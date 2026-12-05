"""Application user model and account roles."""
from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.db import models


class UserManager(DjangoUserManager):
    """Keep Django's built-in user creation behavior and role semantics."""

    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", User.Role.ADMIN)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    """Django-authenticated account with an application-level role."""

    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Administrator"
        STAFF = "STAFF", "Staff"
        BORROWER = "BORROWER", "Borrower"

    email = models.EmailField(unique=True)
    role = models.CharField(
        max_length=8,
        choices=Role.choices,
        default=Role.BORROWER,
        db_index=True,
    )

    objects = UserManager()

    class Meta:
        ordering = ("username",)

    def __str__(self):
        return self.get_full_name() or self.username
