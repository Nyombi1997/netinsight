"""Outils des listes : périodes, pagination côté serveur, tri, filtres."""

from dataclasses import dataclass
from datetime import datetime, time, timedelta

from django.core.paginator import Paginator
from django.utils import timezone

PAGE_SIZES = (25, 50, 100)

PERIODS = [
    ("aujourdhui", "Aujourd'hui"),
    ("24h", "24 dernières heures"),
    ("7j", "7 derniers jours"),
    ("30j", "30 derniers jours"),
    ("90j", "90 derniers jours"),
    ("12m", "12 mois calendaires"),
    ("tout", "Tout l'historique"),
    ("perso", "Période personnalisée"),
]
PERIOD_LABELS = dict(PERIODS)


@dataclass
class Period:
    key: str
    start: datetime = None
    end: datetime = None
    label: str = ""
    error: str = ""

    @property
    def days(self):
        if not self.start:
            return None
        return max(1, (self.end - self.start).days + (1 if (self.end - self.start).seconds else 0))

    def filter(self, queryset, field):
        if self.start:
            queryset = queryset.filter(**{f"{field}__gte": self.start})
        if self.end:
            queryset = queryset.filter(**{f"{field}__lt": self.end})
        return queryset


def _parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def parse_period(params, default="7j", now=None):
    """Période demandée (paramètres periode, du, au) en bornes UTC."""
    now = now or timezone.now()
    key = params.get("periode") or default
    if key not in PERIOD_LABELS:
        key = default
    tz = timezone.get_current_timezone()
    if key == "aujourdhui":
        start = timezone.make_aware(datetime.combine(timezone.localtime(now, tz).date(), time.min), tz)
        return Period(key, start, now, PERIOD_LABELS[key])
    if key == "12m":
        local = timezone.localtime(now, tz)
        year, month = divmod(local.year * 12 + local.month - 12, 12)
        start = datetime(year, month + 1, 1, tzinfo=tz)
        return Period(key, start, now, PERIOD_LABELS[key])
    if key == "tout":
        return Period(key, None, None, PERIOD_LABELS[key])
    if key == "perso":
        first, last = _parse_date(params.get("du")), _parse_date(params.get("au"))
        if not first or not last:
            period = parse_period({"periode": default}, default, now)
            period.error = "Période personnalisée incomplète : indiquez les deux dates."
            return period
        if last < first:
            first, last = last, first
        if (last - first).days > 3660:
            first = last - timedelta(days=3660)
        start = timezone.make_aware(datetime.combine(first, time.min), tz)
        end = timezone.make_aware(datetime.combine(last + timedelta(days=1), time.min), tz)
        return Period(key, start, end, f"Du {first:%d/%m/%Y} au {last:%d/%m/%Y}")
    hours = {"24h": 24, "7j": 24 * 7, "30j": 24 * 30, "90j": 24 * 90}[key]
    return Period(key, now - timedelta(hours=hours), now, PERIOD_LABELS[key])


def paginate(request, queryset, default=25):
    try:
        per_page = int(request.GET.get("par_page") or request.COOKIES.get("ni-size") or default)
    except ValueError:
        per_page = default
    if per_page not in PAGE_SIZES:
        per_page = default
    paginator = Paginator(queryset, per_page)
    return paginator.get_page(request.GET.get("page"))


def apply_sort(request, queryset, allowed, default):
    """Tri sur liste blanche : allowed = {clé publique: champ(s) ORM}."""
    requested = request.GET.get("tri") or default
    key = requested.lstrip("-")
    if key not in allowed:
        requested, key = default, default.lstrip("-")
    fields = allowed[key]
    fields = fields if isinstance(fields, (list, tuple)) else [fields]
    descending = requested.startswith("-")
    from django.db.models import F

    ordering = [F(f).desc(nulls_last=True) if descending else F(f).asc(nulls_last=True) for f in fields]
    return queryset.order_by(*ordering, "pk"), requested


def int_param(params, name):
    value = params.get(name)
    try:
        return int(value) if value not in (None, "") else None
    except ValueError:
        return None
