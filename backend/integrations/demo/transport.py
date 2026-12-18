"""Transport HTTP local pour requests (démonstration et tests).

Les clients NetBox et Oxidized réels sont utilisés tels quels : seule
la couche réseau est remplacée par des réponses JSON servies en
mémoire. Toute URL non déclarée est refusée : aucun appel réseau ne
peut partir de la démonstration ou des tests.
"""

import json
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

import requests
from requests.adapters import BaseAdapter


class BlockedRequest(requests.ConnectionError):
    pass


class JsonTransport(BaseAdapter):
    """Adaptateur requests servant des routes {(hôte, chemin): gestionnaire}.

    Un gestionnaire reçoit (requête, paramètres) et renvoie
    (code HTTP, objet JSON) ou lève une exception requests.
    """

    def __init__(self, routes=None):
        super().__init__()
        self.routes = dict(routes or {})
        self.calls = []

    def add(self, host, path, handler):
        self.routes[(host, path)] = handler

    def send(self, request, **kwargs):
        parts = urlsplit(request.url)
        self.calls.append({"url": request.url, "headers": dict(request.headers),
                           "timeout": kwargs.get("timeout")})
        handler = self.routes.get((parts.hostname, parts.path))
        if handler is None:
            raise BlockedRequest(f"Requête non autorisée vers {parts.hostname}")
        params = {k: v[-1] for k, v in parse_qs(parts.query).items()}
        status, payload = handler(request, params)
        response = requests.Response()
        response.status_code = status
        response.url = request.url
        response.request = request
        if isinstance(payload, (bytes, str)):
            response._content = payload.encode() if isinstance(payload, str) else payload
            response.headers["Content-Type"] = "text/plain"
        else:
            response._content = json.dumps(payload).encode()
            response.headers["Content-Type"] = "application/json"
        if status in (301, 302, 307, 308):
            response.headers["Location"] = "http://ailleurs.invalid/"
        response.encoding = "utf-8"
        return response

    def close(self):
        pass


def paginated(items, base_url, path, default_limit=50, token=None):
    """Gestionnaire paginé au format de l'API NetBox (count/next/results)."""

    def handler(request, params):
        if token is not None and request.headers.get("Authorization") != f"Bearer {token}":
            return 403, {"detail": "Jeton invalide."}
        limit = max(1, min(int(params.get("limit", default_limit)), 1000))
        offset = max(0, int(params.get("offset", 0)))
        page = items[offset:offset + limit]
        next_url = None
        if offset + limit < len(items):
            query = {k: v for k, v in params.items() if k not in ("limit", "offset")}
            query.update(limit=limit, offset=offset + limit)
            scheme, netloc = urlsplit(base_url)[:2]
            next_url = urlunsplit((scheme, netloc, path, urlencode(query), ""))
        return 200, {"count": len(items), "next": next_url, "previous": None, "results": page}

    return handler


def session_with(transport):
    """Session requests dont TOUTES les requêtes passent par le transport."""
    session = requests.Session()
    session.adapters.clear()
    session.mount("http://", transport)
    session.mount("https://", transport)
    return session
