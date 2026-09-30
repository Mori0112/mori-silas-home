# F2-2 Memory Formation / Recognition — implementation record

Status: **B1/B2 implementation passed external final review; F2-2-R1 FIXED / CLOSED;
F2-2 APPROVED FOR PR CLOSEOUT, awaiting merge (not yet COMPLETE)**.
Production durable Active BLOCKED; Stage 2D INCOMPLETE; D-1C deferred to
Move-in Gate. The authorized closeout allows pushing this branch and creating
one PR; merge, production activation and any subsequent package are not authorized.

Current status supersedes the dated initial G3 stop below; that failure and its
evidence are preserved, not rewritten as a success. F2-1 is already merged by
PR #40 at the fixed base. No claim of production eligibility or model quality.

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

## B1/B2 implemented shape and authority boundaries

### Actual formation, not a prefilled candidate

`formation_ingress.FormationIngress.process_page` is an app-owned, synchronous,
finite neutral entry installed on `app.state.whole_mind_formation_ingress`.
The runtime issuer must approve Subject/work and exact source grants; ordinary
request JSON cannot choose its own authority. No scheduler, daemon, Wake or
public candidate API was installed. Empty authorized work returns no material,
opportunity or Scene. Off/Shadow/durable-blocked checks precede Subject/source
owner reads; ordinary Off Home completion may record Home's acceptance witness,
not Mind formation content or a new Off carve-out.

`formation_input.build` reads actual admitted Mori Evidence and accepted Silas
reply slices, then orders verbatim material by Home timestamp and message ID.
It records exact source, range, role, acceptance batch coverage and omissions.
The packet explicitly says source order is not an experience boundary; no
semantic grouping, first-person psychological summary, ranking or Recall.
Same-millisecond order is the existing Home `(created_at_ms,id)` order, not an
invented subjective chronology. A partial accepted batch remains marked partial.
Link URL text is supported; fetching external linked content is not installed.

The controlled responder receives the actual frozen request; tests derive the
accepted text from the selected input slice. Its configured choices prove the
protocol and freedom to select/decline, not autonomous meaning recognition or
good-memory selection by a real model. No model was connected and no donor code
or dependency was imported. UTF-8 input/output and invocation accounting retain
the existing controlled byte unit, not real token/price/billing calibration.

### Accepted replies and non-reinforcing provenance

`db.reply_acceptance` is a Home-owned final-batch witness, atomically written
inside the existing `TurnRepository.complete`. It contains message identities,
accepted body digests and final Turn/attempt/protocol, not a duplicate body store.
Provider output, a Memory Commit without Home completion, pending/failed turns,
or arbitrary Silas rows are not accepted reply sources.

`reply_source` overlays that authority with Subject-scoped immutable bindings
and ephemeral exact read scopes (work/config/purpose/references/time/capability).
The authoritative body remains Home Message/Turn. Producing Scene snapshot,
manifest, optional Commit and settled consumption are independently read back.
Legacy Home's unknown producing input is explicitly unknown, never reconstructed
from the latest context. Pre-0017 replies without a Home acceptance witness are
not backfilled or silently promoted; supporting those historical sources would
need a separately approved evidence basis.

The closed `whole-mind-formation-dependency-v1` / formation Cause profile accepts
an expression occurrence as `causal_history`, not new independent truth. Known
producer roots are inherited/deduplicated; A -> reply -> Material -> Memory does
not manufacture a second A. Unknown producer has an occurrence anchor only and
can support the narrow expression-only profile. Semantic reuse must pass the
composed current Dependency/Cause gate and cannot be obtained by changing role,
profile or calling the old gate. No generic `allow_empty_roots`, synthetic Raw
Evidence, silent repoint or change to the five old dependency roles.

Favorite changes do not mint a new expression. Regenerated old replies can remain
exact historical occurrences; they are not current expressions. Recall/user-delete
blocks new content use while historical owner audit retains known provenance.
This does not settle future privacy-deletion product policy or promise permanent
retention. Bindings/pins/work/coverage are not rewritten by lifecycle changes.

### Two real routes, one canonical Memory/Commit system

