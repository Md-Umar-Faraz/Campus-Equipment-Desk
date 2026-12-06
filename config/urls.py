"""Root URL configuration."""
from django.contrib import admin
from django.urls import include, path

from config.views import health_check

handler500 = "config.views.server_error"

urlpatterns = [
    path("health/", health_check, name="health-check"),
    path("admin/", admin.site.urls),
    path("accounts/", include("apps.accounts.urls")),
    path("dashboard/", include("apps.dashboard.urls")),
    path("inventory/", include("apps.inventory.urls")),
    path("loans/", include("apps.loans.urls")),
]
