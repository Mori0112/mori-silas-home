# F2-2 Memory Formation / Recognition — implementation record

Status: **Stage B authorized; B1 technical gates NOT RUN; NOT APPROVED**.
Production durable Active BLOCKED; Stage 2D INCOMPLETE; D-1C deferred to
Move-in Gate. No subsequent package, push, PR or merge is authorized.

## Exact inputs and protected baseline

- Baseline/main: `b0515019ef35b39a75c2bb951e852107f942a39e`.
- Tree: `7044755f3c951edd4b5d54b9b7ca7d887386581f`.
- Branch: `agent/whole-mind-f2-2-memory-formation-20260930`.
- Worktree: `.worktrees/f2-2-memory-formation`; independently created from the
  verified merge, not the old F2-1 worktree. Existing worktrees and untracked
  material retained. Existing github remote fetched without reconfiguration.
- Authorization package SHA-256:
  `6254f882f16b39242de2ab8821bc8940c44ee177a94e6c371bf260357061c32d`.
- `00` authorization: `0ba70a5a421382fa6d323cd3c76ed84ab2b69c410b939799bf79c1435e165554`.
- Plan (44214 bytes): `58e0af4df8a40eda8930d1166d0e937f98e7b9b8f65c69331d6b0724e0b2833e`.
- Reviewed Chinese source delta (8012 bytes):
  `5e519e8f445ae05b59d59499ca8608b29bea9282105d4e649bb6e0a74c2ff86c`.
- Source survey instructions (11092 bytes):
  `7646b3092af1045bfd10bb87cb51fd31baa974867240078e3448c314d4d65625`.
- Original Stage A ZIP: `50952fa42dcd60965ea8dc3e4a57b075b61efc6c6ca848ace0d89f68945aceaa`.

All outer MANIFEST entries were byte/hash verified. Authorization, full plan,
both source documents and original Stage A Markdown were read. No donor code
was copied or dependencies installed. Previous donor findings remain historical.

## Supported environment

Existing F2-1 runner verified: Python 3.12.14, SQLite 3.53.1, FastAPI 0.139.2,
Pydantic 2.13.4, Uvicorn 0.51.0, cryptography 50.0.1, b2sdk 2.12.0; age v1.3.2.
Only its existing transport-site PYTHONPATH is used. No private database, real
model or account is accessed. Tests use fully migrated disposable file Homes.

## Initial B1 candidate — not a delivered runtime

The initial unpublished 0017 proposes a closed extension of the original Commit
header (create/defer only), plus Home final-batch acceptance witnesses and
Subject-scoped no-body reply bindings. The Home completion hook writes its batch
witness in the same transaction as accepted messages and completed Turn. It is
a Home-owned acceptance fact, not Mind admission or a new Off-mode Mind grant.
The source grant/profile/formation/recognition consumers are **not implemented**.
G1/G2 and v10 recovery therefore remain NOT RUN / incomplete, not implicitly
proven by these initial files.

Before adding further consumers, G3 tests the canonical-header rebuild against
real old Decision, Action, Memory, Candidate and reply histories. An immediate
FK from `mind_memory_uses.commit_id` (0016) is a new compatibility risk compared
with the earlier 0015 -> 0016 rebuild. The real migrator must keep foreign_keys
enabled and roll back all old data, schema and schema_migrations on failure.
The test reports an actual migration failure as failure, not a passing negative.
If this gate fails, the authorization requires stopping at that concrete issue.

No existing migration, F0 contract, global connection policy, provider budget,
frontend/public API or deployment configuration is changed. The new SQL is LF;
its unpublished checksum will be recorded with each tested checkpoint.
