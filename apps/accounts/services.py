"""Small account operations shared by future application views."""
from django.core.exceptions import PermissionDenied, ValidationError

from apps.accounts.models import User
from apps.accounts.permissions import user_has_role


def set_user_role(actor, target, role):
    """Change an application role only when requested by an administrator."""
    if not user_has_role(actor, User.Role.ADMIN):
        raise PermissionDenied("Only an administrator may change user roles.")
    if role not in User.Role.values:
        raise ValidationError({"role": "Choose a valid user role."})

    target.role = role
    target.save(update_fields=("role",))
    return target