| Route / boundary | Actual authority and sink | Result meaning |
|---|---|---|
| Home create/retry | Existing A2/Scene composition chooses `FormationExecution`; seal actual batch/packet, final Budget dispatcher, original Memory coordinator | One controlled call can produce reply plus zero/one create/defer; original Home completion owns final replies. |
| Neutral work -> opportunity -> `FormationIngress.run` | Current work/source/review issuers; canonical Subject Scene claim; named `formation-review:` work; same owner/gates/dispatcher | Silent targetless create/defer/not_now/decline/no_proposal; no fake turn, target, Candidate retirement or Decision. |
| `continue_target` | Original exact candidate/Memory/version continuation authority, not review authority | New closed formation-continuation protocol retains original same-capability parent/root and Scene/work on retry; adopt/revise/retire only. |
| Effect acceptance | Short existing transaction, full actual manifest plus adopted/excluded premises, current source/fence/scope/Cause/Budget; Memory owner savepoint | Effect, original canonical Commit and processing result accepted atomically. Optional rejected proposal may preserve a genuinely independent reply, never storage-success confirmation. |
| Final use / reply / finish | Recheck in actual final transaction; original Home acceptance, Memory use and processing use, Scene completion | Accepted effect before crash is read back and only remaining steps continue; no new generation or fake hidden subjective state. |

New closed names: `controlled-formation-v1`, `controlled-formation-output-v1`,
`formation-memory-commit-v1`, `formation-scene-input-v1`,
`formation-processing-result-v1`; exact-target continuation uses
`controlled-formation-continuation-output-v1`,
`formation-continuation-commit-v1`, `formation-memory-review-v1`.
Old Memory/Decision/Action output and Commit protocols retain their original
shape and meaning. No second Commit registry, arbitrary owner plugin or universal
coordinator. No grant of domain-write/Action retry authority from a Budget balance.

Zero effects produce only a processing result/use, not an empty Commit. The
receipt distinguishes accepted/rejected/not-proposed and preserves the actual
output. `reply_basis=memory`/`operation` remains tied to accepted effect. A valid
new interpretation can use B, explicitly exclude invalid A and retain the same
Memory ID, old version/restriction history. Retiring an invalid-source deferred
candidate uses current disposition authority/input B, not endorsement of A.

### Finite progress, stable opportunities, supported bounds

The nine new tables are Home acceptance witnesses; reply bindings; materials;
finite work; work pages; opportunities; first-offering coverage; processing
results; processing uses. All are immutable WITHOUT ROWID records with INSERT
conflict, UPDATE/DELETE/REPLACE protections. Original current projections remain
their own owners. No copied complete chat-body database.

- One finite work: 0..128 exact admitted source references; actual page: up to 16
  sources, at most eight nonempty pages. Zero work writes nothing. Stable work
  identity derives from Subject and exact references, not caller work name/time.
- Material identity derives from exact pins/roles/interpretation, not config
  generation or work name. First-offering coverage keys original occurrence,
  not mutable message version, grouping/window or config. Replays return original
  page/opportunity/result; a subset/window cannot refresh review or pending slots.
- A new actual source occurrence can justify new material; same text alone is
  not identity. not_now/decline do not mark source/Memory permanently invalid.
  The separate subject-requested re-review producer is **not installed**, as
  allowed by plan §3.3. Caller reason strings/ticks/backlog do not mint requests.
- Material/work payload <=64 KiB, reply binding/use <=16 KiB, result <=128 KiB,
  page/opportunity/coverage <=4 KiB; original Snapshot/Memory payload/output and
  spending ceilings remain unchanged. Size rejection does not strip sources.
- Source/header engineering reads have a separate finite SQLite VM work guard;
  Dependency keeps its own GateLimits/traversal budget. These are not spending
  credits and are not conflated with paid dispatch. Work/audit iterate bounded
  pages/records; current grant lifetime <=5 min from trusted runtime clock.
- Maximum 128-source work is witnessed with 64 genuine temporary Home exchanges
  and actual owners. A maximum engineering page may exceed the unchanged final
  request spending ceiling: its recognition is rejected with zero calls, not
  advertised as spend-authorized merely because audit can read it. The genuine
  small opportunity completes and coverage survives real encrypted restore.

### Recovery and migration compatibility

