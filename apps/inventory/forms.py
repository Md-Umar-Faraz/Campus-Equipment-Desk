"""Validated forms for equipment categories and physical assets."""
from django import forms

from apps.inventory.models import Equipment, EquipmentCategory


class EquipmentCategoryForm(forms.ModelForm):
    class Meta:
        model = EquipmentCategory
        fields = ("name", "description")
        widgets = {
            "name": forms.TextInput(attrs={"autocomplete": "off", "maxlength": 100}),
            "description": forms.Textarea(attrs={"rows": 4}),
        }


class EquipmentForm(forms.ModelForm):
    class Meta:
        model = Equipment
        fields = (
            "name",
            "asset_number",
            "description",
            "category",
            "availability_status",
            "condition",
        )
        widgets = {
            "name": forms.TextInput(attrs={"maxlength": 150}),
            "asset_number": forms.TextInput(attrs={"maxlength": 64, "autocomplete": "off"}),
            "description": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = EquipmentCategory.objects.order_by("name")


class EquipmentFilterForm(forms.Form):
    search = forms.CharField(
        required=False,
        strip=True,
        label="Search equipment",
        widget=forms.SearchInput(attrs={"autocomplete": "off"}),
    )
    category = forms.ModelChoiceField(
        required=False,
        queryset=EquipmentCategory.objects.none(),
        empty_label="All categories",
    )
    availability_status = forms.ChoiceField(
        required=False,
        choices=(("", "All availability statuses"), *Equipment.AvailabilityStatus.choices),
    )
    condition = forms.ChoiceField(
        required=False,
        choices=(("", "All conditions"), *Equipment.Condition.choices),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = EquipmentCategory.objects.order_by("name")
