"""Reusable server-side role checks for views and application services."""
from functools import wraps

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


def user_has_role(user, *roles):
    """Return whether an active user has one of the requested roles."""
    if not getattr(user, "is_authenticated", False) or not getattr(user, "is_active", False):
        return False
    return bool(getattr(user, "is_superuser", False) or getattr(user, "role", None) in roles)


def role_required(*roles):
    """Require authentication and an allowed role; deny authenticated mismatches."""
    if not roles:
        raise ValueError("role_required must be given at least one role")

    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if not getattr(request.user, "is_authenticated", False):
                return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
            if not user_has_role(request.user, *roles):
                raise PermissionDenied("You do not have permission to access this page.")
            return view_func(request, *args, **kwargs)

        return wrapped

    return decorator


class RoleRequiredMixin:
    """Class-based-view mixin enforcing ``allowed_roles`` on the server."""

    allowed_roles = ()

    def dispatch(self, request, *args, **kwargs):
        if not getattr(request.user, "is_authenticated", False):
            return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
        if not self.allowed_roles:
            raise ValueError("RoleRequiredMixin subclasses must define allowed_roles")
        if not user_has_role(request.user, *self.allowed_roles):
            raise PermissionDenied("You do not have permission to access this page.")
        return super().dispatch(request, *args, **kwargs)
