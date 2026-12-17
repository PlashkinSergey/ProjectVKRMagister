from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.contrib.auth.views import redirect_to_login
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

handler400 = "config.error_views.error_400"
handler403 = "config.error_views.error_403"
handler404 = "config.error_views.error_404"
handler500 = "config.error_views.error_500"


def _admin_only(view_func):
    """Пускать к схеме и Swagger UI только администраторов."""
    def wrapped(request, *args, **kwargs):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return redirect_to_login(request.get_full_path())

        from apps.users.permissions import is_admin_user
        if not is_admin_user(user):
            from config.error_views import error_403
            return error_403(request)

        return view_func(request, *args, **kwargs)
    return wrapped


@_admin_only
def schema_view(request, *args, **kwargs):
    return SpectacularAPIView.as_view()(request, *args, **kwargs)


@_admin_only
def swagger_view(request, *args, **kwargs):
    return SpectacularSwaggerView.as_view(url_name="schema")(request, *args, **kwargs)


urlpatterns = [
    path("admin/", admin.site.urls),
    path(
        "login/",
        auth_views.LoginView.as_view(template_name="registration/login.html"),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),

    # Swagger (доступ только администраторам)
    path("api/schema/", schema_view, name="schema"),
    path("api/docs/", swagger_view, name="swagger-ui"),

    path("api/v1/", include("apps.streams.urls")),
    path("ingest/", include("apps.ingestion.urls")),
    path("", include("apps.dashboard.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)