0017 remains unpublished and includes the explicitly approved coupled rebuild
of the original Commit header and immediate child `mind_memory_uses`. All old
rows, IDs, JSON/digests, nullable nonchat turn and child FK/unique/check/guards
survive exactly; no PRAGMA foreign-key bypass, broad connection policy change or
old SQL/checksum edit. Three migration fault points roll schema/history/version
registration back as one transaction. New SQL stays LF. Current raw 0017 hash:
`681e0efba6c365bb3b03ca539e57256170e37f0d5e6a7bc22b4d71dd3c8f0433`.
Intermediate unpublished hashes also remain in their commits and logs: after
first silent path `5b10533737d2bdd4102f671b37144cd55a720f3f87ef75041bb27eedb041debf`;
after same-capability continuation `9aecdf23825406e7622d8ea6a6b509925fcd3b3c61cd65def50768abd84ace1e`.

Private manifest/recovery set is explicitly v10, 49 authority classes (old 40 +
nine new). All new records have actual strict inventory/schema attestation and
owner audits. Scene recovery requires processing/material/reply readers for the
new capability; accepted zero-effect results are known stages, not missing
effects or a fake Subjective Commit. Missing/corrupt required sources, partial
history and unknown contracts are not absence. Audit validates historical
acceptance, not whether all past roots remain currently usable.

Same-database restart resumes the original Scene/input/work/root with legal new
fence. Prior unknown handoff is not resent/refunded. Old backup restore retains
quarantine. A real v9 backup/restore under the preserved clean F2-1 runtime
`191cc67998d89fc93c64d4d5ad13de1b621ec798` is then explicitly upgraded with the
real current migrator; old Commit bytes and quarantine remain. v10 does not
default-fill/accept a v9 manifest. No VM/USB/B2/D-1C reenactment.

## Targeted evidence since G1/G2/G3

Each named raw log includes actual command, supported interpreter/PYTHONPATH,
UTC start/end, tested full SHA, exit status and unchanged clean ending state.
Counts below overlap and must **not** be summed into a full-suite claim.

| Checkpoint | Log / outcome |
|---|---|
| `6aaf4ad4e84dcafff67d4bd854a697d39767578e` | `b1-home-formation-first.log`: 2/2. |
| `017eda7e2d62cb3293810c3b186daf186784bd42` | `b1-silent-recognition-first.log`: 10/10, actual silent path plus G3. |
| `a21d95b3721c0979cf8108d099abb6d7bdca5666` | `b1-target-continuation-first.log`: 15/15, new and old exact-target paths. |
| `192ec6fa89c11bfe987704cd585d536dc8a6990e` | `b2-formation-recovery-first.log`: 2/2, actual v10 age restore. |
| `ac203a17bbb7f1aeb05bf6f1e8c85cbeedddac0e` | `b2-process-coverage-first.log`: 12/12, real process exits, 128-source work and encrypted restore. |
| `728f8c2d78cf02b954ad1a54578d31b5feb08912` | `b2-boundaries-first.log`: 29/29, permission/wire/current-use/batch coverage. |
| `2c7ff8f564b4e2e2b063d1ee82c272fc75788e81` | `b2-restore-and-revision-convergence.log`: unittest 18/18, **not clean evidence**: GBK stderr decoding hid a pinned-helper cleanup traceback. |
| `b2acd3b4efa53c45c1538bd3a6236bd770fe9cf4` | `b2-legacy-migration-recovery-convergence.log`: 106 run / 102 pass / 4 FAIL. UTF-8 capture exposed old helper cleanup; three still-stale 0016 table/count/CLI fixtures. |
| `09885546635a0bb190fd2e7af114170ec7ccce49` | `b2-v9-fixture-confirmed.log`: 19/19; explicit helper connection cleanup and current schema assertions, actual pinned v9 restore + forward upgrade. Runtime unchanged. |

The helper originally called IsolatedAsyncioTestCase cleanup outside its runner;
its captured error did not change subprocess exit. It now closes the owned
connection/temp fixture explicitly. Parent checks UTF-8 stderr for Traceback
and parses the reported v9 contract/count instead of trusting returncode alone.
All unsuccessful logs remain separate; no original evidence was overwritten.

## One independent prereview and limited findings

