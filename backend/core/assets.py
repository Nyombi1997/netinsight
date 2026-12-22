"""Versionnement par ressource, indépendant du rafraîchissement métier."""
from contextvars import ContextVar
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from django.conf import settings
from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import staticfiles_storage
from django.core.files.storage import FileSystemStorage


@lru_cache(maxsize=512)
def _collected(root, name):
    return _stamp(Path(root) / name)


def _stamp(path):
    try:
        stamp = path.stat().st_mtime_ns
        if stamp:
            return str(stamp)
    except OSError:
        pass
    with path.open("rb") as stream:
        digest = sha256()
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
        return digest.hexdigest()[:20]


request_assets = ContextVar("request_assets", default=None)


def asset(name):
    cache = request_assets.get()
    if cache is None:
        return _url(name)
    if name not in cache:
        cache[name] = _url(name)
    return cache[name]


def _url(name):
    parts = urlsplit(name)
    if parts.scheme or parts.netloc or ".." in parts.path.split("/") or parts.path.startswith("/"):
        raise ValueError("Ressource locale attendue.")
    storage = staticfiles_storage
    try:
        url = storage.url(parts.path)
    except (ValueError, OSError):
        url = FileSystemStorage(base_url=settings.STATIC_URL).url(parts.path)
    target = urlsplit(url)
    query = [q for q in (target.query, parts.query) if q]
    try:
        if not settings.DEBUG and hasattr(storage, "stored_name"):
            stamp = _collected(storage.location, storage.stored_name(parts.path))
        else:
            stamp = _stamp(Path(finders.find(parts.path) or storage.path(parts.path)))
        query.append("v=" + stamp)
    except (ValueError, OSError):
        pass
    return urlunsplit(target._replace(query="&".join(query), fragment=parts.fragment))
