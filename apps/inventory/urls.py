"""Inventory management and catalog URLs."""
from django.urls import path

from apps.inventory import views

app_name = "inventory"

urlpatterns = [
    path("", views.EquipmentListView.as_view(), name="equipment-list"),
    path("equipment/new/", views.EquipmentCreateView.as_view(), name="equipment-create"),
    path("equipment/<int:pk>/", views.EquipmentDetailView.as_view(), name="equipment-detail"),
    path("equipment/<int:pk>/edit/", views.EquipmentUpdateView.as_view(), name="equipment-update"),
    path("equipment/<int:pk>/delete/", views.EquipmentDeleteView.as_view(), name="equipment-delete"),
    path("categories/", views.CategoryListView.as_view(), name="category-list"),
    path("categories/new/", views.CategoryCreateView.as_view(), name="category-create"),
    path("categories/<int:pk>/", views.CategoryDetailView.as_view(), name="category-detail"),
    path("categories/<int:pk>/edit/", views.CategoryUpdateView.as_view(), name="category-update"),
    path("categories/<int:pk>/delete/", views.CategoryDeleteView.as_view(), name="category-delete"),
]