Read-only Mencius agent `01a0f1cd-0e22-7dd0-b553-02e7e670fc13` examined the
base-to-`b2acd3b4efa53c45c1538bd3a6236bd770fe9cf4` implementation/SQL/tests.
It reported 1 P1 + 1 P2, initially static findings, not alleged runtime proof:

1. P1: optional reply metadata is normalized by Home but raw output compared by
   Formation use audit; legal acceptance could not restore. Fix normalizes only
   expected comparison using the existing Home function, preserving raw output
   and digest. Real Home -> owner audit -> age restore witness added.
2. P2: favorite/regenerate changes mutable row version after material capture,
   stranding original opportunity. Fix distinguishes current row vs exact prior
   captured version at the source owner, shared by capture/read/work preflight.
   It rechecks acceptance/body/producer plus current source grant/lifecycle;
   preserves all pins/work/opportunity/coverage/Budget identities. Arbitrary
   future/intermediate versions and recalled content do not gain permission.

Red checkpoint `f2b7884094ac176ca981890d3502a533ca1bd31c`,
`prereview-findings-red.log`: 3 run / 3 ERROR, both findings genuinely reproduced.
First fix `ad9b5aabb2776382827d99ede2592d5c6df9d092`,
`prereview-findings-first-fix.log`: 33 run / 31 pass / 2 ERROR: P1 restore passed;
P2 recognition passed but original-work replay still hit a duplicate version
check. That remaining path was fixed, not removed from the test.
`d8463da77abe117970376161805161a8e0c2665a`,
`prereview-findings-confirmed.log`: **34/34**, 28.697s, 10:22:12–10:22:43 UTC,
clean start/end; includes source/lineage/actual routes/current-use regressions.
The same reviewer is performing a limited two-finding recheck; no second broad
review or additional agent. Full backend has not yet run at this record version.

The first limited recheck closed P1 but retained the same P2's intermediate
capture path: binding first observed v1; later accepted work captures v2; another
favorite change produces current v3. `85b820442eaac65ed705ff76d01f1496457038e4`,
`prereview-p2-intermediate-red.log`: **1 run / 1 ERROR**, reproduced that path.
The narrow fix at `a85efce2f28ec6995680398975b8ee0ab1c4fb8c` additionally accepts
an exact already-captured reference proven by the current issued work's accepted
page (or its exact opportunity page). This is a bounded point read, not a global
search, blanket old-version rule or new persistent authority. A different newly
invented work carrying that unproven intermediate version remains denied before
work insertion. Source/current-purpose checks still apply. No SQL, Budget,
contract, pin, material identity or coverage changes.
`prereview-p2-intermediate-confirmed.log`: **35/35**, 28.328s,
10:32:28–10:32:59 UTC, identical clean start/end SHA. It includes the intermediate
capture witness and all earlier prereview/source/lineage/entry negatives.

The same reviewer completed the limited recheck at `a85efce2f28ec6995680398975b8ee0ab1c4fb8c`:
**P1 and P2 both closed**, no direct permission/source regression found in the
narrow fixes. It read the 35/35 raw log and unchanged clean ending, did not run
tests or write files. This closes those findings only, not external acceptance.
Original report and both limited rechecks are retained in the external packet's
`independent-review.md`. The next operation is the single authorized frozen
full backend regression; no frontend/public schema change requires a frontend run.

## W1–W10 witness map and limits

