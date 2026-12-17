"""Утилиты для проверки ролей пользователя."""


def get_user_role(user) -> str:
    if not user or not getattr(user, "is_authenticated", False):
        return "anonymous"

    # AuthUser из apps.users.decorators — роль хранится прямо в .role
    direct = getattr(user, "role", None)
    if isinstance(direct, str) and direct:
        return direct

    # Django User — роль в profile.role
    try:
        return user.profile.role or "viewer"
    except Exception:
        pass

    return "admin" if getattr(user, "is_superuser", False) else "viewer"


def is_admin_user(user) -> bool:
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False):
        return True
    return get_user_role(user) == "admin"


def is_analyst_user(user) -> bool:
    if is_admin_user(user):
        return True
    return get_user_role(user) == "analyst"