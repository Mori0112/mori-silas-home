"""Explicit controlled owner. No runtime import, route or production authority.

Fixture-only SQLite tables exercise atomic domain compare-and-commit. For the
canonical-schema encrypted restore test, structural records are staged through
the same gate using a TEMP fixture owner; recovery does not activate that owner.
"""
import uuid
from dataclasses import replace

from app.whole_mind.dependency import (
    DependencyError, DependencyInput, InputManifest, OwnerHeader, OwnerPin,
)
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID
from app.whole_mind.source_lineage import EvidenceUsePurpose, EvidenceVersionPin

OWNER = "controlled_dependency_fixture"
CONTRACT = "controlled-dependency-owner-v1"


class ControlledOwner:
    contract = CONTRACT

    def __init__(self, connection, *, mode="active", temporary=False):
        self.enabled = mode == "active"
        self.approvals = {}
        self.uses = set()
        self.before_commit = None
        self.before_use = None
        qualifier = "TEMP " if temporary else ""
        connection.execute(f"""CREATE {qualifier}TABLE IF NOT EXISTS fixture_owner (
            id TEXT NOT NULL, version INTEGER NOT NULL, digest TEXT NOT NULL,
            PRIMARY KEY(id,version)) WITHOUT ROWID""")
        connection.execute(f"""CREATE {qualifier}TABLE IF NOT EXISTS fixture_uses (
            operation TEXT PRIMARY KEY, target TEXT NOT NULL) WITHOUT ROWID""")

    def approve(self, manifest):
        self.approvals[manifest.operation] = manifest
        return manifest

    def capture(self, connection, operation):
        return self.approvals.get(operation) if self.enabled else None

    def read(self, connection, pin):
        row = connection.execute("SELECT digest FROM fixture_owner WHERE id=? AND version=?",
                                 (str(pin.identity), pin.version)).fetchone()
        if row is None or pin.contract != self.contract:
            return None
        head = connection.execute("SELECT max(version) FROM fixture_owner WHERE id=?",
                                  (str(pin.identity),)).fetchone()[0]
        return OwnerHeader(pin, row[0], head == pin.version)

    def commit(self, connection, manifest):
        if self.before_commit:
            self.before_commit()
        if self.capture(connection, manifest.operation) != manifest:
            raise DependencyError("Fixture capture not authorized")
        head = connection.execute("SELECT max(version) FROM fixture_owner WHERE id=?",
                                  (str(manifest.target.identity),)).fetchone()[0] or 0
        if head != manifest.target.version - 1:
            raise DependencyError("Fixture compare-and-commit conflict")
        connection.execute("INSERT INTO fixture_owner VALUES (?,?,?)",
            (str(manifest.target.identity), manifest.target.version, manifest.digest))

    def permits_use(self, operation, pin):
        return self.enabled and (operation, pin) in self.uses

    def use(self, connection, operation, pin):
        if self.before_use:
            self.before_use()
        if not self.permits_use(operation, pin):
            raise DependencyError("Fixture use not authorized")
        connection.execute("INSERT INTO fixture_uses VALUES (?,?)", (str(operation), str(pin.identity)))


def manifest_for(*inputs, previous=None, excluded=(), identity=None):
    target = OwnerPin(OWNER, identity or (previous.target.identity if previous else uuid.uuid4()),
                      previous.target.version + 1 if previous else 1,
                      CONTRACT, CANONICAL_SILAS_SUBJECT_ID)
    return InputManifest(uuid.uuid4(), target, tuple(inputs), uuid.uuid4(),
                         "controlled-fixture-generation", previous.target if previous else None,
                         tuple(excluded))


def edge(record_or_pin, role=EvidenceUsePurpose.EVIDENTIAL_SUPPORT):
    pin = record_or_pin if type(record_or_pin) is OwnerPin else EvidenceVersionPin.of(record_or_pin)
    return DependencyInput(pin, role)
