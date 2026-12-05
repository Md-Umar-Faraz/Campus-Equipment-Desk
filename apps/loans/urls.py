"""Borrowing and return URLs."""
from django.urls import path

from apps.loans.views import CheckoutView, LoanDetailView, LoanListView, ReturnConfirmationView

app_name = "loans"

urlpatterns = [
    path("", LoanListView.as_view(), name="loan-list"),
    path("checkout/", CheckoutView.as_view(), name="checkout"),
    path("<int:pk>/", LoanDetailView.as_view(), name="loan-detail"),
    path("<int:pk>/return/", ReturnConfirmationView.as_view(), name="loan-return"),
]
