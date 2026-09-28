"""SCN-R1: real Home projection conflicts, atomic rejection and encrypted restore.

Derived from the final review witness, reproduced before the SQL correction.
Only disposable databases; no PRAGMA weakening or trigger deletion.
"""
from __future__ import annotations
from contextlib import closing
from pathlib import Path
import hashlib
import shutil
import sqlite3
import subprocess
import unittest
import uuid
from dataclasses import replace

from app.db.connection import connect_existing_database
from app.db.migrator import MIGRATIONS_DIR, MigrationError, initialize_database, upgrade_database
from app.recovery.service import create_encrypted_backup, restore_encrypted_backup
from tests.recovery_test_support import configured_age_tools, create_clean_test_checkout, generate_pq_identity
from app.whole_mind.identity import SubjectId
from app.whole_mind.scene import CONTRACT, SceneError, canonical, digest, scene_id, transition
from app.whole_mind.scene_repository import SceneRepository
from app.whole_mind.scene_runtime import SceneComposition
from tests import test_scene_runtime as runtime_fixture
from tests import test_scene_dispatch as dispatch_fixture


def candidate_row(connection, original):
    """A distinct, reducer-valid claim, conflicting only with a projected key."""
    new_key = "scn-r1:" + str(uuid.uuid4())
    subject = SubjectId.from_database(original["subject"])
    identity = scene_id(subject, original["entry"], new_key).encode()
    args = {name: original[name] for name in (
        "entry", "work", "configuration", "capability", "home_turn",
        "home_attempt", "epoch", "lease_ms")}
    args.update(key=new_key, holder="scn-r1-probe-holder")
    if args["home_turn"] is None:
        args["work"] = "nonchat:" + new_key
    command = dict(contract=CONTRACT, scene=identity, subject=subject.to_database(),
                   action="claim", now=original["updated"] + 1, expected=0, args=args)
    state = transition(command, None)  # Actual unmodified production reducer.
    seq = connection.execute("SELECT COALESCE(MAX(seq),0)+1 FROM mind_scene_events").fetchone()[0]
    return (seq, identity, subject.to_database(), canonical(command), canonical(state),
            digest([seq, command, state]))


