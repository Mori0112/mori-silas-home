# F2-1 Memory Core implementation / review record

Current status: **APPROVED FOR PR CLOSEOUT / awaiting PR merge** (2026-09-30).
External implementation review passed; F2-1 is not yet COMPLETE. Earlier pending
review statements below retain their historical version attribution.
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

## B1 initial gate record (historical, before first test)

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

At the initial commit these checks were NOT RUN. That historical statement is
superseded only by the explicit results below, not rewritten as initially green.

## Implemented boundary (2026-09-30, before independent pre-review)

One package B1/B2; no parallel Commit authority, new service, provider, donor
code, automatic curation or public Memory endpoint. `experience-v1` is one
controlled supported shape, not a permanent taxonomy. Empty emotion/significance
is not synthesized and unknown event time stays null. All authorization callbacks
are installed by trusted local composition, never JSON role/owner declarations.

| Record / port | Authority and boundary |
| --- | --- |
| `mind_subjective_commits`, `memory-commit-v1` | Same canonical header/Scene uniqueness. Old Decision/Action contracts still require actual Decision; Memory has null Decision and exactly one closed operation. |
| `mind_memory_versions` + heads | Immutable MemoryId/version, explicit content, accepted time distinct from optional occurrence time, manifest/Cause/Commit/Scene/root binding. Head is a verified projection. |
| `mind_memory_candidates` + events/heads | Only explicit defer persists. Pending → adopted or retired, one terminal event. Payload survives both. `memory-disposition` names the approved retirement event, not a new content/domain fact. |
| `mind_memory_uses` | Exact Commit/result → final Home reply IDs or typed nonchat accepted result; not an extra Memory interpretation. |
| `MemoryComposition` / `MemoryIngress.run` | Current app-owned exact operation authority, current mode/epoch/Subject/fence, no public API or Wake. `list_pending` is scoped ID pagination, not content Recall. |
| `MemoryInputReader` | Closed `memory-scene-input-v1` target/history plus current accepted Evidence/owner slices. Exact issuer-held scope/slots and frozen material are bound to actual adapter wire. Old Recall/read protocols stay unchanged. |

Transitions: create/adopt → Memory v1; revise → same MemoryId next version;
defer → pending candidate (not Memory); retire → historical terminal lifecycle
(not endorsement). One output has zero or one operation. `reply_basis=memory`
requires actual Memory/version. Defer/retire require `operation` result binding;
they cannot fall back to an independent success confirmation. A genuinely
independent ordinary create reply can survive a known atomic owner refusal.
No natural-language classifier or generic response DSL is introduced.

Actual paths:

1. Existing Home create/retry → Scene/accepted batch → original Budget dispatcher
   → controlled-memory output → Memory owner + dependency manifest + Cause receipt
   + canonical Commit in one short transaction → current final Home acceptance,
   exact use link and Scene finish in one transaction. Ordinary Off remains the
   original provider path; no new public Home schema or frontend change.
2. Explicit installed `MemoryContinuation` → exact target/operation authorization
   → nonchat Scene (no fabricated turn/message/Evidence) → immutable snapshot →
   same-capability child of recorded original root → same metered dispatcher →
   canonical acceptance → typed result/use + finish. Retry identity is stable;
   completed replay is history acknowledgement, not a current-use grant. Changed
   replay premises are rejected before acknowledging old history.

Current gate, historical audit and historical review target are separate. Adopt
must actually retain the candidate premise and pass its current dependency/Cause
qualification. Invalid A can be explicitly excluded while valid B rebuilds M/v2;
M/v1, pins, restrictions and receipt lineage survive. Retirement uses valid current
input B plus exact historical disposal target; the invalid candidate is not a
current premise. No global dependency/Cause rule is relaxed.

Engineering bounds: 64 KiB canonical Memory record/output, 128 pending per Subject,
64-ID page with progressing cursor, at most 32 source pins/16 Evidence messages,
existing 1 MiB Scene input engineering limit and existing bounded dependency walk.
These are controlled implementation supports, not psychological capacity or
retention policy. Existing Budget canonical UTF-8 wire bytes/output reservation,
root/pools/unknown accounting remain authoritative; no token/price claim. Internal
provenance is not charged as a different undefined unit, nor stripped to fit.

## Migration, recovery and trust

The B1 compatibility gate passed **before Memory writers were added**: real Home
owners constructed Decision-only and Action histories in a full byte-preserved
0015 file DB; actual migrator ran 0016. Original header IDs/JSON/digests and all
dependent rows/indexes/triggers survive. Deliberate failure after full DDL restores
the old schema, rows and schema_migrations atomically. foreign_keys stays ON;
no global connection changes/sqlite_master writes. Fresh/repeat/checksum/LF new
checkout and closed-contract/REPLACE/update/delete/hidden-key negatives included.
Only new unpublished 0016 evolved within this branch; no registered production
checksum was rewritten. 0001–0015 and six F0 contracts remain byte-identical.

