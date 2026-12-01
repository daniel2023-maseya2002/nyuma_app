"""
Test-only settings. Inherits everything from config.settings and overrides:

  - fast password hasher (MD5)
  - quiet logging
  - disable HSTS/SSL for tests
"""

from .settings import *  # noqa: F401,F403


# Faster password hashing for tests
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']

# Silence log spam during tests
LOGGING['root']['level'] = 'ERROR'                        # noqa: F405
LOGGING['loggers']['django']['level'] = 'ERROR'           # noqa: F405

# Ensure tests never accidentally enable prod hardening
SECURE_SSL_REDIRECT = False
SECURE_HSTS_SECONDS = 0