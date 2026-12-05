"""Atomic checkout and return operations."""
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.inventory.models import Equipment
from apps.loans.models import Loan


@transaction.atomic
def checkout_equipment(*, equipment_id, borrower_id, due_date):
    """Issue one available asset, serializing competing checkouts on its row."""
    try:
        equipment = Equipment.objects.select_for_update().get(pk=equipment_id)
    except Equipment.DoesNotExist as exc:
        raise ValidationError({"equipment": "The selected equipment no longer exists."}) from exc

    try:
        borrower = User.objects.select_for_update().get(pk=borrower_id)
    except User.DoesNotExist as exc:
        raise ValidationError({"borrower": "The selected borrower account no longer exists."}) from exc

    if not borrower.is_active or borrower.role != User.Role.BORROWER:
        raise ValidationError({"borrower": "Select an active borrower account."})
    if equipment.availability_status != Equipment.AvailabilityStatus.AVAILABLE:
        raise ValidationError({"equipment": "This equipment is not available for checkout."})
    if Loan.objects.filter(equipment=equipment, return_date__isnull=True).exists():
        raise ValidationError({"equipment": "This equipment is already on loan."})
    if due_date <= timezone.now():
        raise ValidationError({"due_date": "The due date must be in the future."})

    checkout_date = timezone.now()
    try:
        # Keep the savepoint so a conditional unique-constraint race can be
        # translated without leaving the surrounding transaction unusable.
        with transaction.atomic():
            loan = Loan.objects.create(
                borrower=borrower,
                equipment=equipment,
                checkout_date=checkout_date,
                due_date=due_date,
                status=Loan.Status.ACTIVE,
            )
    except IntegrityError as exc:
        cause = getattr(exc, "__cause__", None)
        constraint_name = getattr(getattr(cause, "diag", None), "constraint_name", None)
        if constraint_name == "one_open_loan_per_equipment":
            raise ValidationError({"equipment": "This equipment is already on loan."}) from exc
        raise

    equipment.availability_status = Equipment.AvailabilityStatus.ON_LOAN
    equipment.save(update_fields=("availability_status", "updated_at"))
    return loan


@transaction.atomic
def return_loan(*, loan_id, returned_at=None):
    """Return an active loan and update its equipment as one transaction."""
    try:
        loan_ref = Loan.objects.only("equipment_id").get(pk=loan_id)
        equipment = Equipment.objects.select_for_update().get(pk=loan_ref.equipment_id)
        loan = Loan.objects.select_for_update().get(pk=loan_id)
    except (Loan.DoesNotExist, Equipment.DoesNotExist) as exc:
        raise ValidationError("The loan or its equipment no longer exists.") from exc

    if loan.status != Loan.Status.ACTIVE or loan.return_date is not None:
        raise ValidationError("This loan has already been returned.")

    loan.return_date = returned_at or timezone.now()
    loan.status = Loan.Status.RETURNED
    loan.save(update_fields=("return_date", "status"))

    equipment.availability_status = Equipment.AvailabilityStatus.AVAILABLE
    equipment.save(update_fields=("availability_status", "updated_at"))
    return loan
