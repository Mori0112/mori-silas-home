"""T1/T2 witnesses: real migrated Home, source owner and accepted producers."""
import json
import time
import sys
import unittest
from contextlib import closing
from unittest.mock import patch

from app.db.connection import immediate_transaction, connect_existing_database
from app.db.reply_acceptance import read_completion, digest as home_digest
from app.whole_mind.context_input import SourceCheck, model_message
from app.whole_mind.context_runtime import ContextAdapter, ContextComposition
from app.whole_mind.context_repository import ContextRepository
from app.whole_mind.scene import digest, scene_id
from app.whole_mind.scene_runtime import SceneComposition, SceneExecution
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.raw_evidence import RawEvidenceId
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.source_lineage import EvidenceUsePurpose, EvidenceVersionPin, SourceChangeScope, SourceChangeKind
from source_lineage_test_support import change_for, approval, ControlledSourceChangeAuthority
from tests import test_scene_dispatch as fixture


class ContextReviewTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.SceneDispatchTests.setUp
    body = fixture.SceneDispatchTests.body
    send = fixture.SceneDispatchTests.send

    async def accepted(self, *, context=True, future=False, multi=False):
        self.before = time.time_ns() // 1000000
        self.after = self.before + 100000
        self.pins = []
        def hook(phase):
            if phase != 'admitted' or not future:
                return
            with closing(connect_existing_database(self.path)) as c:
                repo = RawEvidenceRepository(c)
                for row in c.execute('SELECT id FROM mind_raw_evidence').fetchall():
                    record = repo.get_by_id(RawEvidenceId.from_database(row[0]))
                    change = change_for(record, kind=SourceChangeKind.WITHDRAWAL,
                        scope=SourceChangeScope(EvidenceUsePurpose.SEMANTIC_CONTENT, self.after))
                    RawEvidenceRepository(c, source_change_authority=ControlledSourceChangeAuthority(
                        approval(change))).record_source_change(change)
                    self.pins.append(EvidenceVersionPin.of(repo.get_by_id(record.id)))
        adapter = ContextAdapter() if context else self.adapter
        scene = SceneComposition(enabled=True, phase_hook=hook,
            context=ContextComposition(lambda *args: True, enabled=True) if context else None)
        app = fixture.SceneDispatchTests.app(self, adapter=adapter, scene=scene)
        body = self.body('确切旧输入')
        if multi:
            body['mori_messages'] += self.body('另一条独立输入')['mori_messages']
        suspend = SceneExecution.suspend
        def observe(execution, reason):
            print('HOME_REFUSAL=' + repr(sys.exception()), flush=True)
            return suspend(execution, reason)
        with patch.object(SceneExecution, 'suspend', observe):
            async with app.router.lifespan_context(app):
                _, result = await self.send(app, body)
        self.assertEqual(result['data']['turn']['status'], 'completed', result)
        self.assertEqual(self.provider.calls, 0)
        self.turn = result['data']['turn']['id']
        self.scene_id = scene_id(SUBJECT, 'chat', self.turn).encode()
        self.capture = time.time_ns() // 1000000
        self.assertLess(self.capture, self.after)
        return adapter

    def reply(self):
        row = self.c.execute("SELECT * FROM messages WHERE turn_id=? AND role='silas'", (self.turn,)).fetchone()
        acceptance, _ = read_completion(self.c, self.turn)
        use = ContextRepository(self.c).use(self.scene_id)
        return dict(id=row['id'], version=row['version'], session=row['session_id'], turn=self.turn,
            role='silas', captured_at=self.capture, digest=digest(model_message(row)),
            acceptance=home_digest(acceptance), producer=dict(scene=self.scene_id, digest=digest(use)) if use else None)

    def check(self, ref, now):
        # Controlled trusted runtime clock only; no request supplies a time.
        with patch('time.time_ns', return_value=now * 1000000), immediate_transaction(self.c):
            check = SourceCheck(self.c, SUBJECT)
            result = check.check(ref)
        return check, result

    def timed(self, ref):
        self.check(ref, self.capture)
        before = [EvidenceVersionPin.of(RawEvidenceRepository(self.c).get_by_id(p.evidence_id)) for p in self.pins]
        with self.assertRaisesRegex(ValueError, 'restricted'):
            self.check(ref, self.after)
        self.assertEqual(before, self.pins)
        self.assertEqual([EvidenceVersionPin.of(RawEvidenceRepository(self.c).get_by_id(p.evidence_id))
                          for p in self.pins], before)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_evidence_source_lineage').fetchone()[0], len(self.pins))

    async def test_t1_exact_mori_pin_after_future_registration(self):
        await self.accepted(future=True)
        self.timed(ContextRepository(self.c).call(self.scene_id, 'g0')['refs'][0])

    async def test_t1_context_producing_chain_time(self):
        await self.accepted(future=True)
        self.timed(self.reply())

    async def test_t1_legacy_producing_chain_time(self):
        await self.accepted(context=False, future=True)
        self.timed(self.reply())

    async def test_t2_legacy_manifest_has_children(self):
        await self.accepted(context=False, multi=True)
        check, (_, height) = self.check(self.reply(), self.capture)
        print('T2_LEGACY=' + json.dumps(dict(stats=check.value(), height=height)), flush=True)
        self.assertEqual(height, 1)
        self.assertEqual(check.nodes, 3)
        self.assertEqual(check.edges, 3)
