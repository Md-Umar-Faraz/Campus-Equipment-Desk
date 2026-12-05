"""Loan records with derived overdue status."""
from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from apps.inventory.models import Equipment


class Loan(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        RETURNED = "RETURNED", "Returned"

    borrower = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="loans",
    )
    equipment = models.ForeignKey(
        Equipment,
        on_delete=models.PROTECT,
        related_name="loans",
    )
    checkout_date = models.DateTimeField(default=timezone.now)
    due_date = models.DateTimeField()
    return_date = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=8,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )

    class Meta:
        ordering = ("-checkout_date",)
        constraints = [
            models.CheckConstraint(
                condition=Q(due_date__gte=F("checkout_date")),
                name="loan_due_on_or_after_checkout",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="ACTIVE", return_date__isnull=True)
                    | Q(status="RETURNED", return_date__isnull=False)
                ),
                name="loan_status_matches_return_date",
            ),
            models.UniqueConstraint(
                fields=("equipment",),
                condition=Q(return_date__isnull=True),
                name="one_open_loan_per_equipment",
            ),
        ]
        indexes = [
            models.Index(fields=("borrower", "status"), name="loan_borrower_status_idx"),
            models.Index(fields=("status", "due_date"), name="loan_status_due_idx"),
        ]

    def __str__(self):
        return f"{self.equipment} loaned to {self.borrower}"

    @property
    def is_overdue(self):
        """Overdue is derived from the active loan's due date, never stored."""
        return (
            self.status == self.Status.ACTIVE
            and self.return_date is None
            and self.due_date < timezone.now()
        )
