"""
Test-only settings. Inherits everything from config.settings and overrides:

  - fast password hasher (MD5)
  - quiet logging (ERROR level)
  - file handler defined but not attached (avoids Windows file-lock issues)
  - disable HSTS/SSL for tests
  - disable DEBUG-safety-block overrides (tests run in dev mode)
"""

from .settings import *  # noqa: F401,F403


# ---------------------------------------------------------------------------
# Faster password hashing for tests (200x faster than PBKDF2)
# ---------------------------------------------------------------------------
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']


# ---------------------------------------------------------------------------
# Force dev-mode security (override whatever config.settings resolved to)
# ---------------------------------------------------------------------------
DEBUG = False                       # tests don't need DEBUG=True
SECURE_SSL_REDIRECT = False         # tests use http://testserver
SECURE_HSTS_SECONDS = 0             # no HSTS during tests
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
# Keep LOGGING['handlers'] as defined in settings.py (both 'console' AND
# 'file' present), so security tests that inspect LOGGING['handlers']['file']
# still pass. But detach 'file' from every logger so we never open the log
# file during tests — avoids Windows file-lock errors when the dev server
# is holding logs/nyuma.log open in another terminal.
# ---------------------------------------------------------------------------

# Raise the level so tests don't spam expected 401/403/404 warnings
LOGGING['root']['level'] = 'ERROR'                          # noqa: F405
LOGGING['loggers']['django']['level'] = 'ERROR'             # noqa: F405
LOGGING['loggers']['django.request']['level'] = 'ERROR'     # noqa: F405

# Route loggers to console only — 'file' handler stays DEFINED but UNUSED
LOGGING['root']['handlers'] = ['console']                   # noqa: F405
LOGGING['loggers']['django']['handlers'] = ['console']      # noqa: F405
LOGGING['loggers']['django.request']['handlers'] = ['console']  # noqa: F405