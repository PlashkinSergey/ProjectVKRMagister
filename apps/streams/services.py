import logging
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Optional

import numpy as np
from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from core.drift.config import DriftConfig
from core.drift.pipeline import DriftPipeline
from .deps import container
from .models import Detector, DriftEvent, MetricSnapshot, StreamSession

logger = logging.getLogger(__name__)


@dataclass
class AnalysisResult:
    snapshots_count: int
    events_count: int


def build_drift_config(detectors, base_cfg: DriftConfig) -> DriftConfig:
    """Строит DriftConfig, накатывая параметры детекторов из БД поверх env-дефолтов."""
    overrides = {}
    for d in detectors or []:
        params = d.params or {}
        code = d.code

        if code == "adwin":
            if "delta" in params:
                try:
                    overrides["adwin_delta"] = float(params["delta"])
                except (TypeError, ValueError):
                    pass
        elif code == "ks":
            if "threshold" in params:
                try:
                    overrides["ks_threshold"] = float(params["threshold"])
                except (TypeError, ValueError):
                    pass
        elif code == "kl":
            if "threshold" in params:
                try:
                    overrides["kl_threshold"] = float(params["threshold"])
                except (TypeError, ValueError):
                    pass
            if "bins" in params:
                try:
                    overrides["kl_bins"] = int(params["bins"])
                except (TypeError, ValueError):
                    pass
        elif code == "consensus":
            if "lookback" in params:
                try:
                    overrides["consensus_lookback"] = int(params["lookback"])
                except (TypeError, ValueError):
                    pass

    if not overrides:
        return base_cfg
    return replace(base_cfg, **overrides)


def _get_detector_id_map_sync(codes: list[str]) -> dict[str, int]:
    if not codes:
        return {}
    rows = Detector.objects.filter(code__in=codes).values_list("code", "id")
    return {code: pk for code, pk in rows}


def _persist_analysis_tx(
    session_id: int,
    snapshots: list[dict],
    events: list[dict],
    detector_id_map: dict[str, int],
) -> None:
    now = timezone.now()
    with transaction.atomic():
        if snapshots:
            objs = [
                MetricSnapshot(session_id=session_id, **row)
                for row in snapshots
            ]
            MetricSnapshot.objects.bulk_create(objs, ignore_conflicts=True)

        if events:
            event_objs = []
            for ev in events:
                code = ev.get("detector_code")
                detector_id = detector_id_map.get(code)
                if not detector_id:
                    logger.warning(
                        "Детектор '%s' не найден в справочнике — событие пропущено",
                        code,
                    )
                    continue
                event_objs.append(
                    DriftEvent(
                        session_id=session_id,
                        detector_id=detector_id,
                        drift_type=ev.get("drift_type", "concept"),
                        score=float(ev["score"]),
                        threshold=float(ev["threshold"]),
                        confirmed=bool(ev.get("confirmed", True)),
                        details=ev.get("details", {}),
                        seq=ev.get("seq"),
                        detected_at=ev.get("detected_at") or now,
                    )
                )
            if event_objs:
                DriftEvent.objects.bulk_create(
                    event_objs, ignore_conflicts=True
                )

        StreamSession.objects.filter(pk=session_id).update(
            status="finished",
            finished_at=timezone.now(),
        )


class DriftAnalysisService:
    def __init__(
        self,
        session_id: int,
        reference: list[float],
        algorithms: Optional[list[str]] = None,
        detectors=None,
        uow_factory=None,
        cfg: Optional[DriftConfig] = None,
    ):
        self.session_id = session_id
        self.uow_factory = uow_factory or container.uow

        base_cfg = cfg or DriftConfig.from_dict(settings.DRIFT_CONFIG)
        self.cfg = build_drift_config(detectors, base_cfg) if detectors else base_cfg

        self.algorithms = (
            set(algorithms)
            if algorithms
            else {"adwin", "ks", "kl", "consensus"}
        )
        self.pipeline = DriftPipeline(
            reference=np.asarray(reference, dtype=float),
            cfg=self.cfg,
            enabled_algorithms=list(self.algorithms),
        )

    async def analyze(
        self,
        stream: list[float],
        timestamps: Optional[list[datetime]] = None,
    ) -> AnalysisResult:
        snapshots: list[dict] = []
        events: list[dict] = []

        base_time = timezone.now()

        def ts_for_seq(seq: int) -> datetime:
            if timestamps is not None and 0 <= seq < len(timestamps):
                return timestamps[seq]
            return base_time + timedelta(milliseconds=seq * 10)

        for value in stream:
            sig = self.pipeline.push(float(value))

            if sig.snapshot_due:
                ts = ts_for_seq(sig.seq)
                snapshots.append({
                    "seq": sig.seq,
                    "timestamp": ts,
                    "adwin_value": (
                        float(sig.adwin_width)
                        if sig.adwin_width is not None else None
                    ),
                    "adwin_drift": sig.adwin_fired,
                    "ks_statistic": sig.ks_statistic,
                    "ks_pvalue": sig.ks_pvalue,
                    "ks_drift": sig.ks_drift,
                    "kl_value": sig.kl_value,
                    "kl_drift": sig.kl_drift,
                    "mean_value": sig.mean,
                    "std_value": sig.std,
                    "window_size": sig.window_size,
                })

            if sig.events:
                event_ts = ts_for_seq(sig.seq)
                for ev in sig.events:
                    ev_copy = dict(ev)
                    ev_copy["seq"] = sig.seq
                    ev_copy["detected_at"] = event_ts
                    events.append(ev_copy)

        event_codes = list({
            ev["detector_code"]
            for ev in events
            if ev.get("detector_code")
        })
        detector_id_map = await sync_to_async(
            _get_detector_id_map_sync, thread_sensitive=True
        )(event_codes)

        await sync_to_async(_persist_analysis_tx, thread_sensitive=True)(
            self.session_id, snapshots, events, detector_id_map
        )

        logger.info(
            "Анализ сессии #%s: %d срезов, %d событий (алгоритмы: %s)",
            self.session_id,
            len(snapshots),
            len(events),
            ", ".join(sorted(self.algorithms)),
        )
        return AnalysisResult(len(snapshots), len(events))