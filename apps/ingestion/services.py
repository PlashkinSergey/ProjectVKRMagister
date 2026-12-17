import logging
from typing import Optional

from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.streams.deps import container
from apps.streams.models import DataSource, Dataset, StreamSession
from apps.streams.services import DriftAnalysisService
from .parsers import parse_excel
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


def _create_excel_session_tx(
    user_id: int,
    file_obj,
    original_filename: str,
    reference: list[float],
    size_rows: int,
    detector_ids: list[int],
) -> int:
    with transaction.atomic():
        try:
            file_obj.seek(0)
        except Exception:
            pass

        source = DataSource.objects.create(
            name=f"excel:{original_filename}",
            source_type="excel",
            file=file_obj,
            uploaded_by_id=user_id,
        )
        dataset = Dataset.objects.create(
            source=source,
            name=original_filename,
            dataset_type="excel_upload",
            size_rows=size_rows,
        )
        session = StreamSession.objects.create(
            dataset=dataset,
            scenario="excel_upload",
            created_by_id=user_id,
            reference_stats={"reference": reference},
        )
        if detector_ids:
            session.detectors.set(detector_ids)
        return session.id


def _mark_failed_tx(session_id: int) -> None:
    with transaction.atomic():
        StreamSession.objects.filter(pk=session_id).update(
            status="failed", finished_at=timezone.now()
        )


def _send_stream_to_kafka(
    session_id: int, stream: list[float], kafka_cfg: dict
) -> None:
    from core.kafka.producer import KafkaProducerWrapper

    producer = KafkaProducerWrapper(
        bootstrap_servers=kafka_cfg["bootstrap_servers"],
        topic=kafka_cfg["topic_stream"],
    )
    try:
        key = str(session_id)
        for seq, value in enumerate(stream):
            producer.send(
                key,
                {"session_id": session_id, "seq": seq, "value": float(value)},
            )
        producer.send(key, {"session_id": session_id, "type": "eof"})
        producer.flush(timeout=15.0)
    finally:
        try:
            producer.close()
        except Exception:
            logger.exception("Error closing Kafka producer")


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
        kafka_cfg = settings.KAFKA_CONFIG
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

        session_id = await sync_to_async(
            _create_session_tx, thread_sensitive=True
        )(self.user_id, scenario, reference, len(series), detector_ids)

        if kafka_cfg["enable_kafka"]:
            try:
                await sync_to_async(
                    _send_stream_to_kafka, thread_sensitive=True
                )(session_id, stream, kafka_cfg)
            except Exception:
                logger.exception(
                    "Ошибка отправки в Kafka для сессии #%s", session_id
                )
                await sync_to_async(
                    _mark_failed_tx, thread_sensitive=True
                )(session_id)
                raise
        else:
            service = DriftAnalysisService(
                session_id=session_id,
                reference=reference,
                algorithms=detector_codes,
                detectors=selected_detectors,
                uow_factory=self.uow_factory,
            )
            try:
                await service.analyze(stream)
            except Exception:
                logger.exception("Ошибка анализа сессии #%s", session_id)
                await sync_to_async(
                    _mark_failed_tx, thread_sensitive=True
                )(session_id)
                raise

        return session_id


class ExcelSessionService:
    def __init__(self, user, uow_factory=None):
        self.user = user
        self.user_id = getattr(user, "id", None) or getattr(user, "pk", None)
        self.uow_factory = uow_factory or container.uow

    async def create(
        self,
        *,
        file_obj,
        algorithms: Optional[list[str]] = None,
    ) -> int:
        cfg = settings.DRIFT_CONFIG
        ingestion_cfg = settings.INGESTION_CONFIG
        ref_window = cfg["reference_window"]

        original_filename = getattr(file_obj, "name", "upload.xlsx")

        parse_result = await sync_to_async(
            parse_excel, thread_sensitive=True
        )(
            file_obj,
            max_rows=ingestion_cfg["max_rows"],
            max_size_mb=ingestion_cfg["max_size_mb"],
            min_rows=ref_window + 1,
        )
        if not parse_result.ok:
            raise ValueError(
                parse_result.error or "Ошибка парсинга Excel-файла"
            )

        values = parse_result.values
        timestamps = parse_result.timestamps

        reference = values[:ref_window]
        stream = values[ref_window:]
        stream_timestamps = timestamps[ref_window:]

        max_concurrent = settings.INGESTION_CONFIG.get("max_concurrent_sessions", 5)

        async with self.uow_factory() as uow:
            running = await uow.sessions.acount_running_own(self.user)
            if running >= max_concurrent:
                raise ValueError(
                    f"Уже выполняется {running} сессий (лимит {max_concurrent}). "
                    f"Дождитесь завершения или остановите лишние."
                )
            if algorithms:
                selected_detectors = await uow.detectors.alist_by_codes(algorithms)
            else:
                selected_detectors = await uow.detectors.alist_active()

        if not selected_detectors:
            raise ValueError("Не выбрано ни одного активного алгоритма анализа")

        detector_ids = [d.id for d in selected_detectors]
        detector_codes = [d.code for d in selected_detectors]

        session_id = await sync_to_async(
            _create_excel_session_tx, thread_sensitive=True
        )(
            self.user_id,
            file_obj,
            original_filename,
            reference,
            len(values),
            detector_ids,
        )

        service = DriftAnalysisService(
            session_id=session_id,
            reference=reference,
            algorithms=detector_codes,
            detectors=selected_detectors,
            uow_factory=self.uow_factory,
        )
        try:
            await service.analyze(stream, timestamps=stream_timestamps)
        except Exception:
            logger.exception("Ошибка анализа Excel-сессии #%s", session_id)
            await sync_to_async(
                _mark_failed_tx, thread_sensitive=True
            )(session_id)
            raise

        return session_id