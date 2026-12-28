"""Validation conditionnelle avant les requêtes coûteuses des tableaux."""
from hashlib import sha256

from django.db import connection
from django.http import HttpResponseNotModified
from django.utils import timezone
from django.utils.deprecation import MiddlewareMixin

from .permissions import user_scope

ENDPOINTS = {"dashboard_data", "dashboard_latest", "core:notifications", "capacity_poll"}
PAGES = {"devices:list", "devices:backups", "configurations:changes", "audit:operators",
         "audit:operator_detail", "audit:reviews", "audit:journal", "audit:connections",
         "audit:network_connections", "audit:windows"}


def passive(request):
    match = getattr(request, "resolver_match", None)
    return request.method in ("GET", "HEAD") and (
        request.headers.get("X-NetInsight-Poll") == "1" or (match and match.view_name in ENDPOINTS))


def revision(request, name):
    # Une seule lecture SQL. Pas de contenu métier ni d'identifiant dans l'ETag.
    fields = [
        "(SELECT max(id) FROM integrations_syncrun)",
        "(SELECT finished_at FROM integrations_syncrun ORDER BY id DESC LIMIT 1)",
        "(SELECT max(id) FROM integrations_syncstep)",
        "(SELECT max(id) FROM configurations_configversion)",
        "(SELECT max(id) FROM capacities_point)",
        "(SELECT max(id) FROM capacities_scan)",
        "(SELECT max(updated_at) FROM audit_changeattribution)",
        "(SELECT max(updated_at) FROM audit_changereview)",
    ]
    if name.startswith("audit:") or name == "dashboard_data":
        fields.extend(["(SELECT max(id) FROM audit_auditevent)", "(SELECT max(id) FROM audit_deviceaccessevent)"])
    with connection.cursor() as cursor:
        cursor.execute("SELECT " + ", ".join(fields))
        stamp = cursor.fetchone()
    # Rafraîchir les seuils temporels même lorsqu'une source s'est arrêtée.
    slot = int(timezone.now().timestamp()) // (60 if name == "dashboard_data" else 300)
    scope = tuple(sorted(ids) for ids in user_scope(request.user))
    rights = "*" if request.user.is_superuser else sorted(request.user.get_all_permissions())
    state = (request.user.pk, rights, scope, request.get_full_path(), stamp, slot)
    return '"' + sha256(repr(state).encode()).hexdigest() + '"'


class PollMiddleware(MiddlewareMixin):
    def process_view(self, request, view, args, kwargs):
        name = request.resolver_match.view_name
        if (request.method != "GET" or request.headers.get("X-NetInsight-Poll") != "1"
                or name not in ENDPOINTS | PAGES or not request.user.is_authenticated
                or "export" in request.GET or "format" in request.GET):
            return
        request.poll_tag = revision(request, name)
        if request.headers.get("If-None-Match") == request.poll_tag:
            return HttpResponseNotModified()

    def process_response(self, request, response):
        if hasattr(request, "poll_tag") and response.status_code in (200, 304):
            response["ETag"] = request.poll_tag
        return response
