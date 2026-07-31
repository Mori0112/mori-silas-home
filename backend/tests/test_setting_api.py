from __future__ import annotations

import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

from app.db.connection import connect_database, connect_existing_database
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID, SettingRepository
from app.main import create_app
from app.settings_contract import (
    SETTING_DEFINITIONS,
    SQLITE_MAX_INTEGER,
    SETTING_KEYS,
)
from tests.asgi import request


def error_code(response: dict) -> str:
    return response["error"]["code"]


class SettingApiTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.database_path = (
            Path(self.temporary_directory.name) / "home.sqlite3"
        )
        initialize_database(self.database_path)
        self.app = create_app(self.database_path)
        self.session_id = DEFAULT_SESSION_ID

    @property
    def list_path(self) -> str:
        return f"/api/sessions/{self.session_id}/settings"

    def update_path(self, key: str) -> str:
        return f"{self.list_path}/{key}"

    async def patch(
        self,
        key: str,
        value: object,
        expected_version: object = 0,
    ) -> tuple[int, dict]:
        return await request(
            self.app,
            "PATCH",
            self.update_path(key),
            {
                "value": value,
                "expected_version": expected_version,
            },
        )

    def row_count(self) -> int:
        connection = connect_database(self.database_path)
        try:
            return connection.execute(
                "SELECT COUNT(*) FROM session_settings"
            ).fetchone()[0]
        finally:
            connection.close()

    async def test_get_returns_all_defaults_in_fixed_order_without_writing(
        self,
    ) -> None:
        status, response = await request(self.app, "GET", self.list_path)

        self.assertEqual(status, 200)
        items = response["data"]["items"]
        self.assertEqual(tuple(item["key"] for item in items), SETTING_KEYS)
        self.assertEqual(
            [item["value"] for item in items],
            ["", "default", "", False, "在家", "在家", ""],
        )
        for item in items:
            self.assertEqual(item["version"], 0)
            self.assertIsNone(item["updated_at_ms"])
            self.assertFalse(item["persisted"])
        self.assertEqual(self.row_count(), 0)

    async def test_patch_accepts_every_whitelisted_key_and_value(self) -> None:
        values = {
            "remark": ("  沈砚  ", "沈砚"),
            "backgroundId": ("paper", "paper"),
            "nudgeSuffix": ("  碰了碰你  ", "碰了碰你"),
            "muted": (True, True),
            "aiStatus": ("看书", "看书"),
            "userStatus": ("自定义", "自定义"),
            "userCustomStatus": ("  很开心  ", "很开心"),
        }

        for key, (submitted, expected) in values.items():
            with self.subTest(key=key):
                status, response = await self.patch(key, submitted)
                self.assertEqual(status, 200)
                self.assertTrue(response["data"]["changed"])
                setting = response["data"]["setting"]
                self.assertEqual(setting["key"], key)
                self.assertEqual(setting["value"], expected)
                self.assertEqual(setting["version"], 1)
                self.assertIsInstance(setting["updated_at_ms"], int)
                self.assertTrue(setting["persisted"])

    async def test_every_enum_and_string_boundary_is_accepted(self) -> None:
        values_by_key = {
            "remark": ("", "x" * 64, "中文 emoji 👨‍👩‍👧‍👦"),
            "backgroundId": SETTING_DEFINITIONS[1].allowed_values,
            "nudgeSuffix": ("", "x" * 64, "拍了拍你 🙂"),
            "muted": (False, True),
            "aiStatus": SETTING_DEFINITIONS[4].allowed_values,
            "userStatus": SETTING_DEFINITIONS[5].allowed_values,
            "userCustomStatus": ("", "x" * 64, "摸鱼中 🙂"),
        }

        for key, values in values_by_key.items():
            expected_version = 0
            current_value = next(
                definition.default
                for definition in SETTING_DEFINITIONS
                if definition.key == key
            )
            for value in values or ():
                with self.subTest(key=key, value=value):
                    status, response = await self.patch(
                        key,
                        value,
                        expected_version,
                    )
                    self.assertEqual(status, 200)
                    changed = value != current_value
                    self.assertEqual(response["data"]["changed"], changed)
                    if changed:
                        expected_version += 1
                        current_value = value
                    self.assertEqual(
                        response["data"]["setting"]["version"],
                        expected_version,
                    )
                    self.assertEqual(
                        response["data"]["setting"]["value"],
                        value,
                    )

    async def test_unknown_and_explicitly_excluded_keys_return_400(self) -> None:
        for key in (
            "unknown",
            "customBackground",
            "backgroundAttachmentId",
        ):
            with self.subTest(key=key):
                status, response = await self.patch(key, "private")
                self.assertEqual(status, 400)
                self.assertEqual(
                    error_code(response),
                    "SETTING_KEY_NOT_SUPPORTED",
                )
                self.assertNotIn("private", str(response))

    async def test_custom_background_id_is_an_invalid_value(self) -> None:
        status, response = await self.patch("backgroundId", "custom")

        self.assertEqual(status, 422)
        self.assertEqual(error_code(response), "INVALID_SETTING_VALUE")
        self.assertNotIn("custom", str(response))

    async def test_request_shape_and_strict_types_return_validation_error(
        self,
    ) -> None:
        cases = (
            b"{not-json",
            {"value": "x", "expected_version": 0, "extra": "private"},
            {"value": 1, "expected_version": 0},
            {"value": [], "expected_version": 0},
            {"value": {}, "expected_version": 0},
            {"value": "false", "expected_version": 0},
            {"value": "true", "expected_version": False},
            {"value": "true", "expected_version": "0"},
            {"value": "true", "expected_version": -1},
            {
                "value": "true",
                "expected_version": SQLITE_MAX_INTEGER + 1,
            },
        )
        for body in cases:
            with self.subTest(body_type=type(body).__name__):
                status, response = await request(
                    self.app,
                    "PATCH",
                    self.update_path("muted"),
                    body,
                )
                self.assertEqual(status, 422)
                self.assertEqual(error_code(response), "VALIDATION_ERROR")
                self.assertNotIn("private", str(response))

    async def test_semantically_invalid_values_return_invalid_setting_value(
        self,
    ) -> None:
        cases = (
            ("remark", "x" * 65),
            ("remark", "private\nvalue"),
            ("nudgeSuffix", "private\x00value"),
            ("backgroundId", "unknown-background"),
            ("aiStatus", "unknown-status"),
            ("userStatus", "unknown-status"),
        )
        for key, value in cases:
            with self.subTest(key=key):
                status, response = await self.patch(key, value)
                self.assertEqual(status, 422)
                self.assertEqual(
                    error_code(response),
                    "INVALID_SETTING_VALUE",
                )
                self.assertNotIn(value, str(response))

    async def test_unicode_line_separators_return_private_invalid_value(
        self,
    ) -> None:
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
                status, response = await self.patch(key, invalid_value)
                self.assertEqual(status, 422)
                self.assertEqual(
                    error_code(response),
                    "INVALID_SETTING_VALUE",
                )
                self.assertNotIn(invalid_value, str(response))
                self.assertEqual(self.row_count(), 0)

                saved_status, saved_response = await self.patch(
                    key,
                    saved_value,
                )
                self.assertEqual(saved_status, 200)
                saved_setting = saved_response["data"]["setting"]

                status, response = await self.patch(key, invalid_value, 1)
                self.assertEqual(status, 422)
                self.assertEqual(
                    error_code(response),
                    "INVALID_SETTING_VALUE",
                )
                self.assertNotIn(invalid_value, str(response))

                connection = connect_database(self.database_path)
                try:
                    stored = SettingRepository(connection).get(
                        self.session_id,
                        key,
                    )
                    self.assertEqual(stored.value, saved_setting["value"])
                    self.assertEqual(stored.version, saved_setting["version"])
                    self.assertEqual(
                        stored.updated_at_ms,
                        saved_setting["updated_at_ms"],
                    )
                    connection.execute(
                        """
                        DELETE FROM session_settings
                        WHERE session_id = ? AND key = ?
                        """,
                        (self.session_id, key),
                    )
                finally:
                    connection.close()
        self.assertEqual(self.row_count(), 0)

    async def test_same_value_retry_succeeds_even_with_stale_version(self) -> None:
        first_status, first = await self.patch("remark", "沈砚", 0)
        second_status, second = await self.patch("remark", "  沈砚  ", 0)

        self.assertEqual(first_status, 200)
        self.assertEqual(second_status, 200)
        self.assertTrue(first["data"]["changed"])
        self.assertFalse(second["data"]["changed"])
        self.assertEqual(second["data"]["setting"]["version"], 1)
        self.assertEqual(
            second["data"]["setting"]["updated_at_ms"],
            first["data"]["setting"]["updated_at_ms"],
        )

    async def test_different_value_with_stale_version_returns_private_conflict(
        self,
    ) -> None:
        await self.patch("remark", "original-private", 0)
        status, response = await self.patch(
            "remark",
            "changed-private",
            0,
        )

        self.assertEqual(status, 409)
        self.assertEqual(error_code(response), "SETTING_VERSION_CONFLICT")
        self.assertNotIn("original-private", str(response))
        self.assertNotIn("changed-private", str(response))

        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        self.assertEqual(
            SettingRepository(connection)
            .get(self.session_id, "remark")
            .value,
            "original-private",
        )

    async def test_missing_and_archived_sessions_return_404(self) -> None:
        missing_id = str(uuid.uuid4())
        for method, path, body in (
            ("GET", f"/api/sessions/{missing_id}/settings", None),
            (
                "PATCH",
                f"/api/sessions/{missing_id}/settings/remark",
                {"value": "x", "expected_version": 0},
            ),
        ):
            with self.subTest(method=method):
                status, response = await request(
                    self.app,
                    method,
                    path,
                    body,
                )
                self.assertEqual(status, 404)
                self.assertEqual(error_code(response), "SESSION_NOT_FOUND")

        connection = connect_database(self.database_path)
        connection.execute(
            "UPDATE sessions SET archived_at_ms = 1 WHERE id = ?",
            (self.session_id,),
        )
        connection.close()
        status, response = await request(self.app, "GET", self.list_path)
        self.assertEqual(status, 404)
        self.assertEqual(error_code(response), "SESSION_NOT_FOUND")

    async def test_corrupt_stored_value_returns_private_503(self) -> None:
        connection = connect_database(self.database_path)
        connection.execute(
            """
            INSERT INTO session_settings (
                session_id, key, value_json, version, updated_at_ms
            ) VALUES (?, 'remark', 'private-broken-json', 1, 1)
            """,
            (self.session_id,),
        )
        connection.close()

        for method, path, body in (
            ("GET", self.list_path, None),
            (
                "PATCH",
                self.update_path("remark"),
                {"value": "new-private-value", "expected_version": 1},
            ),
        ):
            with self.subTest(method=method):
                status, response = await request(
                    self.app,
                    method,
                    path,
                    body,
                )
                self.assertEqual(status, 503)
                self.assertEqual(
                    error_code(response),
                    "DATASTORE_UNAVAILABLE",
                )
                serialized = str(response)
                self.assertNotIn("private-broken-json", serialized)
                self.assertNotIn("new-private-value", serialized)

    async def test_sqlite_errors_return_private_503(self) -> None:
        with mock.patch(
            "app.api.routes.SettingRepository.list_for_session",
            side_effect=sqlite3.OperationalError(
                "private SQL and database path"
            ),
        ):
            status, response = await request(
                self.app,
                "GET",
                self.list_path,
            )

        self.assertEqual(status, 503)
        self.assertEqual(error_code(response), "DATASTORE_UNAVAILABLE")
        self.assertNotIn("private SQL", str(response))

    async def test_request_connection_closes_after_success_and_error(
        self,
    ) -> None:
        for side_effect, expected_status in (
            (None, 200),
            (
                sqlite3.OperationalError("private database failure"),
                503,
            ),
        ):
            with self.subTest(expected_status=expected_status):
                real_connection = connect_existing_database(
                    self.database_path,
                    check_same_thread=False,
                )

                class TrackedConnection:
                    def __init__(self) -> None:
                        self.closed = False

                    def __getattr__(self, name: str):
                        return getattr(real_connection, name)

                    def close(self) -> None:
                        self.closed = True
                        real_connection.close()

                tracked = TrackedConnection()
                connection_patch = mock.patch(
                    "app.api.database.connect_existing_database",
                    return_value=tracked,
                )
                repository_patch = mock.patch(
                    "app.api.routes.SettingRepository.list_for_session",
                    side_effect=side_effect,
                )
                with connection_patch, repository_patch:
                    status, _ = await request(
                        self.app,
                        "GET",
                        self.list_path,
                    )

                self.assertEqual(status, expected_status)
                self.assertTrue(tracked.closed)


if __name__ == "__main__":
    unittest.main()