def capture(connection):
    return {table: [tuple(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY 1")]
            for table in ("mind_scene_events", "mind_scenes", "mind_scene_inputs")}


def assert_no_replace_loss(test, connection, original):
    test.assertIsNone(original["sealed"], "This witness isolates an unsealed Scene")
    test.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
    test.assertEqual(connection.execute("PRAGMA ignore_check_constraints").fetchone()[0], 0)
    test.assertEqual(connection.execute("PRAGMA recursive_triggers").fetchone()[0], 0,
                     "Actual runtime differs from the review witness; report it, do not change global configuration")
    test.assertEqual(connection.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0], 14)
    before = capture(connection)
    schema = [tuple(row) for row in connection.execute("SELECT type,name,sql FROM sqlite_schema ORDER BY type,name")]
    row = candidate_row(connection, original)
    connection.execute("SAVEPOINT scn_r1_probe")
    try:
        # Control: the ordinary insert must already reject this uniqueness clash.
        with test.assertRaises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO mind_scene_events VALUES(?,?,?,?,?,?)", row)
        test.assertEqual(capture(connection), before)
        caught = None
        try:
            # Test the OUTER event insert, not just direct REPLACE on mind_scenes.
            connection.execute("INSERT OR REPLACE INTO mind_scene_events VALUES(?,?,?,?,?,?)", row)
        except sqlite3.DatabaseError as error:
            caught = error
        # subTests retain multiple red observations before rolling back the probe.
        with test.subTest(assertion="outer REPLACE rejected"):
            test.assertIsInstance(caught, sqlite3.IntegrityError)
        with test.subTest(assertion="original Scene and events unchanged"):
            test.assertEqual(capture(connection), before)
        with test.subTest(assertion="schema and protections unchanged"):
            test.assertEqual([tuple(r) for r in connection.execute(
                "SELECT type,name,sql FROM sqlite_schema ORDER BY type,name")], schema)
        # Other outer spelling/policies must not leave an orphan candidate event.
        for prefix in ("REPLACE", "INSERT OR IGNORE", "INSERT OR FAIL"):
            with test.subTest(policy=prefix), test.assertRaises(sqlite3.IntegrityError):
                connection.execute(prefix + " INTO mind_scene_events VALUES(?,?,?,?,?,?)", row)
            test.assertEqual(capture(connection), before)
    finally:
        if connection.in_transaction:
            connection.execute("ROLLBACK TO scn_r1_probe")
            connection.execute("RELEASE scn_r1_probe")
    test.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
    test.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
    SceneRepository(connection).audit_recovery_state()


def restored_copy(test):
    root = Path(test.tmp.name)
    tools = configured_age_tools()
    test.assertIsNotNone(tools, "Pinned age is required for SCN-R1 restore verification")
    _, revision = create_clean_test_checkout(root)
    identity = root / "fixture-identity.txt"
    recipient = generate_pq_identity(tools.keygen, identity)
    artifact, receipt = root / "scene.age", root / "receipt.json"
    saved = create_encrypted_backup(source_database_path=test.path, encrypted_artifact_path=artifact,
        receipt_path=receipt, repository_revision=revision, age_tool=tools.verified,
        recipients=(recipient,), created_at_ms=1000)
    target = root / "restored.sqlite3"
    restored = restore_encrypted_backup(encrypted_artifact_path=artifact, receipt_path=receipt,
        identity_path=identity, target_database_path=target, repository_revision=revision,
        age_tool=tools.verified)
    test.assertEqual(saved.audit, restored.audit)
    return target


class SceneActiveProjectionReplaceReviewTests(unittest.TestCase):
    setUp = runtime_fixture.SceneRuntimeTests.setUp

    def test_outer_event_replace_cannot_evict_other_active_scene(self):
        permit = self.repo.claim(self.access)
        with self.assertRaises(SceneError):
            self.repo.claim(replace(self.access, key="other-normal", work="other-normal"))
        original = self.repo.read(permit.scene)
        self.assertEqual(original["status"], "preparing")
        assert_no_replace_loss(self, self.c, original)

    def test_active_projection_protection_survives_real_encrypted_restore(self):
        permit = self.repo.claim(self.access)
        original = self.repo.read(permit.scene)
        with closing(connect_existing_database(restored_copy(self))) as c:
            assert_no_replace_loss(self, c, original)

    def test_same_scene_upsert_and_second_connection_takeover_remain_legal(self):
        permit = self.repo.claim(self.access)
        self.now += 1
        self.repo.advance(self.access, permit, "renew", dict(lease_ms=100))
        # Exact same-id UPSERT stays legal even under an outer OR REPLACE.
        old = self.repo.read(permit.scene)
        command = dict(contract=CONTRACT, scene=old["id"], subject=old["subject"],
            action="renew", now=self.now, expected=old["version"], args=dict(lease_ms=100))
        state = transition(command, old)
        seq = self.c.execute("SELECT MAX(seq)+1 FROM mind_scene_events").fetchone()[0]
        self.c.execute("INSERT OR REPLACE INTO mind_scene_events VALUES(?,?,?,?,?,?)",
            (seq, old["id"], old["subject"], canonical(command), canonical(state), digest([seq, command, state])))
        self.assertEqual(self.repo.read(permit.scene), state)
        with closing(connect_existing_database(self.path)) as second:
            repo = SceneRepository(second, clock=lambda: self.now, lease_ms=100)
            other = replace(self.access, key="new-independent", work="nonchat:new-independent", holder="b")
            with self.assertRaises(SceneError): repo.claim(other)
            self.now += 101
            next_permit = repo.claim(other)  # Explicit expire event, not implicit replacement.
            self.assertEqual(self.repo.read(permit.scene)["status"], "suspended")
            repo.advance(other, next_permit, "suspend", dict(reason="done-preparing"))
            resumed = self.repo.claim(replace(self.access, holder="c"), assessment="prepare")
            self.assertEqual(resumed.scene, permit.scene)
            self.assertGreater(resumed.fence, permit.fence)
        self.assertEqual(self.repo.audit_recovery_state()[1], 2)

    def test_unreleased_0013_old_checksum_is_rejected_without_relabeling(self):
        repo = Path(__file__).resolve().parents[2]
        old = subprocess.run(["git", "-C", str(repo), "show",
            "57f843a0555288647dda1673c6223f9266113626:backend/app/db/migrations/0013_scene_runtime.sql"],
            check=True, capture_output=True).stdout
        self.assertEqual(hashlib.sha256(old).hexdigest(),
            "61432ffc0ad7b9c88c86b72688385e11aa647b79512dfec62a4d5042b9457d6a")
        current = (MIGRATIONS_DIR / "0013_scene_runtime.sql").read_bytes()
        self.assertNotEqual(old, current)
        self.assertNotIn(b"\r", current)
        root = Path(self.tmp.name)
        old_migrations = root / "old-migrations"
        shutil.copytree(MIGRATIONS_DIR, old_migrations)
        (old_migrations / "0013_scene_runtime.sql").write_bytes(old)
        path = root / "disposable-old-0013.sqlite3"
        initialize_database(path, migrations_dir=old_migrations)
        with closing(connect_existing_database(path)) as c:
            before = [tuple(r) for r in c.execute("SELECT * FROM schema_migrations ORDER BY version")]
            schema = [tuple(r) for r in c.execute("SELECT type,name,sql FROM sqlite_schema ORDER BY type,name")]
        with self.assertRaisesRegex(MigrationError, "Checksum mismatch.*0013"):
            upgrade_database(path)
        with closing(connect_existing_database(path)) as c:
            self.assertEqual([tuple(r) for r in c.execute("SELECT * FROM schema_migrations ORDER BY version")], before)
            self.assertEqual([tuple(r) for r in c.execute("SELECT type,name,sql FROM sqlite_schema ORDER BY type,name")], schema)
        self.assertEqual(upgrade_database(path, migrations_dir=old_migrations).applied_versions, ())
        for source in sorted(MIGRATIONS_DIR.glob("*.sql")):
            if int(source.name[:4]) > 12: continue
            relative = "backend/app/db/migrations/" + source.name
            baseline = subprocess.run(["git", "-C", str(repo), "show",
                "7e3fb938390e341cd52008198b61016487b33d71:" + relative],
                check=True, capture_output=True).stdout
            committed = subprocess.run(["git", "-C", str(repo), "show", "HEAD:" + relative],
                check=True, capture_output=True).stdout
            self.assertEqual(committed, baseline, source.name)
            # Old migrations retain their existing checkout filters, not 0013's LF rule.
            checkout = subprocess.run(["git", "-C", str(repo), "cat-file", "--filters", "HEAD:" + relative],
                check=True, capture_output=True).stdout
            self.assertEqual(source.read_bytes(), checkout, source.name)


class SceneHomeProjectionReplaceReviewTests(unittest.IsolatedAsyncioTestCase):
    setUp = dispatch_fixture.SceneDispatchTests.setUp
    app = dispatch_fixture.SceneDispatchTests.app
    body = dispatch_fixture.SceneDispatchTests.body
    send = dispatch_fixture.SceneDispatchTests.send
    states = dispatch_fixture.SceneDispatchTests.states

    async def suspended_home(self):
        def fail_before_seal(phase):
            if phase == "claimed":
                raise RuntimeError("SCN-R1 controlled preparation failure")
        app = self.app(scene=SceneComposition(enabled=True, phase_hook=fail_before_seal))
        async with app.router.lifespan_context(app):
            _, reply = await self.send(app, self.body())
        self.assertEqual(reply["data"]["turn"]["status"], "failed", reply)
        original = self.states()[0]
        self.assertEqual(original["status"], "suspended")
        self.assertIsNotNone(original["home_turn"])
        SceneRepository(self.c).audit_recovery_state()  # Actual Home/A2/Budget readback.
        return original

    async def test_outer_event_replace_cannot_remove_same_home_binding(self):
        original = await self.suspended_home()
        assert_no_replace_loss(self, self.c, original)

    async def test_home_binding_protection_survives_real_encrypted_restore(self):
        original = await self.suspended_home()
        with closing(connect_existing_database(restored_copy(self))) as c:
            assert_no_replace_loss(self, c, original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
