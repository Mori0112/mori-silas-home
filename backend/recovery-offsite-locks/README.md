# D-1B offsite Python dependency locks

These locks cover only the Stage 2D D-1B recovery security dependencies. They
do not replace `backend/requirements.txt` as the general backend dependency
list and do not change the independent age tool lock.

D-1B v1 supports exactly:

- CPython 3.12 on Windows AMD64;
- CPython 3.12 on Ubuntu 24.04 x86_64 with glibc.

For a fresh D-1B-capable environment, install the matching security lock before
the general backend requirements, using pip's native binary-only hash checking:

Windows AMD64:

```text
python -m pip install --require-hashes --only-binary=:all: -r recovery-offsite-locks/cp312-win_amd64.txt
python -m pip install -r requirements.txt
```

Ubuntu 24.04 x86_64/glibc:

```text
python -m pip install --require-hashes --only-binary=:all: -r recovery-offsite-locks/cp312-ubuntu24.04-x86_64-glibc.txt
python -m pip install -r requirements.txt
```

The files also carry those two options so an accidental shorter invocation
still fails closed. Source distributions and local source builds are outside
the supported path. macOS, Windows ARM64, Linux ARM64, musl/Alpine and other
Python minor versions are not represented as supported.

Installing only `requirements.txt` is ordinary import metadata and is not
D-1B supply-chain evidence. An environment that installed the security closure
without the matching hash lock must be recreated or independently remediated;
an already-satisfied pip result does not retroactively prove downloaded bytes.

The combined I1/I2 locks were resolved on 2026-09-17 from official PyPI JSON
metadata and actual wheel bytes. Every wheel's SHA-256 was compared to its
filename-specific digest in `https://pypi.org/pypi/<distribution>/<version>/json`.
Exact filenames and verified hashes are recorded in the pip locks, one eligible
wheel per distribution per supported target. No sdist is included.

The wheel METADATA dependency closure on CPython 3.12 without extras is:

| Distribution | Selected version | Active wheel requirements |
| --- | --- | --- |
| cryptography | 50.0.1 | cffi >=2.0.0 |
| cffi | 2.1.1 | pycparser |
| pycparser | 3.0 | none |
| b2sdk | 2.12.0 | annotated-types >=0.5.0; logfury >=1.0.1,<2; requests >=2.33.0,<3 |
| annotated-types | 0.8.0 | none |
| logfury | 1.0.1 | none |
| requests | 2.34.2 | charset-normalizer >=2,<4; idna >=2.5,<4; urllib3 >=1.26,<3; certifi >=2023.5.7 |
| charset-normalizer | 3.5.1 | none |
| idna | 3.19 | none without extras |
| urllib3 | 2.8.0 | none without extras |
| certifi | 2026.7.22 | none |

The b2sdk `typing-extensions` marker applies only below Python 3.12; `full`
extras (including optional pydantic/tqdm) are not selected. Cryptography's
older-Python typing marker and `ssh` extra are also inactive. This does not
change the backend's independent FastAPI/Pydantic requirements. The shared
annotated-types constraint is compatible with the existing Pydantic pin.

Reproduce Windows artifact verification without installing anything:

```text
python -m pip download --index-url https://pypi.org/simple --require-hashes --only-binary=:all: --python-version 312 --implementation cp --abi cp312 --abi abi3 --abi none --platform win_amd64 -r recovery-offsite-locks/cp312-win_amd64.txt --dest <owned-wheel-directory>
```

For the Linux lock, use its filename and replace `--platform win_amd64` with
`--platform manylinux_2_34_x86_64 --platform manylinux_2_28_x86_64
--platform manylinux_2_17_x86_64 --platform manylinux2014_x86_64`. These are the
eligible selected wheels' tags, all compatible with Ubuntu 24.04's glibc.
This validates target wheel resolution, not execution on Linux. Offline hash
verification can repeat the command with `--no-index --find-links <downloaded>
--dest <new-owned-directory>` instead of `--index-url`.

For cross-target review, the resolver was constrained to CPython 3.12 and the
target platform. The Ubuntu target allowed the compatible manylinux tags up to
glibc 2.39; pip selected the `manylinux_2_34_x86_64` cryptography wheel and the
`manylinux_2_17_x86_64` cffi wheel. A deployment or recovery drill must still
verify that the real machine is CPython 3.12 on the selected platform. It must
not treat ARM64 or musl as covered by these locks.
