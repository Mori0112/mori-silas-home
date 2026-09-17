from __future__ import annotations

import hashlib
import stat
import struct
import tempfile
import unittest
import uuid
import warnings
import zipfile
from pathlib import Path
from unittest.mock import patch

from app.recovery.archive import (
    RecoveryArchiveError,
    create_recovery_envelope,
    extract_recovery_envelope,
)
from app.recovery.audit import audit_database
from app.recovery.contracts import PrivateRecoveryManifest
from recovery_test_support import (
    REPOSITORY_REVISION,
    create_authoritative_recovery_database,
    create_clean_test_checkout,
)


class RecoveryArchiveTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.database = self.root / "source.sqlite3"
        create_authoritative_recovery_database(self.database)
        _, self.revision_evidence = create_clean_test_checkout(self.root)
        audit = audit_database(
            self.database, repository_revision=self.revision_evidence
        )
        raw = self.database.read_bytes()
        self.manifest = PrivateRecoveryManifest.create(
            backup_id=str(uuid.uuid4()),
            created_at_ms=123,
            repository_revision=REPOSITORY_REVISION,
            database_size_bytes=len(raw),
            database_sha256=hashlib.sha256(raw).hexdigest(),
            migrations=audit.migrations,
            recovery_counts=audit.counts,
        )

    def test_exact_envelope_round_trip(self) -> None:
        envelope = self.root / "envelope.zip"
        create_recovery_envelope(
            database_path=self.database,
            manifest=self.manifest,
            output_path=envelope,
        )
        extracted = extract_recovery_envelope(
            envelope_path=envelope,
            destination_directory=self.root / "extracted",
        )
        self.assertEqual(extracted.manifest, self.manifest)
        self.assertEqual(extracted.database_path.read_bytes(), self.database.read_bytes())

    def test_rejects_extra_traversal_absolute_drive_and_nul_names(self) -> None:
        unsafe_names = (
            "extra",
            "../home.sqlite3",
            "/home.sqlite3",
            "C:home.sqlite3",
            "bad\x00name",
            "..\\home.sqlite3",
            "\\\\server\\manifest.json",
            "MANIFEST.JSON",
            "HOME.SQLITE3",
            "ｍanifest.json",
            "manifeśt.json",
            "manifes\u0301t.json",
            "manifest.json/../home.sqlite3",
        )
        for index, name in enumerate(unsafe_names):
            with self.subTest(name=name):
                envelope = self.root / f"unsafe-{index}.zip"
                with zipfile.ZipFile(envelope, "w") as archive:
                    archive.writestr("manifest.json", self.manifest.to_bytes())
                    archive.writestr("home.sqlite3", self.database.read_bytes())
                    try:
                        archive.writestr(name, b"bad")
                    except ValueError:
                        continue
                with self.assertRaises(RecoveryArchiveError):
                    extract_recovery_envelope(
                        envelope_path=envelope,
                        destination_directory=self.root / f"unsafe-out-{index}",
                    )

    def test_rejects_duplicate_symlink_compressed_and_tampered_members(self) -> None:
        cases: list[tuple[str, callable]] = []

        def duplicate(archive: zipfile.ZipFile) -> None:
            archive.writestr("manifest.json", self.manifest.to_bytes())
            archive.writestr("manifest.json", self.manifest.to_bytes())
            archive.writestr("home.sqlite3", self.database.read_bytes())

        def symlink(archive: zipfile.ZipFile) -> None:
            archive.writestr("manifest.json", self.manifest.to_bytes())
            info = zipfile.ZipInfo("home.sqlite3")
            info.create_system = 3
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(info, b"target")

        def compressed(archive: zipfile.ZipFile) -> None:
            archive.writestr("manifest.json", self.manifest.to_bytes())
            archive.writestr(
                "home.sqlite3",
                self.database.read_bytes(),
                compress_type=zipfile.ZIP_DEFLATED,
            )

        def tampered(archive: zipfile.ZipFile) -> None:
            archive.writestr("manifest.json", self.manifest.to_bytes())
            archive.writestr("home.sqlite3", b"not the declared database")

        cases.extend((
            ("duplicate", duplicate),
            ("symlink", symlink),
            ("compressed", compressed),
            ("tampered", tampered),
        ))
        for index, (name, build) in enumerate(cases):
            with self.subTest(name=name):
                envelope = self.root / f"hostile-{index}.zip"
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    with zipfile.ZipFile(envelope, "w", compression=zipfile.ZIP_STORED) as archive:
                        build(archive)
                output = self.root / f"hostile-out-{index}"
                with self.assertRaises(RecoveryArchiveError):
                    extract_recovery_envelope(
                        envelope_path=envelope,
                        destination_directory=output,
                    )
                self.assertFalse(output.exists())

    def test_rejects_explicit_unix_fifo_devices_and_socket(self) -> None:
        special_types = (
            stat.S_IFIFO,
            stat.S_IFBLK,
            stat.S_IFCHR,
            stat.S_IFSOCK,
        )
        for index, file_type in enumerate(special_types):
            with self.subTest(file_type=file_type):
                envelope = self.root / f"special-{index}.zip"
                with zipfile.ZipFile(envelope, "w") as archive:
                    archive.writestr("manifest.json", self.manifest.to_bytes())
                    info = zipfile.ZipInfo("home.sqlite3")
                    info.create_system = 3
                    info.external_attr = (file_type | 0o600) << 16
                    archive.writestr(info, self.database.read_bytes())
                with self.assertRaises(RecoveryArchiveError):
                    extract_recovery_envelope(
                        envelope_path=envelope,
                        destination_directory=self.root / f"special-out-{index}",
                    )

    def test_inventory_rejects_oversized_manifest_and_total_size_overflow(self) -> None:
        envelope = self.root / "bounded.zip"
        with zipfile.ZipFile(envelope, "w") as archive:
            archive.writestr("manifest.json", self.manifest.to_bytes())
            archive.writestr("home.sqlite3", self.database.read_bytes())
        with patch("app.recovery.archive.MAX_PRIVATE_MANIFEST_BYTES", 8):
            with self.assertRaises(RecoveryArchiveError):
                extract_recovery_envelope(
                    envelope_path=envelope,
                    destination_directory=self.root / "manifest-oversized",
                )
        with patch("app.recovery.archive.MAX_TOTAL_UNCOMPRESSED_BYTES", 8):
            with self.assertRaises(RecoveryArchiveError):
                extract_recovery_envelope(
                    envelope_path=envelope,
                    destination_directory=self.root / "total-oversized",
                )

    def test_inventory_preflight_rejects_excess_entries_before_zipfile(self) -> None:
        envelope = self.root / "too-many.zip"
        with zipfile.ZipFile(envelope, "w") as archive:
            archive.writestr("manifest.json", self.manifest.to_bytes())
            archive.writestr("home.sqlite3", self.database.read_bytes())
            archive.writestr("extra", b"x")
        with patch("app.recovery.archive.zipfile.ZipFile") as zip_parser:
            with self.assertRaises(RecoveryArchiveError):
                extract_recovery_envelope(
                    envelope_path=envelope,
                    destination_directory=self.root / "too-many-output",
                )
            zip_parser.assert_not_called()

    def test_inventory_preflight_rejects_oversized_directory_before_zipfile(self) -> None:
        envelope = self.root / "oversized-central.zip"
        create_recovery_envelope(
            database_path=self.database,
            manifest=self.manifest,
            output_path=envelope,
        )
        raw = bytearray(envelope.read_bytes())
        eocd = raw.rfind(b"PK\x05\x06")
        struct.pack_into("<I", raw, eocd + 12, 4_097)
        envelope.write_bytes(raw)
        with patch("app.recovery.archive.zipfile.ZipFile") as zip_parser:
            with self.assertRaises(RecoveryArchiveError):
                extract_recovery_envelope(
                    envelope_path=envelope,
                    destination_directory=self.root / "oversized-central-output",
                )
            zip_parser.assert_not_called()

    def test_zip64_inventory_metadata_for_exact_envelope_is_supported(self) -> None:
        envelope = self.root / "zip64.zip"
        create_recovery_envelope(
            database_path=self.database,
            manifest=self.manifest,
            output_path=envelope,
        )
        raw = envelope.read_bytes()
        eocd = raw.rfind(b"PK\x05\x06")
        fields = struct.unpack_from("<4s4H2IH", raw, eocd)
        central_size = fields[5]
        central_offset = fields[6]
        zip64 = struct.pack(
            "<4sQ2H2I4Q",
            b"PK\x06\x06", 44, 45, 45, 0, 0, 2, 2,
            central_size, central_offset,
        )
        locator = struct.pack("<4sIQI", b"PK\x06\x07", 0, eocd, 1)
        sentinel = struct.pack(
            "<4s4H2IH",
            b"PK\x05\x06", 0, 0, 0xFFFF, 0xFFFF,
            0xFFFFFFFF, 0xFFFFFFFF, 0,
        )
        envelope.write_bytes(raw[:eocd] + zip64 + locator + sentinel)
        extracted = extract_recovery_envelope(
            envelope_path=envelope,
            destination_directory=self.root / "zip64-output",
        )
        self.assertEqual(extracted.manifest, self.manifest)

    def test_zip64_locator_overrides_tampered_small_classic_inventory_before_zipfile(self) -> None:
        envelope = self.root / "zip64-large-inventory.zip"
        with zipfile.ZipFile(envelope, "w", allowZip64=True) as archive:
            for index in range(65_536):
                archive.writestr(f"entry-{index}", b"")
        raw = bytearray(envelope.read_bytes())
        eocd = raw.rfind(b"PK\x05\x06")
        self.assertEqual(raw[eocd - 20 : eocd - 16], b"PK\x06\x07")
        struct.pack_into("<H", raw, eocd + 8, 2)
        struct.pack_into("<H", raw, eocd + 10, 2)
        struct.pack_into("<I", raw, eocd + 12, 64)
        struct.pack_into("<I", raw, eocd + 16, 0)
        envelope.write_bytes(raw)
        with patch("app.recovery.archive.zipfile.ZipFile") as zip_parser:
            with self.assertRaises(RecoveryArchiveError):
                extract_recovery_envelope(
                    envelope_path=envelope,
                    destination_directory=self.root / "zip64-large-output",
                )
            zip_parser.assert_not_called()

    def test_zip64_and_classic_inventory_contradictions_fail_preflight(self) -> None:
        cases = (
            ("count", 1, None, None),
            ("size", 2, -1, None),
            ("offset", 2, None, 1),
        )
        for name, classic_count, size_delta, offset_delta in cases:
            with self.subTest(name=name):
                envelope = self.root / f"zip64-conflict-{name}.zip"
                create_recovery_envelope(
                    database_path=self.database,
                    manifest=self.manifest,
                    output_path=envelope,
                )
                raw = envelope.read_bytes()
                eocd = raw.rfind(b"PK\x05\x06")
                fields = struct.unpack_from("<4s4H2IH", raw, eocd)
                central_size = fields[5]
                central_offset = fields[6]
                zip64 = struct.pack(
                    "<4sQ2H2I4Q",
                    b"PK\x06\x06", 44, 45, 45, 0, 0, 2, 2,
                    central_size, central_offset,
                )
                locator = struct.pack("<4sIQI", b"PK\x06\x07", 0, eocd, 1)
                classic = struct.pack(
                    "<4s4H2IH",
                    b"PK\x05\x06", 0, 0, classic_count, classic_count,
                    central_size + (size_delta or 0),
                    central_offset + (offset_delta or 0), 0,
                )
                envelope.write_bytes(raw[:eocd] + zip64 + locator + classic)
                with patch("app.recovery.archive.zipfile.ZipFile") as zip_parser:
                    with self.assertRaises(RecoveryArchiveError):
                        extract_recovery_envelope(
                            envelope_path=envelope,
                            destination_directory=self.root / f"zip64-conflict-{name}-out",
                        )
                    zip_parser.assert_not_called()

    def test_zip64_sentinel_without_locator_is_rejected_before_zipfile(self) -> None:
        envelope = self.root / "zip64-missing-locator.zip"
        create_recovery_envelope(
            database_path=self.database,
            manifest=self.manifest,
            output_path=envelope,
        )
        raw = bytearray(envelope.read_bytes())
        eocd = raw.rfind(b"PK\x05\x06")
        struct.pack_into("<H", raw, eocd + 8, 0xFFFF)
        struct.pack_into("<H", raw, eocd + 10, 0xFFFF)
        envelope.write_bytes(raw)
        with patch("app.recovery.archive.zipfile.ZipFile") as zip_parser:
            with self.assertRaises(RecoveryArchiveError):
                extract_recovery_envelope(
                    envelope_path=envelope,
                    destination_directory=self.root / "zip64-missing-locator-out",
                )
            zip_parser.assert_not_called()

    def test_raw_nul_member_name_is_rejected(self) -> None:
        envelope = self.root / "nul-name.zip"
        create_recovery_envelope(
            database_path=self.database,
            manifest=self.manifest,
            output_path=envelope,
        )
        raw = envelope.read_bytes()
        self.assertEqual(raw.count(b"manifest.json"), 2)
        envelope.write_bytes(raw.replace(b"manifest.json", b"manifest\x00json"))
        with self.assertRaises(RecoveryArchiveError):
            extract_recovery_envelope(
                envelope_path=envelope,
                destination_directory=self.root / "nul-output",
            )


if __name__ == "__main__":
    unittest.main()
