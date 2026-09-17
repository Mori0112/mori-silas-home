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

The locks were resolved on 2026-09-17 from the PyPI JSON metadata and actual
wheel bytes for `cryptography==50.0.1`. Its CPython dependency metadata selects
`cffi>=2.0.0`; `cffi==2.1.1` selects `pycparser`. The selected closure is pinned
to `cryptography==50.0.1`, `cffi==2.1.1` and `pycparser==3.0`. Wheel filenames
are recorded in each lock beside the SHA-256 values verified from downloaded
artifacts.

For cross-target review, the resolver was constrained to CPython 3.12 and the
target platform. The Ubuntu target allowed the compatible manylinux tags up to
glibc 2.39; pip selected the `manylinux_2_34_x86_64` cryptography wheel and the
`manylinux_2_17_x86_64` cffi wheel. A deployment or recovery drill must still
verify that the real machine is CPython 3.12 on the selected platform. It must
not treat ARM64 or musl as covered by these locks.
