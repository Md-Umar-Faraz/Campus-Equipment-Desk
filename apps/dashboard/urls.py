"""Role-specific dashboards and reporting URLs."""
from django.urls import path

from apps.dashboard.views import (
    AdminDashboardView,
    BorrowerDashboardView,
    DashboardRouterView,
    LoanReportView,
    StaffDashboardView,
)

app_name = "dashboard"

urlpatterns = [
    path("", DashboardRouterView.as_view(), name="home"),
    path("admin/", AdminDashboardView.as_view(), name="admin"),
    path("staff/", StaffDashboardView.as_view(), name="staff"),
    path("borrower/", BorrowerDashboardView.as_view(), name="borrower"),
    path("reports/loans/", LoanReportView.as_view(), name="loan-reports"),
]
