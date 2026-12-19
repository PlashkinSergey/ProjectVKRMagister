"""DRF-обёртки над async-функциями apps.ingestion.api для Swagger.

SyntheticCreateView передаёт уже распарсенный DRF'ом payload (request.data),
чтобы не читать request.body повторно (иначе RawPostDataException).

ExcelCreateView использует MultiPartParser и берёт file/algorithms из
исходного Django-запроса (request._request.FILES/POST), которые уже
заполнены во время CSRF-проверки.
"""
import logging

from asgiref.sync import async_to_sync
from django.http import JsonResponse
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.views import APIView

from apps.ingestion.api import VALID_ALGORITHMS
from apps.ingestion.api import synthetic_create as synthetic_create_async
from apps.ingestion.services import ExcelSessionService
from apps.users.decorators import get_auth_user_sync
from apps.users.permissions import is_analyst_user

logger = logging.getLogger(__name__)


def _unwrap(request):
    return getattr(request, "_request", request)


async def _run_excel_service(user, file_obj, algorithms):
    service = ExcelSessionService(user=user)
    return await service.create(file_obj=file_obj, algorithms=algorithms)


class SyntheticCreateView(APIView):
    @extend_schema(
        summary="Создать синтетическую сессию",
        description=(
            "JSON: {scenario, n, seed?, algorithms: [adwin|ks|kl|consensus, ...]}. "
            "Возвращает ID созданной сессии."
        ),
        tags=["Ingestion"],
        request=OpenApiTypes.OBJECT,
        responses={201: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        django_request = _unwrap(request)
        try:
            return async_to_sync(synthetic_create_async)(
                django_request, payload=request.data
            )
        except Exception as exc:
            logger.exception("SyntheticCreateView failed: %s", exc)
            return JsonResponse({"detail": f"Internal error: {exc}"}, status=500)


class ExcelCreateView(APIView):
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        summary="Загрузить Excel и запустить анализ",
        description=(
            "multipart/form-data: file (.xlsx с колонками time и value), "
            "algorithms — можно несколько значений. Возвращает ID сессии."
        ),
        tags=["Ingestion"],
        request={"multipart/form-data": OpenApiTypes.OBJECT},
        responses={201: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        django_request = _unwrap(request)
        try:
            user = get_auth_user_sync(django_request)
            if not user:
                return JsonResponse({"detail": "Unauthorized"}, status=401)
            if not is_analyst_user(user):
                return JsonResponse(
                    {"detail": "Forbidden: требуется роль analyst или admin"},
                    status=403,
                )

            file_obj = django_request.FILES.get("file")
            if file_obj is None:
                return JsonResponse({"detail": "Файл не загружен"}, status=400)

            algorithms_raw = []
            if hasattr(django_request.POST, "getlist"):
                algorithms_raw = django_request.POST.getlist("algorithms")
            else:
                raw = django_request.POST.get("algorithms")
                if raw:
                    algorithms_raw = [raw]
            algorithms = [a for a in algorithms_raw if a in VALID_ALGORITHMS]

            if not algorithms:
                return JsonResponse(
                    {"detail": "Выберите хотя бы один корректный алгоритм"},
                    status=400,
                )

            session_id = async_to_sync(_run_excel_service)(
                user, file_obj, algorithms
            )
        except ValueError as exc:
            return JsonResponse({"detail": str(exc)}, status=400)
        except Exception as exc:
            logger.exception("Ошибка обработки Excel-файла: %s", exc)
            return JsonResponse(
                {"detail": f"Internal error: {exc}"}, status=500
            )

        return JsonResponse({"session_id": session_id}, status=201)