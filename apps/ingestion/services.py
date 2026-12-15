import logging
from typing import Optional

from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import transaction

from apps.streams.deps import container
from apps.streams.models import DataSource, Dataset, StreamSession
from apps.streams.services import DriftAnalysisService
from .synthetic import generate_scenario

logger = logging.getLogger(__name__)


def _create_session_tx(
    user_id: int,
    scenario: str,
    reference: list[float],
    size_rows: int,
    detector_ids: list[int],
) -> int:
    with transaction.atomic():
        source = DataSource.objects.create(
            name=f"synthetic:{scenario}",
            source_type="synthetic",
            uploaded_by_id=user_id,
        )
        dataset = Dataset.objects.create(
            source=source,
            name=f"Синтетика: {scenario}",
            dataset_type="synthetic",
            size_rows=size_rows,
        )
        session = StreamSession.objects.create(
            dataset=dataset,
            scenario=scenario,
            created_by_id=user_id,
            reference_stats={"reference": reference},
        )
        if detector_ids:
            session.detectors.set(detector_ids)
        return session.id


def _mark_failed_tx(session_id: int) -> None:
    with transaction.atomic():
        StreamSession.objects.filter(pk=session_id).update(status="failed")


class SyntheticSessionService:
    def __init__(self, user, uow_factory=None):
        self.user = user
        self.user_id = getattr(user, "id", None) or getattr(user, "pk", None)
        self.uow_factory = uow_factory or container.uow

    async def create(
        self,
        *,
        scenario: str,
        n: int,
        seed: Optional[int] = None,
        algorithms: Optional[list[str]] = None,
    ) -> int:
        cfg = settings.DRIFT_CONFIG
        ref_window = cfg["reference_window"]

        series = generate_scenario(scenario, n, seed=seed)
        if len(series) <= ref_window:
            raise ValueError(
                f"Количество точек ({len(series)}) должно быть больше "
                f"размера эталонного окна ({ref_window})"
            )

        reference = series[:ref_window]
        stream = series[ref_window:]

        async with self.uow_factory() as uow:
            if algorithms:
                selected_detectors = await uow.detectors.alist_by_codes(algorithms)
            else:
                selected_detectors = await uow.detectors.alist_active()

        if not selected_detectors:
            raise ValueError("Не выбрано ни одного активного алгоритма анализа")

        detector_ids = [d.id for d in selected_detectors]
        detector_codes = [d.code for d in selected_detectors]

        session_id = await sync_to_async(_create_session_tx, thread_sensitive=True)(
            self.user_id, scenario, reference, len(series), detector_ids
        )

        service = DriftAnalysisService(
            session_id=session_id,
            reference=reference,
            algorithms=detector_codes,
            uow_factory=self.uow_factory,
        )

        try:
            await service.analyze(stream)
        except Exception:
            logger.exception("Ошибка анализа сессии #%s", session_id)
            await sync_to_async(_mark_failed_tx, thread_sensitive=True)(session_id)
            raise

        return session_id