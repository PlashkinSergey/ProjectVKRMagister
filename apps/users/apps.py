from django.apps import AppConfig


class UsersConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.users"

    def ready(self):
        from . import signals  # noqa: F401

        from django.contrib import admin
        from .permissions import is_admin_user

        def _has_admin_permission(request):
            return is_admin_user(getattr(request, "user", None))

        admin.site.has_permission = _has_admin_permission