from django.db import IntegrityError, transaction
from django.contrib.admin.sites import AdminSite
from django.core.exceptions import PermissionDenied, ValidationError
from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponse
from django.test import Client, RequestFactory, SimpleTestCase, TestCase
from django.urls import reverse

from apps.accounts.admin import UserAdmin
from apps.accounts.models import User
from apps.accounts.permissions import role_required, user_has_role
from apps.accounts.services import set_user_role
from config.views import server_error


class GenericServerErrorTests(SimpleTestCase):
    def test_generic_error_page_does_not_expose_tracebacks(self):
        request = RequestFactory().get("/")
        request.user = AnonymousUser()

        response = server_error(request)

        self.assertEqual(response.status_code, 500)
        self.assertContains(response, "Please try again in a moment", status_code=500)
        self.assertNotContains(response, "Traceback", status_code=500)


class UserModelTests(TestCase):
    def test_user_defaults_to_borrower_role(self):
        user = User.objects.create_user(
            username="student1",
            email="student1@example.edu",
            password="test-password-123",
        )

        self.assertEqual(user.role, User.Role.BORROWER)
        self.assertTrue(user.is_active)

    def test_email_must_be_unique(self):
        User.objects.create_user(
            username="student1",
            email="student@example.edu",
            password="test-password-123",
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                User.objects.create_user(
                    username="student2",
                    email="student@example.edu",
                    password="test-password-123",
                )

    def test_superuser_defaults_to_admin_role(self):
        admin = User.objects.create_superuser(
            username="siteadmin",
            email="admin@example.edu",
            password="test-password-123",
        )

        self.assertEqual(admin.role, User.Role.ADMIN)
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)


