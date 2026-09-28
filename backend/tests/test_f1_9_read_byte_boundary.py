"""F1-9-R1 real-Home witness adapted from the supplied external regression.

The unmodified supplied test reproduced 1 fail / 1 pass at 938f6894. These
observations additionally check retained provenance and actual dispatch bytes;
all assertions are outside the application's exception handling. Real migrated
Home/owners and unchanged budget policy; only the controlled provider is fake.
"""
from __future__ import annotations
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

from app.whole_mind.budget import canonical
from app.whole_mind.budget_dispatch import FrozenRequest
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.read_boundary import AcceptedSourceReader
from app.whole_mind.scene import MAX_SNAPSHOT_BYTES
from app.whole_mind.scene_repository import SceneRepository
from tests import test_scene_dispatch as fixture
from tests.test_budget_dispatch import policy


class ReadByteBoundaryRegression(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.SceneDispatchTests.setUp
    app = fixture.SceneDispatchTests.app
    body = fixture.SceneDispatchTests.body
    send = fixture.SceneDispatchTests.send

    def batch(self, count: int, chars_each: int) -> dict:
        body = self.body()
        body['mori_messages'] = [dict(client_id=str(uuid.uuid4()), type='text',
            content='x' * chars_each, metadata={}) for _ in range(count)]
        return body

    async def send_observed(self, app, body):
        self.reads = []
        original = AcceptedSourceReader.read

        def observe(reader, permission, slots, **kwargs):
            material = original(reader, permission, slots, **kwargs)
            self.reads.append((permission.max_bytes,
                canonical([vars(m) for m in material]),
                canonical([json.loads(s.material) for s in slots if s.material is not None])))
            return material

        with patch.object(AcceptedSourceReader, 'read', observe), \
                patch.object(self.adapter, 'dispatch', wraps=self.adapter.dispatch) as dispatch:
            response = await self.send(app, body)
        self.dispatched = [call.args[0].wire for call in dispatch.call_args_list]
        return response

    def inspect_sizes(self, rules):
        snapshots = self.c.execute('SELECT data_json FROM mind_scene_inputs').fetchall()
        states = self.c.execute('SELECT data_json FROM mind_scenes').fetchall()
        self.assertEqual(len(snapshots), 1, 'Did not reach real accepted Scene input')
        self.assertEqual(len(states), 1)
        snapshot, state = json.loads(snapshots[0][0]), json.loads(states[0][0])
        self.assertEqual(len(snapshot['messages']), 16)
        self.assertTrue(self.reads, 'Must actually traverse the authorized read boundary')
        for bound, material, slots in self.reads:
            self.assertEqual(bound, MAX_SNAPSHOT_BYTES)
            self.assertEqual(material, canonical(snapshot['messages']))
            self.assertEqual(slots, canonical(snapshot['messages']))
        material = tuple(SimpleNamespace(**m) for m in snapshot['messages'])
        # Pure serialization of the ACTUAL admitted snapshot, using the ACTUAL
        # unchanged adapter. This is not a second call/permit/acceptance.
        request = self.adapter.prepare(material, 'submit', rules)
        body = json.loads(request.wire)
        body['scene'] = dict(scene=state['id'], attempt=state['attempt'],
            fence=state['fence'], snapshot=state['sealed'],
            configuration=state['configuration'])
        request = FrozenRequest(canonical(body).encode('utf-8'))
        self.adapter.validate(request, rules)
        raw_size = len(canonical(snapshot['messages']).encode('utf-8'))
        total_size = len(request.wire) + rules.output_limit
        print(json.dumps(dict(
            internal_source_bytes=raw_size, final_wire_bytes=len(request.wire),
            reserved_output_bytes=rules.output_limit, aggregate_bytes=total_size,
            request_limit=rules.request_limit), sort_keys=True), flush=True)
        return raw_size, total_size, request

    async def test_supported_batch_must_not_charge_internal_provenance_as_wire(self):
        rules = policy()  # Existing fixture: request_limit=10000, output_limit=1000.
        self.assertEqual((rules.request_limit, rules.output_limit), (10000, 1000))
        app = self.app(rules=rules)
        async with app.router.lifespan_context(app):
            status, result = await self.send_observed(app, self.batch(16, 100))
        raw_size, total_size, request = self.inspect_sizes(rules)
        self.assertGreater(raw_size, rules.request_limit,
                           'Fixture did not reach the internal-serialization boundary')
        self.assertLessEqual(total_size, rules.request_limit,
                             'This fixture genuinely exceeds the final request budget')
        self.assertEqual(result['data']['turn']['status'], 'completed',
            f'Valid final request rejected; HTTP={status}, internal={raw_size}, '
            f'wire+reserved_output={total_size}, limit={rules.request_limit}; {result}')
        self.assertEqual((self.adapter.calls, self.provider.calls), (1, 0))
        self.assertEqual(self.dispatched, [request.wire])
        self.assertGreaterEqual(len(self.reads), 3)  # assembly, reserve, handoff
        reservations = self.c.execute(
            "SELECT data_json FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'"
        ).fetchall()
        self.assertEqual(len(reservations), 1)
        reservation = json.loads(reservations[0][0])
        self.assertEqual(reservation['state'], 'settled')
        self.assertEqual(reservation['binding']['input'], len(request.wire))
        self.assertEqual(reservation['binding']['output'], rules.output_limit)
        self.assertEqual(reservation['binding']['payload'], request.fingerprint)
        SceneRepository(self.c).audit_recovery_state()
        BudgetRepository(self.c).audit_recovery_state()

    async def test_genuinely_oversized_final_request_stays_blocked(self):
        rules = policy()
        app = self.app(rules=rules)
        async with app.router.lifespan_context(app):
            _, result = await self.send_observed(app, self.batch(16, 700))
        _, total_size, _ = self.inspect_sizes(rules)
        self.assertGreater(total_size, rules.request_limit)
        self.assertNotEqual(result['data']['turn']['status'], 'completed')
        self.assertEqual((self.adapter.calls, self.provider.calls), (0, 0))
        self.assertEqual(self.dispatched, [])
        self.assertGreaterEqual(len(self.reads), 2)  # reaches actual reserve gate
        self.assertEqual(self.c.execute(
            "SELECT COUNT(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'"
        ).fetchone()[0], 0)
        BudgetRepository(self.c).audit_recovery_state()


if __name__ == '__main__':
    unittest.main(verbosity=2)
