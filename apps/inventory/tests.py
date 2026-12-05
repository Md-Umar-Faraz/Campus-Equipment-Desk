from datetime import timedelta

from django.db import IntegrityError, transaction
from django.contrib.messages import get_messages
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.inventory.models import Equipment, EquipmentCategory
from apps.loans.models import Loan


class InventoryModelTests(TestCase):
    def setUp(self):
        self.category = EquipmentCategory.objects.create(name="Camera")

    def test_category_name_must_be_unique(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                EquipmentCategory.objects.create(name="Camera")

    def test_asset_number_must_be_unique(self):
        Equipment.objects.create(
            name="Mirrorless Camera",
            asset_number="CAM-001",
            category=self.category,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Equipment.objects.create(
                    name="Second Camera",
                    asset_number="CAM-001",
                    category=self.category,
                )

    def test_equipment_defaults_to_available_and_good_condition(self):
        equipment = Equipment.objects.create(
            name="Mirrorless Camera",
            asset_number="CAM-001",
            category=self.category,
        )

        self.assertEqual(equipment.availability_status, Equipment.AvailabilityStatus.AVAILABLE)
        self.assertEqual(equipment.condition, Equipment.Condition.GOOD)


class InventoryViewsTests(TestCase):
    password = "A-strong-campus-password-2042!"

    def setUp(self):
        self.category = EquipmentCategory.objects.create(name="Camera")
        self.equipment = Equipment.objects.create(
            name="Mirrorless Camera",
            asset_number="CAM-001",
            category=self.category,
        )
        self.admin = User.objects.create_user(
            username="inventoryadmin",
            email="inventoryadmin@example.edu",
            password=self.password,
            role=User.Role.ADMIN,
        )
        self.staff = User.objects.create_user(
            username="inventorystaff",
            email="inventorystaff@example.edu",
            password=self.password,
            role=User.Role.STAFF,
        )
        self.borrower = User.objects.create_user(
            username="inventoryborrower",
            email="inventoryborrower@example.edu",
            password=self.password,
            role=User.Role.BORROWER,
        )

    def login_as(self, user):
        self.client.force_login(user)

    def test_anonymous_catalog_access_redirects_to_login(self):
        response = self.client.get(reverse("inventory:equipment-list"))

        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('inventory:equipment-list')}",
        )

    def test_all_roles_can_list_and_view_inventory(self):
        for user in (self.admin, self.staff, self.borrower):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                self.assertEqual(self.client.get(reverse("inventory:equipment-list")).status_code, 200)
                self.assertEqual(
                    self.client.get(
                        reverse("inventory:equipment-detail", args=(self.equipment.pk,))
                    ).status_code,
                    200,
                )
                self.assertEqual(self.client.get(reverse("inventory:category-list")).status_code, 200)
                self.assertEqual(
                    self.client.get(
                        reverse("inventory:category-detail", args=(self.category.pk,))
                    ).status_code,
                    200,
                )

    def test_unfiltered_equipment_list_includes_inventory(self):
        self.client.force_login(self.borrower)

        response = self.client.get(reverse("inventory:equipment-list"))

        self.assertEqual([item.pk for item in response.context["equipment_list"]], [self.equipment.pk])

    def test_staff_can_create_and_edit_categories(self):
        self.login_as(self.staff)
        created = self.client.post(
            reverse("inventory:category-create"),
            {"name": "Audio", "description": "Sound equipment"},
        )
        self.assertEqual(created.status_code, 302)
        category = EquipmentCategory.objects.get(name="Audio")

        updated = self.client.post(
            reverse("inventory:category-update", args=(category.pk,)),
            {"name": "Audio and microphones", "description": "Sound equipment"},
        )
        self.assertEqual(updated.status_code, 302)
        category.refresh_from_db()
        self.assertEqual(category.name, "Audio and microphones")

    def test_duplicate_category_name_is_rejected(self):
        self.login_as(self.staff)

        response = self.client.post(
            reverse("inventory:category-create"),
            {"name": "Camera", "description": ""},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("name", response.context["form"].errors)
        self.assertEqual(EquipmentCategory.objects.filter(name="Camera").count(), 1)

    def test_admin_can_delete_unused_category(self):
        unused = EquipmentCategory.objects.create(name="Unused")
        self.login_as(self.admin)

        confirmation = self.client.get(reverse("inventory:category-delete", args=(unused.pk,)))
        self.assertEqual(confirmation.status_code, 200)
        deleted = self.client.post(reverse("inventory:category-delete", args=(unused.pk,)))

        self.assertEqual(deleted.status_code, 302)
        self.assertFalse(EquipmentCategory.objects.filter(pk=unused.pk).exists())

    def test_category_deletion_is_rejected_when_equipment_uses_it(self):
        self.login_as(self.admin)

        response = self.client.post(
            reverse("inventory:category-delete", args=(self.category.pk,))
        )

        self.assertRedirects(
            response,
            reverse("inventory:category-detail", args=(self.category.pk,)),
        )
        self.assertTrue(EquipmentCategory.objects.filter(pk=self.category.pk).exists())
        self.assertTrue(any("cannot be deleted" in str(m) for m in get_messages(response.wsgi_request)))

    def test_staff_can_create_and_edit_equipment(self):
        self.login_as(self.staff)
        created = self.client.post(
            reverse("inventory:equipment-create"),
            {
                "name": "Wireless Microphone",
                "asset_number": "MIC-001",
                "description": "Handheld microphone",
                "category": self.category.pk,
                "availability_status": Equipment.AvailabilityStatus.AVAILABLE,
                "condition": Equipment.Condition.GOOD,
            },
        )
        self.assertEqual(created.status_code, 302)
        microphone = Equipment.objects.get(asset_number="MIC-001")

        updated = self.client.post(
            reverse("inventory:equipment-update", args=(microphone.pk,)),
            {
                "name": "Wireless Microphone Set",
                "asset_number": "MIC-001",
                "description": "Updated description",
                "category": self.category.pk,
                "availability_status": Equipment.AvailabilityStatus.MAINTENANCE,
                "condition": Equipment.Condition.FAIR,
            },
        )
        self.assertEqual(updated.status_code, 302)
        microphone.refresh_from_db()
        self.assertEqual(microphone.name, "Wireless Microphone Set")
        self.assertEqual(microphone.condition, Equipment.Condition.FAIR)

    def test_duplicate_asset_number_is_rejected(self):
        self.login_as(self.staff)

        response = self.client.post(
            reverse("inventory:equipment-create"),
            {
                "name": "Second Camera",
                "asset_number": "CAM-001",
                "category": self.category.pk,
                "availability_status": Equipment.AvailabilityStatus.AVAILABLE,
                "condition": Equipment.Condition.GOOD,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("asset_number", response.context["form"].errors)
        self.assertEqual(Equipment.objects.filter(asset_number="CAM-001").count(), 1)

    def test_equipment_form_rejects_nonexistent_category(self):
        self.login_as(self.staff)

        response = self.client.post(
            reverse("inventory:equipment-create"),
            {
                "name": "Microphone",
                "asset_number": "MIC-003",
                "category": 999999,
                "availability_status": Equipment.AvailabilityStatus.AVAILABLE,
                "condition": Equipment.Condition.GOOD,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("category", response.context["form"].errors)
        self.assertFalse(Equipment.objects.filter(asset_number="MIC-003").exists())

    def test_admin_can_delete_equipment_without_loans(self):
        self.login_as(self.admin)

        response = self.client.post(
            reverse("inventory:equipment-delete", args=(self.equipment.pk,))
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Equipment.objects.filter(pk=self.equipment.pk).exists())

    def test_equipment_deletion_is_rejected_when_loan_references_it(self):
        checkout = timezone.now()
        Loan.objects.create(
            borrower=self.borrower,
            equipment=self.equipment,
            checkout_date=checkout,
            due_date=checkout + timedelta(days=7),
        )
        self.login_as(self.admin)

        response = self.client.post(
            reverse("inventory:equipment-delete", args=(self.equipment.pk,))
        )

        self.assertRedirects(
            response,
            reverse("inventory:equipment-detail", args=(self.equipment.pk,)),
        )
        self.assertTrue(Equipment.objects.filter(pk=self.equipment.pk).exists())

    def test_name_search_and_asset_search(self):
        Equipment.objects.create(
            name="Tripod",
            asset_number="TRI-004",
            category=self.category,
        )
        self.login_as(self.borrower)

        by_name = self.client.get(reverse("inventory:equipment-list"), {"search": "trip"})
        self.assertEqual([x.asset_number for x in by_name.context["equipment_list"]], ["TRI-004"])

        by_asset = self.client.get(reverse("inventory:equipment-list"), {"search": "cam-001"})
        self.assertEqual([x.asset_number for x in by_asset.context["equipment_list"]], ["CAM-001"])

    def test_category_availability_condition_and_combined_filters(self):
        audio = EquipmentCategory.objects.create(name="Audio")
        Equipment.objects.create(
            name="Microphone",
            asset_number="MIC-002",
            category=audio,
            availability_status=Equipment.AvailabilityStatus.MAINTENANCE,
            condition=Equipment.Condition.FAIR,
        )
        self.login_as(self.borrower)

        combined = self.client.get(
            reverse("inventory:equipment-list"),
            {
                "category": audio.pk,
                "availability_status": Equipment.AvailabilityStatus.MAINTENANCE,
                "condition": Equipment.Condition.FAIR,
                "search": "mic",
            },
        )
        self.assertEqual([x.asset_number for x in combined.context["equipment_list"]], ["MIC-002"])

        category_only = self.client.get(
            reverse("inventory:equipment-list"), {"category": audio.pk}
        )
        self.assertEqual([x.asset_number for x in category_only.context["equipment_list"]], ["MIC-002"])
        status_only = self.client.get(
            reverse("inventory:equipment-list"),
            {"availability_status": Equipment.AvailabilityStatus.MAINTENANCE},
        )
        self.assertEqual([x.asset_number for x in status_only.context["equipment_list"]], ["MIC-002"])
        condition_only = self.client.get(
            reverse("inventory:equipment-list"), {"condition": Equipment.Condition.FAIR}
        )
        self.assertEqual([x.asset_number for x in condition_only.context["equipment_list"]], ["MIC-002"])

        empty = self.client.get(
            reverse("inventory:equipment-list"),
            {"availability_status": "NOT_A_STATUS"},
        )
        self.assertEqual(list(empty.context["equipment_list"]), [])
        self.assertIn("availability_status", empty.context["filter_form"].errors)

    def test_equipment_listing_is_paginated_and_preserves_filters(self):
        for index in range(21):
            Equipment.objects.create(
                name=f"Tripod {index:02}",
                asset_number=f"TRI-{index:03}",
                category=self.category,
            )
        self.login_as(self.borrower)

        response = self.client.get(reverse("inventory:equipment-list"), {"search": "tripod"})

        self.assertEqual(response.context["paginator"].per_page, 20)
        self.assertEqual(len(response.context["equipment_list"]), 20)
        self.assertEqual(response.context["querystring"], "search=tripod")

    def test_borrower_and_staff_cannot_modify_or_delete_inventory(self):
        for user in (self.borrower, self.staff):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                if user.role == User.Role.BORROWER:
                    self.assertEqual(
                        self.client.post(
                            reverse("inventory:equipment-update", args=(self.equipment.pk,)),
                            {
                                "name": "Tampered",
                                "asset_number": "CAM-001",
                                "category": self.category.pk,
                                "availability_status": Equipment.AvailabilityStatus.AVAILABLE,
                                "condition": Equipment.Condition.GOOD,
                            },
                        ).status_code,
                        403,
                    )
                    self.assertEqual(
                        self.client.post(reverse("inventory:equipment-create"), {}).status_code,
                        403,
                    )
                self.assertEqual(
                    self.client.post(
                        reverse("inventory:equipment-delete", args=(self.equipment.pk,))
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.post(reverse("inventory:category-delete", args=(self.category.pk,))).status_code,
                    403,
                )

    def test_borrower_cannot_create_or_edit_categories_or_equipment(self):
        self.login_as(self.borrower)
        for url, data in (
            (reverse("inventory:category-create"), {"name": "Audio"}),
            (reverse("inventory:category-update", args=(self.category.pk,)), {"name": "Tampered"}),
            (reverse("inventory:equipment-create"), {}),
            (reverse("inventory:equipment-update", args=(self.equipment.pk,)), {}),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.post(url, data).status_code, 403)

    def test_anonymous_cannot_post_to_inventory_management(self):
        response = self.client.post(
            reverse("inventory:equipment-create"),
            {"name": "Unauthorized"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith(reverse("accounts:login")))

    def test_delete_confirmation_requires_csrf_protected_post(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        delete_url = reverse("inventory:equipment-delete", args=(self.equipment.pk,))
        client.get(delete_url)

        method_check_client = Client()
        method_check_client.force_login(self.admin)
        self.assertEqual(method_check_client.delete(delete_url).status_code, 405)
        self.assertEqual(client.post(delete_url).status_code, 403)
        token = client.cookies["csrftoken"].value
        response = client.post(delete_url, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 302)
