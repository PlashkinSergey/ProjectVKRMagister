"""Middleware: контекст запроса, логирование 4xx/5xx, защита /admin."""
import logging
import time
import uuid

logger = logging.getLogger("drift.requests")


class RequestContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.request_id = request_id
        start = time.perf_counter()
        try:
            response = self.get_response(request)
        except Exception:
            duration = time.perf_counter() - start
            logger.exception(
                "Unhandled exception: method=%s path=%s duration_ms=%.1f request_id=%s",
                request.method, request.path, duration * 1000, request_id,
            )
            raise

        duration = time.perf_counter() - start
        response["X-Request-ID"] = request_id

        status = response.status_code
        if status >= 400:
            user = getattr(request, "user", None)
            username = (
                user.get_username()
                if user is not None and getattr(user, "is_authenticated", False)
                else "anonymous"
            )
            log_fn = logger.warning if status < 500 else logger.error
            log_fn(
                "HTTP %s: method=%s path=%s duration_ms=%.1f user=%s request_id=%s",
                status, request.method, request.path,
                duration * 1000, username, request_id,
            )
        return response


class AdminAccessMiddleware:
    """Запрещает доступ к /admin для не-администраторов."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path or ""
        if not path.startswith("/admin"):
            return self.get_response(request)

        if path.startswith("/admin/logout"):
            return self.get_response(request)

        from apps.users.permissions import is_admin_user

        user = getattr(request, "user", None)
        is_authenticated = bool(user and getattr(user, "is_authenticated", False))
        is_admin = is_admin_user(user) if is_authenticated else False

        if is_authenticated and not is_admin:
            from config.error_views import error_403
            return error_403(request)

        return self.get_response(request)