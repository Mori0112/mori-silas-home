# F2-2 Memory Formation / Recognition — implementation record

Status: **B1/G3 limited repair authorized; verification pending; NOT APPROVED**.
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

## G3 actual failure and required stop (2026-09-30)

Tested checkpoint: `e967770946b941194a39d35d67e1b405bbbcc0bd`, clean before
and after execution. Candidate 0017 raw SHA-256:
`773c7bb6d2a004a2dad9bc492d21fea0a780687b5f7f0c1ac2cbd9083dec9516`.

Command: existing supported interpreter,
`-B -m unittest tests.test_formation_migration -v`.
Raw command/environment/UTC headers and traceback: `g3-initial-migration.log`,
2026-09-30T07:48:51.6325273Z through 07:48:54.8584411Z, exit 1.
Result: **1 test, 1 ERROR**, not a passing negative test or package acceptance.

The witness first ran four genuine Home/Scene/owner paths against a complete
0016 temporary file database (migration discovery pinned to unchanged 0001–0016):
Action, Decision-only, Memory create, Candidate defer. It independently checked
Action delivered in the separate synthetic local inbox and original owner audits.
At upgrade, the database contained 4 Commit, 2 Decision, 1 Action, 1 Memory,
1 Candidate, 2 Memory-use, 4 Turn and 8 Message rows. No successful owner rows
were fabricated with SQL. Neither private Home nor a real service was used.

The candidate repeats the earlier canonical-header copy/drop/recreate approach.
Its `DROP TABLE mind_subjective_commits` is incompatible with existing rows in
`mind_memory_uses`: 0016 declares that table's `commit_id` FK immediate, unlike
the deferred references from Decision/Memory payload/lifecycle tables. SQLite
raises `FOREIGN KEY constraint failed` during the real migrator, before version
0017 registration. This is a failure of **this new candidate**, not evidence that
the already merged F2-1 runtime or its old migrations are defective.

The exception path independently confirmed exact equality of **all old table
rows**, complete sqlite schema and schema_migrations; `foreign_key_check` was
empty and old Memory/Decision/Action owner audits still succeeded. The red log
includes `G3_FAILURE_FULL_ROLLBACK_CONFIRMED`. This proves rollback, not that the
forward upgrade works. No schema/data survived from the failed candidate.

Per authorization sections 4/G3 and 6, implementation stops here. G1 has only
an initial Home witness draft; source grants, actual reply profile and full G1
checks remain incomplete. G2 is not implemented/tested. B1/B2 formation/review,
v10 readback, encrypted restore, independent pre-review and frozen full backend
are NOT RUN. No existing 924/924 or 4/4 evidence is attributed to F2-2.

### Narrow continuation options, not executed

Recommended next candidate: in 0017's same short migration transaction, preserve
and rebuild the immediate child `mind_memory_uses` together with the canonical
header, restoring its **identical** columns, FK, unique constraints and immutable
triggers/indexes and byte-identical historical rows. It has no incoming declared
FK in 0001–0016. Then repeat this exact nonempty-history gate, add injected late
failure/full rollback and fresh/repeated/checksum/LF witnesses before any further
runtime expansion. This costs a wider but finite migration proof; it does not
require new product behavior, a second Commit registry or changing old SQL.
It is a proposed direction, not a tested solution or permission to continue past
the explicit stop condition.

Do not disable foreign_keys, weaken the global connection policy, change old
checksums, silently reinterpret memory-commit-v1, or create a parallel Commit
registry. Broad constraint deferral is not used as a workaround. No F0 change is
proposed. Await direction on continuing with the coupled forward rebuild.

The post-test change is this status/evidence record only. The local blocking
checkpoint packet contains cumulative patch/list/stat, exact Git state, this
record, original raw red log and runner, plus hashes. It is **not** the promised
completed implementation final-review package. Existing work remains preserved;
no push/PR/merge/production activation or subsequent package has occurred.

## Limited G3 continuation authorization (2026-09-30)

Mori supplied the reviewed repair package, SHA-256
`6405ac1ea657f4859cc93891564593de95e767218f8a0b7c2c9ac2a4c4720993`;
the full `00_B1-G3` authorization is 12012 bytes, SHA-256
`968e3bf7b37ff57578443735789138cd1c7847fa9c3e4c7805d1cc275fea8c94`.
All eight manifest members verified. Existing branch/clean HEAD `6ab0383` and
remote main `b0515019` match. Original red log remains unchanged, SHA-256
`2fedbdc68f33cb261abf7d12e926e8e754888448f446476898b85277e3293f11`.
The reviewer supplied an isolated SQL probe; its 4 passing tests are not Home
tests and are not counted as G3 evidence here.

