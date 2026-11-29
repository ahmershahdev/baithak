import os
from pathlib import Path

import django_stubs_ext
from django.core.exceptions import ImproperlyConfigured

# Lets Django's generic classes (ModelAdmin, QuerySet) take type parameters at runtime.
django_stubs_ext.monkeypatch()

BASE_DIR = Path(__file__).resolve().parent.parent.parent

_MISSING = object()


def env(name: str, default: str | object = _MISSING) -> str:
    value = os.environ.get(name)
    if value is not None:
        return value
    if isinstance(default, str):
        return default
    raise ImproperlyConfigured(f"Set the {name} environment variable.")


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in env(name, default).split(",") if item.strip()]


SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")

INSTALLED_APPS = [
    "daphne",
    "config.apps.BaithakAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "channels",
    "rest_framework",
    "drf_spectacular",
    "apps.accounts",
    "apps.workspaces",
    "apps.chat",
    "apps.files",
    "apps.search",
    "apps.notifications",
    "apps.issues",
    "apps.integrations",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "config.middleware.ApiSecurityHeadersMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.accounts.devices.DeviceMiddleware",
    "apps.workspaces.sso.SsoRequiredMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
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

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "NAME": env("MYSQL_DATABASE", "baithak"),
        "USER": env("MYSQL_USER", "baithak"),
        "PASSWORD": env("MYSQL_PASSWORD"),
        "HOST": env("MYSQL_HOST", "127.0.0.1"),
        "PORT": env("MYSQL_PORT", "3306"),
        "OPTIONS": {"charset": "utf8mb4"},
        "TEST": {"CHARSET": "utf8mb4", "COLLATION": "utf8mb4_0900_ai_ci"},
    }
}

REDIS_URL = env("REDIS_URL", "redis://127.0.0.1:6379/0")

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        # redis-py 8 times reads out after 5 s by default, the same as channels_redis's blocking
        # wait for the next event, so every idle socket crashed and reconnected. Keep it above.
        # It also caps a pool at 100 connections and raises when full: 500 sockets closing at
        # once (each a group_discard) went over in the load check. Redis allows 10000 clients.
        "CONFIG": {
            "hosts": [{"address": REDIS_URL, "socket_timeout": 30, "max_connections": 2000}]
        },
    }
}

# Uploaded files: outside the code and anything the web server serves (AGENTS.md).
FILES_ROOT = Path(env("FILES_ROOT", str(BASE_DIR / "var" / "files")))
# Seconds a signed download link works.
FILE_LINK_MAX_AGE = 12 * 60 * 60
# Base64 AES-256 keys, comma-separated, for stored files and secrets such as two-step sign-in
# keys. The first encrypts; the rest still decrypt, so a key can be rotated (docs/architecture.md,
# Encryption at rest).
ENCRYPTION_KEYS = env_list("ENCRYPTION_KEYS")
# Uploads are scanned by clamd before anyone can download them; "clamd" or, in tests, "fake".
FILE_SCANNER = "clamd"
CLAMAV_HOST = env("CLAMAV_HOST", "127.0.0.1")
CLAMAV_PORT = int(env("CLAMAV_PORT", "3310"))
CLAMAV_TIMEOUT = 60

# Online status lives in REDIS_URL under this prefix (apps/chat/presence.py).
PRESENCE_KEY_PREFIX = "presence"

CELERY_BROKER_URL = env("CELERY_BROKER_URL", "redis://127.0.0.1:6379/1")
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_BEAT_SCHEDULE = {
    "email-unread-notifications": {
        "task": "apps.notifications.tasks.email_unread",
        "schedule": 300.0,
    },
    "prune-webhook-deliveries": {
        "task": "apps.integrations.tasks.prune_deliveries",
        "schedule": 86400.0,
    },
    "rescan-stuck-files": {
        "task": "apps.files.tasks.rescan_stuck",
        "schedule": 600.0,
    },
    "prune-devices": {
        "task": "apps.accounts.tasks.prune_devices",
        "schedule": 86400.0,
    },
}
# Scans get their own queue so a burst of uploads never holds up email or previews.
CELERY_TASK_ROUTES = {"apps.files.tasks.scan_file": {"queue": "scan"}}

