"""Validated staff forms for issuing equipment and filtering loan history."""
from django import forms
from django.utils import timezone

from apps.accounts.models import User
from apps.inventory.models import Equipment
from apps.loans.models import Loan


class CheckoutForm(forms.Form):
    borrower = forms.ModelChoiceField(
        queryset=User.objects.none(),
        error_messages={"invalid_choice": "Select an active borrower account."},
    )
    equipment = forms.ModelChoiceField(
        queryset=Equipment.objects.none(),
        error_messages={"invalid_choice": "Select equipment that is currently available."},
    )
    due_date = forms.DateTimeField(
        input_formats=("%Y-%m-%dT%H:%M",),
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M",
            attrs={"type": "datetime-local"},
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["borrower"].queryset = User.objects.filter(
            is_active=True,
            role=User.Role.BORROWER,
        ).order_by("last_name", "first_name", "username")
        self.fields["equipment"].queryset = Equipment.objects.filter(
            availability_status=Equipment.AvailabilityStatus.AVAILABLE,
        ).select_related("category").order_by("name", "asset_number")

    def clean_due_date(self):
        due_date = self.cleaned_data["due_date"]
        if due_date <= timezone.now():
            raise forms.ValidationError("The due date must be in the future.")
        return due_date


class LoanFilterForm(forms.Form):
    search = forms.CharField(
        required=False,
        strip=True,
        label="Search loans",
        widget=forms.SearchInput(attrs={"autocomplete": "off"}),
    )
    status = forms.ChoiceField(
        required=False,
        choices=(
            ("", "All statuses"),
            (Loan.Status.ACTIVE, "Active"),
            ("OVERDUE", "Overdue"),
            (Loan.Status.RETURNED, "Returned"),
        ),
    )
