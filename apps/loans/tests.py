from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.core.exceptions import ValidationError
from django.db import IntegrityError, close_old_connections, connections, transaction
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.inventory.models import Equipment, EquipmentCategory
from apps.loans.forms import CheckoutForm
from apps.loans.models import Loan
from apps.loans.services import checkout_equipment, return_loan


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


class LendingOperationTests(TestCase):
    password = "A-strong-campus-password-2042!"

    def setUp(self):
        self.checkout_time = timezone.now()
        self.due_date = self.checkout_time + timedelta(days=7)
        self.borrower = User.objects.create_user(
            username="borrower",
            email="borrower@example.edu",
            password=self.password,
            role=User.Role.BORROWER,
        )
        self.staff = User.objects.create_user(
            username="staff",
            email="staff@example.edu",
            password=self.password,
            role=User.Role.STAFF,
        )
        category = EquipmentCategory.objects.create(name="Camera")
        self.equipment = Equipment.objects.create(
            name="Camera",
            asset_number="CAM-101",
            category=category,
        )

    def checkout(self, **overrides):
        values = {
            "equipment_id": self.equipment.pk,
            "borrower_id": self.borrower.pk,
            "due_date": self.due_date,
        }
        values.update(overrides)
        return checkout_equipment(**values)

    def test_checkout_creates_loan_and_marks_equipment_on_loan(self):
        loan = self.checkout()

        self.equipment.refresh_from_db()
        self.assertEqual(loan.status, Loan.Status.ACTIVE)
        self.assertEqual(loan.borrower, self.borrower)
        self.assertEqual(loan.equipment, self.equipment)
        self.assertIsNone(loan.return_date)
        self.assertEqual(self.equipment.availability_status, Equipment.AvailabilityStatus.ON_LOAN)

    def test_checkout_rejects_unavailable_equipment(self):
        self.equipment.availability_status = Equipment.AvailabilityStatus.MAINTENANCE
        self.equipment.save(update_fields=("availability_status",))

        with self.assertRaisesMessage(ValidationError, "not available"):
            self.checkout()

    def test_checkout_rejects_inactive_or_non_borrower_accounts(self):
        self.borrower.is_active = False
        self.borrower.save(update_fields=("is_active",))
        with self.assertRaisesMessage(ValidationError, "active borrower"):
            self.checkout()

        self.borrower.is_active = True
        self.borrower.role = User.Role.STAFF
        self.borrower.save(update_fields=("is_active", "role"))
        with self.assertRaisesMessage(ValidationError, "active borrower"):
            self.checkout()

    def test_checkout_rejects_past_due_dates(self):
        with self.assertRaisesMessage(ValidationError, "future"):
            self.checkout(due_date=self.checkout_time - timedelta(days=1))

    def test_checkout_rejects_equipment_with_existing_open_loan(self):
        self.checkout()

        with self.assertRaisesMessage(ValidationError, "not available"):
            self.checkout()
        self.assertEqual(Loan.objects.filter(equipment=self.equipment).count(), 1)

    def test_return_updates_loan_and_equipment_atomically(self):
        loan = self.checkout()

        returned = return_loan(loan_id=loan.pk)

        self.equipment.refresh_from_db()
        returned.refresh_from_db()
        self.assertEqual(returned.status, Loan.Status.RETURNED)
        self.assertIsNotNone(returned.return_date)
        self.assertEqual(self.equipment.availability_status, Equipment.AvailabilityStatus.AVAILABLE)

    def test_already_returned_loan_cannot_be_returned_twice(self):
        loan = return_loan(loan_id=self.checkout().pk)

        with self.assertRaisesMessage(ValidationError, "already been returned"):
            return_loan(loan_id=loan.pk)

    def test_overdue_status_is_computed_and_returned_loans_are_never_overdue(self):
        overdue = Loan.objects.create(
            borrower=self.borrower,
            equipment=self.equipment,
            checkout_date=self.checkout_time - timedelta(days=8),
            due_date=self.checkout_time - timedelta(days=1),
        )
        self.assertTrue(overdue.is_overdue)

        overdue.return_date = timezone.now()
        overdue.status = Loan.Status.RETURNED
        overdue.save(update_fields=("return_date", "status"))
        self.assertFalse(overdue.is_overdue)

    def test_checkout_form_only_offers_active_borrowers_and_available_equipment(self):
        self.borrower.is_active = False
        self.borrower.save(update_fields=("is_active",))
        self.equipment.availability_status = Equipment.AvailabilityStatus.ON_LOAN
        self.equipment.save(update_fields=("availability_status",))

        form = CheckoutForm()

        self.assertFalse(form.fields["borrower"].queryset.exists())
        self.assertFalse(form.fields["equipment"].queryset.exists())


