import json
import logging

from asgiref.sync import sync_to_async
from django.http import JsonResponse
from drf_spectacular.utils import OpenApiTypes, extend_schema

from apps.ingestion.services import (
    ExcelSessionService,
    SyntheticSessionService,
)
from apps.streams.serializers import SyntheticRequestSerializer
from apps.users.decorators import get_auth_user_sync
from apps.users.permissions import is_analyst_user

logger = logging.getLogger(__name__)

VALID_ALGORITHMS = {"adwin", "ks", "kl", "consensus"}


def _read_body_sync(request) -> bytes:
    return request.body or b""


def _validate_serializer_sync(ser) -> tuple[bool, dict]:
    if ser.is_valid():
        return True, dict(ser.validated_data)
    return False, dict(ser.errors)


def _read_upload_sync(request):
    file_obj = request.FILES.get("file")
    algorithms = []
    if hasattr(request.POST, "getlist"):
        algorithms = request.POST.getlist("algorithms")
    else:
        raw = request.POST.get("algorithms")
        if raw:
            algorithms = [raw]
    algorithms = [a for a in algorithms if a in VALID_ALGORITHMS]
    return file_obj, algorithms


def _check_json_content_type(request) -> bool:
    return (request.content_type or "").lower().split(";")[0].strip() == "application/json"


@extend_schema(
    summary="Создать синтетическую сессию",
    description=(
        "Генерирует поток с заданным сценарием дрейфа и запускает анализ "
        "выбранными алгоритмами. Возвращает ID созданной сессии."
    ),
    tags=["Ingestion"],
    request=OpenApiTypes.OBJECT,
    responses={201: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
)
async def synthetic_create(request, payload=None):
    if request.method != "POST":
        return JsonResponse({"detail": "Method not allowed"}, status=405)

    user = await sync_to_async(get_auth_user_sync, thread_sensitive=True)(request)
    if not user:
        return JsonResponse({"detail": "Unauthorized"}, status=401)

    if not is_analyst_user(user):
        return JsonResponse(
            {"detail": "Forbidden: требуется роль analyst или admin"},
            status=403,
        )

    # Если payload уже передан (из DRF-обёртки), body не читаем —
    # иначе получим RawPostDataException при уже распарсенном потоке.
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
            return JsonResponse({"detail": "Invalid JSON body"}, status=400)

    if not isinstance(payload, dict):
        return JsonResponse({"detail": "JSON payload must be an object"}, status=400)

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


@extend_schema(
    summary="Загрузить Excel и запустить анализ",
    description=(
        "Принимает multipart: file (.xlsx с колонками time и value) и "
        "algorithms[] (несколько значений). Возвращает ID сессии."
    ),
    tags=["Ingestion"],
    request={"multipart/form-data": OpenApiTypes.OBJECT},
    responses={201: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
)
async def excel_create(request):
    if request.method != "POST":
        return JsonResponse({"detail": "Method not allowed"}, status=405)

    user = await sync_to_async(get_auth_user_sync, thread_sensitive=True)(request)
    if not user:
        return JsonResponse({"detail": "Unauthorized"}, status=401)

    if not is_analyst_user(user):
        return JsonResponse(
            {"detail": "Forbidden: требуется роль analyst или admin"},
            status=403,
        )

    file_obj, algorithms = await sync_to_async(
        _read_upload_sync, thread_sensitive=True
    )(request)

    if file_obj is None:
        return JsonResponse({"detail": "Файл не загружен"}, status=400)
    if not algorithms:
        return JsonResponse(
            {"detail": "Выберите хотя бы один корректный алгоритм"}, status=400
        )

    try:
        service = ExcelSessionService(user=user)
        session_id = await service.create(
            file_obj=file_obj,
            algorithms=algorithms,
        )
    except ValueError as exc:
        return JsonResponse({"detail": str(exc)}, status=400)
    except Exception as exc:
        logger.exception("Ошибка обработки Excel-файла: %s", exc)
        return JsonResponse({"detail": f"Internal error: {exc}"}, status=500)

    return JsonResponse({"session_id": session_id}, status=201)