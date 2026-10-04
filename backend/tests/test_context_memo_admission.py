"""Transaction-local admission only; real migrated Home, unchanged limits."""
import unittest

from app.db.connection import immediate_transaction
from app.whole_mind.recent_disclosure import DisclosureRepository
from tests import test_scene_dispatch as fixture


class MemoAdmissionTests(unittest.TestCase):
    setUp = fixture.SceneDispatchTests.setUp

    def test_nested_callback_admission_never_exceeds_128(self):
        repo = DisclosureRepository(self.c)
        with immediate_transaction(self.c), repo.input_reads():
            for n in range(127):
                repo._read_once(('completion', n), lambda n=n: n)
            def parent():
                return repo._read_once(('evidence', 'child'), lambda: 'child')
            repo._read_once(('producer', 'parent'), parent)
            print('NESTED_CAPACITY=' + str(len(repo._reads)), flush=True)
            self.assertLessEqual(len(repo._reads), 128)
            self.assertEqual(repo._read_once(('producer', 'parent'), lambda: self.fail('lost parent')), 'child')

    def test_auxiliary_churn_does_not_flush_expensive_owner_preimages(self):
        repo = DisclosureRepository(self.c)
        with immediate_transaction(self.c), repo.input_reads():
            for n in range(45):
                repo._read_once(('producer', n), lambda n=n: n)
            for n in range(200):
                repo._read_once(('completion', n), lambda n=n: n)
                self.assertLessEqual(len(repo._reads), 128)
            for n in range(45):
                self.assertEqual(repo._read_once(('producer', n), lambda: self.fail('expensive preimage evicted')), n)

    def test_write_inside_nested_callback_cannot_admit_parent_prewrite_value(self):
        self.c.execute('CREATE TEMP TABLE memo_marker(value INTEGER)')
        self.c.execute('INSERT INTO memo_marker VALUES(1)')
        repo = DisclosureRepository(self.c)
        with immediate_transaction(self.c), repo.input_reads():
            def parent():
                value = self.c.execute('SELECT value FROM memo_marker').fetchone()[0]
                self.c.execute('UPDATE memo_marker SET value=2')
                repo._read_once(('evidence', 'child'), lambda: 2)
                return value
            self.assertEqual(repo._read_once(('producer', 'parent'), parent), 1)
            self.assertNotIn(('producer', 'parent'), repo._reads)
            self.assertEqual(repo._read_once(('producer', 'parent'), lambda: 2), 2)

    def test_all_expensive_full_rejects_auxiliary_admission_not_its_read(self):
        repo = DisclosureRepository(self.c)
        calls = []
        with immediate_transaction(self.c), repo.input_reads():
            for n in range(128):
                repo._read_once(('producer', n), lambda n=n: n)
            for _ in range(2):
                repo._read_once(('completion', 0), lambda: calls.append('read'))
            self.assertEqual(calls, ['read', 'read'])
            self.assertEqual(len(repo._reads), 128)
            self.assertNotIn(('completion', 0), repo._reads)
            repo._read_once(('producer', 0), lambda: self.fail('not retained'))
            repo._read_once(('producer', 128), lambda: 128)
            self.assertNotIn(('producer', 1), repo._reads)
            self.assertIn(('producer', 0), repo._reads)
            self.assertEqual(len(repo._reads), 128)


if __name__ == '__main__':
    unittest.main()