class AuthenticationViewTests(TestCase):
    password = "A-strong-campus-password-2042!"

    def registration_data(self, **overrides):
        data = {
            "username": "newborrower",
            "email": "newborrower@example.edu",
            "first_name": "New",
            "last_name": "Borrower",
            "password1": self.password,
            "password2": self.password,
        }
        data.update(overrides)
        return data

    def test_registration_creates_password_hashed_borrower(self):
        response = self.client.post(
            reverse("accounts:register"),
            self.registration_data(),
        )

        self.assertRedirects(response, reverse("accounts:login"))
        user = User.objects.get(username="newborrower")
        self.assertEqual(user.role, User.Role.BORROWER)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertTrue(user.check_password(self.password))

    def test_registration_rejects_duplicate_email(self):
        User.objects.create_user(
            username="existing",
            email="newborrower@example.edu",
            password=self.password,
        )

        response = self.client.post(
            reverse("accounts:register"),
            self.registration_data(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("email", response.context["form"].errors)
        self.assertEqual(User.objects.filter(email__iexact="newborrower@example.edu").count(), 1)

    def test_registration_cannot_assign_privileged_roles_or_flags(self):
        response = self.client.post(
            reverse("accounts:register"),
            self.registration_data(role=User.Role.ADMIN, is_staff="on", is_superuser="on"),
        )

        self.assertRedirects(response, reverse("accounts:login"))
        user = User.objects.get(username="newborrower")
        self.assertEqual(user.role, User.Role.BORROWER)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_registration_uses_django_password_validators(self):
        response = self.client.post(
            reverse("accounts:register"),
            self.registration_data(password1="password", password2="password"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("password2", response.context["form"].errors)
        self.assertFalse(User.objects.filter(username="newborrower").exists())

    def test_login_success_redirects_to_protected_profile(self):
        User.objects.create_user(
            username="borrower",
            email="borrower@example.edu",
            password=self.password,
        )

        response = self.client.post(
            reverse("accounts:login"),
            {"username": "borrower", "password": self.password},
        )

        self.assertRedirects(response, reverse("accounts:profile"))
        self.assertEqual(self.client.get(reverse("accounts:profile")).status_code, 200)

    def test_invalid_login_returns_generic_error(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "unknown", "password": "wrong-password"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Your username or password was incorrect.")

    def test_inactive_account_cannot_authenticate(self):
        User.objects.create_user(
            username="inactive",
            email="inactive@example.edu",
            password=self.password,
            is_active=False,
        )

        response = self.client.post(
            reverse("accounts:login"),
            {"username": "inactive", "password": self.password},
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_is_post_only_and_clears_session(self):
        user = User.objects.create_user(
            username="borrower",
            email="borrower@example.edu",
            password=self.password,
        )
        self.client.force_login(user)

        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        response = self.client.post(reverse("accounts:logout"))

        self.assertRedirects(response, reverse("accounts:login"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_requires_csrf_token(self):
        user = User.objects.create_user(
            username="borrower",
            email="borrower@example.edu",
            password=self.password,
        )
        client = Client(enforce_csrf_checks=True)
        client.force_login(user)
        client.get(reverse("accounts:profile"))

        denied = client.post(reverse("accounts:logout"))
        self.assertEqual(denied.status_code, 403)

        token = client.cookies["csrftoken"].value
        allowed = client.post(reverse("accounts:logout"), HTTP_X_CSRFTOKEN=token)
        self.assertEqual(allowed.status_code, 302)

    def test_registration_and_login_require_csrf_tokens(self):
        client = Client(enforce_csrf_checks=True)
        registration_url = reverse("accounts:register")
        client.get(registration_url)
        registration_data = self.registration_data()

        self.assertEqual(client.post(registration_url, registration_data).status_code, 403)
        registration_token = client.cookies["csrftoken"].value
        created = client.post(
            registration_url,
            registration_data,
            HTTP_X_CSRFTOKEN=registration_token,
        )
        self.assertEqual(created.status_code, 302)

        login_url = reverse("accounts:login")
        client.get(login_url)
        credentials = {"username": "newborrower", "password": self.password}
        self.assertEqual(client.post(login_url, credentials).status_code, 403)
        login_token = client.cookies["csrftoken"].value
        logged_in = client.post(login_url, credentials, HTTP_X_CSRFTOKEN=login_token)
        self.assertEqual(logged_in.status_code, 302)

    def test_profile_requires_authentication(self):
        response = self.client.get(reverse("accounts:profile"))

        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('accounts:profile')}",
        )


class RoleAuthorizationTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.admin = User.objects.create_user(
            username="appadmin",
            email="appadmin@example.edu",
            password="A-strong-campus-password-2042!",
            role=User.Role.ADMIN,
        )
        self.staff = User.objects.create_user(
            username="staff",
            email="staff@example.edu",
            password="A-strong-campus-password-2042!",
            role=User.Role.STAFF,
        )
        self.borrower = User.objects.create_user(
            username="borrower",
            email="borrower@example.edu",
            password="A-strong-campus-password-2042!",
        )

    def request_as(self, user):
        request = self.factory.get("/restricted/")
        request.user = user
        return request

    def test_each_role_can_access_its_authorized_server_side_check(self):
        @role_required(User.Role.ADMIN)
        def admin_page(request):
            return HttpResponse("ok")

        @role_required(User.Role.STAFF)
        def staff_page(request):
            return HttpResponse("ok")

        @role_required(User.Role.BORROWER)
        def borrower_page(request):
            return HttpResponse("ok")

        self.assertEqual(admin_page(self.request_as(self.admin)).status_code, 200)
        self.assertEqual(staff_page(self.request_as(self.staff)).status_code, 200)
        self.assertEqual(borrower_page(self.request_as(self.borrower)).status_code, 200)
        self.assertFalse(self.admin.is_superuser)
        self.assertFalse(self.admin.is_staff)

    def test_wrong_role_is_denied_and_anonymous_user_is_redirected(self):
        @role_required(User.Role.ADMIN)
        def admin_page(request):
            return HttpResponse("ok")

        with self.assertRaises(PermissionDenied):
            admin_page(self.request_as(self.staff))
        with self.assertRaises(PermissionDenied):
            admin_page(self.request_as(self.borrower))

        anonymous = self.request_as(AnonymousUser())
        response = admin_page(anonymous)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith(reverse("accounts:login")))

    def test_admin_role_does_not_grant_django_admin_site_access(self):
        site = AdminSite()
        request = self.request_as(self.admin)
        self.assertFalse(site.has_permission(request))

        self.admin.is_staff = True
        self.admin.save(update_fields=("is_staff",))
        request = self.request_as(self.admin)
        self.assertTrue(site.has_permission(request))

        self.admin.is_active = False
        self.admin.save(update_fields=("is_active",))
        request = self.request_as(self.admin)
        self.assertFalse(site.has_permission(request))

    def test_django_admin_role_fields_are_protected(self):
        self.staff.is_staff = True
        self.staff.save(update_fields=("is_staff",))
        user_admin = UserAdmin(User, AdminSite())

        readonly = user_admin.get_readonly_fields(self.request_as(self.staff), self.borrower)

        self.assertIn("role", readonly)
        self.assertIn("is_staff", readonly)
        self.assertIn("is_superuser", readonly)

        self.admin.is_staff = True
        self.admin.save(update_fields=("is_staff",))
        admin_readonly = user_admin.get_readonly_fields(self.request_as(self.admin), self.borrower)
        self.assertNotIn("role", admin_readonly)
        self.assertIn("is_staff", admin_readonly)
        self.assertIn("is_superuser", admin_readonly)

    def test_application_admin_can_change_roles_without_granting_django_privileges(self):
        self.admin.is_staff = True
        self.admin.save(update_fields=("is_staff",))
        self.borrower.role = User.Role.STAFF
        user_admin = UserAdmin(User, AdminSite())

        user_admin.save_model(
            self.request_as(self.admin),
            self.borrower,
            form=None,
            change=True,
        )
        self.borrower.refresh_from_db()

        self.assertEqual(self.borrower.role, User.Role.STAFF)
        self.assertFalse(self.borrower.is_staff)
        self.assertFalse(self.borrower.is_superuser)

    def test_admin_site_rejects_unauthorized_role_change(self):
        self.staff.is_staff = True
        self.staff.save(update_fields=("is_staff",))
        self.borrower.role = User.Role.ADMIN
        user_admin = UserAdmin(User, AdminSite())

        with self.assertRaises(PermissionDenied):
            user_admin.save_model(
                self.request_as(self.staff),
                self.borrower,
                form=None,
                change=True,
            )

    def test_application_admin_cannot_grant_django_staff_privileges(self):
        self.admin.is_staff = True
        self.admin.save(update_fields=("is_staff",))
        self.borrower.is_staff = True
        user_admin = UserAdmin(User, AdminSite())

        with self.assertRaises(PermissionDenied):
            user_admin.save_model(
                self.request_as(self.admin),
                self.borrower,
                form=None,
                change=True,
            )

    def test_only_administrator_can_change_application_roles(self):
        with self.assertRaises(PermissionDenied):
            set_user_role(self.staff, self.borrower, User.Role.STAFF)
        with self.assertRaises(PermissionDenied):
            set_user_role(self.borrower, self.staff, User.Role.ADMIN)

        updated = set_user_role(self.admin, self.borrower, User.Role.STAFF)

        self.assertEqual(updated.role, User.Role.STAFF)
        self.assertFalse(updated.is_staff)
        self.assertFalse(updated.is_superuser)

    def test_role_service_rejects_unknown_roles(self):
        with self.assertRaises(ValidationError):
            set_user_role(self.admin, self.borrower, "ROOT")