class LendingViewTests(TestCase):
    password = "A-strong-campus-password-2042!"

    def setUp(self):
        self.borrower = User.objects.create_user(
            username="borrower",
            email="borrower@example.edu",
            password=self.password,
        )
        self.other_borrower = User.objects.create_user(
            username="other",
            email="other@example.edu",
            password=self.password,
        )
        self.staff = User.objects.create_user(
            username="staff",
            email="staff@example.edu",
            password=self.password,
            role=User.Role.STAFF,
        )
        self.admin = User.objects.create_user(
            username="admin",
            email="admin@example.edu",
            password=self.password,
            role=User.Role.ADMIN,
        )
        category = EquipmentCategory.objects.create(name="Camera")
        self.equipment = Equipment.objects.create(
            name="Camera",
            asset_number="CAM-202",
            category=category,
        )

    def create_loan(self, borrower=None, due_date=None, status=Loan.Status.ACTIVE):
        checkout = timezone.now() - timedelta(days=8)
        return Loan.objects.create(
            borrower=borrower or self.borrower,
            equipment=self.equipment,
            checkout_date=checkout,
            due_date=due_date or timezone.now() + timedelta(days=2),
            status=status,
            return_date=timezone.now() if status == Loan.Status.RETURNED else None,
        )

    def test_staff_can_checkout_from_form_and_borrower_cannot(self):
        checkout_url = reverse("loans:checkout")
        self.client.force_login(self.borrower)
        self.assertEqual(self.client.get(checkout_url).status_code, 403)

        self.client.force_login(self.staff)
        due = timezone.localtime(timezone.now() + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M")
        response = self.client.post(
            checkout_url,
            {"borrower": self.borrower.pk, "equipment": self.equipment.pk, "due_date": due},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Loan.objects.count(), 1)
        self.equipment.refresh_from_db()
        self.assertEqual(self.equipment.availability_status, Equipment.AvailabilityStatus.ON_LOAN)

    def test_checkout_form_rejects_past_due_date(self):
        self.client.force_login(self.staff)
        past = timezone.localtime(timezone.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")

        response = self.client.post(
            reverse("loans:checkout"),
            {"borrower": self.borrower.pk, "equipment": self.equipment.pk, "due_date": past},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("due_date", response.context["form"].errors)
        self.assertEqual(Loan.objects.count(), 0)

    def test_borrowers_only_see_their_own_loans(self):
        own = self.create_loan(borrower=self.borrower)
        self.create_loan(borrower=self.other_borrower, status=Loan.Status.RETURNED)
        self.client.force_login(self.borrower)

        listing = self.client.get(reverse("loans:loan-list"))
        self.assertEqual([loan.pk for loan in listing.context["loans"]], [own.pk])
        self.assertEqual(
            self.client.get(reverse("loans:loan-detail", args=(own.pk,))).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse("loans:loan-detail", args=(own.pk + 1,))).status_code,
            404,
        )

    def test_staff_and_admin_can_view_all_loans(self):
        self.create_loan(borrower=self.borrower)
        self.create_loan(
            borrower=self.other_borrower,
            due_date=timezone.now() + timedelta(days=3),
            status=Loan.Status.RETURNED,
        )

        for user in (self.staff, self.admin):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                response = self.client.get(reverse("loans:loan-list"))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["paginator"].count, 2)

    def test_anonymous_loan_access_redirects_to_login(self):
        response = self.client.get(reverse("loans:loan-list"))

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith(reverse("accounts:login")))

    def test_overdue_filter_excludes_returned_loans(self):
        overdue = self.create_loan(due_date=timezone.now() - timedelta(days=1))
        returned = self.create_loan(
            borrower=self.other_borrower,
            due_date=timezone.now() - timedelta(days=2),
            status=Loan.Status.RETURNED,
        )
        self.client.force_login(self.staff)

        response = self.client.get(reverse("loans:loan-list"), {"status": "OVERDUE"})

        self.assertEqual([loan.pk for loan in response.context["loans"]], [overdue.pk])
        self.assertNotIn(returned.pk, [loan.pk for loan in response.context["loans"]])

    def test_loan_search_and_pagination(self):
        for index in range(21):
            Loan.objects.create(
                borrower=self.other_borrower,
                equipment=self.equipment,
                checkout_date=timezone.now() - timedelta(days=10 + index),
                due_date=timezone.now() + timedelta(days=1),
                status=Loan.Status.RETURNED,
                return_date=timezone.now() - timedelta(days=1),
            )
        self.client.force_login(self.staff)

        response = self.client.get(reverse("loans:loan-list"), {"search": "other@example.edu"})

        self.assertEqual(response.context["paginator"].per_page, 20)
        self.assertEqual(response.context["paginator"].count, 21)
        self.assertEqual(len(response.context["loans"]), 20)
        self.assertEqual(response.context["querystring"], "search=other%40example.edu")

    def test_return_confirmation_and_return_operation_are_staff_only(self):
        loan = self.create_loan()
        return_url = reverse("loans:loan-return", args=(loan.pk,))
        self.client.force_login(self.borrower)
        self.assertEqual(self.client.post(return_url).status_code, 403)

        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(return_url).status_code, 200)
        response = self.client.post(return_url)
        self.assertEqual(response.status_code, 302)
        loan.refresh_from_db()
        self.equipment.refresh_from_db()
        self.assertEqual(loan.status, Loan.Status.RETURNED)
        self.assertEqual(self.equipment.availability_status, Equipment.AvailabilityStatus.AVAILABLE)

    def test_return_view_rejects_second_return(self):
        loan = self.create_loan(status=Loan.Status.RETURNED)
        self.client.force_login(self.staff)

        response = self.client.post(reverse("loans:loan-return", args=(loan.pk,)))

        self.assertEqual(response.status_code, 302)
        loan.refresh_from_db()
        self.assertEqual(loan.status, Loan.Status.RETURNED)


