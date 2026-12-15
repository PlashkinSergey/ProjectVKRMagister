import json
import logging

from asgiref.sync import sync_to_async
from django.http import JsonResponse

from apps.ingestion.services import SyntheticSessionService
from apps.streams.serializers import SyntheticRequestSerializer
from apps.users.decorators import get_auth_user_sync

logger = logging.getLogger(__name__)


def _read_body_sync(request) -> bytes:
    return request.body or b""


def _validate_serializer_sync(ser) -> tuple[bool, dict]:
    if ser.is_valid():
        return True, dict(ser.validated_data)
    return False, dict(ser.errors)


async def synthetic_create(request):
    if request.method != "POST":
        return JsonResponse({"detail": "Method not allowed"}, status=405)

    user = await sync_to_async(get_auth_user_sync, thread_sensitive=True)(request)
    if not user:
        return JsonResponse({"detail": "Unauthorized"}, status=401)

    if user.role not in ("admin", "analyst"):
        return JsonResponse(
            {"detail": "Forbidden: требуется роль analyst или admin"},
            status=403,
        )

    raw_body = await sync_to_async(_read_body_sync, thread_sensitive=True)(request)
    try:
        payload = json.loads(raw_body or b"{}")
    except ValueError:
        return JsonResponse({"detail": "Invalid JSON body"}, status=400)

    ser = SyntheticRequestSerializer(data=payload)
    is_valid, result = await sync_to_async(
        _validate_serializer_sync, thread_sensitive=True
    )(ser)

    if not is_valid:
        return JsonResponse(
            {"detail": "Validation error", "errors": result}, status=400
        )

    try:
        service = SyntheticSessionService(user=user)
        session_id = await service.create(
            scenario=result["scenario"],
            n=result["n"],
            seed=result.get("seed"),
            algorithms=result["algorithms"],
        )
    except ValueError as exc:
        return JsonResponse({"detail": str(exc)}, status=400)
    except Exception as exc:
        logger.exception("Ошибка запуска синтетического потока: %s", exc)
        return JsonResponse({"detail": f"Internal error: {exc}"}, status=500)

    return JsonResponse({"session_id": session_id}, status=201)