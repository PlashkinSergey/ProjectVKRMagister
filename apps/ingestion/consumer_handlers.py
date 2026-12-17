import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.streams.models import Detector, DriftEvent, MetricSnapshot, StreamSession
from apps.streams.services import build_drift_config
from core.drift.config import DriftConfig
from core.drift.pipeline import DriftPipeline

logger = logging.getLogger(__name__)


@dataclass
class SessionState:
    session_id: int
    pipeline: DriftPipeline
    base_time: datetime
    snapshots: list[dict] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    flushed_snapshots: int = 0


class StreamProcessor:
    def __init__(self):
        self.states: dict[int, SessionState] = {}
        self.cfg = DriftConfig.from_dict(settings.DRIFT_CONFIG)
        self.flush_every = settings.KAFKA_CONFIG.get("flush_every", 500)

    def _load_session_state(self, session_id: int) -> Optional[SessionState]:
        try:
            session = (
                StreamSession.objects
                .select_related("dataset")
                .prefetch_related("detectors")
                .get(pk=session_id, status="running")
            )
        except StreamSession.DoesNotExist:
            logger.warning("Session %s not found or not running", session_id)
            return None

        reference = session.reference_stats.get("reference", [])
        if not reference:
            logger.warning("Session %s has empty reference", session_id)
            return None

        detectors = list(session.detectors.all())
        enabled = (
            [d.code for d in detectors]
            if detectors
            else ["adwin", "ks", "kl", "consensus"]
        )

        cfg = (
            build_drift_config(detectors, self.cfg)
            if detectors
            else self.cfg
        )

        pipeline = DriftPipeline(
            reference=reference,
            cfg=cfg,
            enabled_algorithms=enabled,
        )
        return SessionState(
            session_id=session_id,
            pipeline=pipeline,
            base_time=timezone.now(),
        )

    def _mark_session_failed(self, session_id: int, reason: str) -> None:
        updated = StreamSession.objects.filter(
            pk=session_id, status="running"
        ).update(status="failed", finished_at=timezone.now())
        logger.error(
            "Session #%s marked as failed (%s); rows updated: %s",
            session_id, reason, updated,
        )

    def _flush_snapshots(self, state: SessionState) -> None:
        if not state.snapshots:
            return
        with transaction.atomic():
            objs = [
                MetricSnapshot(session_id=state.session_id, **row)
                for row in state.snapshots
            ]
            MetricSnapshot.objects.bulk_create(objs, ignore_conflicts=True)
        state.flushed_snapshots += len(state.snapshots)
        state.snapshots.clear()

    def handle(self, payload: dict) -> bool:
        session_id = payload.get("session_id")
        if session_id is None:
            logger.warning("Message without session_id: %s", payload)
            return True

        state = self.states.get(session_id)
        if state is None:
            state = self._load_session_state(session_id)
            if state is None:
                self._mark_session_failed(
                    session_id, "no reference or session not running"
                )
                return True
            self.states[session_id] = state

        msg_type = payload.get("type")
        if msg_type == "eof":
            self._finalize(state)
            return True

        value = payload.get("value")
        if value is None:
            logger.warning("Message without value: %s", payload)
            return True

        try:
            val = float(value)
        except (TypeError, ValueError):
            logger.warning("Invalid value type: %r", value)
            return True

        sig = state.pipeline.push(val)
        ts = state.base_time + timedelta(milliseconds=sig.seq * 10)

        if sig.snapshot_due:
            state.snapshots.append({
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

            if len(state.snapshots) >= self.flush_every:
                self._flush_snapshots(state)

        if sig.events:
            for ev in sig.events:
                ev_copy = dict(ev)
                ev_copy["seq"] = sig.seq
                ev_copy["detected_at"] = ts
                state.events.append(ev_copy)

        return False

    def _finalize(self, state: SessionState) -> None:
        detector_codes = list({
            ev["detector_code"]
            for ev in state.events
            if ev.get("detector_code")
        })
        detector_map: dict[str, int] = {}
        if detector_codes:
            detector_map = dict(
                Detector.objects
                .filter(code__in=detector_codes)
                .values_list("code", "id")
            )

        now = timezone.now()
        try:
            with transaction.atomic():
                updated = StreamSession.objects.filter(
                    pk=state.session_id, status="running"
                ).update(status="finished", finished_at=now)

                if updated == 0:
                    logger.warning(
                        "Session #%s is not running — finalize skipped",
                        state.session_id,
                    )
                    return

                if state.snapshots:
                    objs = [
                        MetricSnapshot(session_id=state.session_id, **row)
                        for row in state.snapshots
                    ]
                    MetricSnapshot.objects.bulk_create(objs, ignore_conflicts=True)

                if state.events:
                    event_objs = []
                    for ev in state.events:
                        detector_id = detector_map.get(ev["detector_code"])
                        if not detector_id:
                            logger.warning(
                                "Detector '%s' not found — event skipped",
                                ev["detector_code"],
                            )
                            continue
                        event_objs.append(
                            DriftEvent(
                                session_id=state.session_id,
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
        finally:
            self.states.pop(state.session_id, None)

        logger.info(
            "Session #%s finalized: %d snapshots total, %d events",
            state.session_id,
            state.flushed_snapshots + len(state.snapshots),
            len(state.events),
        )