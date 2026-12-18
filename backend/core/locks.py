"""Verrou applicatif partagé reposant sur PostgreSQL.

Un verrou consultatif de session (pg_try_advisory_lock) empêche deux
synchronisations de s'exécuter en même temps, quel que soit le
conteneur qui les lance. Il est libéré explicitement, et
automatiquement par PostgreSQL si le processus s'arrête.
"""

import zlib
from contextlib import contextmanager

from django.db import connection


class LockNotAcquired(Exception):
    pass


def lock_key(name):
    """Clé entière stable (signée 64 bits) dérivée d'un nom."""
    return zlib.crc32(f"config-portal:{name}".encode()) & 0x7FFFFFFF


@contextmanager
def advisory_lock(name):
    key = lock_key(name)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [key])
        acquired = cursor.fetchone()[0]
    if not acquired:
        raise LockNotAcquired(name)
    try:
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s)", [key])
