from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.inventory.models import Equipment, EquipmentCategory
from apps.loans.models import Loan


class LoanModelConstraintTests(TestCase):
    def setUp(self):
        self.borrower = User.objects.create_user(
            username="borrower",
            email="borrower@example.edu",
            password="test-password-123",
        )
        category = EquipmentCategory.objects.create(name="Camera")
        self.equipment = Equipment.objects.create(
            name="Mirrorless Camera",
            asset_number="CAM-001",
            category=category,
        )
        self.checkout = timezone.now()
        self.due = self.checkout + timedelta(days=7)

    def create_loan(self, **overrides):
        values = {
            "borrower": self.borrower,
            "equipment": self.equipment,
            "checkout_date": self.checkout,
            "due_date": self.due,
        }
        values.update(overrides)
        return Loan.objects.create(**values)

    def test_only_one_unreturned_loan_per_equipment(self):
        self.create_loan()
        second_borrower = User.objects.create_user(
            username="borrower2",
            email="borrower2@example.edu",
            password="test-password-123",
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_loan(borrower=second_borrower)

    def test_returned_loan_does_not_block_a_later_active_loan(self):
        self.create_loan(
            status=Loan.Status.RETURNED,
            return_date=self.checkout + timedelta(days=2),
        )

        next_loan = self.create_loan(checkout_date=self.due, due_date=self.due + timedelta(days=7))

        self.assertEqual(next_loan.status, Loan.Status.ACTIVE)

    def test_due_date_cannot_precede_checkout_date(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_loan(due_date=self.checkout - timedelta(seconds=1))

    def test_returned_status_requires_a_return_date(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_loan(status=Loan.Status.RETURNED)