| Group | Actual witnesses / independent readback |
|---|---|
| W1 actual formation | `test_formation_runtime` actual same-call packet and both-side neutral work; `test_formation_boundaries` empty work, same-text new occurrence; exact slices and explicit batch coverage, not semantic-model quality. |
| W2 authority | `test_reply_source` forged member/version/Subject/expiry; `test_formation_boundaries` unissued/foreign grants and mode read spy; `test_formation_lineage` unknown producer/role relabel negatives. |
| W3 Home | `test_formation_runtime` real ASGI create/replay to Scene/Budget/Memory/Commit/Home use; optional rejected proposal cannot fabricate successful Memory confirmation. |
| W4 free review | `test_formation_runtime` partial expression create, decline, deferred exact adoption; `test_formation_boundaries` not_now/no_proposal and competing claim. Zero choices audited without fake Commit/turn. |
| W5 silence/repeat | Work/page/opportunity/result replay; `test_formation_recovery` overlapping/subset work first-coverage and neutral zero calls; same-text new occurrence; explicit re-review producer remains uninstalled, not caller-authorized. |
| W6 final gate | `test_formation_boundaries` wire mutation, invalidation after generation, same Memory A->B revision, invalid candidate retire; `test_formation_lineage` root revocation/current gate and preserved historical occurrence. |
| W7 Budget/modes | Actual dispatcher wire binding/zero rejected dispatch, same-root target continuation, maximum page spend rejection without deleting metadata, Off/Shadow/blocked no new Mind read; old BUD-R1/W4 and shared pool tests included in planned full regression. |
| W8 competition/crash | `test_formation_process` actual os._exit before/after Home stages, processing result/finish, work/page writes; original Scene/root/no unknown resend; `test_formation_boundaries` distinct connections for same opportunity and chat/nonchat Subject claim. |
| W9 bounded history | Maximum 128 sources and eight finite pages, subset coverage; malformed/immutable source/record checks; all nine new table UPDATE/DELETE/REPLACE/rowid negatives; current source/version checks and live-source changes. |
| W10 migration/recovery | `test_formation_migration` actual nonempty 0016 old owners, exact child constraints, 3 rollback points, LF/checksum; `test_formation_recovery` strict v10/max-shape real age, pinned v9 explicit upgrade/quarantine; prereview omitted metadata restore; old targeted migration/recovery and planned full backend. |

F0 evidence layers remain their original meanings. Controlled READY fixtures and
responder protocol results are not production ACTIVE ELIGIBLE. No actual Recall,
real model selection/semantic calibration, presentation/privacy-delete UI,
psychological owner, autonomous background life or further F2/F3/F5 is claimed.
The full backend is justified once by migration/recovery/common Scene/Commit/
dispatcher changes; frontend and Home public schema are unchanged. Required
runtime/SQL/test fixes after any full run must receive separately labelled new
evidence, not a manufactured combined green total.

## Final frozen verification and docs-only handoff (2026-09-30)

This section supersedes earlier prospective statements about the full run,
without rewriting their historical evidence. Both runs below used the same
clean frozen SHA `0a9b6176984e8349c8203f1cb45616928179d1c9`, with identical
start/end HEAD and empty start/end status. The last runtime/test repair remains
`a85efce2f28ec6995680398975b8ee0ab1c4fb8c`; subsequent changes are only this
record and PROJECT_STATUS.md. No SQL/runtime/tests changed during or after
these runs. No frontend/public protocol change required a frontend run.

| Evidence | Actual result and scope |
|---|---|
| `backend-frozen-full.log` | `python -B -m unittest discover -s tests -v`; 10:35:11.8518863–11:03:00.7486236 UTC; 1665.354s; **802 run / 793 pass / 9 loader ERROR**, exit 1, no skips. This full run is FAIL, not green. |
| `runtime-import-diagnostic.log` | 11:04:36–37 UTC, same frozen SHA; actual imports failed in elevated execution context. Existing cryptography/b2sdk appeared as namespace packages with `__file__=None`; required child modules were not found. |
| `backend-missing-modules-supported-context.log` | Only the exact nine unloaded modules below, ordinary supported execution context; 11:07:18.4868290–11:50:24.8759201 UTC; 2583.456s; **176/176**, exit 0, no skips. Same interpreter, dependency paths and frozen SHA; not another full discovery run. |

The full-run loader errors were exactly `test_recovery_offsite_cli`,
`test_recovery_offsite_contracts`, `test_recovery_offsite_discovery`,
`test_recovery_offsite_handoff`, `test_recovery_offsite_producer`,
`test_recovery_offsite_reconciliation`, `test_recovery_offsite_supervisor`,
`test_recovery_offsite_transport`, and
`test_recovery_offsite_transport_recovery`. Their missing imports were
`cryptography.hazmat`, `cryptography.exceptions`, or `b2sdk.v3`, not failed
application assertions. Ordinary-context actual imports of InvalidSignature,
Ed25519PrivateKey and B2Api succeeded from the existing support site; observed
versions were cryptography 50.0.1 and b2sdk 2.12.0. The evidence establishes an
execution-context visibility difference, not a diagnosed global OS root cause.
No dependency installation, upgrade/downgrade, credential repair or runtime
change was used. The supplement is evidence for precisely the missing modules;
it does not erase the original FAIL or establish a single final 969/969 run.

