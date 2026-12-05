"""Server-rendered inventory pages with server-side role enforcement."""
from django.contrib import messages
from django.db import IntegrityError
from django.db.models import Count, Q
from django.db.models.deletion import ProtectedError
from django.shortcuts import redirect
from django.urls import reverse, reverse_lazy
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from apps.accounts.models import User
from apps.accounts.permissions import RoleRequiredMixin
from apps.inventory.forms import EquipmentCategoryForm, EquipmentFilterForm, EquipmentForm
from apps.inventory.models import Equipment, EquipmentCategory


VIEW_ROLES = (User.Role.ADMIN, User.Role.STAFF, User.Role.BORROWER)
EDIT_ROLES = (User.Role.ADMIN, User.Role.STAFF)


class InventoryRoleMixin(RoleRequiredMixin):
    allowed_roles = VIEW_ROLES


class InventoryEditorMixin(RoleRequiredMixin):
    allowed_roles = EDIT_ROLES


class InventoryAdminMixin(RoleRequiredMixin):
    allowed_roles = (User.Role.ADMIN,)


class EquipmentListView(InventoryRoleMixin, ListView):
    model = Equipment
    template_name = "inventory/equipment_list.html"
    context_object_name = "equipment_list"
    paginate_by = 20

    def get_queryset(self):
        queryset = Equipment.objects.select_related("category")
        self.filter_form = EquipmentFilterForm(self.request.GET or None)
        if self.filter_form.is_valid():
            cleaned = self.filter_form.cleaned_data
            search = cleaned.get("search", "")
            if search:
                queryset = queryset.filter(
                    Q(name__icontains=search) | Q(asset_number__icontains=search)
                )
            if cleaned.get("category"):
                queryset = queryset.filter(category=cleaned["category"])
            if cleaned.get("availability_status"):
                queryset = queryset.filter(availability_status=cleaned["availability_status"])
            if cleaned.get("condition"):
                queryset = queryset.filter(condition=cleaned["condition"])
        else:
            queryset = queryset.none()
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["filter_form"] = self.filter_form
        query = self.request.GET.copy()
        query.pop("page", None)
        context["querystring"] = query.urlencode()
        return context


class EquipmentDetailView(InventoryRoleMixin, DetailView):
    model = Equipment
    template_name = "inventory/equipment_detail.html"
    context_object_name = "equipment"

    def get_queryset(self):
        return Equipment.objects.select_related("category")


class EquipmentCreateView(InventoryEditorMixin, CreateView):
    model = Equipment
    form_class = EquipmentForm
    template_name = "inventory/equipment_form.html"
    success_url = reverse_lazy("inventory:equipment-list")

    def form_valid(self, form):
        try:
            response = super().form_valid(form)
        except IntegrityError:
            form.add_error("asset_number", "An equipment item with this asset number already exists.")
            return self.form_invalid(form)
        messages.success(self.request, "Equipment was added.")
        return response


class EquipmentUpdateView(InventoryEditorMixin, UpdateView):
    model = Equipment
    form_class = EquipmentForm
    template_name = "inventory/equipment_form.html"
    context_object_name = "equipment"

    def get_queryset(self):
        return Equipment.objects.select_related("category")

    def get_success_url(self):
        return reverse("inventory:equipment-detail", kwargs={"pk": self.object.pk})

    def form_valid(self, form):
        try:
            response = super().form_valid(form)
        except IntegrityError:
            form.add_error("asset_number", "An equipment item with this asset number already exists.")
            return self.form_invalid(form)
        messages.success(self.request, "Equipment details were updated.")
        return response


class EquipmentDeleteView(InventoryAdminMixin, DeleteView):
    model = Equipment
    http_method_names = ["get", "post", "head", "options"]
    template_name = "inventory/equipment_confirm_delete.html"
    success_url = reverse_lazy("inventory:equipment-list")
    context_object_name = "equipment"

    def form_valid(self, form):
        equipment = self.object
        try:
            response = super().form_valid(form)
        except ProtectedError:
            messages.error(self.request, "This equipment cannot be deleted because loan records reference it.")
            return redirect("inventory:equipment-detail", pk=equipment.pk)
        messages.success(self.request, "Equipment was deleted.")
        return response


class CategoryListView(InventoryRoleMixin, ListView):
    model = EquipmentCategory
    template_name = "inventory/category_list.html"
    context_object_name = "categories"

    def get_queryset(self):
        return EquipmentCategory.objects.annotate(equipment_count=Count("equipment"))


class CategoryDetailView(InventoryRoleMixin, DetailView):
    model = EquipmentCategory
    template_name = "inventory/category_detail.html"
    context_object_name = "category"

    def get_queryset(self):
        return EquipmentCategory.objects.prefetch_related("equipment")


class CategoryCreateView(InventoryEditorMixin, CreateView):
    model = EquipmentCategory
    form_class = EquipmentCategoryForm
    template_name = "inventory/category_form.html"
    success_url = reverse_lazy("inventory:category-list")

    def form_valid(self, form):
        try:
            response = super().form_valid(form)
        except IntegrityError:
            form.add_error("name", "A category with this name already exists.")
            return self.form_invalid(form)
        messages.success(self.request, "Category was added.")
        return response


class CategoryUpdateView(InventoryEditorMixin, UpdateView):
    model = EquipmentCategory
    form_class = EquipmentCategoryForm
    template_name = "inventory/category_form.html"
    context_object_name = "category"

    def get_success_url(self):
        return reverse("inventory:category-detail", kwargs={"pk": self.object.pk})

    def form_valid(self, form):
        try:
            response = super().form_valid(form)
        except IntegrityError:
            form.add_error("name", "A category with this name already exists.")
            return self.form_invalid(form)
        messages.success(self.request, "Category details were updated.")
        return response


class CategoryDeleteView(InventoryAdminMixin, DeleteView):
    model = EquipmentCategory
    http_method_names = ["get", "post", "head", "options"]
    template_name = "inventory/category_confirm_delete.html"
    success_url = reverse_lazy("inventory:category-list")
    context_object_name = "category"

    def form_valid(self, form):
        category = self.object
        try:
            response = super().form_valid(form)
        except ProtectedError:
            messages.error(self.request, "This category cannot be deleted while equipment uses it.")
            return redirect("inventory:category-detail", pk=category.pk)
        messages.success(self.request, "Category was deleted.")
        return response
