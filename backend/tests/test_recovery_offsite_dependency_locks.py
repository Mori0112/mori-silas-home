from __future__ import annotations

import re
import unittest
from pathlib import Path


LOCK_ROOT = Path(__file__).resolve().parents[1] / "recovery-offsite-locks"
EXPECTED = {
    "cp312-win_amd64.txt": {
        "cryptography": (
            "50.0.1",
            "cryptography-50.0.1-cp311-abi3-win_amd64.whl",
            "aed8db4f6d71c51efb89530e12d9464e7bf2923d46c3205dc794a2a93f8c0648",
        ),
        "cffi": (
            "2.1.1",
            "cffi-2.1.1-cp312-cp312-win_amd64.whl",
            "f53e442b08449d42821fa4a4fba000095af9f62742a500f978a9f557ec44339a",
        ),
        "pycparser": (
            "3.0",
            "pycparser-3.0-py3-none-any.whl",
            "b727414169a36b7d524c1c3e31839a521725078d7b2ff038656844266160a992",
        ),
    },
    "cp312-ubuntu24.04-x86_64-glibc.txt": {
        "cryptography": (
            "50.0.1",
            "cryptography-50.0.1-cp311-abi3-manylinux_2_34_x86_64.whl",
            "51afcfceb15597cf2635068e4ac9a56b2abde622edde17f37d85fd7b5306497a",
        ),
        "cffi": (
            "2.1.1",
            "cffi-2.1.1-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl",
            "c1453022f490d2459a11819d83ad1d586e9ff65a12ac3e705ffebd46d3685dcf",
        ),
        "pycparser": (
            "3.0",
            "pycparser-3.0-py3-none-any.whl",
            "b727414169a36b7d524c1c3e31839a521725078d7b2ff038656844266160a992",
        ),
    },
}


def _parsed_requirements(text: str) -> dict[str, tuple[str, str]]:
    collapsed = re.sub(r"\\\r?\n\s*", " ", text)
    matches = re.findall(
        r"(?m)^([a-z0-9-]+)==([^\s]+)\s+--hash=sha256:([0-9a-f]{64})$",
        collapsed,
    )
    return {name: (version, digest) for name, version, digest in matches}


class OffsiteDependencyLockTests(unittest.TestCase):
    def test_only_two_frozen_platform_locks_exist(self) -> None:
        self.assertEqual(
            {path.name for path in LOCK_ROOT.glob("*.txt")}, set(EXPECTED)
        )

    def test_locks_are_binary_only_hashed_and_exactly_pinned(self) -> None:
        for filename, packages in EXPECTED.items():
            with self.subTest(lock=filename):
                text = (LOCK_ROOT / filename).read_text(encoding="utf-8")
                self.assertIn("--require-hashes\n", text)
                self.assertIn("--only-binary=:all:\n", text)
                parsed = _parsed_requirements(text)
                self.assertEqual(set(parsed), set(packages))
                for package, (version, wheel, digest) in packages.items():
                    self.assertEqual(parsed[package], (version, digest))
                    self.assertIn(f"# wheel: {wheel}\n", text)
                    self.assertTrue(wheel.endswith(".whl"))
                    self.assertNotIn(".tar.gz", wheel)
                self.assertEqual(parsed["cryptography"][0], "50.0.1")

    def test_lock_targets_do_not_claim_unsupported_platforms(self) -> None:
        joined = "\n".join(
            path.read_text(encoding="utf-8") for path in LOCK_ROOT.glob("*.txt")
        )
        for unsupported in (
            "macosx",
            "arm64",
            "aarch64",
            "musllinux",
            "cp311-cp311",
            "cp313-cp313",
        ):
            self.assertNotIn(unsupported, joined.lower())

    def test_backend_direct_requirement_pins_cryptography_exactly(self) -> None:
        requirements = (
            Path(__file__).resolve().parents[1] / "requirements.txt"
        ).read_text(encoding="utf-8").splitlines()
        self.assertEqual(
            [line for line in requirements if line.startswith("cryptography")],
            ["cryptography==50.0.1"],
        )

    def test_documented_install_path_is_hash_checked_and_binary_only(self) -> None:
        readme = (LOCK_ROOT / "README.md").read_text(encoding="utf-8")
        normalized = " ".join(readme.split())
        self.assertIn("--require-hashes --only-binary=:all:", readme)
        self.assertIn("CPython 3.12 on Windows AMD64", readme)
        self.assertIn("CPython 3.12 on Ubuntu 24.04 x86_64 with glibc", readme)
        self.assertIn("must not treat ARM64 or musl as covered", normalized)
        self.assertIn("security lock before the general backend requirements", normalized)
        self.assertIn("Installing only `requirements.txt`", readme)


if __name__ == "__main__":
    unittest.main()
