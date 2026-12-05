"""Forms for public account registration."""
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ValidationError

from apps.accounts.models import User


class BorrowerRegistrationForm(UserCreationForm):
    """Create a borrower account without exposing privilege-bearing fields."""

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email", "first_name", "last_name")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email address already exists.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.role = User.Role.BORROWER
        user.is_staff = False
        user.is_superuser = False
        if commit:
            user.save()
            self.save_m2m()
        return user
