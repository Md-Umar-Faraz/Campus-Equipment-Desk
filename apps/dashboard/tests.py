from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.dashboard.services import administrator_summary
from apps.inventory.models import Equipment, EquipmentCategory
from apps.loans.models import Loan


class DashboardAccessAndStatisticsTests(TestCase):
    password = "A-strong-campus-password-2042!"

    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin",
            email="admin@example.edu",
            password=self.password,
            role=User.Role.ADMIN,
        )
        self.staff = User.objects.create_user(
            username="staff",
            email="staff@example.edu",
            password=self.password,
            role=User.Role.STAFF,
        )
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
        self.cameras = EquipmentCategory.objects.create(name="Cameras")
        self.audio = EquipmentCategory.objects.create(name="Audio")
        self.available = self.make_equipment(
            "Available camera",
            "CAM-AVAILABLE",
            category=self.cameras,
            status=Equipment.AvailabilityStatus.AVAILABLE,
            condition=Equipment.Condition.EXCELLENT,
        )
        self.active_asset = self.make_equipment(
            "Active camera",
            "CAM-ACTIVE",
            category=self.cameras,
            status=Equipment.AvailabilityStatus.ON_LOAN,
        )
        self.overdue_asset = self.make_equipment(
            "Overdue microphone",
            "MIC-OVERDUE",
            category=self.audio,
            status=Equipment.AvailabilityStatus.ON_LOAN,
            condition=Equipment.Condition.FAIR,
        )
        self.returned_asset = self.make_equipment(
            "Returned tripod",
            "TRI-RETURNED",
            category=self.cameras,
            status=Equipment.AvailabilityStatus.AVAILABLE,
        )
        self.active_loan = self.make_loan(
            self.borrower,
            self.active_asset,
            due_date=timezone.now() + timedelta(days=4),
        )
        self.overdue_loan = self.make_loan(
            self.borrower,
            self.overdue_asset,
            due_date=timezone.now() - timedelta(days=2),
        )
        self.returned_loan = self.make_loan(
            self.borrower,
            self.returned_asset,
            status=Loan.Status.RETURNED,
            due_date=timezone.now() - timedelta(days=4),
            return_date=timezone.now() - timedelta(days=3),
        )

    def make_equipment(self, name, asset_number, *, category, status, condition=Equipment.Condition.GOOD):
        return Equipment.objects.create(
            name=name,
            asset_number=asset_number,
            category=category,
            availability_status=status,
            condition=condition,
        )

    def make_loan(self, borrower, equipment, *, status=Loan.Status.ACTIVE, due_date, return_date=None, checkout_date=None):
        checkout_date = checkout_date or timezone.now() - timedelta(days=5)
        return Loan.objects.create(
            borrower=borrower,
            equipment=equipment,
            checkout_date=checkout_date,
            due_date=due_date,
            status=status,
            return_date=return_date,
        )

    def test_admin_dashboard_access_and_actual_statistics(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse("dashboard:admin"))

        self.assertEqual(response.status_code, 200)
        summary = response.context["summary"]
        self.assertEqual(summary["users"], {"total": 4, "borrowers": 2, "staff": 1})
        self.assertEqual(summary["categories"], 2)
        self.assertEqual(
            summary["equipment"],
            {"total": 4, "available": 2, "on_loan": 2},
        )
        self.assertEqual(
            summary["loans"],
            {"total": 3, "active": 2, "returned": 1, "overdue": 1},
        )
        self.assertEqual(
            sum(row.equipment_count for row in response.context["equipment_by_category"]),
            4,
        )
        self.assertEqual(
            sum(row["total"] for row in response.context["equipment_by_condition"]),
            4,
        )
        self.assertTrue(response.context["activity"])

    def test_admin_aggregates_use_a_fixed_small_number_of_queries(self):
        with self.assertNumQueries(4):
            data = administrator_summary()
        self.assertEqual(data["loans"]["total"], 3)

    def test_staff_dashboard_is_operational_and_contains_no_user_statistics(self):
        self.client.force_login(self.staff)

        response = self.client.get(reverse("dashboard:staff"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["equipment"]["total"], 4)
        self.assertEqual(response.context["loans"]["active"], 2)
        self.assertEqual(response.context["loans"]["overdue"], 1)
        self.assertEqual(response.context["recently_issued"].count(), 3)
        self.assertNotIn("summary", response.context)
        self.assertNotIn("users", response.context)
        self.assertEqual([loan.pk for loan in response.context["upcoming_due"]], [self.active_loan.pk])

    def test_borrower_dashboard_contains_only_personal_loan_records(self):
        other_asset = self.make_equipment(
            "Other borrower camera",
            "CAM-OTHER",
            category=self.cameras,
            status=Equipment.AvailabilityStatus.ON_LOAN,
        )
        other_loan = self.make_loan(
            self.other_borrower,
            other_asset,
            due_date=timezone.now() + timedelta(days=2),
        )
        self.client.force_login(self.borrower)

        response = self.client.get(reverse("dashboard:borrower"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {loan.pk for loan in response.context["active_loans"]},
            {self.active_loan.pk, self.overdue_loan.pk},
        )
        self.assertEqual([loan.pk for loan in response.context["overdue_loans"]], [self.overdue_loan.pk])
        self.assertNotIn(other_loan.pk, [loan.pk for loan in response.context["active_loans"]])
        self.assertNotContains(response, "Other borrower camera")
        self.assertContains(response, "borrower@example.edu")

    def test_dashboard_router_redirects_by_role_and_anonymous_to_login(self):
        response = self.client.get(reverse("dashboard:home"))
        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('dashboard:home')}",
        )

        for user, target in (
            (self.admin, "dashboard:admin"),
            (self.staff, "dashboard:staff"),
            (self.borrower, "dashboard:borrower"),
        ):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                self.assertRedirects(response := self.client.get(reverse("dashboard:home")), reverse(target))

    def test_role_boundaries_return_forbidden(self):
        cases = (
            (self.admin, "dashboard:staff"),
            (self.admin, "dashboard:borrower"),
            (self.staff, "dashboard:admin"),
            (self.staff, "dashboard:borrower"),
            (self.borrower, "dashboard:admin"),
            (self.borrower, "dashboard:staff"),
            (self.borrower, "dashboard:loan-reports"),
        )
        for user, route in cases:
            with self.subTest(role=user.role, route=route):
                self.client.force_login(user)
                self.assertEqual(self.client.get(reverse(route)).status_code, 403)