The repair uses explicit column lists to preserve both tables, drops the immediate
child before its parent, restores the same child DDL and its three immutable
triggers, then drops transaction-private copies. No foreign-key deferral or
connection/migrator change. Only these two old tables are rebuilt. G1/profile
code remains at the prior draft while G3 is tested.

The original positive test stays positive. Added actual nonchat adoption/use with
NULL turn, live-schema FK/view closure inspection, exact child schema/index/FK
comparison, three fault points including the end of the migration, old owner
audits, UPDATE/DELETE/REPLACE and immediate-FK/CHECK/rowid negatives, fresh/repeat/
checksum and new-checkout LF. Results below will bind the actual tested commit.

### G3 local verification, then G1

`g3-coupled-rebuild-first.log` at `49ef8dbf4718d1eddfdd171f4e04e025c3b6dbb7`
retains 4 run / 3 pass / 1 teardown error: the fresh-database checksum inspection
used a SQLite context manager without closing the Windows file handle. All
migration assertions passed; fixture cleanup was not silently ignored.
`6f816629ef52274719fa027493eabc05a8439641` fixes only that fixture with `closing`.
`g3-coupled-rebuild-confirmed.log` reports **4/4**, 2026-09-30 08:25:53–08:25:58 UTC.
0017 SHA-256 at this gate is
`35c484abfd38525c2f3bec73979591b9cfa0ce04c5255a8cbdd11d1d082e6274`.
The original migration failure and both subsequent logs are retained separately.
G3 is passed for this candidate, not overall F2-2 acceptance.

G1 next adds a narrow accepted-expression view with exact issuer-held scope,
Home-completion witness readback, producing Scene provenance (legacy input
lineage remains unknown), current lifecycle checks and no duplicate reply body.
Targeted tests cover actual completion/outer-commit visibility, an earlier
accepted Memory without a reply, no-effect replies, replay, forged source rows,
Subject/version scope, favorite/regenerate/recall and immutable conflict paths.
This is the source gate checkpoint; final formation/recognition composition,
G2 and v10 recovery remain unproved and are not presented as complete.

### G1/G2 gate results and B1 continuation

G1 first ran 8 tests at `4b3f560a6ef4dddb0df17596d0ca8e983442d9e6`: 7 passed,
one regeneration fixture supplied a non-64-character request hash and hit the
existing CHECK before regeneration. Corrected fixture plus real process exits
before/after Home commit: **9/9** at `b5cc74d3eeca4905c86d4d44d36d48c0b0eccc1d`.
Both logs retained. G2 initial **6/6** at `747e7e42d6e93f8873f2f07bd5d6ca708a2c5ceb`
uses actual Home, Material, Dependency and Cause owners. Anchors never become
Raw Evidence. Unknown producer lineage is explicit; semantic promotion denied.

Related gate/legacy run at that same SHA: **86 run / 84 pass / 2 old migration-list
fixture failures** (expected lists ended at 0016). No runtime failure was relabelled.
After those exact list updates and whole-input identity preflight, **92/92** at
`2978dab00183d6f9036eb91f7e1e4bb7d1768233`, 08:52:29–08:52:53 UTC;
`gates-and-legacy-confirmed.log`. Includes G1, G2, G3, existing Dependency/final
review, Cause and Memory tests. Revised unpublished 0017 at that checkpoint:
`dbe6485f0a00a4a04ad6d2dc8a86fb70c2c2a7e3839e0385c6676b3c2f7384b8`.
These are preliminary gates and old-path compatibility, not final F2-2 acceptance.

B1 now connects the actual verbatim builder, new closed Snapshot/output and the
original Memory/Commit owner. Every offered source is retained in the Snapshot;
the new manifest retains selected inputs plus explicit non-adopted inputs, without
changing legacy v1 exclusion semantics. Zero effects get a processing receipt, not
an empty Commit. Old versions retain their exact meaning. New results/uses and
the eventual finite processing-work/opportunity records still require v10 audit,
entry/recovery coverage and independent pre-review before package completion.