AUTH_USER_MODEL = "accounts.User"
# Sign-in throttling counts attempts here, so it has to be shared by every process.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": env("CACHE_URL", "redis://127.0.0.1:6379/2"),
    }
}

FRONTEND_URL = env("FRONTEND_URL", "http://localhost:5173")
# Email verification links (apps/accounts/tokens.py); reset codes have their own 10 minutes.
PASSWORD_RESET_TIMEOUT = 10 * 60
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "Baithak <no-reply@ahmershah.dev>")

# Email goes out through Resend's SMTP relay; the API key is the SMTP password. Without a key
# (local development) mail is printed to the console instead.
EMAIL_HOST = "smtp.resend.com"
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_HOST_USER = "resend"
EMAIL_HOST_PASSWORD = env("RESEND_API_KEY", "")
EMAIL_TIMEOUT = 10
EMAIL_BACKEND = (
    "django.core.mail.backends.smtp.EmailBackend"
    if EMAIL_HOST_PASSWORD
    else "django.core.mail.backends.console.EmailBackend"
)

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.ScopedRateThrottle"],
    # "invite" limits how much email one person can make Baithak send to strangers.
    "DEFAULT_THROTTLE_RATES": {
        "auth": "10/minute",
        "invite": "30/hour",
        "post": "120/minute",
        "availability": "30/minute",
        "contact": "5/hour",
        "upload": "60/hour",
        "search": "60/minute",
        # Per sending address; GitHub sends from addresses shared by everyone it serves.
        "hooks": "300/minute",
        # Per incoming webhook, whoever calls it (apps/integrations/throttles.py).
        "incoming": "30/minute",
    },
    # How many proxies sit in front of the app. 0 means the client address is REMOTE_ADDR and a
    # client-sent X-Forwarded-For is ignored, so nobody can dodge the throttle by forging it.
    "NUM_PROXIES": int(env("NUM_PROXIES", "0")),
}

# For emails with no account, so they answer like real ones (apps/core/lockout.py).
SIGNIN_MAX_FAILURES = 3
SIGNIN_LOCKOUT_SECONDS = 60 * 60

SUPPORT_EMAIL = env("SUPPORT_EMAIL", "support@ahmershah.dev")
SITE_URL = env("SITE_URL", "https://ahmershah.dev")

# Empty reCAPTCHA keys turn the check off.
RECAPTCHA_V3_SITE_KEY = env("RECAPTCHA_V3_SITE_KEY", "")
RECAPTCHA_V3_SECRET_KEY = env("RECAPTCHA_V3_SECRET_KEY", "")
RECAPTCHA_V2_SITE_KEY = env("RECAPTCHA_V2_SITE_KEY", "")
RECAPTCHA_V2_SECRET_KEY = env("RECAPTCHA_V2_SECRET_KEY", "")
RECAPTCHA_V3_MIN_SCORE = float(env("RECAPTCHA_V3_MIN_SCORE", "0.5"))

# "Continue with Google" (apps/accounts/oidc.py); an empty client id hides the button.
GOOGLE_CLIENT_ID = env("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = env("GOOGLE_CLIENT_SECRET", "")

SPECTACULAR_SETTINGS = {
    "TITLE": "Baithak API",
    "VERSION": "0.1.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "ENUM_NAME_OVERRIDES": {
        "RoleEnum": "apps.workspaces.serializers.ROLE_CHOICES",
        "InvitableRoleEnum": "apps.workspaces.serializers.INVITABLE_ROLE_CHOICES",
        "MessageKindEnum": "apps.chat.serializers.MESSAGE_KIND_CHOICES",
        "WebhookKindEnum": "apps.integrations.serializers.WEBHOOK_KIND_CHOICES",
        "DeliveryStatusEnum": "apps.integrations.serializers.DELIVERY_STATUS_CHOICES",
        "StatusEnum": "apps.issues.serializers.STATUS_CHOICES",
    },
}

# Argon2id for every new or changed password. PBKDF2 stays second so older hashes still verify
# and are rehashed with Argon2id at the next sign-in.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "apps.accounts.validators.StrongPasswordValidator"},
]

LANGUAGE_CODE = "en"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