The successful full-run cases include the applicable old BUD-R1, SCN-R1,
CR-R1, F1-7/8/9 and Memory/Formation paths; the nine-module supplement covers
the remaining offsite contract/transport/recovery fixtures. All use controlled
temporary data and existing local tools, not private stores, real providers or
a renewed D-1C/VM/USB/B2 exercise. Raw failed and successful logs remain separate.

The delivery packet carries exact cumulative and per-tested-SHA patches,
changed-file list/stat/history, original commands/logs, independent prereview
and limited rechecks, governing input fingerprints, manifest and hashes.
The export verifies the cumulative patch against the exact baseline using an
isolated index and compares the result with final HEAD; it also verifies every
ZIP member. The final metadata names the actual docs-only handoff HEAD rather
than pretending that HEAD itself had a new full run. Old migrations 0001–0016
and F0 remain byte-unchanged; no database, dependency tree, private key or .env
belongs in the packet. Final local branch must be clean.

No remaining P1/P2 from the single prereview is claimed open, but external
approval is still required and the split test evidence is explicitly disclosed.
F2-2 remains **NOT APPROVED / pending external final review**; production durable
Active **BLOCKED**, Stage 2D **INCOMPLETE**, D-1C **deferred to Move-in Gate**.
No push, PR, merge, production enablement or later package is authorized/performed.

## External final review R1 — supplemental handoff (2026-09-30)

The earlier prereview closure was not external approval. External review opened
one P2, F2-2-R1: initial content selection was incorrectly also a dependency
waiver for actual exposed input. This section records its real reproduction and
repair, not a claim that the original delivery was defect-free.

### Exact input, original state and red evidence

- R1 ZIP SHA-256: `bbcbfc67b4218d7fa9d6a19e23545e439488228158a27c97c3eb44773f3bb02f`;
  all 19 manifest members' lengths/hashes verified before use.
- `00_R1_限定修补授权.md`: 8453 bytes,
  `3981dd11cf9d9c2c6f3b4686aea4ea94f18682ead1e116f30d3f0a08d199436f`.
- Original clean reviewed HEAD `194a9fe56e15c48aba0ef8b1de02132ce45a5b3d`,
  tree `65c407e7e0aebcdb0971a62ba9937cb0da69f59b`; same original F2-2 branch,
  worktree and main/base `b0515019ef35b39a75c2bb951e852107f942a39e`.
  Remote main was read back at that base, no reset/stash/rebase/new worktree.
- Original final ZIP is unchanged: 1204126 bytes,
  `558229a18764571b5107c5108350a0aaa8ac1613fa07a252a2fa68f3cb5f0174`.
- Reviewer test copied byte-for-byte outside Git: 7026 bytes,
  `35939795f16d981edb4de1c2b019e64d13ab51d15ca0233a75b812d82090fd8b`.
  This file was not part of the reviewed HEAD. The log explicitly identifies
  the external file, hash, command, clean HEAD, UTC and final unchanged state.
- `r1-reviewed-head-red.log`, 12:45:56.9555867–12:46:00.1936396 UTC:
  **3 run / 1 pass / 2 FAIL**, 1.591s, exit 1. Partial-content defer/adopt while
  both inputs qualify passed. After the first Scene completed, B withdrawal did
  not stop later candidate adoption; likewise excluding occurrence-only R did
  not stop semantic-content acceptance. Both failures were `ValueError not
  raised`, not imports, budget errors or malformed fixture payloads. These are
  actual migrated temporary Home/Scene/Budget/Memory/Dependency/Cause paths;
  the package's isolated parameter-routing probe was not used as Home proof.

### Narrow change and the actual consumer closure