Recovery manifest/set v9 includes six exact Memory counts/classes and independent
Memory owner readback, Commit/Scene mandatory readers, schema attestation. A v8
manifest is not filled with synthetic zero fields: use its pinned v8 runtime for
restore/readback, then explicit forward migration to 0016 before v9 operation.
Normal same-DB restart retains Scene/Commit/root and never resends unknown.
Old-backup restore remains Budget quarantine; successful owner audit grants no
dispatch/query permission. Existing local age encryption only, no D-1C device drill.

Trusted local installation controls mode/configuration, scope/continuation grants,
clocks and controlled adapters; ordinary caller values confer none of these.
Independent ordinary reply classification is a closed typed adapter contract,
not proof about arbitrary natural language. Review/Memory history retained here
does not grant presentation, search, automatic future surfacing or domain writes.
Unknown/result-missing generation remains blocked instead of invented adoption;
no daily Mori unlock/product UI was added. Production installation remains blocked.

## W1–W10 evidence map

| Group | Actual witnesses (all synthetic full-migration Home DBs) |
| --- | --- |
| W1 | `test_memory_core`: real Home create/empty effects via revision seed, ordinary fragment/null time, actual Commit with zero Decisions. |
| W2 | `test_memory_core`, `test_memory_boundaries`, `test_memory_revision`: real defer/adopt/retire, chat/nonchat competition, no fake Evidence, current target authorization, original root child. |
| W3 | `test_memory_boundaries`: independent connections same candidate, exact Subject, missing reader, changed replay, unissued slot/bool fence; `test_memory_process`: actual replacement processes. |
| W4 | Final accept and post-Commit reply source withdrawal; candidate receipt revocation before dispatch; old source pins preserved (`test_memory_boundaries`). |
| W5 | `test_memory_revision`: invalid A → restricted v1 → same-ID v2/B excluding A; invalid candidate adopt refused, precise lawful retire succeeds. |
| W6 | Exact material mutation and forged slot/grant deny; 16 individually small inputs exceed unchanged aggregate budget, zero continuation dispatch; real unicode/emoji/escapes retained. |
| W7 | Atomic failure, independent vs Memory/operation-dependent replies, failed retire leaves pending and cannot confirm; `mind_memory_uses` audits actual sink including old reply history. |
| W8 | Real os._exit in 10 Home phases plus 6 typed-continuation phases; same Scene/child, no half adoption, no unknown refund/blind retry, accepted Commit resumes without regeneration. |
| W9 | `test_memory_migration`, `test_memory_recovery`: nonempty old owners, rollback, checksum/LF, guards/corruption, 65536-byte record, 128 pending + overflow + retire/reuse, all-page age restore. |
| W10 | `test_memory_modes` reuses actual W4 barrier with Memory capability: Off/Shadow/blocked after handoff rejects late writes and retains holds. Normal restart and old backup separately covered. Full affected F1 regression still pending below. |

## Versioned raw evidence (not additive totals)

Every log carries full tested HEAD, exact runner/command, UTC start/end, exit and
start/end clean status. Logs are ignored outputs and exported explicitly, not Git.

| SHA | Log | Actual result |
| --- | --- | --- |
| `44506655b638f780be735810b019e877ad25e4ac` | b1-migration-first | 1/1 |
| `9872b154ad087fb078ab681f662c2715ff82dfc9` | b1-migration-gate | 2/2 compatibility gate |
| `daea855d7d2f2a0218b390d3da739f8cb2f6bcf1` | b1-home-first | 18/18 Memory + old Commit/Action |
| `98dd81d75139b5ba8e8fbed9884cad719e13f03f` | b2-continuation-first | 6/6 |
| `6b3e1ebb457e9c69b5d892268ae6252a84127e4a` | b2-revision-first | 6 run / 5 pass / 1 error: revision Cause scope needed previous receipt |
| `d464991b837706f904454e89902a3a059d0007a6` | b2-revision-confirmed | 6/6; stable Cause scope history retained, audit uses receipt state-version not scope sequence |
| `4271072aa37825ce0445e29a6e8777ee1d3bd9a8` | b2-recovery-first | 11/11, original 65-candidate page witness and age restore |
| `50202416201317ea8819143bfdc4adf94b1848bd` | b2-boundaries-first | 8/8 |
| `4663876e928228a19bb2ec900abf7515f664b7be` | b2-max-continuation-modes | 28 run / 26 pass / 1 fail / 1 error; old table-set fixture omitted new tables; max-output fixture correctly hit background budget. Both real process suites and 6 mode cases passed. |
| `b570948d5f239157ea6edc0d810b4271efd3ea31` | b2-max-confirmed | 20/20; table list corrected, after max test output reservation tightened to 1000, no pool raised/cleared. Real 128-capacity and age restore. |
| `80b7fdbe0e5b5383e74d4576661eb9e1a2fa2bed` | b2-final-boundaries | 19 run / 18 pass / 1 fail: eight slices actually fit; negative fixture did not cross ceiling. |
| `8bab7d040efe2c299fca95c55e57fe9d5ab6b146` | b2-final-boundaries-confirmed | 19/19; sixteen slices actually cross unchanged ceiling; no provenance deletion/budget increase. |

