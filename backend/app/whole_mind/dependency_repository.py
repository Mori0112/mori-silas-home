"""Owner of structural records only; target state belongs to its domain owner."""
from __future__ import annotations

import sqlite3

from .dependency import (DependencyError, InputManifest, MAX_INPUTS, MAX_MANIFEST_BYTES,
                         OwnerPin, ReplyExpressionPin, ROLE_IMPACT, canonical, pin_value, source_key)
from .source_lineage_storage import evidence_read_snapshot


class DependencyRepository:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    @evidence_read_snapshot
    def get(self, pin: OwnerPin) -> InputManifest:
        if type(pin) is not OwnerPin:
            raise TypeError("Typed owner pin required.")
        row = self.connection.execute("""SELECT operation_id, length(CAST(manifest_json AS BLOB)) AS size
            FROM mind_dependency_manifests WHERE target_owner=? AND target_id=? AND target_version=?""",
            (pin.owner, str(pin.identity), pin.version)).fetchone()
        if row is None or row["size"] > MAX_MANIFEST_BYTES:
            raise DependencyError("Missing or unbounded input manifest.")
        m = self.by_operation(row["operation_id"])
        if m.target != pin:
            raise DependencyError("Target contract/Subject binding mismatch.")
        return m

    @evidence_read_snapshot
    def by_operation(self, operation: str) -> InputManifest:
        row = self.connection.execute("""SELECT * FROM mind_dependency_manifests
            WHERE operation_id=? AND length(CAST(manifest_json AS BLOB))<=?""",
            (operation, MAX_MANIFEST_BYTES)).fetchone()
        if row is None:
            raise DependencyError("Missing manifest.")
        m = InputManifest.decode(row["manifest_json"])
        if (str(m.operation), m.target.subject.to_database(), m.target.owner,
            str(m.target.identity), m.target.version, m.target.contract, m.digest, len(m.inputs)) != (
                row["operation_id"], row["subject_id"], row["target_owner"], row["target_id"],
                row["target_version"], row["target_contract"], row["manifest_sha256"], row["input_count"]):
            raise DependencyError("Manifest index/digest binding mismatch.")
        rows = self.connection.execute("""SELECT * FROM mind_dependency_edges
            WHERE manifest_id=? ORDER BY ordinal LIMIT ?""", (operation, MAX_INPUTS + 1)).fetchall()
        expected = [(operation, n, *source_key(i.pin), i.role.value, canonical(pin_value(i.pin)))
                    for n, i in enumerate(m.inputs)]
        if [tuple(r) for r in rows] != expected:
            raise DependencyError("Missing, extra or corrupt dependency edge.")
        if m.previous:
            prior = self.connection.execute("""SELECT operation_id, manifest_json FROM mind_dependency_manifests
                WHERE target_owner=? AND target_id=? AND target_version=?
                  AND length(CAST(manifest_json AS BLOB))<=?""",
                (m.previous.owner, str(m.previous.identity), m.previous.version, MAX_MANIFEST_BYTES)).fetchone()
            if prior is None:
                raise DependencyError("Missing prior-version manifest.")
            old = InputManifest.decode(prior["manifest_json"])
            self.validate_disposition(old, m)
            result = self.connection.execute("""SELECT result FROM mind_dependency_revalidations
                WHERE old_manifest=? AND new_manifest=?""", (prior["operation_id"], operation)).fetchone()
            if result is None or result[0] != "owner_rebuilt_new_version":
                raise DependencyError("Missing or corrupt revalidation result.")
        return m

    def append(self, m: InputManifest, now: int):
        """Internal final-transaction persistence, not a public acceptance path."""
        if not self.connection.in_transaction:
            raise DependencyError("Manifest acceptance requires the owner transaction.")
        self.connection.execute("INSERT INTO mind_dependency_manifests VALUES (?,?,?,?,?,?,?,?,?,?)",
            (str(m.operation), m.target.subject.to_database(), m.target.owner, str(m.target.identity),
             m.target.version, m.target.contract, m.encode(), m.digest, len(m.inputs), now))
        self.connection.executemany("INSERT INTO mind_dependency_edges VALUES (?,?,?,?,?,?,?,?)",
            [(str(m.operation), n, *source_key(i.pin), i.role.value, canonical(pin_value(i.pin)))
             for n, i in enumerate(m.inputs)])
        if m.previous:
            old = self.get(m.previous)
            self.validate_disposition(old, m)
            self.connection.execute("INSERT INTO mind_dependency_revalidations VALUES (?,?,?,?)",
                (str(old.operation), str(m.operation), "owner_rebuilt_new_version", now))

    @staticmethod
    def validate_disposition(old, new):
        if new.previous != old.target:
            raise DependencyError("Revalidation owner/version mismatch.")
        # Every old premise must be retained exactly, or explicitly excluded.
        # Extra newly considered but excluded premises are permitted and audited.
        if not set(old.inputs).issubset(set(new.inputs) | set(new.excluded)):
            raise DependencyError("Unaccounted old premise; silent replacement is forbidden.")

    def restrict(self, m: InputManifest, ordinal: int, cause: str, now: int):
        self.connection.execute("""INSERT INTO mind_dependency_obligations
            SELECT ?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM mind_dependency_obligations
            WHERE manifest_id=? AND ordinal=? AND cause=?)""",
            (str(m.operation), ordinal, cause, now, str(m.operation), ordinal, cause))

    @evidence_read_snapshot
    def restrictions(self, pin: OwnerPin):
        m = self.get(pin)
        # Unbounded history is for audit only, never called from the authority gate.
        rows = self.connection.execute("""SELECT o.*, r.recorded_at_ms AS superseded_at_ms
            FROM mind_dependency_obligations o LEFT JOIN mind_dependency_revalidations r
            ON o.manifest_id=r.old_manifest WHERE o.manifest_id=?
            ORDER BY o.opened_at_ms,o.ordinal,o.cause""", (str(m.operation),)).fetchall()
        return tuple(dict(row, impact=ROLE_IMPACT[m.inputs[row["ordinal"]].role].value,
            historical_existence="retained", old_version_current_use="restricted",
            interval_disposition="superseded_not_restored" if row["superseded_at_ms"] is not None
                                 else "open") for row in rows)

    def is_restricted(self, m):
        return self.connection.execute("""SELECT 1 FROM mind_dependency_obligations
            WHERE manifest_id=? LIMIT 1""", (str(m.operation),)).fetchone() is not None

    def restricted_impacts(self, m):
        return tuple(dict.fromkeys(ROLE_IMPACT[item.role] for n, item in enumerate(m.inputs)
            if self.connection.execute("""SELECT 1 FROM mind_dependency_obligations
                WHERE manifest_id=? AND ordinal=? LIMIT 1""", (str(m.operation), n)).fetchone()))

    @evidence_read_snapshot
    def audit_recovery_state(self) -> tuple[int, int, int, int]:
        """Read back every owned structural record, without conferring use authority.

        Domain content/readback remains with future domain owners. Unknown owner
        references are retained, not activated; the runtime gate rejects them.
        """
        manifests = {}
        for row in self.connection.execute("SELECT operation_id FROM mind_dependency_manifests"):
            m = self.by_operation(row[0])
            manifests[str(m.operation)] = m
        edge_count = sum(len(m.inputs) for m in manifests.values())
        actual_edges = self.connection.execute("SELECT count(*) FROM mind_dependency_edges").fetchone()[0]
        if actual_edges != edge_count:
            raise DependencyError("Orphaned dependency edges.")
        results = {}
        for row in self.connection.execute("SELECT * FROM mind_dependency_revalidations"):
            old, new = manifests.get(row["old_manifest"]), manifests.get(row["new_manifest"])
            if old is None or new is None or row["result"] != "owner_rebuilt_new_version":
                raise DependencyError("Orphaned or unsupported revalidation result.")
            self.validate_disposition(old, new)
            times = self.connection.execute("""SELECT recorded_at_ms FROM mind_dependency_manifests
                WHERE operation_id IN (?,?) ORDER BY target_version""",
                (row["old_manifest"], row["new_manifest"])).fetchall()
            if not 0 <= times[0][0] <= times[1][0] == row["recorded_at_ms"]:
                raise DependencyError("Invalid revalidation interval.")
            results[row["new_manifest"]] = row
        for key, m in manifests.items():
            if (m.previous is not None) != (key in results):
                raise DependencyError("Missing/extraneous revalidation result.")
            for i in (*m.inputs, *m.excluded):
                from .source_lineage import EvidenceVersionPin
                from .raw_evidence_repository import RawEvidenceRepository
                if type(i.pin) is OwnerPin:
                    self.get(i.pin)  # Historical exact binding, not current eligibility.
                    if i.pin.subject != m.target.subject:
                        raise DependencyError("Cross-subject dependency.")
                elif type(i.pin) is ReplyExpressionPin:
                    from .reply_source import ReplySourceRepository
                    if i.pin.subject != m.target.subject:
                        raise DependencyError('Cross-subject expression.')
                    ReplySourceRepository(self.connection).read(str(i.pin.identity),i.pin.subject)
                else:
                    record = RawEvidenceRepository(self.connection).get_by_id(i.pin.evidence_id)
                    actual = EvidenceVersionPin.of(record)
                    if (record.subject_id != m.target.subject
                            or i.pin.validity_version > actual.validity_version
                            or i.pin.lineage_version > actual.lineage_version
                            or pin_value(i.pin) | {"version": actual.validity_version, "lineage": actual.lineage_version}
                               != pin_value(actual)):
                        raise DependencyError("Invalid historical evidence pin.")
        obligations = 0
        for row in self.connection.execute("SELECT * FROM mind_dependency_obligations"):
            m = manifests.get(row["manifest_id"])
            if m is None or not 0 <= row["ordinal"] < len(m.inputs) or not row["cause"]:
                raise DependencyError("Invalid revalidation obligation.")
            opened = row["opened_at_ms"]
            created = self.connection.execute("""SELECT recorded_at_ms FROM mind_dependency_manifests
                WHERE operation_id=?""", (row["manifest_id"],)).fetchone()[0]
            if type(opened) is not int or opened < created:
                raise DependencyError("Invalid restricted interval start.")
            obligations += 1
        return len(manifests), edge_count, obligations, len(results)
