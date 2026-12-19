"""DRF-обёртки над async-функциями apps.streams.api для Swagger."""
import logging

from asgiref.sync import async_to_sync
from django.http import JsonResponse
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework.views import APIView

from .api import (
    detector_settings as detector_settings_async,
    detectors_catalog as detectors_catalog_async,
    session_detail as session_detail_async,
    session_metrics as session_metrics_async,
    sessions_list as sessions_list_async,
)

logger = logging.getLogger(__name__)


def _unwrap(request):
    return getattr(request, "_request", request)


class SessionsListView(APIView):
    @extend_schema(
        summary="Список сессий анализа",
        description="Возвращает сессии, доступные текущему пользователю.",
        tags=["Sessions"],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        return async_to_sync(sessions_list_async)(_unwrap(request))


class SessionDetailView(APIView):
    @extend_schema(
        summary="Детали сессии",
        description="Получить сессию и список её событий дрейфа.",
        tags=["Sessions"],
        parameters=[
            OpenApiParameter("pk", OpenApiTypes.INT, OpenApiParameter.PATH,
                             description="ID сессии"),
        ],
        responses={200: OpenApiTypes.OBJECT, 404: OpenApiTypes.OBJECT},
    )
    def get(self, request, pk: int):
        return async_to_sync(session_detail_async)(_unwrap(request), pk)

    @extend_schema(
        summary="Обновить сессию",
        description="Разрешены поля scenario и status.",
        tags=["Sessions"],
        parameters=[
            OpenApiParameter("pk", OpenApiTypes.INT, OpenApiParameter.PATH),
        ],
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
    )
    def patch(self, request, pk: int):
        try:
            return async_to_sync(session_detail_async)(
                _unwrap(request), pk, payload=request.data
            )
        except Exception as exc:
            logger.exception("SessionDetailView.patch failed: %s", exc)
            return JsonResponse({"detail": f"Internal error: {exc}"}, status=500)

    @extend_schema(
        summary="Удалить сессию",
        tags=["Sessions"],
        parameters=[
            OpenApiParameter("pk", OpenApiTypes.INT, OpenApiParameter.PATH),
        ],
        responses={204: None},
    )
    def delete(self, request, pk: int):
        return async_to_sync(session_detail_async)(_unwrap(request), pk)


class SessionMetricsView(APIView):
    @extend_schema(
        summary="Метрики сессии",
        description="Временной ряд метрик (ADWIN / KS / KL / mean / std).",
        tags=["Metrics"],
        parameters=[
            OpenApiParameter("pk", OpenApiTypes.INT, OpenApiParameter.PATH),
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request, pk: int):
        return async_to_sync(session_metrics_async)(_unwrap(request), pk)


class DetectorsCatalogView(APIView):
    @extend_schema(
        summary="Справочник активных детекторов",
        tags=["Detectors"],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        return async_to_sync(detectors_catalog_async)(_unwrap(request))


class DetectorSettingsView(APIView):
    @extend_schema(
        summary="Настройки детекторов (GET)",
        description="Все детекторы + env-дефолты.",
        tags=["Detectors"],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        return async_to_sync(detector_settings_async)(_unwrap(request))

    @extend_schema(
        summary="Обновить настройки детекторов",
        description="Обновляет params / default_threshold / is_active в транзакции.",
        tags=["Detectors"],
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        try:
            return async_to_sync(detector_settings_async)(
                _unwrap(request), payload=request.data
            )
        except Exception as exc:
            logger.exception("DetectorSettingsView.post failed: %s", exc)
            return JsonResponse({"detail": f"Internal error: {exc}"}, status=500)