One independent read-only pre-review is in progress at `8bab7d0`; no findings
claimed closed yet. Related legacy regressions and one frozen full backend are
still pending. No frontend tests planned: no frontend/public Home protocol change.
Old F1 889/889 and other historical totals are not F2-1 results. Final delivery
must append exact results, findings/remediation and final-vs-tested differences.

## Independent pre-review and narrow remediation

The preceding paragraph records the pre-review start, not its final verdict.
Russell reviewed `8bab7d0` (observed `432177a` was docs-only). Static findings:

- P2-1: candidate lifecycle accepted unknown schema/version and unchecked event
  fields when digest/indexes were self-consistent. Fixed by closed per-state shape,
  exact deterministic IDs, version/types, canonical Commit/operation/result/time
  and disposal manifest binding, without recursive Commit/lifecycle readback.
- P2-2: absent Commit foreground checks scanned all Memory JSON by Scene. Fixed
  by exact deterministic Commit ID probes through existing UNIQUE indexes. Full
  history audit still visits all records independently; exact orphans still fail.
  No new index/migration or increased work ceiling.

Author reproduced both at clean `432177a97376044f3519d895f887e61fcdceea45` using
`prereview-findings-red.log`: two tests, eight failed assertions (seven malformed
pending fields plus growing query work). Probe SHA-256
`9307dc373d37a27321c152dc1cc7b0d378d63cc3448c1310972ef3d8abcd3076`.
For ten missing-Commit lookups, SQLite VM work grew from 350 to 5460 with only
64 unrelated real-owner deferred histories. No fabricated successful rows.

Fix/test commit `1005325b6202f86e68ab8c3f06a7f7a137ca5137`:
`prereview-fixes-targeted.log` **33/33**, 80.764 seconds, no skips. All new Memory
modules included; pending/adopted/retired corruption negatives, exact orphan
rejection, real dual-entry process exits, maximum shape/capacity and age restore.
The same missing-Commit witness now costs 370/370 steps (empty/64 histories).
Original red probe/log retained; final regression source in
`backend/tests/test_memory_review_findings.py` extends it with terminal/orphan cases.

`b2-legacy-regression.log` at `432177a` was intentionally stopped while the CR-R1
large-history fixture was still constructing, to fix the confirmed review issues
before freezing. It is **partial / not a passing suite** (exit 1), not a test
failure verdict and not a claimed regression total. Completed lines are preserved;
no source changed while that process ran. The subsequent single full backend must
cover these old paths; do not add partial counts to another run.

Limited read-only re-review of the two fixes is pending; frozen full backend NOT RUN.

## Final local handoff (2026-09-30)

The last line above is the recorded pre-freeze state. Both P2 findings are now
closed by the **same** read-only reviewer after inspection of `1005325`:
`lifecycle()` closed schema/header bindings; `commit_for_scene()` indexed orphan
checks; `record/candidate/audit` links; accepting `_proposal/_event/write` ordering;
existing 0016 UNIQUE indexes; corresponding fixture assertions. No recursive
Commit/lifecycle loop or new current-use requirement in historical audit was
found. No remaining blocker/high/medium finding in that review's scope. Reviewer
ran no tests; execution results below are the primary implementer's evidence.
The review transcription and limited re-review attribution are exported separately.

Exactly one frozen complete backend run:

- SHA: `acd3634796fd043c984ba40649ef6276de829dd2` (docs-only after runtime `1005325`).
- Command: supported interpreter, `python -B -m unittest discover -s tests -v`.
- `final-backend-frozen.log`: **924/924, no skips, 2586.155 seconds**, exit 0.
- UTC: 2026-09-29 16:55:29.0943851 → 17:38:38.0349354.
- Start/end HEAD identical; worktree clean throughout. No source edits during run.
- Covers the actual affected F1 paths including BUD-R1, SCN-R1, CR-R1, F1-7/8/9,
  source lineage, recovery/migration/public Home paths, plus new Memory witnesses.
  Recovery/offsite tests use controlled temporary fixtures, not real B2/VM/USB
  accounts or another D-1C drill. No unrelated frontend run.

