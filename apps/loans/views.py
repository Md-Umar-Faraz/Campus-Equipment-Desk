"""Server-rendered lending pages using the atomic loan services."""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View
from django.views.generic import DetailView, ListView

from apps.accounts.models import User
from apps.accounts.permissions import RoleRequiredMixin
from apps.loans.forms import CheckoutForm, LoanFilterForm
from apps.loans.models import Loan
from apps.loans.services import checkout_equipment, return_loan


READ_ROLES = (User.Role.ADMIN, User.Role.STAFF, User.Role.BORROWER)
STAFF_ROLES = (User.Role.ADMIN, User.Role.STAFF)


class LoanReadMixin(RoleRequiredMixin):
    allowed_roles = READ_ROLES


class LoanStaffMixin(RoleRequiredMixin):
    allowed_roles = STAFF_ROLES


class LoanListView(LoanReadMixin, ListView):
    model = Loan
    template_name = "loans/loan_list.html"
    context_object_name = "loans"
    paginate_by = 20

    def get_queryset(self):
        user = self.request.user
        queryset = Loan.objects.select_related(
            "borrower",
            "equipment",
            "equipment__category",
        )
        if user.role == User.Role.BORROWER and not user.is_superuser:
            queryset = queryset.filter(borrower=user)

        self.filter_form = LoanFilterForm(self.request.GET)
        if not self.filter_form.is_valid():
            return queryset.none()

        cleaned = self.filter_form.cleaned_data
        term = cleaned.get("search", "")
        if term:
            queryset = queryset.filter(
                Q(borrower__username__icontains=term)
                | Q(borrower__email__icontains=term)
                | Q(borrower__first_name__icontains=term)
                | Q(borrower__last_name__icontains=term)
                | Q(equipment__name__icontains=term)
                | Q(equipment__asset_number__icontains=term)
            )

        status = cleaned.get("status")
        if status == "OVERDUE":
            queryset = queryset.filter(
                status=Loan.Status.ACTIVE,
                return_date__isnull=True,
                due_date__lt=timezone.now(),
            )
        elif status:
            queryset = queryset.filter(status=status)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["filter_form"] = self.filter_form
        query = self.request.GET.copy()
        query.pop("page", None)
        context["querystring"] = query.urlencode()
        return context


class LoanDetailView(LoanReadMixin, DetailView):
    model = Loan
    template_name = "loans/loan_detail.html"
    context_object_name = "loan"

    def get_queryset(self):
        queryset = Loan.objects.select_related(
            "borrower",
            "equipment",
            "equipment__category",
        )
        user = self.request.user
        if user.role == User.Role.BORROWER and not user.is_superuser:
            queryset = queryset.filter(borrower=user)
        return queryset


class CheckoutView(LoanStaffMixin, View):
    template_name = "loans/checkout_form.html"

    def get(self, request, *args, **kwargs):
        return render(request, self.template_name, {"form": CheckoutForm()})

    def post(self, request, *args, **kwargs):
        form = CheckoutForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, {"form": form}, status=200)

        try:
            loan = checkout_equipment(
                equipment_id=form.cleaned_data["equipment"].pk,
                borrower_id=form.cleaned_data["borrower"].pk,
                due_date=form.cleaned_data["due_date"],
            )
        except ValidationError as exc:
            if hasattr(exc, "error_dict"):
                for field, errors in exc.error_dict.items():
                    form.add_error(field if field in form.fields else None, errors)
            else:
                form.add_error(None, exc.messages)
            return render(request, self.template_name, {"form": form}, status=200)

        messages.success(request, "Equipment was issued to the borrower.")
        return redirect("loans:loan-detail", pk=loan.pk)


class ReturnConfirmationView(LoanStaffMixin, View):
    template_name = "loans/return_confirm.html"
    http_method_names = ["get", "post", "head", "options"]

    def get_loan(self, pk):
        return get_object_or_404(
            Loan.objects.select_related("borrower", "equipment", "equipment__category"),
            pk=pk,
        )

    def get(self, request, pk):
        loan = self.get_loan(pk)
        return render(request, self.template_name, {"loan": loan})

    def post(self, request, pk):
        try:
            loan = return_loan(loan_id=pk)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
            return redirect("loans:loan-detail", pk=pk)
        messages.success(request, "Equipment return was recorded.")
        return redirect("loans:loan-detail", pk=loan.pk)
