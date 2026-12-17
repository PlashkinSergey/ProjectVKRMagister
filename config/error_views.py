"""Кастомные обработчики ошибок: JSON для API-путей, HTML для страниц."""
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import requires_csrf_token


def _is_api(request) -> bool:
    path = getattr(request, "path", "") or ""
    return path.startswith("/api/") or path.startswith("/ingest/api/")


def _render_error(request, status: int, title: str, message: str):
    request_id = getattr(request, "request_id", None)
    if _is_api(request):
        return JsonResponse(
            {"detail": message, "status": status, "request_id": request_id},
            status=status,
        )
    return render(
        request,
        "errors/error.html",
        {
            "status": status,
            "title": title,
            "message": message,
            "request_id": request_id,
        },
        status=status,
    )


@requires_csrf_token
def error_400(request, exception=None):
    return _render_error(
        request, 400, "Некорректный запрос",
        "Запрос содержит некорректные данные.",
    )


@requires_csrf_token
def error_403(request, exception=None):
    return _render_error(
        request, 403, "Доступ запрещён",
        "У вас нет прав для доступа к этому ресурсу.",
    )


@requires_csrf_token
def error_404(request, exception=None):
    return _render_error(
        request, 404, "Страница не найдена",
        "Запрошенная страница или объект не найдены.",
    )


@requires_csrf_token
def error_500(request):
    return _render_error(
        request, 500, "Внутренняя ошибка",
        "Произошла непредвиденная ошибка. Мы уже разбираемся.",
    )