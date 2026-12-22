"""Balises et filtres communs des gabarits NetInsight (chargés automatiquement)."""

from datetime import datetime, timedelta

from django import template
from django.utils import timezone
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe

from core.assets import asset

register = template.Library()
register.simple_tag(asset)

MISSING = mark_safe('<span class="missing">Non disponible</span>')


@register.simple_tag
def icon(name, css="", label=""):
    """Icône Lucide (sprite local). Décorative sauf si un libellé est fourni."""
    href = f"{asset('img/icons.svg')}#{name}"
    if label:
        return format_html('<svg class="icon {}" role="img" aria-label="{}"><use href="{}"></use></svg>',
                           css, label, href)
    return format_html('<svg class="icon {}" aria-hidden="true" focusable="false"><use href="{}"></use></svg>',
                       css, href)


@register.filter
def dt(value, arg=""):
    """Date locale (fuseau du portail) : JJ/MM/AAAA HH:MM, avec « s » pour les secondes."""
    if not value:
        return MISSING
    if isinstance(value, datetime):
        value = timezone.localtime(value) if timezone.is_aware(value) else value
        fmt = "%d/%m/%Y %H:%M:%S" if arg == "s" else ("%d/%m/%Y" if arg == "d" else "%d/%m/%Y %H:%M")
        return value.strftime(fmt)
    return value.strftime("%d/%m/%Y")


@register.filter
def dt_iso(value):
    if not value:
        return ""
    return timezone.localtime(value).isoformat(timespec="seconds")


@register.filter
def ago(value):
    """Durée écoulée en français (« il y a 3 h »)."""
    if not value:
        return MISSING
    delta = timezone.now() - value
    seconds = int(delta.total_seconds())
    if seconds < 0:
        return "à venir"
    if seconds < 60:
        return "à l'instant"
    if seconds < 3600:
        return f"il y a {seconds // 60} min"
    if seconds < 86400:
        return f"il y a {seconds // 3600} h"
    days = seconds // 86400
    return f"il y a {days} jour{'s' if days > 1 else ''}"


@register.filter
def missing(value, label="Non disponible"):
    if value in (None, "", [], ()):
        return format_html('<span class="missing">{}</span>', label)
    return value


@register.filter
def nb(value):
    """Nombre avec séparateur de milliers français."""
    if value is None or value == "":
        return "0"
    try:
        number = int(value)
    except (TypeError, ValueError):
        return value
    return f"{number:,}".replace(",", "\u202f")


@register.filter
def pct(value, digits=1):
    if value is None:
        return "—"
    text = f"{float(value):.{int(digits)}f}".replace(".", ",")
    if text.endswith(",0"):
        text = text[:-2]
    return f"{text}\u00a0%"


@register.filter
def duration(value):
    if value is None or value == "":
        return MISSING
    seconds = float(value.total_seconds() if isinstance(value, timedelta) else value)
    if seconds < 60:
        return f"{seconds:.1f}".replace(".", ",") + "\u00a0s"
    minutes, rest = divmod(int(round(seconds)), 60)
    if minutes < 60:
        return f"{minutes} min {rest:02d} s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes:02d} min"


@register.filter
def initials(user):
    if not user or not getattr(user, "is_authenticated", False):
        return ""
    first, last = (user.first_name or "").strip(), (user.last_name or "").strip()
    if first or last:
        return ((first[:1] + last[:1]) or first[:2]).upper()
    return user.get_username()[:2].upper()


@register.filter
def display_name(user):
    if not user:
        return ""
    full = user.get_full_name().strip() if hasattr(user, "get_full_name") else ""
    return full or user.get_username()


# --- Badges de statut -------------------------------------------------------