| Changed file | R1 behavior / unchanged boundary |
|---|---|
| `formation_continuation.py` | `captured_inputs` retains the exact sealed current `source.inputs`, including original roles and pinned versions; validates declared selection and refuses expression-only -> semantic-content. Historical target is not an input merely because it is the review target. |
| `formation_runtime.py` | create/defer uses the complete current input tuple. Initial output `premises/excluded` remains in the accepted output as content disposition; it is not copied to dependency `excluded` to remove an actual input. |
| `memory_runtime.py` | Only the named formation continuation uses the same complete capture. Ordinary F2-1 Memory protocol is unchanged. Revision still binds same owner/version `previous` and exact old excluded premises; retire still consumes current authorized disposition inputs, not invalid candidate content. |
| `memory_repository.py` | Formation Commit readback reconstructs complete expected inputs and interpretation from the sealed Scene and accepted output, independently checks the manifest and empty initial dependency exclusion; the existing revision history check remains. This is reached by current_input, may_use, operation/use readback, Formation result linkage and strict recovery. |
| `test_formation_actual_inputs.py` | Seven real Home witnesses: original 3 plus Memory current-use/rebuild, continuation's own omitted material, continuation profile ceiling, invalid candidate retire and real encrypted historical restoration. |

No new source/owner/grant, migration, table, field, protocol dispatcher or
background service was introduced. The complete input tuple is already bounded
by the existing Scene/material/current-source admission and final wire binding.
The original Dependency owner creates/checks edges for every manifest input;
direct source restriction, recursive current gate, Cause root/anchor derivation
and continuation source-scope closure therefore reach previously unselected B.
These shared engines were not modified or replaced by cached allowed results.
Content remains exactly the freely chosen fragment, not all input text.

Original input roles are retained rather than weakened by selected-role claims.
Silas occurrence remains an anchor, not a new external Evidence root; existing
root deduplication and unknown-producer rules are unchanged. Formation output
cannot promote a frozen expression-only scope even by choosing only another
source, including when that scope comes through an existing Memory/Candidate.
Necessary same-transaction scope, source, Scene fence, Cause and Budget checks
remain in the actual accepting and final-use paths. Independent reply failure
isolation is unchanged and cannot manufacture a storage-success confirmation.

For legitimate revision, only the new Scene's actual current input is captured.
Old A/B can remain historical `previous/excluded` while valid C produces v2 of
the same MemoryId; old content/restrictions and origin Budget root remain. An
invalid deferred candidate may still be retired with a current authorized C,
without adopting that candidate as a fact or restoring its source. The tests
independently read the new manifest, original history, Cause roots, projections,
actual provider call counts and restored Home owners.

Pre-fix unpublished F2-2 records with incomplete captured input are not silently
rewritten/backfilled or declared independent by the stricter reader; they fail
closed if supplied to the new strict Commit audit. Original test/evidence files
remain intact. This does not change the accepted F2-1 protocol or erase history,
and is not a migration of a production Home. Correct new histories remain
recoverable even after their source becomes currently restricted.

### Versioned validation, failures preserved, limited review

Same supported Python 3.12.14 / SQLite 3.53.1, fixed dependency paths and local
age tool as the original delivery; temporary file Home only. No dependency
installation, real model/account/private database or environment repair.
Raw commands and environment paths are retained in `run-r1.ps1` and each log.

| Commit / log | Actual outcome |
|---|---|
| `a14b59b465495eead96a5b8f939b4b15cc34df39`, `r1-first-fix.log` | Runtime repair + tests; **24 run / 20 pass / 4 ERROR**. Original R1 three passed, but four new cases queried nonexistent SQL column `accepted_at_ms` instead of reading the actual record schema. Test error, not R1 red. |
| `de927d08e4e970cec91a5d4bef7fefa1aa3c3ccf`, `r1-fixture-confirmed.log` | Test-query-only repair; **24 run / 23 pass / 1 FAIL**. Background continuation's existing window budget rejected before the intended profile boundary. This was not accepted as a correct profile negative. |
| `111fa462ca94714acb5a6f20f36041c087c24998`, `r1-targeted-confirmed.log` | Only deterministic trusted test-clock scheduling changed; **27/27**, 16.478s, 12:52:12.7102179–12:52:30.5320149 UTC. Includes 7 repository R1 cases, 3 unchanged external repeated controls and 17 neighboring cases; not 27 distinct new tests. Real restricted-candidate encrypted restore included. |
| Same `111fa462…`, `r1-adjacent-regression.log` | **148/148**, 643.987s, 12:53:19.8941293–13:04:05.4591776 UTC. Formation lineage/prereview/process/recovery/migration, reply source, legacy Memory, Dependency/Cause including CR-R1, and actual read/composition/R1-byte-scope regression. No skips. |

