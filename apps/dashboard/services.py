"""Efficient aggregate queries shared by role-specific dashboards."""
from datetime import timedelta

from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.accounts.models import User
from apps.inventory.models import Equipment, EquipmentCategory
from apps.loans.models import Loan


def equipment_summary():
    return Equipment.objects.aggregate(
        total=Count("pk"),
        available=Count(
            "pk",
            filter=Q(availability_status=Equipment.AvailabilityStatus.AVAILABLE),
        ),
        on_loan=Count(
            "pk",
            filter=Q(availability_status=Equipment.AvailabilityStatus.ON_LOAN),
        ),
    )


def loan_summary(queryset=None, *, now=None):
    now = now or timezone.now()
    queryset = Loan.objects.all() if queryset is None else queryset
    return queryset.aggregate(
        total=Count("pk"),
        active=Count("pk", filter=Q(status=Loan.Status.ACTIVE, return_date__isnull=True)),
        returned=Count("pk", filter=Q(status=Loan.Status.RETURNED)),
        overdue=Count(
            "pk",
            filter=Q(
                status=Loan.Status.ACTIVE,
                return_date__isnull=True,
                due_date__lt=now,
            ),
        ),
    )


def administrator_summary(*, now=None):
    now = now or timezone.now()
    users = User.objects.aggregate(
        total=Count("pk"),
        borrowers=Count("pk", filter=Q(role=User.Role.BORROWER)),
        staff=Count("pk", filter=Q(role=User.Role.STAFF)),
    )
    return {
        "users": users,
        "equipment": equipment_summary(),
        "categories": EquipmentCategory.objects.count(),
        "loans": loan_summary(now=now),
    }


def equipment_by_category():
    return EquipmentCategory.objects.annotate(
        equipment_count=Count("equipment")
    ).order_by("name")


def equipment_by_condition():
    rows = Equipment.objects.values("condition").annotate(total=Count("pk")).order_by("condition")
    labels = dict(Equipment.Condition.choices)
    return [{"label": labels[row["condition"]], "total": row["total"]} for row in rows]


def loan_activity(*, days=30, now=None):
    now = now or timezone.now()
    start = now - timedelta(days=days - 1)
    return (
        Loan.objects.filter(checkout_date__gte=start)
        .annotate(day=TruncDate("checkout_date"))
        .values("day")
        .annotate(issued=Count("pk"))
        .order_by("day")
    )
