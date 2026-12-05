"""Validated filters for staff and administrator loan reports."""
from datetime import datetime, time, timedelta

from django import forms
from django.utils import timezone

from apps.accounts.models import User
from apps.inventory.models import Equipment
from apps.loans.models import Loan


class LoanReportFilterForm(forms.Form):
    start_date = forms.DateField(
        required=False,
        label="Checked out on or after",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    end_date = forms.DateField(
        required=False,
        label="Checked out through",
        widget=forms.DateInput(attrs={"type": "date"}),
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
    borrower = forms.ModelChoiceField(
        required=False,
        queryset=User.objects.none(),
        empty_label="All borrowers",
    )
    equipment = forms.ModelChoiceField(
        required=False,
        queryset=Equipment.objects.none(),
        empty_label="All equipment",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["borrower"].queryset = User.objects.filter(
            role=User.Role.BORROWER
        ).order_by("last_name", "first_name", "username")
        self.fields["equipment"].queryset = Equipment.objects.select_related(
            "category"
        ).order_by("name", "asset_number")

    def clean(self):
        cleaned = super().clean()
        start_date = cleaned.get("start_date")
        end_date = cleaned.get("end_date")
        if start_date and end_date and start_date > end_date:
            raise forms.ValidationError("Start date must be on or before end date.")
        return cleaned


def apply_report_filters(queryset, cleaned_data, *, now=None):
    """Apply validated report filters to a loan queryset."""
    now = now or timezone.now()
    start_date = cleaned_data.get("start_date")
    end_date = cleaned_data.get("end_date")
    if start_date:
        start = timezone.make_aware(
            datetime.combine(start_date, time.min),
            timezone.get_current_timezone(),
        )
        queryset = queryset.filter(checkout_date__gte=start)
    if end_date:
        end_exclusive = timezone.make_aware(
            datetime.combine(end_date + timedelta(days=1), time.min),
            timezone.get_current_timezone(),
        )
        queryset = queryset.filter(checkout_date__lt=end_exclusive)

    borrower = cleaned_data.get("borrower")
    equipment = cleaned_data.get("equipment")
    if borrower:
        queryset = queryset.filter(borrower=borrower)
    if equipment:
        queryset = queryset.filter(equipment=equipment)

    status = cleaned_data.get("status")
    if status == "OVERDUE":
        queryset = queryset.filter(
            status=Loan.Status.ACTIVE,
            return_date__isnull=True,
            due_date__lt=now,
        )
    elif status:
        queryset = queryset.filter(status=status)
    return queryset
