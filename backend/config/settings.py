from django.core.exceptions import ImproperlyConfigured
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
    "capacities",
    "devices",
    "configurations",
    "integrations",
    "audit",
    "core",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "core.middleware.SecurityHeadersMiddleware",
    "core.middleware.PortalSessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "core.polling.PollMiddleware",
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
                "core.context_processors.portal",
            ],
            "builtins": ["django.templatetags.static", "core.templatetags.portal"],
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
        "OPTIONS": {"connect_timeout": 4},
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

# Les tests n'exigent pas collectstatic (stockage simple pendant les tests).
TEST_RUNNER = "core.test_runner.PortalTestRunner"

# Identité visuelle (les noms techniques restent « config-portal »).
PORTAL_NAME = "NetInsight"
PORTAL_PUBLISHER = "Liquid IT"
PORTAL_VERSION = "0.5.0"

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


def _sync_seconds(source, default):
    fallback = SYNC_INTERVAL_MINUTES * 60 if os.environ.get("SYNC_INTERVAL_MINUTES") else default
    seconds = int(os.environ.get(f"{source}_SYNC_INTERVAL_SECONDS") or fallback)
    if seconds <= 0:
        raise ImproperlyConfigured("Intervalle de synchronisation non positif.")
    return seconds


NETBOX_SYNC_INTERVAL_SECONDS = _sync_seconds("NETBOX", 600)
OXIDIZED_SYNC_INTERVAL_SECONDS = _sync_seconds("OXIDIZED", 120)
GIT_SYNC_INTERVAL_SECONDS = _sync_seconds("GIT", 120)

# Part maximale d'objets pouvant disparaître d'une source en une seule
# synchronisation. Au-delà, aucun objet n'est marqué absent (protection
# contre une réponse partielle ou vide).
SYNC_MAX_REMOVAL_RATIO = _env_float("SYNC_MAX_REMOVAL_RATIO", 0.2)

# Lecture des versions de configuration (profil Ingénieur).
#
# - "local"    : lecture directe d'un dépôt Git monté en lecture seule
#                (CONFIG_READER_GIT_PATH, ou DEMO_GIT_PATH en démonstration) ;
# - "remote"   : service interne dédié (config-reader) joint par HTTP ; le
#                service web ne monte alors aucun dépôt ;
# - "disabled" : consultation indisponible (valeur par défaut en production).
# Le contenu est toujours masqué avant de quitter le lecteur.

CONFIG_READER_MODE = (os.environ.get("CONFIG_READER_MODE") or (
    "local" if DEMO_MODE and APP_ENV != "production" else "disabled"
)).strip().lower()
CONFIG_READER_GIT_PATH = (os.environ.get("CONFIG_READER_GIT_PATH") or "").strip()
CONFIG_READER_URL = (os.environ.get("CONFIG_READER_URL") or "").strip().rstrip("/")
CONFIG_READER_TOKEN = os.environ.get("CONFIG_READER_TOKEN") or ""
CONFIG_READER_TIMEOUT = _env_float("CONFIG_READER_TIMEOUT", 10)
# Limites de la recherche dans les configurations.
CONFIG_SEARCH_MAX_RESULTS = int(os.environ.get("CONFIG_SEARCH_MAX_RESULTS") or 200)
CONFIG_SEARCH_TIMEOUT = _env_float("CONFIG_SEARCH_TIMEOUT", 8)

# Adresse IP des journaux d'audit : REMOTE_ADDR par défaut. Derrière un
# proxy inverse de confiance uniquement, indiquer le nombre de proxys
# ajoutant X-Forwarded-For (0 = en-tête ignoré).
AUDIT_TRUSTED_PROXY_COUNT = int(os.environ.get("AUDIT_TRUSTED_PROXY_COUNT") or 0)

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
        "configurations": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "audit": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "urllib3": {
            "handlers": ["console"],
            "level": "WARNING",
            "propagate": False,
        },
    },
}

# Les cookies sont partagés entre ports d'un même hôte.
if APP_ENV == "development":
    SESSION_COOKIE_NAME += "_dev"
    CSRF_COOKIE_NAME += "_dev"
elif (APP_ENV != "production" or DEMO_MODE or CONFIG_READER_MODE == "local"
      or DEBUG or not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS):
    raise ImproperlyConfigured("Paramètres de production non sûrs.")

if not 0 < SESSION_COOKIE_AGE <= 1800 or not 0 < AXES_FAILURE_LIMIT <= 5:
    raise ImproperlyConfigured("Limites de connexion invalides.")

SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = _env_bool("PORTAL_HTTPS", False)
CSRF_TRUSTED_ORIGINS = [origin.strip() for origin in
                        os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if origin.strip()]
TRUSTED_PROXY_IPS = {ip.strip() for ip in os.getenv("TRUSTED_PROXY_IPS", "").split(",") if ip.strip()}
if SESSION_COOKIE_SECURE and TRUSTED_PROXY_IPS:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
MIDDLEWARE.insert(0, "core.middleware.ProxyBoundary")
for name in ("django.request", "django.security", "axes"):
    LOGGING["loggers"][name] = {"handlers": ["console"], "level": "WARNING", "propagate": False}
