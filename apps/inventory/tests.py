from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.inventory.models import Equipment, EquipmentCategory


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
