from unittest import TestCase
from unittest.mock import patch

from django.db import OperationalError
from django.http import HttpResponsePermanentRedirect
from django.middleware.security import SecurityMiddleware
from django.test import RequestFactory, override_settings

from config.views import health_check


class HealthCheckTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    @patch("config.views.connection.cursor")
    def test_loopback_health_check_requires_database_and_returns_generic_response(self, cursor):
        response = health_check(
            self.factory.get("/health/", REMOTE_ADDR="127.0.0.1", HTTP_HOST="localhost")
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"ok\n")
        cursor.assert_called_once_with()

    @patch("config.views.connection.cursor")
    def test_external_http_health_request_redirects_to_https(self, cursor):
        response = health_check(
            self.factory.get("/health/", REMOTE_ADDR="192.0.2.10", HTTP_HOST="localhost")
        )

        self.assertIsInstance(response, HttpResponsePermanentRedirect)
        self.assertEqual(response["Location"], "https://localhost/health/")
        cursor.assert_not_called()

    @patch("config.views.connection.cursor", side_effect=OperationalError("private database detail"))
    def test_database_failure_returns_generic_unavailable_response(self, cursor):
        response = health_check(
            self.factory.get("/health/", REMOTE_ADDR="127.0.0.1", HTTP_HOST="localhost")
        )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.content, b"unavailable\n")
        self.assertNotIn(b"private database detail", response.content)
        cursor.assert_called_once_with()

    @override_settings(
        SECURE_SSL_REDIRECT=True,
        SECURE_REDIRECT_EXEMPT=[r"^health/$"],
    )
    def test_security_middleware_exempts_only_the_health_path(self):
        middleware = SecurityMiddleware(lambda request: None)
        health_request = self.factory.get(
            "/health/", REMOTE_ADDR="127.0.0.1", HTTP_HOST="localhost"
        )
        application_request = self.factory.get(
            "/accounts/login/", REMOTE_ADDR="127.0.0.1", HTTP_HOST="localhost"
        )

        self.assertIsNone(middleware.process_request(health_request))
        response = middleware.process_request(application_request)
        self.assertIsInstance(response, HttpResponsePermanentRedirect)
        self.assertEqual(response["Location"], "https://localhost/accounts/login/")
