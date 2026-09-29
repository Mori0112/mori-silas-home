# F2-1 Memory Core implementation / review record

Status: Stage B authorized, **NOT APPROVED / pending external review**.
F1 limited engineering COMPLETE; production durable Active BLOCKED;
Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate. No later F2 package.

## Approved inputs and baseline

- Base/main: `06227f019c6e485409715b40a19f8f3327a26ff2` (PR #39).
- Tree: `fd5eab31879f72404fe5c496a8e18a04c4de7790`.
- Plan: 45095 bytes, SHA-256 `fd8cce2fd121de8491412908b5ee9104a3b4306d097159d9c59ef2036a452ed2`.
- Original Stage A ZIP: 375052 bytes, SHA-256 `6636b8ab7e3db5df1a64e2753edf11558693e1d00ec1a19f9b817ee92042c608`.
- Mori's Stage B authorization in this conversation governs one B1/B2 package.
  Its new conditions include operation-result-bound confirmations and lawful
  retirement of an invalid-source candidate without adopting its content.
- Branch: `agent/whole-mind-f2-1-memory-core-20260929` in the dedicated
  `.worktrees/f2-1-memory-core` checkout. Old worktrees/materials retained.

Remote main and fetched commit/tree match the approval. The approved plan's
fingerprint was checked. No runtime/contract/donor redesign is being performed.

## B1 migration compatibility gate (not yet passed)

The initial candidate 0016 only rebuilds the canonical Commit header. It keeps
the six existing columns, old IDs/JSON/digests, nullable Decision only for the
closed new Memory contract, and all old immutable guards. No Memory writer or
new entry path has been implemented. Existing migrations 0001–0015 are untouched.

`test_memory_migration` constructs an actual Action via the existing Home ASGI,
Scene, Budget, Commit, Decision, Action and independent local inbox provider.
Only migration discovery is pinned to a byte-for-byte copy of 0001–0015 during
legacy construction. The test then invokes the real migrator on the candidate
0016, verifies old rows and owner readback, and verifies complete rollback on
failure. It never fabricates owner history, disables foreign keys or modifies
the global connection policy. A compatibility failure is an explicit stop point.

## Supported environment

Reuse the recorded F1-9 Python 3.12.14 / SQLite 3.53.1 runner and its existing
transport-site PYTHONPATH; FastAPI 0.139.2, Pydantic 2.13.4, Uvicorn 0.51.0,
cryptography 50.0.1, b2sdk 2.12.0; local age v1.3.2. No dependencies installed.
An initial check of the general bundled Python found no FastAPI; it was not
used for testing. The existing supported runner was then read from the prior
technical record and successfully verified. This was environment discovery,
not a failed Home test. Only synthetic temporary Home/provider databases.

Full B1/B2, W1–W10, independent pre-review and final backend run remain NOT RUN.
No claim of Memory implementation completion or production eligibility.
