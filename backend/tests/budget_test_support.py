"""Controlled local authorities over temporary real Home databases only."""
import json
import sys
import uuid

from app.db.connection import connect_existing_database
from app.whole_mind.budget import BudgetCommand, BudgetOperationId, UNIT, canonical
from app.whole_mind.budget_runtime import BudgetRuntime
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID


class Authority:
    enabled = True

    def __init__(self):
        self.commands = {}

    def resolve(self, operation):
        return self.commands.get(operation)

    def issue(self, action, *, subject=CANONICAL_SILAS_SUBJECT_ID, operation=None, **args):
        op = operation or BudgetOperationId(uuid.uuid4())
        self.commands[op] = BudgetCommand(op, subject, action, canonical(args), "controlled-fixture-approval-v1")
        return op


class Driver:
    def __init__(self, connection):
        self.authority = Authority()
        self.runtime = BudgetRuntime(connection, self.authority)

    def do(self, action, **args):
        return self.runtime.execute(self.authority.issue(action, **args)).value

    def start(self, continuity="same_store", backup=None, configuration="fixture-config-v1"):
        self.control = self.do("start", continuity=continuity, backup=backup,
                               configuration=configuration, window_ms=1000)
        return self.control

    def admit(self, work="work-1", parent=None, cap=None, background=False):
        return self.do("admit", epoch=self.control["epoch"], work=work, issuer="fixture-named-work",
                       parent=parent, background=background, capability="controlled-provider-v1", cap=cap or [10, 10000, 10000])

    def reserve_args(self, chain, attempt="attempt-1", **overrides):
        args = dict(epoch=self.control["epoch"], chain=chain["id"], attempt=attempt, payload="a" * 64,
                    input=100, output=100, unit=UNIT, configuration=self.control["configuration"], now_ms=1000,
                    home_cap=[100, 100000, 100000], background_cap=[2, 1000, 1000], request_limit=10000)
        args.update(overrides)
        return args

    def reserve(self, chain, attempt="attempt-1", **overrides):
        return self.do("reserve", **self.reserve_args(chain, attempt, **overrides))

    def handoff(self, r):
        return self.do("handoff", reservation=r["id"], expected_version=r["version"],
                       epoch=self.control["epoch"], payload=r["binding"]["payload"])

    def settle(self, r, usage=None, evidence="fixture-final-usage"):
        return self.do("settle", reservation=r["id"], expected_version=r["version"],
                       usage=usage or [1, 100, 20], evidence=evidence, unit=UNIT)


if __name__ == "__main__":
    # Subprocesses use the actual SQLite repository and serialize only fixture
    # authority approvals. They may exit abruptly at durable protocol boundaries.
    import os
    if sys.argv[2] == "dispatch-crash":
        import asyncio
        from pathlib import Path
        from app.main import create_app
        from app.db.repositories import DEFAULT_SESSION_ID
        from app.whole_mind.budget_dispatch import BudgetComposition, ControlledFixedAdapter
        from app.whole_mind.runtime_gate import build_runtime_gate_snapshot, CHAT_INGRESS_MODE_ENV
        from tests.test_budget_dispatch import policy, ready
        from tests.asgi import request

        class CrashAdapter(ControlledFixedAdapter):
            checks = 0
            def validate(self, frozen, policy):
                self.checks += 1
                if sys.argv[3] == "before_handoff" and self.checks == 2:
                    os._exit(23)
                return super().validate(frozen, policy)

            def dispatch(self, frozen):
                if sys.argv[3] == "before_external":
                    os._exit(23)
                evidence = super().dispatch(frozen)
                with open(sys.argv[4], "wb") as proof:
                    proof.write(evidence.output); proof.flush(); os.fsync(proof.fileno())
                os._exit(23)

        async def run():
            path=Path(sys.argv[1])
            composition=BudgetComposition(policy(),CrashAdapter(),lambda p:p==path,enabled=True,clock=lambda:1000)
            app=create_app(path,whole_mind_runtime_gate=build_runtime_gate_snapshot({CHAT_INGRESS_MODE_ENV:"active"}),
                           whole_mind_durable_activation=ready(),whole_mind_budget=composition)
            async with app.router.lifespan_context(app):
                await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/turns",dict(
                    client_turn_id=str(uuid.uuid4()),kind="submit",mori_messages=[dict(
                        client_id=str(uuid.uuid4()),type="text",content="controlled crash input",metadata={})]))
        asyncio.run(run())
        raise AssertionError("Expected abrupt process exit")
    connection = connect_existing_database(sys.argv[1])
    d = Driver(connection)
    data = json.loads(sys.argv[2])
    for item in data:
        d.do(item.pop("action"), **item)
    os._exit(23)
