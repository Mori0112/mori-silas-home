"""Forward migration and real encrypted restore, with closed owner inventory."""
from contextlib import closing
from pathlib import Path
import hashlib
import shutil
import subprocess
import tempfile
import unittest

from app.db.connection import connect_existing_database
from app.db.migrator import MIGRATIONS_DIR, MigrationError, initialize_database, upgrade_database
from app.recovery.audit import audit_database
from app.recovery.service import create_encrypted_backup, restore_encrypted_backup
from app.whole_mind.budget import BudgetError, MAX_DEPTH, MAX_POOLS
from app.whole_mind.budget_dispatch import BudgetComposition, ControlledFixedAdapter
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.budget_restore import restore_boundary_path, read_restore_boundary
from tests.budget_test_support import Driver
from tests.recovery_test_support import configured_age_tools, create_clean_test_checkout, generate_pq_identity
from tests.test_budget_dispatch import policy


class BudgetRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); self.path = self.root / "home.sqlite3"

    def test_0011_forward_idempotent_lf_checkout_checksum_and_negative(self):
        old = self.root / "old"; old.mkdir()
        for source in MIGRATIONS_DIR.glob("*.sql"):
            if int(source.name[:4]) <= 11:
                shutil.copy2(source, old / source.name)
        self.assertEqual(initialize_database(self.path, migrations_dir=old).current_version,11)
        self.assertEqual(upgrade_database(self.path).applied_versions,(12,13, 14, 15, 16, 17, 18))
        self.assertEqual(upgrade_database(self.path).applied_versions,())
        source=MIGRATIONS_DIR / "0012_budget_runtime.sql"
        self.assertNotIn(b"\r",source.read_bytes())
        repo=Path(__file__).resolve().parents[2]
        blob=subprocess.run(("git","-C",str(repo),"show","HEAD:backend/app/db/migrations/0012_budget_runtime.sql"),
                            check=True,capture_output=True).stdout
        self.assertEqual(blob,source.read_bytes())
        checkout=self.root/"new-checkout"; checkout.mkdir()
        subprocess.run(("git","-C",str(repo),"-c","core.autocrlf=true","checkout-index",
                        "--prefix="+checkout.as_posix()+"/","--",
                        "backend/app/db/migrations/0012_budget_runtime.sql"),check=True,capture_output=True)
        self.assertEqual((checkout/"backend/app/db/migrations/0012_budget_runtime.sql").read_bytes(),blob)
        with closing(connect_existing_database(self.path)) as c:
            self.assertEqual(c.execute("SELECT checksum FROM schema_migrations WHERE version=12").fetchone()[0],
                             hashlib.sha256(blob).hexdigest())
        changed=self.root/"changed"; shutil.copytree(MIGRATIONS_DIR,changed)
        target=changed/source.name
        target.write_bytes(target.read_bytes()+b"\n-- changed fixture\n")
        with self.assertRaises(MigrationError):
            upgrade_database(self.path,migrations_dir=changed)

    def test_maximum_shape_real_encrypted_restore_quarantine_and_legitimate_recovery(self):
        tools=configured_age_tools()
        if tools is None:
            self.skipTest("Pinned age tool required")
        _,revision=create_clean_test_checkout(self.root)
        initialize_database(self.path)
        with closing(connect_existing_database(self.path)) as c:
            d=Driver(c); d.start()
            chain=d.admit("root",background=True)
            for depth in range(1,MAX_DEPTH):
                chain=d.admit("child-"+str(depth),parent=chain["id"],background=True)
            r=d.handoff(d.reserve(chain))
            self.assertEqual(len(r["pools"]),MAX_POOLS)
            d.do("unknown",reservation=r["id"],expected_version=r["version"],
                 reason="lost-return",floor=[1,100,0],evidence="partial")
            counts=BudgetRepository(c).audit_recovery_state()
        identity=self.root/"test-identity.txt"
        recipient=generate_pq_identity(tools.keygen,identity)
        artifact=self.root/"backup.age"; receipt=self.root/"receipt.json"
        saved=create_encrypted_backup(source_database_path=self.path,encrypted_artifact_path=artifact,
            receipt_path=receipt,repository_revision=revision,age_tool=tools.verified,
            recipients=(recipient,),created_at_ms=1000)
        restored_path=self.root/"restored.sqlite3"
        result=restore_encrypted_backup(encrypted_artifact_path=artifact,receipt_path=receipt,
            identity_path=identity,target_database_path=restored_path,repository_revision=revision,age_tool=tools.verified)
        self.assertEqual(saved.audit,result.audit)
        self.assertEqual(result.audit.counts["whole_mind_budget_events"],counts[0])
        self.assertEqual(result.audit.counts["whole_mind_budget_projections"],counts[1])
        self.assertTrue(restore_boundary_path(restored_path).is_file())
        with closing(connect_existing_database(restored_path)) as c:
            for _ in range(2):
                composition=BudgetComposition(policy(),ControlledFixedAdapter(),lambda p:True,enabled=True)
                composition.startup(c)
                control=BudgetRepository(c).read("control")
                self.assertTrue(control["quarantined"])
            d=Driver(c); d.control=control
            with self.assertRaises(BudgetError):
                d.reserve(chain,"escape-after-restore")
            # This controlled fixture has no post-backup spending. Only a new
            # trusted assertion may clear the gap; it does not erase unknown.
            d.do("reconcile_restore",epoch=control["epoch"],backup=read_restore_boundary(restored_path),
                 proof="fixture-no-post-snapshot-spend",conclusion="verified_no_post_snapshot_spend")
            self.assertEqual(BudgetRepository(c).read("home:1")["held"],[1,100,100])
            self.assertFalse(BudgetRepository(c).read("control")["quarantined"])
            # Settlement/replay remains independent of live quota.
            restored_r=BudgetRepository(c).read(r["id"])
            d.settle(restored_r)
            self.assertEqual(BudgetRepository(c).read("home:1")["used"],[1,100,20])
            composition=BudgetComposition(policy(),ControlledFixedAdapter(),lambda p:True,enabled=True)
            composition.startup(c)
            self.assertFalse(BudgetRepository(c).read("control")["quarantined"])
            BudgetRepository(c).audit_recovery_state()
        audit_database(restored_path,repository_revision=revision)
