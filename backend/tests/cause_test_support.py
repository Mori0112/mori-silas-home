"""Controlled test-only authority; intentionally absent from runtime composition."""
import os
import uuid

from app.db.connection import connect_database
from app.whole_mind.cause_admission import CauseAdmission
from app.whole_mind.cause_receipt import (CauseRequest, CauseRevocation,
    REQUEST_AUTHORITY_CONTRACT)
from app.whole_mind.dependency import DependencyError
from tests.dependency_test_support import ControlledOwner, OWNER


class ControlledCauseAuthority:
    contract = REQUEST_AUTHORITY_CONTRACT

    def __init__(self, *requests, mode="active"):
        self.enabled = mode == "active"
        self.requests = {r.operation: r for r in requests}

    def admission(self, operation):
        r = self.requests.get(operation)
        return r if self.enabled and type(r) is CauseRequest else None

    def revocation(self, operation):
        r = self.requests.get(operation)
        return r if self.enabled and type(r) is CauseRevocation else None


class CauseOwner(ControlledOwner):
    def __init__(self, connection, **kw):
        super().__init__(connection, **kw)
        self.requirements = {}

    def cause_requirement(self, operation, pin):
        if (operation, pin) not in self.requirements:
            raise DependencyError("This cause-sensitive operation has no approved requirement")
        return self.requirements[operation, pin]


def crash_cause(path, encoded, revoke, committed):
    c = connect_database(path)
    r = (CauseRevocation if revoke else CauseRequest).decode(encoded)
    service = CauseAdmission(c, owners={OWNER: CauseOwner(c)}, authority=ControlledCauseAuthority(r))
    if not committed:
        table = "mind_cause_revocations" if revoke else "mind_cause_receipts"
        c.set_trace_callback(lambda sql: os._exit(81) if sql.startswith("INSERT INTO " + table) else None)
    result = service.revoke(r.operation) if revoke else service.admit(r.operation)
    os._exit(82 if result.admitted else 83)
