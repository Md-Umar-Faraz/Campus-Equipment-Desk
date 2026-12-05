"""Root URL configuration."""
from django.contrib import admin
from django.urls import include, path

handler500 = "config.views.server_error"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("apps.accounts.urls")),
    path("dashboard/", include("apps.dashboard.urls")),
    path("inventory/", include("apps.inventory.urls")),
    path("loans/", include("apps.loans.urls")),
]
