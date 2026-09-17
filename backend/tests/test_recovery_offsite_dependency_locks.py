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

COMMON_I2 = {
    "b2sdk": ("2.12.0", "b2sdk-2.12.0-py3-none-any.whl", "58af4e925b2ed0422b4f2f26ee3f53c7045520ae6ddcbe65b5bc9e4b99725bce"),
    "annotated-types": ("0.8.0", "annotated_types-0.8.0-py3-none-any.whl", "f072f4d804ea359e4eaf198b1af7a8b0943881a87f31bb764f8bf219bb9419e0"),
    "logfury": ("1.0.1", "logfury-1.0.1-py3-none-any.whl", "b4f04be1701a1df644afc3384d6167d64c899f8036b7eefc3b6c570c6a9b290b"),
    "requests": ("2.34.2", "requests-2.34.2-py3-none-any.whl", "2a0d60c172f83ac6ab31e4554906c0f3b3588d37b5cb939b1c061f4907e278e0"),
    "idna": ("3.19", "idna-3.19-py3-none-any.whl", "815e7be7a7806d54abb586dc943addc79e8b2ee16915059658cbeff4b1b43bf4"),
    "urllib3": ("2.8.0", "urllib3-2.8.0-py3-none-any.whl", "0cf3cae568d36aa9576b28dfb35f11328f1cb974ca7647d9475ebb86c75ac6e3"),
    "certifi": ("2026.7.22", "certifi-2026.7.22-py3-none-any.whl", "62f22742b58a1a33014a2b6b706588a8d7e2a88ae7bd1a6ebe8c992928483775"),
}
for _packages in EXPECTED.values():
    _packages.update(COMMON_I2)
EXPECTED["cp312-win_amd64.txt"]["charset-normalizer"] = (
    "3.5.1", "charset_normalizer-3.5.1-cp312-cp312-win_amd64.whl",
    "3617ac3cfd8b9888f145ad89dd6e692285834b0201c6074a5eeaad3fd4d668c2",
)
EXPECTED["cp312-ubuntu24.04-x86_64-glibc.txt"]["charset-normalizer"] = (
    "3.5.1", "charset_normalizer-3.5.1-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.manylinux_2_28_x86_64.whl",
    "b9af956078716df40d985fb0dfeb2c2120c5ca92ba4ff4b388acfd01cdc14d08",
)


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
                self.assertEqual(parsed["b2sdk"][0], "2.12.0")
                # Every non-comment, non-option line must be accounted for;
                # a loose requirement cannot hide outside the matching regex.
                entries = [line for line in re.sub(r"\\\r?\n\s*", " ", text).splitlines()
                           if line.strip() and not line.startswith(("#", "--"))]
                self.assertEqual(len(entries), len(parsed))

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
        self.assertEqual([line for line in requirements if line.startswith("b2sdk")], ["b2sdk==2.12.0"])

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
