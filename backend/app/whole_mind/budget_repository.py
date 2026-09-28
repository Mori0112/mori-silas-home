"""Budget event sink and independent, read-only replay of every accepted event."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from ..db.connection import immediate_transaction
from .budget import (BudgetCommand, BudgetError, BudgetOperationId, CONTRACT, canonical, decode,
                     digest, integer, require, transition)
from .identity import SubjectIdentityRepository


@dataclass(frozen=True)
class BudgetResult:
    value: dict
    replayed: bool


class BudgetRepository:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def event(row):
        command = decode(row["command_json"])
        require(command.get("contract") == CONTRACT, "Unknown budget event contract")
        changes = decode(row["changes_json"], 131072)
        result = decode(row["result_json"])
        require(row["operation_id"] == command["operation"] and row["subject_id"] == command["subject"],
                "Corrupt event identity")
        require(row["digest"] == digest([row["seq"], command, changes, result]), "Corrupt event digest")
        return command, changes, result

    def read(self, identifier):
        row = self.connection.execute(
            "SELECT h.data_json, e.* FROM mind_budget_heads h JOIN mind_budget_events e "
            "ON e.seq=h.event_seq WHERE h.id=?", (identifier,)).fetchone()
        if row is None:
            return None
        _, changes, _ = self.event(row)
        value = decode(row["data_json"], 16384)
        require(value == changes.get(identifier) and value["id"] == identifier, "Corrupt budget projection")
        return value

    def execute(self, operation, authority):
        return self._execute(operation, authority)

    def _execute_composed(self, operation, authority, accepting_guard):
        """Trusted Scene composition only. Rejection commits owner restrictions.

        The caller must interpret gate_denied AFTER this transaction closes.
        Public execute remains standalone, without a nested-transaction option.
        """
        return self._execute(operation, authority, accepting_guard)

    def _execute(self, operation, authority, accepting_guard=None):
        require(not self.connection.in_transaction, "Budget boundary requires a standalone short transaction")
        proposal = self._proposal(operation, authority)
        with immediate_transaction(self.connection):
            return self._execute_in_transaction(operation, authority, accepting_guard, _expected=proposal)

    @staticmethod
    def _proposal(operation, authority):
        # Disabled ports must perform zero SQL, including reads of other Subjects.
        require(authority is not None and authority.enabled is True, "Budget capability disabled")
        require(type(operation) is BudgetOperationId, "Typed operation required")
        proposal = authority.resolve(operation)
        require(type(proposal) is BudgetCommand and proposal.operation == operation, "Unapproved operation")
        command = proposal.encode()
        require(len(canonical(command).encode("utf-8")) <= 65536, "Budget command too large")
        return proposal

    def _execute_in_transaction(self, operation, authority, accepting_guard=None, *, _expected=None):
        """Trusted accepting-owner composition; never opens a replacement transaction.

        Reuses the public owner's validation, reducer, replay and event sink.
        A caller must commit normal gate denial and abort any interrupted unit.
        """
        require(self.connection.in_transaction, "Budget accepting transaction required")
        proposal = self._proposal(operation, authority)
        require(_expected is None or proposal == _expected, "Stale operation approval")
        command = proposal.encode()
        current = authority.resolve(operation)
        require(current == proposal and authority.enabled is True, "Stale operation approval")
        subject = SubjectIdentityRepository(self.connection).resolve_silas().id
        require(subject == proposal.subject, "Unknown/cross-subject budget authority")
        if accepting_guard is not None and accepting_guard() is not True:
            return BudgetResult({"gate_denied": True}, False)
        require(self.connection.in_transaction, "SQLite aborted accepting transaction")
        row = self.connection.execute("SELECT * FROM mind_budget_events WHERE operation_id=?",
                                      (command["operation"],)).fetchone()
        if row:
            saved, _, result = self.event(row)
            require(saved == command, "Operation replay conflict")
            return BudgetResult(result, True)
        changes, result = transition(command, self.read)
        seq = integer(self.connection.execute("SELECT COALESCE(MAX(seq),0)+1 FROM mind_budget_events").fetchone()[0])
        self.connection.execute("INSERT INTO mind_budget_events VALUES(?,?,?,?,?,?,?)", (
            seq, command["operation"], command["subject"], canonical(command), canonical(changes),
            canonical(result), digest([seq, command, changes, result])))
        return BudgetResult(result, False)

    def audit_recovery_state(self):
        """Bound each replay unit, stream history through a scratch SQLite projection.

        No current feature flag, consumption budget or smaller live profile is
        consulted. Scratch state is not a second authority and never escapes this
        call. Whole-file size is already bounded by the recovery envelope contract.
        """
        owns = not self.connection.in_transaction
        if owns:
            self.connection.execute("BEGIN")
        scratch = sqlite3.connect(":memory:")
        scratch.execute("CREATE TABLE projection(id TEXT PRIMARY KEY, data TEXT, seq INTEGER) WITHOUT ROWID")
        try:
            subject = SubjectIdentityRepository(self.connection).resolve_silas().id.to_database()
            def read(identifier):
                row = scratch.execute("SELECT data FROM projection WHERE id=?", (identifier,)).fetchone()
                return decode(row[0], 16384) if row else None
            count = 0
            for row in self.connection.execute("SELECT * FROM mind_budget_events ORDER BY seq"):
                count += 1
                require(row["seq"] == count and row["subject_id"] == subject, "Broken budget event history")
                command, saved, result = self.event(row)
                changes, expected = transition(command, read)
                require(changes == saved and result == expected, "Budget event transition/projection mismatch")
                for identifier, state in changes.items():
                    scratch.execute("INSERT INTO projection VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data,seq=excluded.seq",
                                    (identifier, canonical(state), count))
            heads = 0
            for row in self.connection.execute("SELECT * FROM mind_budget_heads ORDER BY id"):
                heads += 1
                expected = scratch.execute("SELECT data,seq FROM projection WHERE id=?", (row["id"],)).fetchone()
                require(expected is not None and tuple(expected) == (row["data_json"], row["event_seq"]),
                        "Missing/corrupt budget projection")
            require(heads == scratch.execute("SELECT COUNT(*) FROM projection").fetchone()[0], "Deleted budget projection")
            return count, heads
        except (KeyError, TypeError, RecursionError) as error:
            raise BudgetError("Malformed budget history") from error
        finally:
            scratch.close()
            if owns:
                self.connection.rollback()
