"""Protection des secrets dans les messages, journaux et rapports.

Les erreurs des intégrations sont enregistrées en base (exécutions,
anomalies) et journalisées : elles passent toutes par sanitize_error()
qui retire les jetons, mots de passe, identifiants d'URL et valeurs
secrètes configurées, puis tronque le message.
"""

import logging
import os
import re

MAX_ERROR_LENGTH = 500

# Variables d'environnement dont la valeur ne doit jamais apparaître.
SECRET_ENV_VARS = (
    "NETBOX_TOKEN",
    "DJANGO_SECRET_KEY",
    "POSTGRES_PASSWORD",
    "OXIDIZED_PASSWORD",
    "CONFIG_READER_TOKEN",
)

REDACTED = "[masqué]"

_PATTERNS = (
    # En-têtes d'authentification HTTP.
    (re.compile(r"(?i)\b(authorization\s*[:=]\s*)(bearer|token|basic)?\s*[^\s,;'\"]+"),
     r"\1" + REDACTED),
    (re.compile(r"(?i)\b(bearer|token)\s+[A-Za-z0-9._~+/=-]{6,}"), r"\1 " + REDACTED),
    # Identifiants dans une URL : scheme://user:password@host
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@"), r"\1" + REDACTED + "@"),
    # Paramètres clé=valeur sensibles (requêtes, formulaires, JSON simple).
    (re.compile(
        r"(?i)([\"']?\b(?:password|passwd|pwd|secret|token|api[_-]?key|community|"
        r"enable|key)\b[\"']?\s*[:=]\s*)[\"']?[^\s,;&'\"}]+[\"']?"),
     r"\1" + REDACTED),
)


def _configured_secrets():
    values = []
    for name in SECRET_ENV_VARS:
        value = os.environ.get(name, "")
        if len(value) >= 6:
            values.append(value)
    return values


def redact(text, extra_secrets=()):
    """Masque les secrets connus et les motifs sensibles d'un texte."""
    if text is None:
        return ""
    text = str(text)
    for secret in (*_configured_secrets(), *extra_secrets):
        if secret and len(secret) >= 4:
            text = text.replace(secret, REDACTED)
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def sanitize_error(error, extra_secrets=(), max_length=MAX_ERROR_LENGTH):
    """Message d'erreur sûr : masqué, sur une ligne et tronqué."""
    if isinstance(error, BaseException):
        message = str(error) or error.__class__.__name__
    else:
        message = str(error or "")
    message = redact(message, extra_secrets)
    message = " ".join(message.split())
    if len(message) > max_length:
        message = message[: max_length - 1] + "…"
    return message


class RedactSecretsFilter(logging.Filter):
    """Filtre de journalisation qui masque les secrets des messages."""

    def filter(self, record):
        if record.name.startswith(("django.request", "django.security", "axes")):
            record.msg = "Événement de sécurité HTTP (%s)"
            record.args = (getattr(record, "status_code", "-"),)
            record.exc_info = record.exc_text = None
            return True
        try:
            message = record.getMessage()
        except Exception:  # pragma: no cover - message mal formé
            return False
        record.msg = redact(message)
        record.args = ()
        if record.exc_info:
            # La trace complète peut contenir des secrets : on ne garde
            # que le type de l’exception.
            exc = record.exc_info[1]
            record.msg = f"{record.msg} ({exc.__class__.__name__})"
            record.exc_info = None
            record.exc_text = None
        return True
