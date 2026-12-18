import os
from pathlib import Path
from datetime import timedelta

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]

DEBUG = os.environ.get(
    "DJANGO_DEBUG", "False"
).lower() == "true"

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ["DJANGO_ALLOWED_HOSTS"].split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    "axes",

    "accounts",
    "dashboard",
    "devices",
    "configurations",
    "integrations",
    "audit",
    "core",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "axes.middleware.AxesMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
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

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ["POSTGRES_DB"],
        "USER": os.environ["POSTGRES_USER"],
        "PASSWORD": os.environ["POSTGRES_PASSWORD"],
        "HOST": os.environ["POSTGRES_HOST"],
        "PORT": os.environ["POSTGRES_PORT"],
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LANGUAGE_CODE = "fr-fr"

TIME_ZONE = os.environ.get(
    "DJANGO_TIME_ZONE", "Africa/Kinshasa"
)

USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Authentification

LOGIN_URL = "/connexion/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/connexion/"

AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]

# Sessions

SESSION_COOKIE_AGE = int(
    os.environ.get("SESSION_TIMEOUT_MINUTES", "30")
) * 60

SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = True

SESSION_COOKIE_NAME = "config_portal_session"
CSRF_COOKIE_NAME = "config_portal_csrf"

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

# Protection des connexions

AXES_FAILURE_LIMIT = int(
    os.environ.get("MAX_LOGIN_ATTEMPTS", "5")
)

AXES_COOLOFF_TIME = timedelta(minutes=15)
AXES_RESET_ON_SUCCESS = True
AXES_LOCKOUT_PARAMETERS = ["username"]
# Page affichée (HTTP 429) lorsqu'un compte est temporairement verrouillé.
AXES_LOCKOUT_TEMPLATE = "accounts/lockout.html"

# Sécurité HTTP

SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"

# Environnement d'exécution
#
# APP_ENV vaut "production" par défaut : un environnement doit se déclarer
# explicitement "development" pour autoriser le mode démonstration.


def _env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on", "oui"}


def _env_float(name, default):
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return float(default)


APP_ENV = (os.environ.get("APP_ENV") or "production").strip().lower()
DEMO_MODE = _env_bool("DEMO_MODE", False)
DEMO_GIT_PATH = os.environ.get("DEMO_GIT_PATH") or str(
    BASE_DIR / "var" / "demo" / "configs.git"
)

# Intégrations (vides = désactivées). Le jeton NetBox n'est transmis
# qu'au service de synchronisation, jamais au service web.

NETBOX_URL = (os.environ.get("NETBOX_URL") or "").strip().rstrip("/")
NETBOX_TOKEN = os.environ.get("NETBOX_TOKEN") or ""
NETBOX_TIMEOUT = _env_float("NETBOX_TIMEOUT", 30)
NETBOX_VERIFY_SSL = _env_bool("NETBOX_VERIFY_SSL", True)
NETBOX_PAGE_SIZE = int(os.environ.get("NETBOX_PAGE_SIZE") or 200)

OXIDIZED_URL = (os.environ.get("OXIDIZED_URL") or "").strip().rstrip("/")
OXIDIZED_TIMEOUT = _env_float("OXIDIZED_TIMEOUT", 30)
OXIDIZED_VERIFY_SSL = _env_bool("OXIDIZED_VERIFY_SSL", True)

OXIDIZED_GIT_PATH = (os.environ.get("OXIDIZED_GIT_PATH") or "").strip()
OXIDIZED_GIT_REF = (os.environ.get("OXIDIZED_GIT_REF") or "HEAD").strip()
GIT_COMMAND_TIMEOUT = _env_float("GIT_COMMAND_TIMEOUT", 120)

# Synchronisation

SYNC_ENABLED = _env_bool("SYNC_ENABLED", False)
SYNC_INTERVAL_MINUTES = int(os.environ.get("SYNC_INTERVAL_MINUTES") or 10)
# Part maximale d'objets pouvant disparaître d'une source en une seule
# synchronisation. Au-delà, aucun objet n'est marqué absent (protection
# contre une réponse partielle ou vide).
SYNC_MAX_REMOVAL_RATIO = _env_float("SYNC_MAX_REMOVAL_RATIO", 0.2)

# Journalisation : les messages des intégrations sont masqués.

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "redact_secrets": {"()": "core.security.RedactSecretsFilter"},
    },
    "formatters": {
        "standard": {
            "format": "%(asctime)s %(levelname)s %(name)s %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "filters": ["redact_secrets"],
            "formatter": "standard",
        },
    },
    "loggers": {
        "integrations": {
            "handlers": ["console"],
            "level": os.environ.get("SYNC_LOG_LEVEL", "INFO"),
            "propagate": False,
        },
        "urllib3": {
            "handlers": ["console"],
            "level": "WARNING",
            "propagate": False,
        },
    },
}
