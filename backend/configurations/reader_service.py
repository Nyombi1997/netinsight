"""Service interne de lecture des configurations (config-reader).

Application WSGI minimale, sans Django ni base de données, exécutée par
Gunicorn dans un conteneur qui seul monte le dépôt Git Oxidized en
lecture seule. Elle ne renvoie que du contenu MASQUÉ.

Variables : CONFIG_READER_GIT_PATH (dépôt), CONFIG_READER_TOKEN (jeton
partagé avec le service web, obligatoire), CONFIG_READER_TIMEOUT.

Points d'accès (POST JSON, en-tête « Authorization: Bearer <jeton> ») :
- /read   {"commit", "path"}  -> {"lines", "masked_values"} ou 422 {"blocked"}
- /search {"commit", "paths", "mode", "term", "max_results", "timeout"}
- GET /health -> {"status": "ok"}
Aucune requête ni contenu n'est journalisé.
"""

import hmac
import json
import os

from .gitreader import GitBlobReader, ReaderError
from .masking import MaskingBlocked
from . import readercore

MAX_BODY = 512 * 1024


def _json(start_response, status, payload):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    start_response(status, [("Content-Type", "application/json; charset=utf-8"),
                            ("Content-Length", str(len(body))), ("Cache-Control", "no-store")])
    return [body]


def make_app(git_path=None, token=None, timeout=None):
    git_path = git_path if git_path is not None else os.environ.get("CONFIG_READER_GIT_PATH", "")
    token = token if token is not None else os.environ.get("CONFIG_READER_TOKEN", "")
    timeout = float(timeout or os.environ.get("CONFIG_READER_TIMEOUT") or 10)

    def app(environ, start_response):
        method, path = environ.get("REQUEST_METHOD", "GET"), environ.get("PATH_INFO", "")
        if method == "GET" and path == "/health":
            return _json(start_response, "200 OK", {"status": "ok"})
        if method == "GET" and path == "/ready":
            ready = bool(token and git_path and os.access(os.path.join(git_path, "objects"), os.R_OK | os.X_OK))
            return _json(start_response, "200 OK" if ready else "503 Service Unavailable", {"ok": ready})
        if not token:
            return _json(start_response, "503 Service Unavailable", {"error": "Jeton non configuré."})
        supplied = environ.get("HTTP_AUTHORIZATION", "")
        if not hmac.compare_digest(supplied.encode(), f"Bearer {token}".encode()):
            return _json(start_response, "401 Unauthorized", {"error": "Non autorisé."})
        if method != "POST" or path not in ("/read", "/search"):
            return _json(start_response, "404 Not Found", {"error": "Introuvable."})
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BODY:
            return _json(start_response, "400 Bad Request", {"error": "Requête invalide."})
        try:
            data = json.loads(environ["wsgi.input"].read(length))
            if not isinstance(data, dict):
                raise ValueError
            if path == "/read" and not isinstance(data.get("path"), str):
                raise ValueError
            reader = GitBlobReader(git_path, timeout=timeout)
            if path == "/read":
                document = readercore.read_masked(reader, data.get("commit"), data.get("path"))
                return _json(start_response, "200 OK",
                             {"lines": document.lines, "masked_values": document.masked_values})
            paths = data.get("paths")
            if (not isinstance(paths, list) or not all(isinstance(p, str) for p in paths)
                    or not isinstance(data.get("term"), str) or not isinstance(data.get("mode"), str)):
                raise ValueError
            query = readercore.build_query(data["mode"], data["term"])
            limited = len(paths) > 5000
            paths = paths[:5000]
            max_results = max(1, min(int(data.get("max_results") or 200), 1000))
            search_timeout = max(1.0, min(float(data.get("timeout") or timeout), 30.0))
            results, truncated, blocked = readercore.search(
                reader, data.get("commit"), paths, query, max_results, search_timeout)
            return _json(start_response, "200 OK",
                         {"results": results, "truncated": truncated or limited, "blocked": blocked})
        except MaskingBlocked as exc:
            return _json(start_response, "422 Unprocessable Entity", {"blocked": str(exc)})
        except (ReaderError, readercore.QueryError) as exc:
            return _json(start_response, "400 Bad Request", {"error": str(exc)})
        except (ValueError, TypeError, KeyError):
            return _json(start_response, "400 Bad Request", {"error": "Requête invalide."})

    return app


application = make_app()
