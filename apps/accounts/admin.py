"""Django admin integration for the custom user model."""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.core.exceptions import PermissionDenied

from apps.accounts.models import User
from apps.accounts.permissions import user_has_role


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    fieldsets = DjangoUserAdmin.fieldsets + (("Campus access", {"fields": ("role",)}),)
    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        ("Personal information", {"fields": ("email", "first_name", "last_name", "role")}),
    )
    list_display = ("username", "email", "first_name", "last_name", "role", "is_active", "is_staff")
    list_filter = ("role", "is_active", "is_staff", "is_superuser")

    def get_readonly_fields(self, request, obj=None):
        readonly = set(super().get_readonly_fields(request, obj))
        if not request.user.is_superuser:
            readonly.update(("is_staff", "is_superuser"))
        if not user_has_role(request.user, User.Role.ADMIN):
            readonly.add("role")
        return tuple(sorted(readonly))

    def save_model(self, request, obj, form, change):
        if not request.user.is_superuser:
            original = (
                User.objects.only("role", "is_staff", "is_superuser").get(pk=obj.pk)
                if change
                else None
            )
            original_staff = original.is_staff if original else False
            original_superuser = original.is_superuser if original else False
            original_role = original.role if original else User.Role.BORROWER
            if obj.is_staff != original_staff or obj.is_superuser != original_superuser:
                raise PermissionDenied("Only a Django superuser may change Django staff privileges.")
            if obj.role != original_role and not user_has_role(request.user, User.Role.ADMIN):
                raise PermissionDenied("Only an application administrator may change user roles.")
        super().save_model(request, obj, form, change)