class CampusDeskEndToEndTests(TestCase):
    """Exercise the main account, inventory, and lending journey across apps."""

    password = "A-strong-campus-password-2042!"

    def test_borrower_registration_to_staff_return_and_loan_history(self):
        registration = self.client.post(
            reverse("accounts:register"),
            {
                "username": "e2e-borrower",
                "email": "e2e-borrower@example.edu",
                "first_name": "E2E",
                "last_name": "Borrower",
                "password1": self.password,
                "password2": self.password,
            },
        )
        self.assertRedirects(registration, reverse("accounts:login"))
        borrower = User.objects.get(username="e2e-borrower")
        self.assertEqual(borrower.role, User.Role.BORROWER)
        self.assertTrue(self.client.login(username=borrower.username, password=self.password))
        self.assertEqual(self.client.get(reverse("loans:checkout")).status_code, 403)
        self.assertRedirects(
            self.client.post(reverse("accounts:logout")),
            reverse("accounts:login"),
        )

        staff = User.objects.create_user(
            username="e2e-staff",
            email="e2e-staff@example.edu",
            password=self.password,
            role=User.Role.STAFF,
        )
        self.client.force_login(staff)
        category_response = self.client.post(
            reverse("inventory:category-create"),
            {"name": "E2E Cameras", "description": "Workflow test category."},
        )
        self.assertRedirects(category_response, reverse("inventory:category-list"))
        category = EquipmentCategory.objects.get(name="E2E Cameras")

        equipment_data = {
            "name": "E2E Camera",
            "asset_number": "E2E-CAM-001",
            "description": "Workflow test asset.",
            "category": category.pk,
            "availability_status": Equipment.AvailabilityStatus.AVAILABLE,
            "condition": Equipment.Condition.GOOD,
        }
        created = self.client.post(reverse("inventory:equipment-create"), equipment_data)
        self.assertRedirects(created, reverse("inventory:equipment-list"))
        equipment = Equipment.objects.get(asset_number="E2E-CAM-001")

        equipment_data["name"] = "E2E Camera Updated"
        updated = self.client.post(
            reverse("inventory:equipment-update", args=(equipment.pk,)),
            equipment_data,
        )
        self.assertRedirects(updated, reverse("inventory:equipment-detail", args=(equipment.pk,)))
        search = self.client.get(reverse("inventory:equipment-list"), {"search": "Updated"})
        self.assertEqual([item.pk for item in search.context["equipment_list"]], [equipment.pk])

        due_date = timezone.localtime(timezone.now() + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M")
        checkout_url = reverse("loans:checkout")
        checkout_data = {
            "borrower": borrower.pk,
            "equipment": equipment.pk,
            "due_date": due_date,
        }
        checkout = self.client.post(checkout_url, checkout_data)
        self.assertEqual(checkout.status_code, 302)
        loan = Loan.objects.get(borrower=borrower, equipment=equipment)
        equipment.refresh_from_db()
        self.assertEqual(equipment.availability_status, Equipment.AvailabilityStatus.ON_LOAN)

        duplicate_checkout = self.client.post(checkout_url, checkout_data)
        self.assertEqual(duplicate_checkout.status_code, 200)
        self.assertEqual(Loan.objects.filter(equipment=equipment, return_date__isnull=True).count(), 1)
        self.assertEqual(self.client.get(reverse("dashboard:staff")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:loan-reports")).status_code, 200)

        admin = User.objects.create_user(
            username="e2e-admin",
            email="e2e-admin@example.edu",
            password=self.password,
            role=User.Role.ADMIN,
        )
        self.client.force_login(admin)
        self.assertEqual(self.client.get(reverse("dashboard:admin")).status_code, 200)

        self.client.force_login(borrower)
        borrower_dashboard = self.client.get(reverse("dashboard:borrower"))
        self.assertEqual(borrower_dashboard.status_code, 200)
        self.assertEqual([item.pk for item in borrower_dashboard.context["active_loans"]], [loan.pk])
        self.assertEqual(self.client.get(reverse("loans:loan-detail", args=(loan.pk,))).status_code, 200)

        self.client.force_login(staff)
        return_url = reverse("loans:loan-return", args=(loan.pk,))
        self.assertEqual(self.client.get(return_url).status_code, 200)
        self.assertEqual(self.client.post(return_url).status_code, 302)
        loan.refresh_from_db()
        equipment.refresh_from_db()
        self.assertEqual(loan.status, Loan.Status.RETURNED)
        self.assertIsNotNone(loan.return_date)
        self.assertEqual(equipment.availability_status, Equipment.AvailabilityStatus.AVAILABLE)

        self.client.force_login(borrower)
        history = self.client.get(reverse("loans:loan-list"))
        self.assertEqual([item.pk for item in history.context["loans"]], [loan.pk])


class ConcurrentCheckoutTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        category = EquipmentCategory.objects.create(name="Camera")
        self.equipment = Equipment.objects.create(
            name="Camera",
            asset_number="CAM-RACE",
            category=category,
        )
        self.borrowers = [
            User.objects.create_user(
                username=f"borrower{index}",
                email=f"borrower{index}@example.edu",
                password="A-strong-campus-password-2042!",
            )
            for index in range(2)
        ]

    def test_two_concurrent_checkouts_issue_one_physical_asset_once(self):
        barrier = Barrier(2)
        due_date = timezone.now() + timedelta(days=7)

        def attempt(borrower_id):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                checkout_equipment(
                    equipment_id=self.equipment.pk,
                    borrower_id=borrower_id,
                    due_date=due_date,
                )
                return "issued"
            except ValidationError:
                return "rejected"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(attempt, [user.pk for user in self.borrowers]))

        self.assertCountEqual(results, ["issued", "rejected"])
        self.assertEqual(Loan.objects.filter(equipment=self.equipment).count(), 1)
        self.equipment.refresh_from_db()
        self.assertEqual(self.equipment.availability_status, Equipment.AvailabilityStatus.ON_LOAN)
