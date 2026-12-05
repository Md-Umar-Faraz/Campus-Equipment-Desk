"""Role-specific dashboards and filtered loan reports."""
from datetime import timedelta

from django.contrib.auth.mixins import AccessMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Count
from django.shortcuts import redirect
from django.utils import timezone
from django.views.generic import TemplateView

from apps.accounts.models import User
from apps.accounts.permissions import RoleRequiredMixin, user_has_role
from apps.dashboard.forms import LoanReportFilterForm, apply_report_filters
from apps.dashboard.services import (
    administrator_summary,
    equipment_by_category,
    equipment_by_condition,
    equipment_summary,
    loan_activity,
    loan_summary,
)
from apps.inventory.models import Equipment
from apps.loans.models import Loan


class DashboardRouterView(AccessMixin, TemplateView):
    """Redirect an authenticated user to the dashboard for their role."""

    def get(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if user_has_role(request.user, User.Role.ADMIN):
            return redirect("dashboard:admin")
        if user_has_role(request.user, User.Role.STAFF):
            return redirect("dashboard:staff")
        if user_has_role(request.user, User.Role.BORROWER):
            return redirect("dashboard:borrower")
        raise PermissionDenied("No dashboard is available for this account.")


class AdminDashboardView(RoleRequiredMixin, TemplateView):
    allowed_roles = (User.Role.ADMIN,)
    template_name = "dashboard/admin.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        now = timezone.now()
        context["summary"] = administrator_summary(now=now)
        context["equipment_by_category"] = equipment_by_category()
        context["equipment_by_condition"] = equipment_by_condition()
        context["loan_groups"] = (
            Loan.objects.values("status").annotate(total=Count("pk")).order_by("status")
        )
        context["recent_loans"] = Loan.objects.select_related(
            "borrower", "equipment"
        ).order_by("-checkout_date")[:8]
        context["activity"] = loan_activity(now=now)
        return context


class StaffDashboardView(RoleRequiredMixin, TemplateView):
    allowed_roles = (User.Role.STAFF,)
    template_name = "dashboard/staff.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        now = timezone.now()
        context["equipment"] = equipment_summary()
        context["loans"] = loan_summary(now=now)
        context["recently_issued"] = Loan.objects.select_related(
            "borrower", "equipment"
        ).order_by("-checkout_date")[:8]
        context["recently_returned"] = Loan.objects.filter(
            status=Loan.Status.RETURNED
        ).select_related("borrower", "equipment").order_by("-return_date")[:8]
        context["upcoming_due"] = Loan.objects.filter(
            status=Loan.Status.ACTIVE,
            return_date__isnull=True,
            due_date__gte=now,
            due_date__lte=now + timedelta(days=7),
        ).select_related("borrower", "equipment").order_by("due_date")[:8]
        return context


class BorrowerDashboardView(RoleRequiredMixin, TemplateView):
    allowed_roles = (User.Role.BORROWER,)
    template_name = "dashboard/borrower.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        now = timezone.now()
        loans = Loan.objects.filter(borrower=self.request.user).select_related(
            "equipment", "equipment__category"
        )
        context["active_loans"] = loans.filter(
            status=Loan.Status.ACTIVE,
            return_date__isnull=True,
        ).order_by("due_date")
        context["overdue_loans"] = context["active_loans"].filter(due_date__lt=now)
        context["upcoming_due"] = context["active_loans"].filter(
            due_date__gte=now,
            due_date__lte=now + timedelta(days=7),
        )
        context["returned_loans"] = loans.filter(
            status=Loan.Status.RETURNED
        ).order_by("-return_date")[:10]
        context["loan_summary"] = loan_summary(loans, now=now)
        return context


class LoanReportView(RoleRequiredMixin, TemplateView):
    allowed_roles = (User.Role.ADMIN, User.Role.STAFF)
    template_name = "dashboard/reports.html"
    paginate_by = 25

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        self.filter_form = LoanReportFilterForm(self.request.GET)
        base_queryset = Loan.objects.select_related("borrower", "equipment", "equipment__category")
        if self.filter_form.is_valid():
            filtered = apply_report_filters(
                base_queryset,
                self.filter_form.cleaned_data,
                now=timezone.now(),
            )
        else:
            filtered = base_queryset.none()

        paginator, page, object_list, is_paginated = self.paginate_queryset(
            filtered, self.paginate_by
        )
        context.update(
            {
                "filter_form": self.filter_form,
                "loans": object_list,
                "paginator": paginator,
                "page_obj": page,
                "is_paginated": is_paginated,
                "summary": loan_summary(filtered),
                "loan_groups": filtered.values("status").annotate(total=Count("pk")).order_by("status"),
            }
        )
        query = self.request.GET.copy()
        query.pop("page", None)
        context["querystring"] = query.urlencode()
        return context

    def paginate_queryset(self, queryset, page_size):
        from django.core.paginator import Paginator

        paginator = Paginator(queryset, page_size)
        page = paginator.get_page(self.request.GET.get("page"))
        return paginator, page, page.object_list, page.has_other_pages()
