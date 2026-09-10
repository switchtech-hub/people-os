"""Test settings. Faster hashing, no external services."""

from peopleos.settings.common import *  # noqa: F401,F403
from peopleos.settings.common import INSTALLED_APPS, MIDDLEWARE

DEBUG = False
ALLOWED_HOSTS = ["testserver", "localhost"]

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# WhiteNoise serves collected static files, which tests do not exercise.
MIDDLEWARE = [m for m in MIDDLEWARE if "whitenoise" not in m]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

# Concrete models used only to exercise peopleos.lib. Never installed elsewhere.
INSTALLED_APPS = INSTALLED_APPS + ["peopleos.lib.tests.support"]

EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# Axes is disabled for the suite so that repeated logins in unrelated tests do
# not trip a lockout. The tests that exercise lockout re-enable it explicitly
# with override_settings(AXES_ENABLED=True).
AXES_ENABLED = False
