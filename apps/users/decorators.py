from dataclasses import dataclass
from functools import wraps

from asgiref.sync import sync_to_async
from django.contrib.auth.views import redirect_to_login


@dataclass(frozen=True)
class AuthUser:
    id: int
    username: str
    role: str
    is_authenticated: bool = True
    is_staff: bool = False
    is_superuser: bool = False


def get_auth_user_sync(request):
    """
    Синхронная функция: безопасно вычисляет request.user и profile.role.
    Должна вызываться только через sync_to_async.
    """
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return None

    from apps.users.models import Profile

    try:
        profile = user.profile
    except (Profile.DoesNotExist, AttributeError):
        default_role = "admin" if getattr(user, "is_superuser", False) else "viewer"
        profile, _ = Profile.objects.get_or_create(
            user=user,
            defaults={"role": default_role},
        )

    return AuthUser(
        id=user.pk,
        username=user.get_username(),
        role=profile.role,
        is_authenticated=True,
        is_staff=bool(getattr(user, "is_staff", False)),
        is_superuser=bool(getattr(user, "is_superuser", False)),
    )


def async_login_required(view_func):
    """Аналог @login_required для async def-вьюшек в Django 4.2."""

    @wraps(view_func)
    async def _wrapped_view(request, *args, **kwargs):
        auth_user = await sync_to_async(
            get_auth_user_sync, thread_sensitive=True
        )(request)

        if not auth_user:
            return redirect_to_login(request.get_full_path())

        request.auth_user = auth_user
        return await view_func(request, *args, **kwargs)

    return _wrapped_view