Both successful runs began and ended at the same clean `111fa462…` checkpoint.
Runtime was last changed at `a14b59b…`; later pre-test commits changed only the
new test. The last test uses the existing trusted window transition, advancing
test time by 1001ms before a second background call. All caps, payload/source
metadata, root/child chain identities and previous debits remain; there was no
budget increase, refund or input trimming to make the profile test pass.
The exact expected profile refusal and one real dispatch are asserted.

One limited read-only review by Mencius
`01a0f1cd-0e22-7dd0-b553-02e7e670fc13` reviewed the R1 delta at `111fa462…` and
direct consumers. **No new finding**; complete current capture, source/profile
restriction, valid historical revision/retire, unchanged legacy protocol and
test authority/budget boundaries confirmed. It read the 27/27 log, ran no tests
and wrote nothing. Full report is `R1_LIMITED_REVIEW.md` in the supplement; this
is not external final approval or a new broad architecture audit.

### Impact assessment and stop

No full-backend rerun: the four runtime edits are confined to the new formation
capture/Commit-readback branches. Shared Dependency/Cause traversal, legacy
protocol interpretation, migrations/schema/recovery layout, cross-capability
dispatcher, public Home schema and frontend are unchanged. The 148-case direct
regression includes original nonempty migration/rollback, maximum shapes,
cross-page and pinned v9/v10 actual age restoration, plus real process faults.
0017 remains SHA-256
`681e0efba6c365bb3b03ca539e57256170e37f0d5e6a7bc22b4d71dd3c8f0433`;
0001–0016 and all six F0 contracts remain unchanged. No full-suite claim is made
for the new version. Prior 793 pass/9 loader errors and separate 176/176 at
`0a9b617…`, and original 35/35 at `a85efce…`, retain their original attribution.

After these tests, only PROJECT_STATUS.md and this record are updated. The
supplement records the actual final HEAD/tree/clean status, exact R1 increment
and full base cumulative patch, per-tested-SHA differences, raw red/green logs,
input/test hashes, limited review and manifest. Patch application is checked
from both reviewed HEAD and original base in isolated indexes; final trees
must equal the handoff HEAD. ZIP member size/hash checks are required. No real
workspace index, original logs or prior ZIP is overwritten.

**R1 repaired locally / pending external review; F2-2 NOT APPROVED.** Production
durable Active BLOCKED; Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate.
Local evidence commits only: no push, PR, merge, production enablement or later
F2/F3/F5 work. Stop here for external review.

## External final approval and PR closeout (2026-09-30)

The external final review closed F2-2-R1 as **FIXED / CLOSED** and approved
F2-2 for PR closeout. The reviewed handoff HEAD is
`1307ffe2aaeaa8e66ce6e0feef35754bed9d55cc` (tree
`3a433cb5a7c9aa825172c284379d5f88985d6b44`) on the original branch,
based on `b0515019ef35b39a75c2bb951e852107f942a39e`. From the tested
`111fa462ca94714acb5a6f20f36041c087c24998` to that handoff HEAD, only
`PROJECT_STATUS.md` and this review record changed. This closeout changes only
those two status documents; the eventual PR HEAD must be checked separately and
must not be described as newly tested runtime.

The R1 version-specific evidence remains 27/27 targeted (including three
repeated external controls) and 148/148 adjacent regression at `111fa462…`,
both exit 0 without skips; the latter includes encrypted restore. The original
full-backend attempt at `0a9b617…` remains 793 pass / 9 loader import errors,
exit 1, with separate 176/176 at the same SHA. R1 red tests and subsequent
fixture-scheduling failures remain recorded above; no R1-post-fix full-backend
result is claimed. External approval permits the docs-only push/PR, not merge or
production Active. F1 and F2-1 remain complete; F2-2 awaits merge and F2 as a
whole is not complete. Stage 2D remains INCOMPLETE and D-1C remains deferred
to the Move-in Gate. No subsequent F2/F3/F5 package begins here.
