"""Settings shared by every environment.

SECRET_KEY and the database URL are read from the environment with no fallback.
The application must refuse to start without them - see docs/05-SECURITY-AND-DATA-PROTECTION.md.
"""

import os
from datetime import timedelta
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()

# Load .env if present. Real environments set variables directly; this is purely
# so local development matches what docs/07-GETTING-STARTED.md describes.
_dotenv = BASE_DIR / ".env"
if _dotenv.exists():
    environ.Env.read_env(str(_dotenv))

# --- Project identity ---
PROJECT_NAME = "Greenswitch People OS"

# --- Secrets ---
# os.environ raises KeyError when unset, which is the behaviour we want.
SECRET_KEY = os.environ["SECRET_KEY"]

DEBUG = False
ALLOWED_HOSTS: list[str] = env.list("ALLOWED_HOSTS", default=[])

# --- Application definition ---
DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "axes",  # login rate limiting and lockout
]

PROJECT_APPS = [
    "peopleos.apps.core",
    "peopleos.apps.accounts",
    "peopleos.apps.people",
    "peopleos.apps.documents",
    "peopleos.apps.leave",
    "peopleos.apps.assets",
    "peopleos.apps.compliance",
    "peopleos.apps.lifecycle",
    "peopleos.apps.pay",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + PROJECT_APPS

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Must come after AuthenticationMiddleware: audit fields depend on it.
    "peopleos.lib.middleware.CurrentUserMiddleware",
    "peopleos.lib.middleware.ForcePasswordChangeMiddleware",
    "peopleos.lib.middleware.SessionTimeoutMiddleware",
    # Axes must be last so it sees the outcome of authentication.
    "axes.middleware.AxesMiddleware",
]

ROOT_URLCONF = "peopleos.urls"
WSGI_APPLICATION = "peopleos.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "peopleos" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# --- Database ---
DATABASES = {"default": env.db("DATABASE_URL")}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Authentication ---
# Set before the first migration. Changing this later means rebuilding the database.
AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Authentication ---
# AxesStandaloneBackend must come first so a locked-out attempt never reaches
# ModelBackend and never validates a password.
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]

LOGIN_URL = "accounts.LoginView"
LOGIN_REDIRECT_URL = "core.HomeView"
LOGOUT_REDIRECT_URL = "accounts.LoginView"
PASSWORD_RESET_TIMEOUT = 60 * 60 * 24  # one day

# --- Login rate limiting (django-axes) ---
# Lock the (username, IP) pair rather than the IP alone: everyone in the Na-aka
# hub shares an outbound address, and IP-only lockout would take the whole
# office offline when one person fat-fingers a password.
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
# Without this, axes records attempts against a null username on a custom user
# model and the lockout quietly degrades to IP-only. See the module docstring.
AXES_USERNAME_FORM_FIELD = "username"
AXES_USERNAME_CALLABLE = "peopleos.apps.accounts.axes.get_username"
# Without this, axes resolves the address from REMOTE_ADDR, which behind
# Railway's edge is a proxy in 100.64.0.0/10 that differs from request to
# request - so every failure gets a bucket of its own and nothing ever reaches
# the limit. The same function the access log uses, for the same reason.
AXES_CLIENT_IP_CALLABLE = "peopleos.lib.net.client_ip"
AXES_FAILURE_LIMIT = env.int("AXES_FAILURE_LIMIT", default=5)
AXES_COOLOFF_TIME = timedelta(minutes=env.int("AXES_COOLOFF_MINUTES", default=30))
AXES_RESET_ON_SUCCESS = True
AXES_LOCKOUT_TEMPLATE = "registration/locked_out.html"
AXES_VERBOSE = True

# --- Sessions ---
# SESSION_COOKIE_AGE is the *idle* timeout: with SESSION_SAVE_EVERY_REQUEST the
# cookie is reissued on each request, so the clock restarts while you are working.
# SESSION_ABSOLUTE_TIMEOUT caps the whole session regardless of activity and is
# enforced by peopleos.lib.middleware.SessionTimeoutMiddleware.
SESSION_COOKIE_AGE = env.int("SESSION_IDLE_SECONDS", default=60 * 60)
SESSION_ABSOLUTE_TIMEOUT = env.int("SESSION_ABSOLUTE_SECONDS", default=8 * 60 * 60)
SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = True

# --- Email (Mailjet SMTP relay) ---
# Mailjet is the group's transactional provider. We use the SMTP relay rather
# than the API so this needs no extra dependency; if delivery webhooks are wanted
# later, that is an ADR and the anymail package.
EMAIL_BACKEND = env.str("EMAIL_BACKEND", default="django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = env.str("EMAIL_HOST", default="in-v3.mailjet.com")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_USE_TLS = True
EMAIL_HOST_USER = env.str("MAILJET_API_KEY", default="")
EMAIL_HOST_PASSWORD = env.str("MAILJET_SECRET_KEY", default="")
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = env.str("DEFAULT_FROM_EMAIL", default="People OS <no-reply@cisdnigeria.org>")
SERVER_EMAIL = DEFAULT_FROM_EMAIL

# --- Internationalisation ---
LANGUAGE_CODE = "en-gb"
TIME_ZONE = "Africa/Lagos"
USE_I18N = True
USE_TZ = True

# --- Static files ---
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "peopleos" / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# Documents are never served from a public URL. See docs/05.
MEDIA_ROOT = BASE_DIR / "private-media"
# MEDIA_URL is None on purpose, not merely unset. Django's default is '/',
# which makes document.file.url return '/documents/<person>/<uuid>.pdf' - an
# address that serves nothing today and looks exactly like one that should.
# With None, FileSystemStorage.url raises instead, so no code can casually
# hand out a link and no future URLconf is invited to make one work.
MEDIA_URL = None
DOCUMENT_MAX_UPLOAD_BYTES = env.int("DOCUMENT_MAX_UPLOAD_BYTES", default=10 * 1024 * 1024)
# Days before expiry at which a warning is sent. Configuration, so moving
# them is a setting rather than a deployment.
DOCUMENT_EXPIRY_ALERT_DAYS = env.list("DOCUMENT_EXPIRY_ALERT_DAYS", cast=int, default=[60, 30, 7])

# --- Security ---
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

# --- Logging ---
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "standard"},
    },
    "root": {"handlers": ["console"], "level": env.str("LOG_LEVEL", default="INFO")},
}
