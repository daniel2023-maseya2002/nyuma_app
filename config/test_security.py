"""
Tests for production hardening — logging, headers, health.

Run with:
    python manage.py test config.test_security --settings=config.settings_test -v 2
"""

from pathlib import Path

from django.conf import settings
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APITestCase


class LoggingConfigTests(TestCase):
    def test_logging_has_file_and_console_handlers(self):
        self.assertIn('handlers', settings.LOGGING)
        self.assertIn('file', settings.LOGGING['handlers'])
        self.assertIn('console', settings.LOGGING['handlers'])

    def test_file_handler_retains_14_days(self):
        self.assertEqual(
            settings.LOGGING['handlers']['file']['backupCount'], 14,
        )

    def test_log_dir_exists(self):
        self.assertTrue(Path(settings.LOG_DIR).exists())


class SecurityHeaderTests(TestCase):
    """Check headers are correct when prod hardening is active."""

    @override_settings(
        DEBUG=False,
        X_FRAME_OPTIONS='DENY',
        SECURE_CONTENT_TYPE_NOSNIFF=True,
    )
    def test_x_frame_options_deny(self):
        resp = self.client.get('/health/')
        self.assertEqual(resp.headers.get('X-Frame-Options'), 'DENY')

    @override_settings(
        DEBUG=False,
        SECURE_CONTENT_TYPE_NOSNIFF=True,
    )
    def test_content_type_nosniff(self):
        resp = self.client.get('/health/')
        self.assertEqual(resp.headers.get('X-Content-Type-Options'), 'nosniff')

    @override_settings(
        DEBUG=False,
        SECURE_HSTS_SECONDS=31536000,
    )
    def test_hsts_on_secure_request(self):
        # HSTS is only sent on HTTPS requests
        resp = self.client.get('/health/', secure=True)
        self.assertIn('Strict-Transport-Security', resp.headers)

    @override_settings(
        DEBUG=False,
        SECURE_SSL_REDIRECT=True,
    )
    def test_http_redirects_to_https_in_prod(self):
        resp = self.client.get('/health/', secure=False)
        self.assertEqual(resp.status_code, 301)
        self.assertTrue(resp.url.startswith('https://'))


class HealthCheckTests(APITestCase):
    def test_health_endpoint_returns_ok(self):
        resp = self.client.get('/health/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()
        self.assertEqual(data['status'], 'ok')
        self.assertEqual(data['service'], 'nyuma-backend')

    def test_health_is_public(self):
        # No auth needed
        resp = self.client.get('/health/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)


class SecretKeyTests(TestCase):
    def test_secret_key_is_set(self):
        self.assertTrue(settings.SECRET_KEY)
        self.assertGreater(len(settings.SECRET_KEY), 20)

    def test_default_env_is_dev(self):
        # When DJANGO_SETTINGS_ENV is not set, IS_PROD should be False
        from config import settings as settings_module
        # In tests, we should never be in prod mode unless explicitly set
        self.assertFalse(getattr(settings_module, 'IS_PROD', False))