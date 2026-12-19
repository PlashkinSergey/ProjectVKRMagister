import json
import re

from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema

from apps.streams.deps import container
from apps.streams.models import Detector, StreamSession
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

VALID_PARAM_SPEC = {
    "adwin": {"delta": ("float", 0, None)},
    "ks": {"threshold": ("float", 0, 1)},
    "kl": {"threshold": ("float", 0, None), "bins": ("int", 2, 1000)},
    "consensus": {"lookback": ("int", 1, 100000)},
}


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
                    "is_active": d.is_active,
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
            "is_active": d.is_active,
        } for d in detectors],
        many=True,
    ).data


def _read_body_sync(request) -> bytes:
    return request.body or b""


async def _require_user(request):
    return await sync_to_async(get_auth_user_sync, thread_sensitive=True)(request)


def _apply_detector_settings(payload_list):
    if not isinstance(payload_list, list):
        raise ValueError("Field 'detectors' must be a list")

    updated: list[str] = []
    with transaction.atomic():
        for item in payload_list:
            if not isinstance(item, dict):
                raise ValueError("Each detector item must be an object")

            code = item.get("code")
            if not isinstance(code, str) or not code:
                raise ValueError("Detector 'code' must be a non-empty string")

            try:
                detector = Detector.objects.get(code=code)
            except Detector.DoesNotExist:
                continue

            spec = VALID_PARAM_SPEC.get(code)
            if spec is None:
                continue

            if "params" not in item:
                new_params = dict(detector.params or {})
            else:
                params_raw = item["params"]
                if not isinstance(params_raw, dict):
                    raise ValueError("Field 'params' must be an object")
                new_params = {}
                for k, v in params_raw.items():
                    if k not in spec:
                        continue
                    kind, lo, hi = spec[k]
                    try:
                        fv = float(v)
                    except (TypeError, ValueError) as exc:
                        raise ValueError(f"Invalid value for param '{k}'") from exc
                    if kind == "int":
                        if not fv.is_integer():
                            raise ValueError(f"Param '{k}' must be an integer")
                        fv = int(fv)
                    if lo is not None and fv < lo:
                        raise ValueError(f"Param '{k}' < {lo}")
                    if hi is not None and fv > hi:
                        raise ValueError(f"Param '{k}' > {hi}")
                    new_params[k] = fv

            if "default_threshold" not in item:
                dt = detector.default_threshold
            else:
                raw_dt = item["default_threshold"]
                if raw_dt is None:
                    dt = None
                else:
                    try:
                        dt = float(raw_dt)
                    except (TypeError, ValueError) as exc:
                        raise ValueError("Invalid default_threshold") from exc
                    if dt < 0:
                        raise ValueError("default_threshold must be >= 0")

            if "is_active" not in item:
                ia = detector.is_active
            else:
                if not isinstance(item["is_active"], bool):
                    raise ValueError("Field 'is_active' must be boolean")
                ia = item["is_active"]

            detector.params = new_params
            detector.default_threshold = dt
            detector.is_active = ia
            detector.save(
                update_fields=["params", "default_threshold", "is_active", "updated_at"]
            )
            updated.append(code)

    return updated


@extend_schema(
    summary="Список сессий анализа",
    description="Возвращает сессии, доступные текущему пользователю.",
    tags=["Sessions"],
    responses={200: OpenApiTypes.OBJECT},
)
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


@extend_schema(
    summary="Детали сессии (GET / PATCH / DELETE)",
    description="Получить, обновить (scenario / status) или удалить сессию.",
    tags=["Sessions"],
    parameters=[
        OpenApiParameter("pk", OpenApiTypes.INT, OpenApiParameter.PATH,
                         description="ID сессии"),
    ],
    responses={200: OpenApiTypes.OBJECT},
)
async def session_detail(request, pk: int, payload=None):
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

    # PATCH: payload может прийти из DRF-обёртки (request.data),
    # иначе читаем body (прямой Django-view).
    if payload is None:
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


@extend_schema(
    summary="Метрики сессии",
    description="Временной ряд метрик (ADWIN / KS / KL / mean / std) по сессии.",
    tags=["Metrics"],
    parameters=[
        OpenApiParameter("pk", OpenApiTypes.INT, OpenApiParameter.PATH),
    ],
    responses={200: OpenApiTypes.OBJECT},
)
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


@extend_schema(
    summary="Справочник активных детекторов",
    tags=["Detectors"],
    responses={200: OpenApiTypes.OBJECT},
)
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


@extend_schema(
    summary="Настройки детекторов (GET / POST)",
    description=(
        "GET — все детекторы + env-дефолты. "
        "POST — обновить params / default_threshold / is_active в транзакции."
    ),
    tags=["Detectors"],
    request=OpenApiTypes.OBJECT,
    responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
)
async def detector_settings(request, payload=None):
    if request.method not in ("GET", "POST"):
        return JsonResponse({"detail": "Method not allowed"}, status=405)

    user = await _require_user(request)
    if not user:
        return JsonResponse({"detail": "Unauthorized"}, status=401)

    if request.method == "GET":
        async with container.uow() as uow:
            detectors = await uow.detectors.alist_all()
        data = await _serialize_detectors(detectors)
        return JsonResponse({
            "results": data,
            "env_defaults": {
                "adwin_delta": settings.DRIFT_CONFIG["adwin_delta"],
                "ks_threshold": settings.DRIFT_CONFIG["ks_threshold"],
                "kl_threshold": settings.DRIFT_CONFIG["kl_threshold"],
                "kl_bins": settings.DRIFT_CONFIG["kl_bins"],
                "consensus_lookback": settings.DRIFT_CONFIG["consensus_lookback"],
            },
        })

    if not is_analyst_user(user):
        return JsonResponse(
            {"detail": "Forbidden: требуется роль analyst или admin"},
            status=403,
        )

    if payload is None:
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

    detectors_payload = payload.get("detectors")
    if not isinstance(detectors_payload, list):
        return JsonResponse({"detail": "Field 'detectors' must be a list"}, status=400)

    try:
        updated = await sync_to_async(
            _apply_detector_settings, thread_sensitive=True
        )(detectors_payload)
    except ValueError as exc:
        return JsonResponse({"detail": str(exc)}, status=400)

    return JsonResponse({"updated": updated}, status=200)