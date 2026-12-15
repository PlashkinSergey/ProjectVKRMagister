from typing import Optional

from asgiref.sync import sync_to_async
from django.db.models import Avg, Count, Q
from django.utils import timezone

from apps.streams.models import (
    DataSource,
    Dataset,
    DriftEvent,
    MetricSnapshot,
    StreamSession,
)
from .base import BaseRepository


def _user_role(user) -> str:
    return getattr(user, "role", None) or "viewer"


def _user_id(user):
    return getattr(user, "id", None) or getattr(user, "pk", None)


def _user_sessions_qs(user):
    role = _user_role(user)
    qs = StreamSession.objects.select_related("dataset").prefetch_related("detectors")
    if role == "admin":
        return qs
    uid = _user_id(user)
    return qs.filter(Q(created_by_id=uid) | Q(shared_with__id=uid)).distinct()


def _filter_by_user(qs, user):
    if _user_role(user) == "admin":
        return qs
    uid = _user_id(user)
    return qs.filter(
        Q(session__created_by_id=uid) | Q(session__shared_with__id=uid)
    ).distinct()


class DataSourceRepository(BaseRepository):
    async def acreate(self, **kwargs) -> DataSource:
        return await DataSource.objects.acreate(**kwargs)


class DatasetRepository(BaseRepository):
    async def acreate(self, **kwargs) -> Dataset:
        return await Dataset.objects.acreate(**kwargs)

    async def aget(self, pk: int) -> Optional[Dataset]:
        try:
            return await Dataset.objects.aget(pk=pk)
        except Dataset.DoesNotExist:
            return None


class StreamSessionRepository(BaseRepository):
    async def acreate(self, **kwargs) -> StreamSession:
        return await StreamSession.objects.acreate(**kwargs)

    async def aget(self, pk: int) -> Optional[StreamSession]:
        try:
            return await StreamSession.objects.aget(pk=pk)
        except StreamSession.DoesNotExist:
            return None

    async def aget_for_user(self, user, pk: int) -> Optional[StreamSession]:
        qs = _user_sessions_qs(user).filter(pk=pk)
        try:
            return await qs.aget()
        except StreamSession.DoesNotExist:
            return None

    async def alist_for_user(self, user, limit: int = 50) -> list[StreamSession]:
        qs = (
            _user_sessions_qs(user)
            .annotate(events_count=Count("events", distinct=True))
            .order_by("-started_at")[:limit]
        )
        return [s async for s in qs]

    async def acount_for_user(self, user) -> int:
        return await _user_sessions_qs(user).acount()

    async def alatest_with_metrics_for_user(self, user) -> Optional[StreamSession]:
        def _sync():
            qs = StreamSession.objects.filter(metrics__isnull=False).distinct()
            if _user_role(user) != "admin":
                uid = _user_id(user)
                qs = qs.filter(
                    Q(created_by_id=uid) | Q(shared_with__id=uid)
                ).distinct()
            return qs.order_by("-started_at").first()

        return await sync_to_async(_sync, thread_sensitive=True)()

    async def afinish(self, session_id: int, status: str = "finished") -> None:
        await StreamSession.objects.filter(pk=session_id).aupdate(
            status=status,
            finished_at=timezone.now(),
        )

    async def aset_detectors(self, session_id: int, detector_ids: list[int]) -> None:
        def _do():
            session = StreamSession.objects.get(pk=session_id)
            session.detectors.set(detector_ids)

        await sync_to_async(_do, thread_sensitive=True)()


class MetricSnapshotRepository(BaseRepository):
    async def abulk_create(self, snapshots: list[MetricSnapshot]) -> list[MetricSnapshot]:
        return await MetricSnapshot.objects.abulk_create(snapshots)

    async def abulk_create_dicts(self, session_id: int, rows: list[dict]) -> None:
        objs = [MetricSnapshot(session_id=session_id, **row) for row in rows]
        await MetricSnapshot.objects.abulk_create(objs)

    async def alist_since(self, session_id: int, since=None) -> list[MetricSnapshot]:
        qs = MetricSnapshot.objects.filter(session_id=session_id)
        if since is not None:
            qs = qs.filter(timestamp__gte=since)
        return [m async for m in qs.order_by("timestamp")]

    async def aavg_ks_pvalue_for_user(self, user) -> Optional[float]:
        def _sync():
            qs = _filter_by_user(MetricSnapshot.objects.all(), user)
            return qs.aggregate(avg=Avg("ks_pvalue"))["avg"]

        return await sync_to_async(_sync, thread_sensitive=True)()


class DriftEventRepository(BaseRepository):
    async def acreate(self, **kwargs) -> DriftEvent:
        return await DriftEvent.objects.acreate(**kwargs)

    async def abulk_create_dicts(self, rows: list[dict]) -> None:
        objs = [DriftEvent(**row) for row in rows]
        await DriftEvent.objects.abulk_create(objs)

    async def alist_for_session(self, session_id: int) -> list[DriftEvent]:
        return [
            e async for e in DriftEvent.objects.filter(session_id=session_id)
            .select_related("detector")
            .order_by("-detected_at")
        ]

    async def alist_recent_for_user(self, user, limit: int = 5) -> list[DriftEvent]:
        qs = _filter_by_user(
            DriftEvent.objects.select_related("detector", "session"), user
        )
        qs = qs.order_by("-detected_at")[:limit]
        return [e async for e in qs]

    async def astats_for_user(self, user) -> dict:
        def _sync():
            qs = _filter_by_user(DriftEvent.objects.all(), user)
            return {
                "total": qs.count(),
                "confirmed": qs.filter(confirmed=True).count(),
            }

        return await sync_to_async(_sync, thread_sensitive=True)()

    async def aalgo_distribution_for_user(self, user) -> list[dict]:
        def _sync():
            qs = _filter_by_user(DriftEvent.objects.all(), user)
            rows = (
                qs.values("detector__code", "detector__name")
                .annotate(count=Count("id"))
                .order_by("-count")
            )
            return [
                {
                    "code": r["detector__code"] or "unknown",
                    "name": r["detector__name"] or "Unknown",
                    "count": r["count"],
                }
                for r in rows
            ]

        return await sync_to_async(_sync, thread_sensitive=True)()