BADGES = {
    "device": {
        "success": ("badge-success", "circle-check", "Succès"),
        "failure": ("badge-danger", "circle-x", "Échec"),
        "pending": ("badge-warning", "clock", "En attente"),
        "unmonitored": ("badge-neutral", "eye-off", "Non supervisé"),
        "archived": ("badge-neutral", "archive", "Archivé"),
        "unreferenced": ("badge-accent", "circle-help", "Non référencé"),
        "to_verify": ("badge-warning", "triangle-alert", "Correspondance à vérifier"),
    },
    "collection": {
        "success": ("badge-success", "circle-check", "Succès"),
        "failure": ("badge-danger", "circle-x", "Échec"),
        "pending": ("badge-warning", "clock", "En attente"),
        "unknown": ("badge-neutral", "circle-help", "Statut inconnu"),
        "none": ("badge-neutral", "minus", "Aucune collecte"),
    },
    "attribution": {
        "confirmed": ("badge-success", "badge-check", "Confirmée"),
        "correlated": ("badge-info", "link", "Corrélée"),
        "equipment": ("badge-info", "git-commit-horizontal", "Dernier commit équipement identifié"),
        "conflict": ("badge-warning", "triangle-alert", "Conflit"),
        "to_verify": ("badge-warning", "triangle-alert", "À vérifier"),
        "unidentified": ("badge-neutral", "user-x", "Non identifiée"),
        "no_source": ("badge-neutral", "unplug", "Source de journalisation non configurée"),
    },
    "review": {
        "to_justify": ("badge-danger", "file-warning", "À justifier"),
        "pending": ("badge-warning", "hourglass", "En attente de validation"),
        "validated": ("badge-success", "circle-check", "Validé"),
        "rejected": ("badge-danger", "circle-x", "Rejeté"),
        "out_of_window": ("badge-warning", "clock-alert", "Hors fenêtre"),
        "not_applicable": ("badge-neutral", "circle-slash", "Non applicable"),
    },
    "severity": {
        "info": ("badge-info", "info", "Information"),
        "warning": ("badge-warning", "triangle-alert", "Avertissement"),
        "error": ("badge-danger", "octagon-alert", "Erreur"),
    },
    "sync": {
        "running": ("badge-info", "loader", "En cours"),
        "success": ("badge-success", "circle-check", "Réussie"),
        "partial": ("badge-warning", "triangle-alert", "Partielle"),
        "failed": ("badge-danger", "circle-x", "Échouée"),
        "interrupted": ("badge-neutral", "circle-pause", "Interrompue"),
        "skipped": ("badge-neutral", "minus", "Non exécutée"),
    },
    "change": {
        "added": ("badge-info", "file-plus", "Ajout"),
        "modified": ("badge-neutral", "file-pen", "Modification"),
        "deleted": ("badge-danger", "file-x", "Suppression"),
        "renamed": ("badge-accent", "file-symlink", "Renommage"),
    },
    "access": {
        "login_success": ("badge-success", "log-in", "Connexion réussie"),
        "login_failure": ("badge-danger", "shield-x", "Connexion échouée"),
        "logout": ("badge-neutral", "log-out", "Déconnexion"),
        "config_command": ("badge-info", "terminal", "Commande de configuration"),
        "lockout": ("badge-danger", "lock", "Verrouillage"),
    },
    "outcome": {
        "success": ("badge-success", "check", "Réussite"),
        "failure": ("badge-danger", "x", "Échec"),
    },
    "bool": {
        True: ("badge-warning", "moon", "Oui"),
        False: ("badge-neutral", "sun", "Non"),
    },
}


@register.simple_tag
def badge(kind, value, label=""):
    css, name, default = BADGES.get(kind, {}).get(value, ("badge-neutral", "circle-help", str(value or "—")))
    return format_html('<span class="{}">{}<span>{}</span></span>', css, icon(name, "h-3 w-3"), label or default)


# --- Paramètres d'URL, tri ----------------------------------------------------
# Icônes du tri (sprite) : icon="arrow-down" icon="arrow-up" icon="arrow-up-down"

@register.simple_tag(takes_context=True)
def qs(context, **kwargs):
    """Chaîne de requête courante avec des paramètres remplacés (None supprime)."""
    request = context.get("request")
    params = request.GET.copy() if request else None
    if params is None:
        return ""
    for key, value in kwargs.items():
        if value is None or value == "":
            params.pop(key, None)
        else:
            params[key] = value
    if "page" not in kwargs:
        params.pop("page", None)
    encoded = params.urlencode()
    return f"?{encoded}" if encoded else "?"


@register.simple_tag(takes_context=True)
def sort_th(context, key, label, css="", col=""):
    request = context.get("request")
    current = request.GET.get("tri", "") if request else ""
    active = current.lstrip("-") == key
    descending = current.startswith("-")
    target = key if (not active or descending) else f"-{key}"
    params = request.GET.copy()
    params["tri"] = target
    params.pop("page", None)
    arrow = ("arrow-down" if descending else "arrow-up") if active else "arrow-up-down"
    aria = ' aria-sort="descending"' if active and descending else (' aria-sort="ascending"' if active else "")
    col_attr = format_html(' data-col="{}"', col) if col else ""
    return format_html(
        '<th scope="col" class="{}"{}{}><a class="inline-flex items-center gap-1 hover:text-primary" href="?{}">'
        '{}{}</a></th>',
        css, mark_safe(aria), col_attr, params.urlencode(), label, icon(arrow, "h-3 w-3 opacity-60"),
    )


@register.filter
def get_item(mapping, key):
    """Valeur d'un dictionnaire ou champ d'un formulaire (None si absent)."""
    if hasattr(mapping, "fields") and hasattr(mapping, "__getitem__"):
        return mapping[key] if key in mapping.fields else None
    try:
        return mapping.get(key)
    except AttributeError:
        return None


@register.filter
def split(value, sep=None):
    return str(value).split(sep)


@register.filter
def json_attr(value):
    return escape(value)


@register.filter
def mask_html(line):
    """Ligne déjà masquée côté serveur : échappement puis mise en forme du marqueur."""
    from html import escape

    from configurations.masking import MASK

    html = escape(str(line), quote=False)
    if MASK in html:
        html = html.replace(MASK, f'<span class="secret-mask">{MASK}</span>')
    return mark_safe(html)