One explicitly recorded **post-full test-fixture-only** strengthening:
`716f0983d761949a796a6dcde379b1b309f87fea` changes only
`backend/tests/test_memory_review_findings.py` (restore original immutable trigger
before corrupt-history owner readback in both pending/terminal probes, plus EOF
normalization). This removes ambiguity from the fixture's original comment about
schema coherence. The original red probe remains untouched as historical evidence;
it demonstrated owner readback behavior, not acceptance by full schema attestation.
`b2-post-full-fixture.log`: **4/4**, 9.432 seconds, exit 0, clean start/end at that
SHA. Same 370/370 indexed-work observation. No runtime, SQL, migration, F0, budget,
configuration, frontend or public protocol change after the full run. Do **not**
claim a full run on the final fixture revision; do **not** sum 33+924+4 as unique
coverage. The independent reviewer reviewed the runtime fix; this later fixture
strengthening was diff-checked and executed by the implementer, not attributed
to an additional independent audit.

After `716f0983`, final tracked changes are only PROJECT_STATUS and this review
record. Full final HEAD/clean status, all tested-version deltas, cumulative file
list/patch/stat and exact-baseline application/tree check are in the review ZIP.
New unpublished 0016 raw SHA-256:
`49ef9a65ae50c003cec65a99c88399f98b19c1c2bd6cca5f6c0aff5e6ff3b927`.
Old 0001–0015 and F0 files remain unchanged. Remote main was re-read after testing
and still equals the approved `06227f019c6e485409715b40a19f8f3327a26ff2`.

Limits remain explicit: controlled local byte adapter only; no real cognition,
Recall/search/ranking, automatic Memory creation/curation, presentation product,
Wake/Agency, third Action or new life source. The continuation cannot replace a
frozen input or blind-retry unknown/result-missing generation. A v8 backup requires
its pinned runtime before explicit forward migration; v9 does not reinterpret it.
Maximum record/pending/page sizes are engineering supports, not permanent mental
capacity, significance, retention or deletion policy. No donor code/dependency was
copied. Stage A's versioned donor observations remain references, not new audits.

**F2-1 is NOT APPROVED / pending external final review.** F1 limited engineering
COMPLETE; production durable Active BLOCKED; Stage 2D INCOMPLETE;
D-1C deferred to Move-in Gate. Local commits only; no push/PR/merge or later F2.

## External final review and docs-only PR closeout (2026-09-30)

沈砚's supplied external review approves `a0121be2881bcf961343862d6d1fcec006dbe214`,
tree `25f1f3f688bea1e729ceae944aad3ef01f3b5388`, for PR closeout. Both P2 fixes
are accepted; no remaining blocker/high/medium was identified in that review.
Review document SHA-256: `f8268ae5510a72ea2e966ad910443c7d4ce246319efc07ca53d82bc8c1f0e496`;
PR authorization SHA-256: `62dc7572e4c3d98c6e8bbe739ae8574f4ff37d97b9dce7a7084fdaab7f836b34`.
The original 602027-byte review ZIP hash remains
`03537b776a8077ed1a74a6becfbb5d55e68f250c0a7a0ce018b616e16e0285e4`.

Closeout re-read remote main at `06227f019c6e485409715b40a19f8f3327a26ff2`,
confirmed the reviewed HEAD/tree, clean checkout, 43-file cumulative list,
original ZIP/patch and 0016 hashes, and exact-base patch application record's
tree against Git. Only PROJECT_STATUS.md and this record change after reviewed
HEAD; runtime/SQL/migrations/tests/F0 and production gates remain unchanged.

Evidence remains 33/33 at `1005325`, frozen 924/924 (no skips, 2586.155s) at
`acd3634`, and fixture-only 4/4 at `716f0983`; no rerun or summed test count.
Original red and stopped partial logs remain historical evidence. The external
reviewer's 6/6 SQLite 3.46.1 synthetic SQL checks supplement, not replace, actual
Home owner/migrator evidence on supported SQLite 3.53.1; the reviewer did not
rerun Home's 924 or 4 tests. No tests are run for this docs-only closeout.

This authorization permits pushing the existing branch and creating one PR,
not merging or enabling auto-merge. Await Mori's explicit merge authorization.
F1 limited engineering COMPLETE; F2-1 awaiting merge, not F2 COMPLETE; later F2
packages NOT STARTED. Controlled Memory Core is not automatic memory generation,
Recall/search, Current Context, real psychological/model validation, production
presentation or Wake. Production durable Active BLOCKED; Stage 2D INCOMPLETE;
D-1C deferred to Move-in Gate. Earlier NOT APPROVED records are preserved above.