class LoanReportTests(TestCase):
    password = "A-strong-campus-password-2042!"

    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin",
            email="admin@example.edu",
            password=self.password,
            role=User.Role.ADMIN,
        )
        self.staff = User.objects.create_user(
            username="staff",
            email="staff@example.edu",
            password=self.password,
            role=User.Role.STAFF,
        )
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
        category = EquipmentCategory.objects.create(name="Camera")
        self.equipment = Equipment.objects.create(
            name="Report camera",
            asset_number="CAM-REPORT",
            category=category,
        )
        self.other_equipment = Equipment.objects.create(
            name="Other report camera",
            asset_number="CAM-REPORT-2",
            category=category,
        )
        now = timezone.now()
        self.match = self.make_loan(
            self.borrower,
            self.equipment,
            checkout=now - timedelta(days=2),
            due=now - timedelta(days=1),
        )
        self.make_loan(
            self.other_borrower,
            self.other_equipment,
            checkout=now - timedelta(days=10),
            due=now + timedelta(days=4),
        )
        self.make_loan(
            self.borrower,
            self.other_equipment,
            checkout=now - timedelta(days=1),
            due=now - timedelta(days=1),
            returned=now,
            status=Loan.Status.RETURNED,
        )

    def make_loan(self, borrower, equipment, *, checkout, due, status=Loan.Status.ACTIVE, returned=None):
        return Loan.objects.create(
            borrower=borrower,
            equipment=equipment,
            checkout_date=checkout,
            due_date=due,
            status=status,
            return_date=returned,
        )

    def test_report_filters_date_status_borrower_equipment_and_overdue(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("dashboard:loan-reports"),
            {
                "start_date": (timezone.localdate() - timedelta(days=3)).isoformat(),
                "end_date": timezone.localdate().isoformat(),
                "status": "OVERDUE",
                "borrower": self.borrower.pk,
                "equipment": self.equipment.pk,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual([loan.pk for loan in response.context["loans"]], [self.match.pk])
        self.assertEqual(response.context["summary"]["overdue"], 1)

    def test_invalid_filter_values_are_rejected_without_returning_unfiltered_data(self):
        self.client.force_login(self.staff)

        invalid_status = self.client.get(
            reverse("dashboard:loan-reports"),
            {"status": "NOT_A_STATUS"},
        )
        self.assertEqual(list(invalid_status.context["loans"]), [])
        self.assertIn("status", invalid_status.context["filter_form"].errors)

        invalid_dates = self.client.get(
            reverse("dashboard:loan-reports"),
            {
                "start_date": timezone.localdate().isoformat(),
                "end_date": (timezone.localdate() - timedelta(days=1)).isoformat(),
            },
        )
        self.assertEqual(list(invalid_dates.context["loans"]), [])
        self.assertTrue(invalid_dates.context["filter_form"].non_field_errors())

        invalid_borrower = self.client.get(
            reverse("dashboard:loan-reports"),
            {"borrower": "999999"},
        )
        self.assertEqual(list(invalid_borrower.context["loans"]), [])
        self.assertIn("borrower", invalid_borrower.context["filter_form"].errors)

    def test_staff_can_report_but_borrower_and_anonymous_cannot(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("dashboard:loan-reports")).status_code, 200)
        self.client.force_login(self.borrower)
        self.assertEqual(self.client.get(reverse("dashboard:loan-reports")).status_code, 403)
        self.client.logout()
        response = self.client.get(reverse("dashboard:loan-reports"))
        self.assertEqual(response.status_code, 302)

    def test_report_paginates_detailed_records(self):
        for index in range(23):
            equipment = Equipment.objects.create(
                name=f"Camera {index}",
                asset_number=f"CAM-PAGE-{index}",
                category=self.equipment.category,
            )
            checkout = timezone.now() - timedelta(days=index + 1)
            Loan.objects.create(
                borrower=self.borrower,
                equipment=equipment,
                checkout_date=checkout,
                due_date=checkout + timedelta(days=7),
                status=Loan.Status.RETURNED,
                return_date=checkout + timedelta(days=2),
            )
        self.client.force_login(self.staff)

        response = self.client.get(reverse("dashboard:loan-reports"))

        self.assertEqual(response.context["paginator"].per_page, 25)
        self.assertEqual(response.context["paginator"].count, 26)
        self.assertEqual(len(response.context["loans"]), 25)
