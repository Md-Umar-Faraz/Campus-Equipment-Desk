"""Authentication views using Django's built-in session authentication."""
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import render
from django.urls import reverse_lazy
from django.views.generic import CreateView

from apps.accounts.forms import BorrowerRegistrationForm


class RegistrationView(CreateView):
    form_class = BorrowerRegistrationForm
    template_name = "accounts/register.html"
    success_url = reverse_lazy("accounts:login")


class AccountLoginView(LoginView):
    template_name = "accounts/login.html"


class AccountLogoutView(LogoutView):
    # Django's LogoutView accepts POST only, which keeps logout CSRF protected.
    next_page = reverse_lazy("accounts:login")


@login_required
def profile(request):
    return render(request, "accounts/profile.html")
