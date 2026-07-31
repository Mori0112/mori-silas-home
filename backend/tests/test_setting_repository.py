from __future__ import annotations

import sqlite3
import tempfile
import threading
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.db.connection import connect_database, connect_existing_database
from app.db.migrator import initialize_database
from app.db.repositories import (
    DEFAULT_SESSION_ID,
    SettingRepository,
    SettingVersionConflictError,
)
from app.settings_contract import (
    SETTING_KEYS,
    InvalidSettingValueError,
    InvalidStoredSettingError,
)


class SettingRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.database_path = (
            Path(self.temporary_directory.name) / "home.sqlite3"
        )
        initialize_database(self.database_path)
        self.connection = connect_database(self.database_path)
        self.addCleanup(self.connection.close)
        self.repository = SettingRepository(self.connection)
        self.session_id = DEFAULT_SESSION_ID

    def setting_row_count(self) -> int:
        return self.connection.execute(
            "SELECT COUNT(*) FROM session_settings"
        ).fetchone()[0]

    def test_defaults_are_returned_in_order_without_creating_rows(self) -> None:
        records = self.repository.list_for_session(self.session_id)

        self.assertEqual(tuple(record.key for record in records), SETTING_KEYS)
        self.assertEqual(
            [record.value for record in records],
            ["", "default", "", False, "在家", "在家", ""],
        )
        for record in records:
            self.assertEqual(record.version, 0)
            self.assertIsNone(record.updated_at_ms)
            self.assertFalse(record.persisted)
        self.assertEqual(self.setting_row_count(), 0)

    def test_all_whitelisted_settings_round_trip_valid_values(self) -> None:
        values = {
            "remark": ("  沈砚 👨‍👩‍👧‍👦  ", "沈砚 👨‍👩‍👧‍👦"),
            "backgroundId": ("linen", "linen"),
            "nudgeSuffix": ("  碰了碰你  ", "碰了碰你"),
            "muted": (True, True),
            "aiStatus": ("想你", "想你"),
            "userStatus": ("自定义", "自定义"),
            "userCustomStatus": ("  开心  ", "开心"),
        }

        for index, (key, (submitted, expected)) in enumerate(
            values.items(),
            start=1,
        ):
            with self.subTest(key=key):
                result = self.repository.update(
                    self.session_id,
                    key,
                    submitted,
                    expected_version=0,
                    updated_at_ms=index,
                )
                self.assertTrue(result.changed)
                self.assertEqual(result.setting.value, expected)
                self.assertEqual(result.setting.version, 1)
                self.assertEqual(result.setting.updated_at_ms, index)
                self.assertTrue(result.setting.persisted)
                self.assertEqual(
                    self.repository.get(self.session_id, key),
                    result.setting,
                )

        self.assertEqual(self.setting_row_count(), len(SETTING_KEYS))

    def test_versions_advance_only_for_effective_changes(self) -> None:
        first = self.repository.update(
            self.session_id,
            "remark",
            "  初始  ",
            expected_version=0,
            updated_at_ms=100,
        )
        replay = self.repository.update(
            self.session_id,
            "remark",
            "初始",
            expected_version=0,
            updated_at_ms=200,
        )
        changed = self.repository.update(
            self.session_id,
            "remark",
            "后来",
            expected_version=1,
            updated_at_ms=200,
        )

        self.assertEqual(first.setting.version, 1)
        self.assertFalse(replay.changed)
        self.assertEqual(replay.setting.version, 1)
        self.assertEqual(replay.setting.updated_at_ms, 100)
        self.assertTrue(changed.changed)
        self.assertEqual(changed.setting.version, 2)
        self.assertEqual(changed.setting.updated_at_ms, 200)

    def test_stale_version_with_different_value_conflicts(self) -> None:
        original = self.repository.update(
            self.session_id,
            "remark",
            "原值",
            expected_version=0,
            updated_at_ms=100,
        )

        with self.assertRaises(SettingVersionConflictError):
            self.repository.update(
                self.session_id,
                "remark",
                "私密新值",
                expected_version=0,
                updated_at_ms=200,
            )

        self.assertEqual(
            self.repository.get(self.session_id, "remark"),
            original.setting,
        )

    def test_sessions_are_isolated_and_foreign_key_is_enforced(self) -> None:
        other_session_id = str(uuid.uuid4())
        self.connection.execute(
            """
            INSERT INTO sessions (
                id, kind, title, created_at_ms, updated_at_ms
            ) VALUES (?, 'home', 'other', 1, 1)
            """,
            (other_session_id,),
        )
        self.repository.update(
            self.session_id,
            "remark",
            "Mori",
            expected_version=0,
            updated_at_ms=1,
        )
        self.repository.update(
            other_session_id,
            "remark",
            "Silas",
            expected_version=0,
            updated_at_ms=1,
        )

        self.assertEqual(
            self.repository.get(self.session_id, "remark").value,
            "Mori",
        )
        self.assertEqual(
            self.repository.get(other_session_id, "remark").value,
            "Silas",
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.repository.update(
                str(uuid.uuid4()),
                "remark",
                "orphan",
                expected_version=0,
            )

        self.connection.execute(
            "DELETE FROM sessions WHERE id = ?",
            (other_session_id,),
        )
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM session_settings WHERE session_id = ?",
                (other_session_id,),
            ).fetchone()[0],
            0,
        )

    def test_invalid_request_values_are_rejected_before_writing(self) -> None:
        cases = (
            ("muted", "true"),
            ("remark", "x\nprivate"),
            ("remark", "x" * 65),
            ("backgroundId", "custom"),
            ("aiStatus", "未知"),
        )
        for key, value in cases:
            with self.subTest(key=key, value_type=type(value).__name__):
                with self.assertRaises(InvalidSettingValueError):
                    self.repository.update(
                        self.session_id,
                        key,
                        value,
                        expected_version=0,
                    )
        self.assertEqual(self.setting_row_count(), 0)

    def test_unicode_line_separators_are_rejected_before_writing(self) -> None:
        cases = (
            ("remark", "saved remark", "private\u2028value", "U+2028"),
            (
                "nudgeSuffix",
                "saved suffix",
                "private\u2029value",
                "U+2029",
            ),
        )
        for key, saved_value, invalid_value, codepoint in cases:
            with self.subTest(key=key, codepoint=codepoint):
                with self.assertRaises(InvalidSettingValueError):
                    self.repository.update(
                        self.session_id,
                        key,
                        invalid_value,
                        expected_version=0,
                    )
                self.assertEqual(self.setting_row_count(), 0)

                saved = self.repository.update(
                    self.session_id,
                    key,
                    saved_value,
                    expected_version=0,
                    updated_at_ms=100,
                ).setting
                with self.assertRaises(InvalidSettingValueError):
                    self.repository.update(
                        self.session_id,
                        key,
                        invalid_value,
                        expected_version=1,
                        updated_at_ms=200,
                    )
                self.assertEqual(
                    self.repository.get(self.session_id, key),
                    saved,
                )
                self.connection.execute(
                    """
                    DELETE FROM session_settings
                    WHERE session_id = ? AND key = ?
                    """,
                    (self.session_id, key),
                )
        self.assertEqual(self.setting_row_count(), 0)

    def test_corrupt_json_type_enum_version_and_time_fail_closed(self) -> None:
        corrupt_values = (
            ("remark", "{broken", 1, 1),
            ("remark", '"  not-normalized  "', 1, 1),
            ("muted", '"false"', 1, 1),
            ("backgroundId", '"custom"', 1, 1),
            ("remark", '"valid"', "bad", 1),
            ("remark", '"valid"', 1, "bad"),
        )
        self.connection.execute("PRAGMA ignore_check_constraints = ON")
        for key, value_json, version, updated_at_ms in corrupt_values:
            with self.subTest(
                key=key,
                version_type=type(version).__name__,
                time_type=type(updated_at_ms).__name__,
            ):
                self.connection.execute("DELETE FROM session_settings")
                self.connection.execute(
                    """
                    INSERT INTO session_settings (
                        session_id, key, value_json, version, updated_at_ms
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        self.session_id,
                        key,
                        value_json,
                        version,
                        updated_at_ms,
                    ),
                )
                with self.assertRaises(InvalidStoredSettingError):
                    self.repository.get(self.session_id, key)
                with self.assertRaises(InvalidStoredSettingError):
                    self.repository.list_for_session(self.session_id)

    def test_two_different_concurrent_writes_have_one_winner_20_times(
        self,
    ) -> None:
        with ThreadPoolExecutor(max_workers=2) as executor:
            for iteration in range(20):
                self.connection.execute(
                    """
                    DELETE FROM session_settings
                    WHERE session_id = ? AND key = 'remark'
                    """,
                    (self.session_id,),
                )
                barrier = threading.Barrier(2)

                def write(value: str) -> str:
                    connection = connect_existing_database(
                        self.database_path,
                        timeout_seconds=2.0,
                    )
                    try:
                        barrier.wait()
                        try:
                            SettingRepository(connection).update(
                                self.session_id,
                                "remark",
                                value,
                                expected_version=0,
                            )
                        except SettingVersionConflictError:
                            return "conflict"
                        return "changed"
                    finally:
                        connection.close()

                results = [
                    future.result()
                    for future in (
                        executor.submit(write, f"左-{iteration}"),
                        executor.submit(write, f"右-{iteration}"),
                    )
                ]
                self.assertEqual(sorted(results), ["changed", "conflict"])
                stored = self.repository.get(self.session_id, "remark")
                self.assertEqual(stored.version, 1)
                self.assertIn(stored.value, {f"左-{iteration}", f"右-{iteration}"})


if __name__ == "__main__":
    unittest.main()
