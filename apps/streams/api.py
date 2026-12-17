import json
import re

from asgiref.sync import sync_to_async
from django.http import HttpResponse, JsonResponse

from apps.streams.deps import container
from apps.streams.models import StreamSession
from apps.users.decorators import get_auth_user_sync
from apps.users.permissions import is_analyst_user
from .serializers import (
    DetectorSerializer,
    DriftEventSerializer,
    MetricPointSerializer,
    SessionListItemSerializer,
)

MAX_PK = 2**63 - 1
SCENARIO_RE = re.compile(r"^[a-zA-Z0-9_\-]{1,64}$")


def _valid_pk(pk: int) -> bool:
    return isinstance(pk, int) and 0 < pk <= MAX_PK


def _check_json_content_type(request) -> bool:
    return (request.content_type or "").lower().split(";")[0].strip() == "application/json"


@sync_to_async(thread_sensitive=True)
def _serialize_sessions(sessions):
    out = []
    for s in sessions:
        out.append({
            "id": s.id,
            "name": s.dataset.name,
            "source_type": s.dataset.dataset_type,
            "scenario": s.scenario or s.dataset.dataset_type,
            "status": s.status,
            "started_at": s.started_at,
            "points_count": s.dataset.size_rows,
            "events_count": getattr(s, "events_count", 0),
            "detectors": [
                {
                    "code": d.code,
                    "name": d.name,
                    "kind": d.kind,
                    "description": d.description,
                    "default_threshold": d.default_threshold,
                    "params": d.params,
                }
                for d in s.detectors.all()
            ],
        })
    return SessionListItemSerializer(out, many=True).data


@sync_to_async(thread_sensitive=True)
def _serialize_metrics(metrics):
    return MetricPointSerializer(
        [{
            "seq": m.seq,
            "timestamp": m.timestamp,
            "adwin_value": m.adwin_value,
            "adwin_drift": m.adwin_drift,
            "ks_statistic": m.ks_statistic,
            "ks_pvalue": m.ks_pvalue,
            "ks_drift": m.ks_drift,
            "kl_value": m.kl_value,
            "kl_drift": m.kl_drift,
            "mean_value": m.mean_value,
            "std_value": m.std_value,
            "window_size": m.window_size,
        } for m in metrics],
        many=True,
    ).data


@sync_to_async(thread_sensitive=True)
def _serialize_events(events):
    return DriftEventSerializer(
        [{
            "id": e.id,
            "seq": e.seq,
            "detected_at": e.detected_at,
            "algorithm": e.detector.code,
            "drift_type": e.drift_type,
            "score": e.score,
            "threshold": e.threshold,
            "confirmed": e.confirmed,
            "details": e.details,
        } for e in events],
        many=True,
    ).data


@sync_to_async(thread_sensitive=True)
def _serialize_detectors(detectors):
    return DetectorSerializer(
        [{
            "code": d.code,
            "name": d.name,
            "kind": d.kind,
            "description": d.description,
            "default_threshold": d.default_threshold,
            "params": d.params,
        } for d in detectors],
        many=True,
    ).data


def _read_body_sync(request) -> bytes:
    return request.body or b""


async def _require_user(request):
    return await sync_to_async(get_auth_user_sync, thread_sensitive=True)(request)


async def sessions_list(request):
    if request.method != "GET":
        return JsonResponse({"detail": "Method not allowed"}, status=405)

    user = await _require_user(request)
    if not user:
        return JsonResponse({"detail": "Unauthorized"}, status=401)

    async with container.uow() as uow:
        sessions = await uow.sessions.alist_for_user(user, limit=100)

    data = await _serialize_sessions(sessions)
    return JsonResponse({"results": data})


async def session_detail(request, pk: int):
    if request.method not in ("GET", "PATCH", "DELETE"):
        return JsonResponse({"detail": "Method not allowed"}, status=405)

    if not _valid_pk(pk):
        return JsonResponse({"detail": "Not found"}, status=404)

    user = await _require_user(request)
    if not user:
        return JsonResponse({"detail": "Unauthorized"}, status=401)

    async with container.uow() as uow:
        session = await uow.sessions.aget_for_user(user, pk)

    if not session:
        return JsonResponse({"detail": "Not found"}, status=404)

    if request.method in ("PATCH", "DELETE"):
        if not is_analyst_user(user):
            return JsonResponse({"detail": "Forbidden"}, status=403)
        if user.role != "admin" and session.created_by_id != user.id:
            return JsonResponse({"detail": "Forbidden"}, status=403)

    if request.method == "GET":
        async with container.uow() as uow:
            events = await uow.events.alist_for_session(pk)
        data = await _serialize_sessions([session])
        events_data = await _serialize_events(events)
        return JsonResponse({"session": data[0], "events": events_data})

    if request.method == "DELETE":
        await StreamSession.objects.filter(pk=pk).adelete()
        return HttpResponse(status=204)

    if not _check_json_content_type(request):
        return JsonResponse(
            {"detail": "Unsupported Media Type: ожидается application/json"},
            status=415,
        )

    raw_body = await sync_to_async(_read_body_sync, thread_sensitive=True)(request)
    try:
        payload = json.loads(raw_body or b"{}")
    except ValueError:
        return JsonResponse({"detail": "Invalid JSON"}, status=400)

    if not isinstance(payload, dict):
        return JsonResponse({"detail": "JSON payload must be an object"}, status=400)

    allowed = {"scenario", "status"}
    updates = {k: v for k, v in payload.items() if k in allowed}
    if not updates:
        return JsonResponse({"detail": "No allowed fields"}, status=400)

    if "status" in updates:
        if updates["status"] not in StreamSession.Status.values:
            return JsonResponse({"detail": "Invalid status"}, status=400)

    if "scenario" in updates:
        val = updates["scenario"]
        if not isinstance(val, str) or not SCENARIO_RE.match(val):
            return JsonResponse({"detail": "Invalid scenario"}, status=400)

    await StreamSession.objects.filter(pk=pk).aupdate(**updates)
    return JsonResponse({"updated": updates})


async def session_metrics(request, pk: int):
    if request.method != "GET":
        return JsonResponse({"detail": "Method not allowed"}, status=405)

    if not _valid_pk(pk):
        return JsonResponse({"detail": "Not found"}, status=404)

    user = await _require_user(request)
    if not user:
        return JsonResponse({"detail": "Unauthorized"}, status=401)

    async with container.uow() as uow:
        session = await uow.sessions.aget_for_user(user, pk)
    if not session:
        return JsonResponse({"detail": "Not found"}, status=404)

    async with container.uow() as uow:
        metrics = await uow.metrics.alist_since(pk)

    data = await _serialize_metrics(metrics)
    return JsonResponse({"results": data})


async def detectors_catalog(request):
    if request.method != "GET":
        return JsonResponse({"detail": "Method not allowed"}, status=405)

    user = await _require_user(request)
    if not user:
        return JsonResponse({"detail": "Unauthorized"}, status=401)

    async with container.uow() as uow:
        detectors = await uow.detectors.alist_active()

    data = await _serialize_detectors(detectors)
    return JsonResponse({"results": data})