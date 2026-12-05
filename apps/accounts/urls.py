"""Authentication and personal account URLs."""
from django.urls import path

from apps.accounts.views import AccountLoginView, AccountLogoutView, RegistrationView, profile

app_name = "accounts"

urlpatterns = [
    path("register/", RegistrationView.as_view(), name="register"),
    path("login/", AccountLoginView.as_view(), name="login"),
    path("logout/", AccountLogoutView.as_view(), name="logout"),
    path("profile/", profile, name="profile"),
]
