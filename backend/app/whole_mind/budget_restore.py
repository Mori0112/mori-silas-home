"""Deployment boundary receipt created by the supported restore path.

Not a quota authority or proof against out-of-band file rollback/deletion. Its
presence makes even a ready historical ledger require fresh gap reconciliation.
The receipt stays after reconciliation; the ledger records which receipt cleared.
"""
from pathlib import Path
import os
import uuid
from .budget import canonical, decode, digest, keys, require


def restore_boundary_path(database):
    return Path(str(database) + ".budget-restore.json")


def restore_boundary_bytes(manifest):
    return canonical({"contract": "home-budget-restore-boundary-v1", "backup": manifest.backup_id,
                      "database_sha256": manifest.database_sha256,
                      "revision": manifest.repository_revision}).encode("utf-8")


def read_restore_boundary(database):
    path = restore_boundary_path(database)
    if not os.path.lexists(path):
        return None
    require(path.is_file() and path.stat().st_size <= 4096, "Invalid restore boundary receipt")
    value = decode(path.read_text(encoding="utf-8"), 4096)
    keys(value, "contract backup database_sha256 revision")
    require(value["contract"] == "home-budget-restore-boundary-v1", "Unknown restore boundary")
    require(type(value["backup"]) is str and str(uuid.UUID(value["backup"])) == value["backup"],
            "Invalid backup identity")
    for key, size in (("database_sha256", 64), ("revision", 40)):
        require(type(value[key]) is str and len(value[key]) == size
                and all(c in "0123456789abcdef" for c in value[key]), "Invalid restore fingerprint")
    return "restore:" + digest(value)
