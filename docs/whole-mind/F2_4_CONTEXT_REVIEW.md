# F2-4 Current Context — implementation / review record

> 当前：2026-10-04 外部终审通过，F2-4 受控工程范围 APPROVED FOR PR CLOSEOUT／待合并。四项 P2、pinned 旧版恢复及当前入口与冻结 C1 隔离已有对应证据；接受相同 backend 实现的449＋715分段覆盖1164个支持ID，不是一次连续完整回归。8个冻结实验不计通过或skip；原ERROR与第39/46轮自然失权UNKNOWN保留。代码冻结，本轮仅两份文档及PR收尾，合并须Mori单独授权。F2整体未完成、F3未开始；production durable Active BLOCKED；Stage 2D INCOMPLETE；D-1C deferred to Move-in Gate。下文旧停点均为历史状态，最新结论见末节。

## 2026-10-02 C1 candidate checkpoint — FAILED / NOT APPROVED

Stopped under candidate authorization §5 (scale brake). No B2/G1 expansion,
full backend, push, PR, merge or production activation. The candidate is NOT
ready for acceptance. T1/T2 remain externally CLOSED for their prior difference;
this candidate has additional OPEN findings. All earlier history below survives.

### Actual implementation and coverage claims (not acceptance)

Only `c1-g0-evidence-v1`: accepted Context G0 → exact Home sources / child G0
calls; installed `controlled-provider-v1` → admitted Mori Evidence manifest
leaves retaining their individual roles. Uninstalled producer types refuse.
`context_checks.py` prepares postorder structural records before dispatch;
`RecentReader.validate` consumes them in existing final accepting transactions.
`SourceCheck`, recursive GateLimits, and spending policy values are unchanged.
Context call/use remain canonical actual-input/acceptance evidence. New checks
are revocable structural premises, NOT source, semantic owner, grant or Cause.

|Read / mutable fact|Candidate barrier or existing protection|Evidence / limit|
|---|---|---|
|Home message exact version/body/status/session/turn and accepted batch|Home UPDATE/DELETE, collision INSERT/REPLACE, completed-turn append bump Home revision|Home-only trigger bodies; no Mind reference. Legacy exact REPLACE test passed. Exhaustive collision/mode matrix NOT RUN|
|Home completed turn identity and acceptance|Turn mutation/deletion/collision barrier; existing immutable acceptance owner readback|Ordinary pending/new-turn transitions excluded; 96 hot rounds retain one proof scope|
|Evidence identity/head/validity, lazy Home synchronization|Raw Evidence mutation/collision and validity append barriers; existing owner current-use|Home deletion before Evidence sync refuses distant ancestor; this alone does NOT prove synchronization writes survive (review H1)|
|Source lineage restrictions / dependency obligations|Lineage and obligation INSERT bump Mind revision; existing immutable histories|Time-boundary proof expires without a new pin; no semantic obligation is cleared|
|Producing Scene / settled budget / manifests|Completed Scene and settled head UPDATE; relevant new manifest/edge barriers; original projection/event guards|Not a verified exhaustive SQL mutation matrix; scope deliberately excludes other producer profiles|
|Subject, config, current Scene / request authority|Subject barriers; config + new runtime incarnation in proof scope; current read/recheck/final gates|Clock rollback invalidates incarnation; live request authority loss refuses dispatch|
|Proof / edges / progress|Immutable WITHOUT ROWID tables, collision guards, canonical hashes, schema comparison|These do not prove trusted issuance against new self-consistent INSERT; review H2 remains OPEN|

The implementation uses two revision rows, proof headers, direct-edge records
and append-only recheck progress. No transitive closure, new service, daemon or
second body store. Proof writes themselves do not advance revisions. Home
barrier is one-way Home→revision; it does not grant Off-mode Mind permission.
Actual all-mode tests for this new barrier remain a gap, not presumed complete.

Reuse requires matching runtime/config/Subject/revisions and `checked <= now <
until` (no upper bound only when no applicable future boundary exists). Each
new runtime creates a new incarnation; clock rollback refuses and rotates it.
Final gate rechecks the current scope. Schema is compared against canonical
migrations initially and guarded by the schema cookie subsequently. These are
declared supported-SQL/schema assumptions, not cryptographic protection against
arbitrary database writers or file corruption; review H2 is within the promised
SQL-insertion coverage and is NOT excused by that physical-corruption limit.

Bounded preparation has 256 frames, 2048 slices, 30-second service deadline;
each slice has up to 8 discovery actions, yields after its measured 100ms
threshold is observed, and retains the original reader's node/edge limits.
This is not a hard 100ms transaction guarantee (an indivisible operation may
exceed it). Meter declares 1 MiB result bytes and 409600 VM steps per slice.
Progress reads the previous persisted cursor in the same job; current code
does NOT offer cross-process resume of an old cursor. A new runtime rebuilds.
Cancellation/revocation stops the service, not a grant refresh or silent retry.

### Exact test versions — do not combine into a green total

All logs carry command, interpreter/dependency identity, UTC times, frozen SHA
and clean start/end state. Only disposable fully migrated synthetic Home data
and controlled responders were used. No full backend or frontend was run.

|SHA / original log|Observed result|
|---|---|
|`ed4786619c5cd20b5c52b4043017bfbf9da8de37` / `c1-candidate-first.log`|1/1, two real rounds|
|same / `c1-candidate-24-first.log`|1 FAIL; round 16 step-byte limit; kept original red|
|`023f5db7aacea0ff924640c8c25292be1554a8d6` / `c1-candidate-24-local-memo.log`|1/1, original 24-round positive after transaction-local immutable call memoization|
|`d25a52d60da8d4a4f403bd4cc4341e163b23177f` / `c1-candidate-96-cold-first.log`|1 FAIL; 96 hot rounds succeeded but restart did not|
|`6c4276d6a5a408f92989c59903856bb34c1c87f1` / `c1-candidate-24-cold-sliced.log`|1/1 composite: 24 hot + restart + unrelated historical edit|
|`fb0c4c243b1286b8255db03cd1d79071e30d1782` / `c1-candidate-boundaries-first.log`|17/17: 5 new boundary cases, 1 candidate migration, 9 unchanged T1/T2 regressions, 2 adjacent migration cases|
|same / `c1-candidate-long-restore.log`|3 run / 2 pass / 1 FAIL. 96 hot passed, restart failed; distant Home ancestor deletion refused; 24-round real encrypted restore passed|

Latest SQL/runtime/tests SHA is `fb0c4c243b1286b8255db03cd1d79071e30d1782`;
subsequent repository changes in this checkpoint are review documentation only.
No claim of final all-green, C1 closure, or candidate equivalence is made.

### What the real measurements do and do not show

At 96 hot rounds, historical graph depth reaches 96, but the stable recent
window still has 31 direct inputs/edges and 15 proof reads; final-gate measured
SQL is 436 and owner-result bytes approximately 758489. Exact ID/version/turn/
order and previous full-turn checks in the hot witness pass, with zero legacy
provider calls and unchanged budget caps. This is finite evidence, not support
for arbitrary history, all input sizes or all scopes.

24-round cold witness at `6c4276d`: restart 34 slices, 24 new checks, 2.733s,
8791 measured SQL statements, maximum slice 157.375ms; unrelated historical
edit 37 slices, 25 new checks, 2.996s, 9321 measured SQL statements, maximum
slice 144.745ms. Both max measured slice bytes: 759415. However cold suffix
completeness oracle is weaker than the hot test (review M3); passing does not
establish independent full-window equivalence.

96-round restart at `fb0c4c2`: 77 measured slices, 16864 measured SQL statements,
max slice 183.439ms / 862112 bytes, then `Recent grant expired/revoked`; no
completion. The generic error includes Scene authority/liveness and several
conditions. It does NOT establish expiry of the 300-second grant or heartbeat
lock contention. No direct heartbeat exception chain was captured. The second
96-round cold case (unrelated edit) was not reached. Normal long-history restart
acceptance therefore FAILED; retain the partial progress, not call it success.

Counter limitations: `Meter` counts queries/results through its wrapper, and
VM instructions while its handler is installed. Current authority calls using
the original connection and pre-handler checks are not all included in the
SQL/byte counters. These are NOT complete end-to-end work measurements or
provider tokens. Also `fetchall` allocates before its byte check (review M2).
Do not represent the current numbers as proof of complete engineering bounds.

### Persistence / compatibility evidence and limits

0001–0019 are unchanged relative to `c128f232`; 0020 is a new unpublished
candidate, fixed LF by exact .gitattributes entry. Original draft at `ed478661`
SHA256 `d28decc2edbd6606b6c241937d4974d48cf2d2f96298b60f95576ca3d7167375`;
latest draft at `fb0c4c2` SHA256
`b77cbcc19ed9227502a796131462f61fa621c06d0b40ba75a599d394c60ec59f`.
Only disposable tests used the earlier draft; no existing registered real Home
or checksum was edited. Original Git versions/logs preserve both drafts.

Strict recovery set/private manifest v11→v12 adds the Home revision, Mind
revision, Context calls/uses, checks, edges and progress. `ContextCheckAudit`
independently reads historical records without granting current permission.
The real nonempty 0019→0020 witness preserves old owner rows, checks rollback
including schema_migrations, repeated upgrade, checksum negative and LF.
The 24-round age backup/restore independently reads 24 calls, 24 uses, 23 checks,
473 edges and 74 progress rows; old-format/missing-inventory negatives and
restored quarantine/zero dispatch are tested. This is NOT D-1C or general B2.
Corrupt-progress coverage is incomplete (review M1); normal restore passing
does not certify all malformed history or maximum 256-frame records.

### One limited read-only pre-review: OPEN findings, not remediated

Reviewer Hooke reviewed `c128f232`→`fb0c4c2`, without writing/running tests or
accessing private data. Exact report is included as `c1-independent-review.md`.
Runtime results there were relayed, not independently rerun. Static findings:

- H1 High: `MeterCursor` does not forward `rowcount` required by Evidence
  synchronization; AttributeError can roll back a newly synchronized restriction.
  Existing Home-header-first negative does not reach that branch.
- H2 High (SQL insertion model): proof hit checks self-consistency, not trusted
  issuance / actual complete input and child binding. A newly inserted coherent
  digest is not authenticated issuance. Static path, NOT a reproduced public API
  exploit. Stronger restore audit does not substitute for final acceptance.
- M1 Medium: progress audit omits same-job cross-page binding, terminal sequence
  rules and completed-root proof linkage.
- M2 Medium: MeterCursor.fetchall checks byte limits after full materialization.
- M3 Medium: cold suffix oracle uses received length; does not independently
  ensure all expected recent full turns survive.

No fixes claimed. The 96-cold failure triggers authorization §5's scale brake;
additional safety/measurement gaps preclude endorsement. Do not continue by
raising caps, broadening authority, concealing the error or adding a platform.
Minimal next decision is whether to authorize a narrow follow-up that first
captures the actual lost-authority cause and closes H1/H2, then proves bounded
cold progress and stronger readback/oracles. It is NOT approval to resume B2.
Concurrency of final source change, all-mode barrier writes, mixed-proof SQL
insertion, process-exit cursor continuation and maximum-shape history still
lack the requested complete witness. These are explicit uncompleted items.

Current result: C1 FAILED / B1 PARTIAL / NOT APPROVED. Production durable Active
BLOCKED; Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate. Stop for external
limited review with all changes preserved.

### Original candidate authorization record

Start: `c128f232e76a24e456fe6643245aff3a76df9673`, clean. Remote main checked:
`676665600934ac2119db036c808d5a51ae338dfc`. The supplied candidate authorization
is 13942 bytes, SHA256 `dae1fd57b0cb65308c426f6d9583b213b3a7229c68ddff4f769e7f8c79a8fce9`;
design SHA256 `81e675f87d12b3b6bc58cde25f9892d76b3e91410453514c2fda8f15edd55a2d`;
review SHA256 `69b75a26818e69193f241aac80bd8054a5e028084dd865312c364d841607d675`.
All input member lengths/hashes match the supplied manifest.

T1/T2 are externally CLOSED for the previous limited difference. C1 remains
unproved. This authorization permits only a controlled C1 candidate, its bounded
structural records/barriers/recheck and necessary local persistence verification.
The two approved F0 Transactions paragraphs are applied before runtime changes;
the other five F0 documents and default recursive GateLimits remain unchanged.
Profile: accepted `controlled-context-v1` G0 calls and the installed
`controlled-provider-v1` producer with admitted Mori Evidence leaves only.
No implicit profile extension to G1, Recall, Memory, Action or production.
No B2, full backend run, push/PR/merge or later package is authorized.

This section records implementation as it happens; it does not replace any red
test or acceptance history below. Historical statuses remain tied to their SHA.

Status: B1 PARTIAL / C1 EARLY GATE OPEN / NOT APPROVED. Stopped at the authorized
early feasibility gate; no production activation. This is not package completion.

Base: `676665600934ac2119db036c808d5a51ae338dfc` (PR #42 merged).
Branch: `agent/whole-mind-f2-4-current-context-20261002`.
F2-3 is merged; its old red tests and follow-up results retain their original versions.
Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate. No later package authorized.

## Authorized inputs

- Stage B ZIP SHA256 `de807de2876d3d1a409b05710fa923e35694476818f759f89924acbd24a508c2`.
- Authorization: 13302 bytes, SHA256 `57291b5daee77d41bb479920ee8f3e78dd8839933c76689d2df31b39a4d09d5a`.
- Plan: 31807 bytes, SHA256 `21cfac656cc2ca657f021f1d22b9e16a8b169523b2f3d43c297f235013ec90cc`.
- Stage A scope: 16795 bytes, SHA256 `9940caa88ec6e8a4d37daa77205e6a999acb1cd688c95a115fc83d03ae5aa1f7`.

All package member sizes/hashes checked against its manifest before implementation.
Remote main matched the base. Old worktrees/untracked content preserved.

## Execution order and gates

One package B1/B2. First: nonempty 0018 upgrade/rollback/constraint witness;
then real multi-turn recent input and original-budget search-to-answer witnesses.
C1 must cover recursively inherited inputs, not only bytes or one isolated turn.
C2 preserves an actual G1 budget opportunity without increasing any cap.
C3 separates local receipt from exact measured handoff and adapter input.
Only after these gates close: remaining recovery/compatibility, one read-only
independent review, narrow repairs and a frozen full backend run.

Current implementation is incomplete. No test result or recovery compatibility
is claimed merely from adding schema or protocol names.

## Early migration evidence

`663c722486eca892e943f74fddda9697c37da52c`, `b1-migration-first.log`:
2 run / 1 pass / 1 cleanup ERROR. The real nonempty 0018 Memory/Recall/Home
upgrade, injected rollback, FK and old immutable constraints passed. The fresh
database test left a SQLite handle open: SQLite's transaction context does not
close the connection on Windows. Fixture-only repair uses `contextlib.closing`;
the original error log is retained. This is not reported as 2/2.

`bd91ef85692142a221c4abc32193a717ecf5e106`: migration rerun 2/2.
During B1, still-unreleased 0019 adds the actual Home attempt to the Context call
key; only temporary fixture databases used the earlier candidate. The original
candidate remains in `663c722`; no registered real Home database was rewritten.
The updated 0019 must receive fresh migration evidence, not inherit 2/2.

`ec356d45477efa3866c975264994d9321570536d`, `b1-context-first.log`:
two actual Home rounds pass, 24-round gate fails on round 9 (`context_node_limit`).
First diagnostic cause: the tentative dedup key included per-read capture time,
so one exact source was counted repeatedly. Narrow repair removes capture time
from traversal identity, retaining it in call evidence. No cap, source or gate
was removed. The original failing test/log remain; longer-chain behavior still
requires a new run.

## C1 gate outcome and exact evidence ownership

`6fcef7a5d2b52379f674879fe7cbb63ae55deb0b`,
`b1-context-canonical-dedup.log`: 2 run / 1 pass / 1 FAIL. The first 16 actual
Home rounds complete. Round 17, with the first complete-unit eviction and 31
direct inputs remaining, refuses on its 257th edge against the unchanged 256
edge limit. Exact-source dedup now works; prior producing calls remain reachable
through the retained replies. The complete history does not shrink with the
displayed suffix. This rejects this candidate traversal, not all possible designs.

`20c28c256292faa0ae3b94b9fda257e52aaa828c` adds test evidence only:

- `b1-context-sink-witness.log`: 3 run / 2 pass / 1 FAIL. Two real rounds and
  current-16 + prior two-sided exchange pass. The 24-round positive test remains
  red at 17, without skip/expectedFailure or changing the success assertion.
- Before that assertion fails, independent owner/sink checks establish 16 actual
  controlled dispatches, zero legacy provider calls, 16 Context reply uses, zero
  failed-turn Silas replies and no failed-turn `context:g0:1` reservation.
- `b1-migration-and-old-seams.log`: 30/30, comprising current 0019 migration,
  existing Budget, BUD-R1, Scene, Recall runtime and FINAL-R1 exact-version tests.
  These do not close C1 and are not a full-backend result.

Original policy unchanged: chain `[4,100000,10000]`, Home `[8,1000000,100000]`,
request total 10000/output reserve 1000. Test windows advance with real waits;
retry does not receive a new chain. Python 3.12.14, SQLite 3.53.1; original fixed
dependencies through the previously supported runner's PYTHONPATH. No installation.
The initial bare-interpreter metadata check lacked the already-used extra site;
the original runner configuration resolved it without modifying the environment.

`stats.depth` records actual recursion visits, not memoized subtree height.
The gate also checks cached height. Low logged visit depth must not be presented
as proof of shallow full provenance. The post-round-four suffix oracle is weak;
successful counts are not claimed as complete recent-boundary acceptance.

## Limited independent review — NOT full package review

One read-only reviewer inspected base → `6fcef7a` and the corresponding red log;
no tests or changes by the reviewer. `20c28c2` test additions were outside that
review. Full returned report is preserved as `limited-review.md` in the package.

Open findings (static, not yet independently reproduced or repaired):

1. **High:** SourceCheck passes historical `captured_at` into current-use checks.
   Future-effective restrictions may become applicable without a new pin. Use
   one trusted current traversal time, retaining capture time only as provenance.
2. **Medium:** the legacy-producer branch checks Evidence inputs directly without
   the same structural node/edge/depth accounting. Its SQL bound is not proof of
   consistent structural limits. Route these checks through shared accounting,
   preserve roles and versions, and do not compensate by raising limits.

The reviewer confirmed the measured n-squared edge growth (before eviction) and
noted that a depth-17 path also exists by round 17. Producer-batch memoization may
reduce duplicated owner reads for multi-message replies but cannot alone repair
the supplied one-reply-per-turn failure. Do not move edge accounting after node
dedup to erase real distinct edges.

No further runtime expansion is performed after the C1 stop. These findings
remain explicit blockers in an incomplete local checkpoint, not approved code.

## Minimal next decision and unfinished boundary

Recommend a narrow revisit of historical producing-input audit versus current
disclosure/semantic-use traversal, preserving exact direct lineage and required
current revocation checks. Explore bounded shared owner readback / same-call
memoization rather than copying text or a transitive closure. An accepted digest
cannot substitute for current permission. No alternative is proved yet.

Dropping an optional *whole* recent suffix before accepting any of its material
may avoid a total refusal, but repeatedly omitting the immediately prior lawful
reply would not satisfy C1 or the protected-recent experience. It is not silently
selected as a successful fix. Increasing global bounds or cutting ancestors is
not authorized by a failing usability test.

NOT RUN / incomplete: G0→S0→G1 search integration, C2/C3, Context producer support
across F2-2/F2-3, full provenance/version/negative/long-text/interleaving matrix,
new Scene mandatory readers, v12 recovery inventory, v11 pinned encrypted restore,
full package independent review and frozen backend suite. Ordinary old-seam
regressions do not prove these new paths. Search explicitly refuses rather than
returning the pre-search draft. No F0, old migration, frontend or deployment change.

The unpublished 0019 variants are retained in `663c722` and `ec356d4`; only
disposable test databases used them. Final candidate 0019 has fresh migration
evidence in the 30-test run. No real registered database checksum was rewritten.

Start/end remote main: `676665600934ac2119db036c808d5a51ae338dfc`.
Final handoff is an early-gate checkpoint, not a completed F2-4 final review.
No push, PR, merge, production activation or next package. Existing work is kept.

## 2026-10-02 limited continuation — T1/T2 repaired, C1 still blocked

This section supersedes the *current* open-finding status above, not its history.
Start `14b7d3931ac5da7fbe9d97c06b562fb7d70e148f`, clean; remote main still
`676665600934ac2119db036c808d5a51ae338dfc`. Authorization: Mori's pasted
“B1 早期复核与限定续工”: only T1/T2 and one C1 alternative within existing authority;
stop if a new persistent eligibility authority or changed disclosure rule is needed.
No such new authority has been implemented. B2 is NOT authorized by this checkpoint.

### Red → repair → bounded regression (no stitched all-green claim)

| Revision | Log | Actual result |
|---|---|---|
| `79a9125021e56988cdf5dacab0077a12ee1c705c` | limited-t1-t2-red.log | 4 FAIL: T2 real accounting failure; three T1 fixture preparation failures, **not** T1 reproduction |
| `e93bb72d8b3c8f1f5c264c3974b7ea1e87f95b88` | limited-t1-setup-diagnostic.log | 1 FAIL; exposed fixture SQLite connection used in ASGI worker thread |
| `0d56050cb46484bf6550e10bd1b4e39e38961ae3` | limited-t1-t2-real-red.log | 4 genuine FAIL: three expired-time permissions wrongly allowed; legacy height 0/nodes 1/edges 1 instead of 1/3/3 |
| `712e185cf99debb8b254537749009ac72c225dec` | limited-t1-t2-first-green.log | Same 4/4 PASS after runtime repair |
| `5a43f42ae8ad0c5b7321635512980a7ab8aecabf` | limited-t1-t2-expanded.log | 8 PASS / 1 fixture ERROR: tried to restart already-started Budget composition |
| `82efa60256046fd65f8697495808ec31daf5f8d2` | limited-targeted-regression.log | 39/39 PASS, including 9 new narrow tests, 2 early Context positives, existing Budget/BUD-R1/Scene/Recall/FINAL-R1 |
| same `82efa602` | limited-c1-still-red.log | 1 FAIL: original 24-round positive still stops at round 17 |

Fixture repairs use a separately opened/closed connection on its owning thread,
and a new legitimately started app composition on the same temporary Home.
No global connection policy, owner result, budget or permission was weakened.
Each run used the original fixed interpreter/dependencies, a fully migrated
temporary file Home and real owners; no private data or model. Logs contain exact
commands, environment, start/end SHA, timestamps and clean status.

T1: one trusted current time per SourceCheck, supplied afresh by Scene composition
at each RecentReader.validate. Capture time remains unchanged historical evidence.
Real A2/Home fixtures register a future semantic restriction **before** Scene/input
capture, complete before it applies, then cross its boundary with the same pin.
Direct Mori, Context-producing reply and old controlled-provider reply all now
refuse. The recent-Mori test crosses the trusted clock between actual capture and
validation in a second real Home request: no second adapter call, reservation or
reply/use. The first call's settled history remains. Four other roles remain
permitted by the deliberately semantic-only restriction; no role collapse.

T2: both Home-reference nodes and exact manifest-input nodes use `_begin/_finish`
for the same cumulative nodes/edges/depth limits. Legacy inputs call `check_input`
with their original typed pin and role; subtree height is no longer zero.
Home-reference and bare manifest-input views are distinct structural nodes when
both occur; no invented Home body reference is attached to a manifest-only pin.
Same-traversal Evidence permission reuse is keyed by `(exact pin, role)`, never
shared across uses or checks. All incoming edges are charged before cache lookup.
Tests cover old/new producer shapes, two replies sharing a real old producing call,
five roles, the inclusive 256-edge bound and cached height at depth 16/17.
`depth` retains its old visited-recursion meaning; new `graph_depth` includes cached
subtree heights and is only a checked lower bound if traversal aborts. `evidence_reads`
counts distinct successful/attempted Evidence current-use evaluations per pin/role,
not all repository calls or SQL statements. `work` counts progress-handler callbacks
per 100 VM instructions; `bytes` is unique materialized Home-message canonical bytes.
None is a provider token or billing measure.

### C1 assessment: why no safe shortcut was installed

1. `ContextRepository.bind_call/accept_reply` preserves all exact G0 direct refs
   and the final Home acceptance in `mind_context_calls/uses`; later display
   trimming does not alter earlier call records. Its `call/use` readers prove
   canonical records, producing Scene/Subject, Home acceptance and settled Budget
   binding. They do **not** certify current ancestor eligibility or completed
   invalidation propagation.
2. `0010_dependency_integrity.sql:72–100` reacts to changed Evidence versions and
   new owner manifests through registered `mind_dependency_edges` only.
   `DependencyRepository.is_restricted` checks obligations, not a completion
   watermark. Context's additional recent-input refs are JSON in call records,
   not registered Context dependent manifests. The Scene manifest only covers its
   original Mori batch. Absence of an obligation cannot certify the rest of G0.
3. Even registering the direct Context edges would not itself solve this:
   `dependency_gate._Traversal.walk` still recursively reads pinned ancestors;
   timed restrictions can activate without another version event. A successful
   current-use proof would need exact coverage, current change/permission scope,
   time horizon, corruption/reader failure and restart/restore invalidation rules.
   No existing Context owner record supplies that proof. F0 Transactions §4.2/4.4
   forbids treating an unpropagated/absent restriction as permission.
4. Same-producing-call memoization is safe only inside one bounded check. It can
   save reads for multiple reply messages but does not shorten the one-reply-per-
   turn graph. No alternative implementation was added merely to save SQL while
   claiming that C1 had closed. Nor were expressions relabelled as independent
   Evidence/causal roots or historical-only to evade semantic-use restrictions.

Current measured result after T1/T2 and a strengthened independent sink oracle:

| Round | Direct refs | Nodes | Edges | Checked graph depth | VM callbacks | Home bytes | Evidence evaluations |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | 1 | 1 | 1 | 1 | 7 | 213 | 1 |
| 8 | 15 | 15 | 64 | 8 | 76 | 3013 | 8 |
| 16 | 31 | 31 | 256 | 16 | 155 | 6213 | 16 |
| 17, refused | 31 | 32 | 257 | ≥16, unfinished | 154 | 6213 | 16 |

The oracle now compares exact Home message ID/version/turn/order/content records,
whole selected turn batches, and the immediately preceding accepted reply; it
does not equate repeated text counts or “some Silas exists” with correctness.
16 accepted dispatches/uses remain; failed round has zero Silas replies and no
`context:g0:1` reservation, legacy provider zero. The original [4,100000,10000]
chain policy and global traversal bounds are unchanged. This gives evidence for
16 consecutive short rounds in this fixture, **not** a supported long-conversation
range. The 24-round positive remains red, not expectedFailure/skip. A longer
multi-eviction success run is NOT RUN because no safe new candidate exists.

**Specific approval boundary / smallest next proposal (not implemented):** review
whether the existing Context/Dependency owners may gain an explicit, auditable
current-eligibility projection tied to complete direct-call provenance, source
changes and time horizons, with recursive fallback whenever coverage is unknown.
This would introduce durable authority/invalidation and recovery obligations,
not just memoization; it therefore requires the additional decision named in this
authorization. Benefits would be bounded reuse without erasing old inputs; risks
are incomplete invalidation, time expiry and restore freshness. No schema or
permission changes are made on this assumption. Alternatively changing disclosure
semantics would be a separate product/contract decision, not an engineering fix.

### Limited difference review and stop

Local read-only diff review (not a new independent full-package review): runtime
diff is confined to `context_input.py`; all memo state is traversal-local, role/time
scoped; current rechecks still occur in accepting transactions; normal denials
retain the existing `ContextExecution.accepting` return-false boundary. Old
capture/pins and all prior records are unchanged. Tests add red/green witnesses and
replace the weak recent-tail oracle. 0019, 0001–0018, F0, production config, global
limits and Budget accounting are byte-for-byte unchanged from this turn's start.
The original independent `limited-review.md` is retained and not restated as a new
approval. T1/T2 are locally repaired with targeted evidence, pending external review.

No full suite, new migration/recovery run, G1/search expansion or B2 was executed.
Original 30/30 remains at `20c28c2`; it is not combined with 39/39 into a new total.
**C1 FAILED / B1 PARTIAL / NOT APPROVED.** production durable Active BLOCKED;
Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate. Stop here for external review.

## 2026-10-02 — limited recent-disclosure candidate: V1 STOP / NOT APPROVED

This append does not supersede any earlier failed C1 result. T1/T2 remain externally
closed; C1 stays frozen/FAILED and H1/H2/M1/M2/M3 remain OPEN. The current controlled
candidate has **not** established trusted coverage. V2 and V3 are NOT RUN. No B2,
full backend, G1, production activation, push, PR or merge occurred.

### Exact authority, versions and implemented subset

Authorization: `F2-4_近期阅读替代_限定候选实施包_2026-10-02.zip`, 23970 bytes.
`F2-4_近期阅读替代_限定候选实施授权_2026-10-02.md` SHA-256
`13367eccdd29e3ff2a12830c45aea74acc921f31719b06ef4a70b707e2d7272f`.
All supplied manifest member bytes/hashes were checked and retained outside Git.

- Original worktree `.worktrees/f2-4-current-context`; branch
  `agent/whole-mind-f2-4-current-context-20261002`.
- Start `ff0165ed9121497ed969e3b45c575e1988a9b728`, tree
  `e67b8f7795673d3576c3465c3e4651abb10a6862`.
- Real remote main at start and closeout readback:
  `676665600934ac2119db036c808d5a51ae338dfc` (no fetch or branch switch).
- Latest runtime/SQL repair `5df4f3f41a1fa975d2dbfa08f1c016d71e1dd490`.
- Latest tested source/test snapshot `170b76425ff744a0c96efba871606541de9fecc2`;
  after the runtime repair it adds only two failing V1 tests plus their helper.
  Subsequent closeout is documentation only; final SHA is in package git-state.

Approved narrow F0 Transactions and Typed Interfaces additions were committed
before the candidate implementation. They distinguish disclosure-for-this-use
from factual/authority qualification; no Flags change or broad Off exception.
Those clauses authorize a conditional design, not evidence this code meets it.

Candidate changes: new forward `0021_recent_disclosure.sql` and LF attribute,
`recent_disclosure.py`, two narrow Context read/accept bridges, one test module.
0001–0020 unchanged; 0021 is new/unreleased and its intermediate versions are in
the local commits and patches, not silently checksum-relabelled installed DBs.
Only disposable synthetic Home DBs were migrated. No actual user DB was opened.

Implemented experimental responsibilities: body-free Home change journal;
conservative Home/lineage/controlled restriction projection; canonical call/use
and legacy `controlled-provider-v1` direct-input view, coverage and edges;
bounded 64-child propagation cursor, reached restrictions and guarded closure.
Input bodies remain in Home; no transitive body store. New G0 profile is selected
only by app-owned Context composition, default off; no HTTP activation entry.
Existing Scene/fence, current input gate, Budget and final Home accepting TX remain.
No new path uses the C1 proof service or falls back to it (real entry witness).

This is incomplete: profile/purpose still needs explicit persisted/wire version
binding rather than the current internal flag alone. Independent scoped owner
audit, trustworthy complete legacy coverage, prior validity/quarantine absorption,
all mutation paths, actual bounded SQL accounting, and cross-page acceptance
coverage have not closed. Do not install 0021 in an existing Home on this evidence.

### Actual tests and failure history (do not sum into a final total)

Supported existing Python 3.12.14 / SQLite 3.53.1, existing dependencies; no install.
Every named run uses real migrated temporary file SQLite and real Home/Scene/
Budget owners plus controlled responder. Logs contain command and tested SHA.

| SHA / log | Result and exact meaning |
|---|---|
| `294213d…` / `v1-entry-red.log` | 1 FAIL: initial real G0 still reached frozen C1; kept as feature red. |
| `abc5fc8…` / `v1-entry-first.log` | 1/1: candidate actual entry avoids C1; one controlled call, zero legacy fallback. |
| `536ec73…` / `v1-closure-first.log` | 5/5: small closure, same-TX race, forged update/replace, foreign Subject, clean new input. Not full V1. |
| `8bdc389…` / `v1-old-history-first.log` | 7 run / 6 pass / 1 fixture ERROR: ORDER BY 2 on one-column table. |
| `f665ad5…` / `v1-old-history-fixture-corrected.log` | 1 fixture FAIL: sorted migration rows compared by prefix. |
| `06caa6b…` / `v1-old-history-identity-corrected.log` | 1/1: real nonempty v20 upgrade, injected migration failure whole rollback, unchanged old rows, repeated upgrade, old soft-delete barrier. |
| `2ede2c8…` / `v1-reviewer-source-red-verified.log` | 2 real FAIL: forged future Home projection and favorite+group change both leak indirect B/C in actual wire and complete Home. |
| `5df4f3f…` / `v1-reviewer-source-remediation.log` | 9/9: narrow SQL origin binding, readback comparison and favorite exemption repair; both indirect leak IDs now absent. No V2/V3 conclusion. |
| `170b764…` / `v1-remaining-blockers-red.log` | 2 real FAIL: untrusted first coverage insert; pre-journal quarantine actually disclosed by G0. V1 STOP. |

`v1-reviewer-source-red.log` is retained separately: tests did execute/fail, but
Git SHA/status capture was blocked by sandbox identity (`dubious ownership`).
Its printed empty HEAD/clean claim is **not reliable version evidence**. The
verified repeat above is authoritative for that red. External runner now aborts
on failed Git capture; no global safe.directory or connection strategy changed.

Independent-tail strengthening for this limited witness: A is a 5000-byte input,
B genuinely consumed A, C is a 2500-byte input. Under the unchanged 10000 request
limit, C's full suffix contains B but excludes A's large complete turn. Tests
assert actual indexed A→B and B→C, and absence of direct A→C before attacking.
They then inspect the actual adapter wire and Home sink. No private text, fake
normal owner results, increased quota, lease, global graph limit or source pruning.
Oracle limit from the independent follow-up: the A/B/C input relation is asserted
against the candidate edge table, not an independent complete wire-input catalogue.
The helper asserts no B/C disclosure and zero legacy calls; Home completion and
one controlled call are observed in these logs, not asserted for every variant.
Thus this is not yet the full independent V1/V3 oracle required by the package.

The small initial closure observed 3 propagation pages / 4 reached nodes / 3 replies.
These are not long-chat costs. 24/96 rounds, process restart, time/release matrices,
complete SQL/row/byte measurements are **NOT RUN**. The code's `sql_vm=0` placeholder
is not a measurement or evidence of bounded zero work. No cost improvement over C1
is claimed. Current synchronization uses broad integrity queries; scalability is
unproven. Do not reinterpret 9 passing cases as the candidate's full acceptance.

### One independent review, targeted repairs, explicit remaining stop

Plato performed one read-only V1 review, then confined follow-up to findings and
repair evidence. Report records and limited follow-ups are included in the package
(links normalized to repository-relative locations; follow-up advice condensed);
the reviewer did not run tests or edit files. Initial findings: two blocker,
two high, one medium oracle gap. Not a general whole-package approval.

1. Projection origin collision: reproduced; SQL now binds original source/time
   and insert boundary, runtime detects conflicting pre-existing Home/lineage
   projections. Limited independent follow-up recognizes this original counterexample
   as repaired, with two-path evidence in the 9/9 run; no blanket projection approval.
2. **OPEN blocker — coverage acceptance is still bypassable.** On an actual v20
   Home accepted provider reply, its synthetic source is removed before upgrade.
   In v21 `DisclosureRepository.cover()` rejects `Missing influencing source`.
   A direct first INSERT with canonical-view-consistent values nevertheless succeeds
   with every schema trigger intact: coverage=1, pending=0. This is a real accepting
   boundary violation, not merely a hash mismatch during later audit. The new red
   proves this write/pending violation; it does not claim to have additionally
   reproduced the reviewer's longer corrupted-grandancestor wire scenario.
3. **OPEN high — pre-journal quarantine is not absorbed.** Real Evidence owner
   quarantines a changed group/fingerprint in v20 while Home message remains sent.
   Actual migrator upgrades to v21. New real Home G0 receives both the old root and
   its reply, calls the controlled adapter once and accepts the reply. No legacy
   provider call occurs. Known ambiguous old restriction became implicit permission.
4. Favorite exemption omitted identity fields: reproduced; client/reply-to/group
   are now compared. Limited independent follow-up recognizes this counterexample
   as repaired along with finding 1.
5. Oracle gap: pure indirect and initial-insert counterexamples added. It is only
   partially addressed; full V1 cross-page/legacy acceptance remains unproven.

Per authorization §4 V1 and §6, trusted write/independent readback did not close:
**stop here rather than build V2/V3 on this false allowance basis**. This is a
failure of the submitted candidate, not a claim that all bounded alternatives
are impossible. Current code and red tests are retained, not reset/cleaned.

Smallest next repair direction, NOT implemented: inductive parent-before-child
coverage; exact complete owner input universe; same-TX independent canonical owner
validation required even for first direct SQL insert; atomic full edge insertion
and pending removal. Merely checking parent coverage exists is insufficient.
Existing Python owner digest/Scene/Home/Budget checks could be forced by a
connection-local read-only trigger callback, but function registration is a new
explicit trusted connection boundary, not a self-issued persistent certificate.
Missing/untrusted callback must fail closed; old weak coverage must not be treated
as a trusted root. This needs concrete acceptance/restart/readback evidence before
proceeding, not a wider permission statement or Mori choosing SQL columns.
Legacy validity/quarantine must also map conservatively from exact owner facts,
without upgrading basis-only correction into blanket disclosure denial or release.

### Old C1/recovery and final boundary

Actual recovery still invokes `ContextCheckAudit` in `backend/app/recovery/audit.py`.
Nothing disabled or filled its mandatory reader. Its unresolved failures are not
fixed by the new path avoiding it. Scoped full new-record owner audit and complete
recovery compatibility/encrypted restore remain unverified; no claim that ordinary
entry tests prove them. No old-backup quarantine or production gate is lifted.

Final artifact is a **failed V1 candidate checkpoint**, despite the required
candidate-review ZIP name. It contains limited/cumulative patches (old unapproved
C1 is separately identified), exact git state, unchanged migration identities,
raw red/green logs, independent review, test-version diffs and hashes. Final
documentation does not cause another runtime test run.

**V1 FAILED / V2 NOT RUN / V3 NOT RUN; B1 PARTIAL / NOT APPROVED; C1 frozen;
B2 NOT AUTHORIZED; production durable Active BLOCKED; Stage 2D INCOMPLETE;
D-1C deferred to Move-in Gate.** No push, PR, merge or later-stage work.

## 2026-10-02 RD-V1-1 / RD-V1-2 only: candidate repair checkpoint

Current scope supersedes only the previous stop on these two defects, not the
historical findings above. Original branch/worktree retained; start/reviewed HEAD
`85ffeeafdec67b33ceb4a4d395dfe8f0e197a934`; main remains
`676665600934ac2119db036c808d5a51ae338dfc`. Initial tree was clean.
User authorization is the chat document “近期披露 V1：复核结论与定点修补”, §5.
No new F0 edit, C1 fallback, global connection policy, quota or dependency change.

### RD-V1-1: strict acceptance, not an external ticket

`0022_recent_owner_coverage.sql` adds one strict protocol projection over the
existing canonical Home/Context/Scene/Budget inputs. `recent_owner_accept` invokes
`recent_owner_verify` on **every first INSERT**, including direct SQL. Trusted
application composition installs `DisclosureRepository._verify_insert` on that
same connection. It only reads owners inside the accepting transaction; it does
not accept caller/provider booleans, cached permissions or reusable credentials.
Absent/raising/non-success callback fails closed. Controlling the Python process
or replacing its functions is outside this trust model; a SQL function name is
not a signature. No cross-process authority service or signing registry added.

The callback reads complete owner call/use and Home acceptance, the associated
Scene and settled Budget record, exact ordered inputs, Subject/source identity,
historical version pins and original roles. Each Silas parent must already have
strict v2 coverage and match its actual owner acceptance. Its own direct producer
is reread; all ancestors are not recursively rescanned. Unready parents are not
guessed complete in lexical order. Unknown/missing inputs, absent owners and
incomplete/cyclic pending cannot produce closure. Three real accepted turns plus
controlled missing-strict-projection corruption prove parent-before-child and
count owner calls (preflight + trigger verification), not V3 performance.

Existing weak coverage and edges are never deleted, rewritten or silently relabelled.
New `mind_recent_owner_targets` enumerates accepted outputs independently of the
filtered edge view. Existing weak targets remain pending until their full owner
preimage and exact old edges pass verification. New weak inserts require a strict
row in the same transaction; strict insert, edge fill and pending removal are
atomic. Rollback leaves no partial strict/weak/edge/pending changes.

### RD-V1-2: old ambiguity is not permission

Before granting disclosure, `sync()` reads non-eligible A1 heads through the real
RawEvidence owner and binds exact validity events into conservative restrictions
using the reserved `controlled:a1-validity:<event>` identity. SQL verifies the
event/source/Subject/interval binding. Existing page propagation then reaches
derived replies. These old ambiguous quarantine facts are not treated as an
explicit basis-only correction or silently released. Current/history distinction
and original event history remain; normal refused reads do not erase accepted
owner restrictions. No new basis-only release classification is invented here.

Genuine nonempty v20 → v22 tests build a sent Home source, let its real Evidence
owner quarantine a fingerprint/group mismatch, upgrade with the actual migrator,
then prove root + reply absent from actual G0 wire while clean new input completes.
Separate pure-indirect A→B→C tests derive the expected input relation from actual
adapter wire and original call refs, not the new edge table: B saw A, C saw B but
did not see A. They check IDs, versions, roles, turns, body digests, Evidence pins
and Home reply acceptance; denied A/B/C are absent, controlled calls=1, legacy=0,
new Home reply accepted. Source owner state remains restricted.

An additional **isolated absence-of-journal witness** temporarily omits/restores
the Home update trigger while creating a real fingerprint mismatch and real A1
transition; schema is restored before G0. Only the A1 restriction exists, so its
indirect blocking cannot be credited to the Home journal. This is not represented
as a genuine old-runtime multi-turn upgrade. The genuine old upgrade and this
isolated causal-projection witness are complementary, not interchangeable.

### Migration and limited scope

0001–0021 bytes/checksums remain unchanged. Forward 0022 starts in LF, registers
its actual SHA, rejects changed-checksum replay and supports repeated upgrade.
Real nonempty weak-v21 upgrade retains every preexisting row; strict projection
starts empty. Injected migration failure rolls back schema/rows/version registry.
An invalid weak-v21 record remains historical but cannot pass direct strict
INSERT or actual Home entry (zero controlled/legacy calls and zero reply).

The new class is a limited candidate protocol, **not a complete recovery release**.
Full strict inventory/owner audit/encrypted restore and deployed protocol binding
remain unverified; no new recovery format claim. `ContextCheckAudit` remains in
the existing mandatory recovery path. Old C1/H1/H2/M1/M2/M3/cold failures are frozen,
not repaired by avoiding them. V2/V3, 24/96 rounds and restart scale tests NOT RUN.
`sql_vm=0` is still a placeholder; broad synchronization/readback cost not measured.

### Exact evidence versions (never summed)

| Commit / raw log | Actual result and limit |
|---|---|
| `85ffeeaf…` / `rd-v1-original-red.log` | 2 FAIL: original first-insert bypass and actual old-quarantine G0 disclosure reproduced before edits. |
| `12f1c715…` / `rd-v1-first-targeted.log` | 11 run / 8 pass / 3 fixture FAIL: old upgrade assertions expected `(21,)`, actual `(21,22)`; retained, not defect-red evidence. |
| `9f40dc3…` / `rd-v1-expanded-first.log` | 27 executions pass, including 11 duplicates from an imported TestCase; only 16 distinct tests. Import fixed, not advertised as 27 independent cases. |
| `3360f6ee…` / `rd-v1-complete-targeted.log` | 19/19 (11 original + 8 limited). |
| Same `3360f6ee…` / `rd-v1-adjacent-regression.log` | 36/36: real Evidence validity/fingerprint and Scene entry/Off/Shadow/blocked paths. |
| `1875314…` / `rd-v1-review-evidence-followup.log` | 22 run / 21 pass / 1 test with 2 subtest ERROR: Context CHECK rejected corruption fixture preparation; not a runtime defect or successful rejection oracle. |
| `98665ec49daf6d4fc91985a4f968e985367e22f9` / `rd-v1-final-targeted.log` | 22/22. Fixture keeps SQL shape and corrupts owner digest, restores guards before callback. Same runtime/SQL as 3360f6e; only test evidence changed. |

Commands, interpreter, UTC start/end, clean status and exact SHA are in each raw
log. Python/SQLite and dependencies are the existing supported environment.
Only temporary synthetic Home databases and controlled adapters were used.
No full backend/frontend, real provider/private chats or V2/V3 tests were run.
Final status docs do not trigger another test cycle.

### One read-only review and limited evidence follow-up

Einstein reviewed `85ffeeaf→3360f6e` read-only; no tests/mutations, no newly confirmed
reachable bypass in this limited trust model. Report flags evidence gaps rather
than granting acceptance: owner corruption matrix, full wire fields and A1-only
indirect isolation. The following test-only changes add those specific witnesses;
original reports/logs remain in the repair package. This is not an exhaustive
matrix of every version/role/order mutation or a supported mixed-legacy input
protocol: corrupted filtered-view tests are labelled as such, not a real future
source/producer. No blanket whole-candidate approval is inferred.

The same reviewer inspected only `3360f6e→98665ec` and the new logs: no new
finding. Full wire-field coverage and A1-only isolation gaps are closed in their
stated fixture scope; four-owner corruption coverage is improved, not exhaustive.
The genuine old-runtime indirect-chain upgrade and all valid-shaped version/role/
order mutations are not claimed tested. No second broad review or runtime change.

**RD-V1-1/2 repaired with limited evidence, awaiting external review / NOT APPROVED.**
B1 PARTIAL; V2/V3 NOT RUN; B2 NOT AUTHORIZED; C1 frozen; production durable Active
BLOCKED; Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate. Stop after export,
no push/PR/merge, no later-stage implementation.

## 2026-10-03 — RD-V1 external closure, V2/V3 limited continuation

Authority: Mori's supplied “F2-4_RD-V1修补复核通过与V2V3续验_2026-10-02.md”,
section 4, and the original limited recent-disclosure candidate authorization.
RD-V1-1 / RD-V1-2 are externally CLOSED only for their two reviewed defects.
This does not approve all V1 attack surfaces or this candidate. Start:
`1e710d39badac842e3226bdb128f3f63089cc27a`, clean, original branch/worktree;
remote main independently remained `676665600934ac2119db036c808d5a51ae338dfc`.
No second worktree, reset/clean/stash, changed dependencies, private data or model.

### V2: explicit basis semantics, not a blanket revision exemption

Forward 0023 adds one immutable, exact source-lineage classification:
`basis-correction-disclosure-v1`. 0001–0022 bytes/checksums are unchanged.
`RawEvidenceRepository.record_basis_correction` uses the original source-change
acceptance transaction and separately requires an exact current
`resolve_basis_disclosure` authorization. Ordinary source-change authority alone,
provider text, HTTP labels, old revision or quarantine are not this authority.
Original formal lineage still restricts facts/semantic support, decision reason
and authorization prerequisite. No Memory/Decision/Action owner gate changed.

The classification's first SQL INSERT requires a temporary, trusted connection
callback reading the exact accepted source history in the same transaction.
Missing callback, wrong binding, old operation relabelling, UPDATE/DELETE/REPLACE
and failed transaction are rejected. The callback is removed after acceptance.
This trusts the controlled application/connection, not an attacker replacing
Python functions. It is not a general release mechanism or new permission service.

Real Home tests prove old/corrected expression can both reach G0 after the named
acceptance, while the Evidence owner still refuses formal purposes. They do NOT
constitute complete end-to-end Memory/Decision/Action revalidation tests.
Direct and pure-indirect no-word-overlap restriction witnesses reuse the actual
wire/call refs rather than derive expected ancestry from disclosure edges.
Two independent half-open time intervals, final-acceptance changes after dispatch,
Off/Shadow Home change before A1 synchronization, and clean new input/gap are
covered. Consumption already settled is retained when a new reply is refused.
The controlled authority/responder proves the protocol, not language understanding.

The real nonempty v22→v23 witness retains all old rows, fails/rolls back an
injected migration, then upgrades/replays successfully. Prior v20/v21 migration
and strict callback negatives remain. This is NOT a new full recovery release.

### V3: actual process, independent input oracle and actual measurements

`tests/recent_v3_worker.py` runs an actual child process using real temporary
Home, Scene, Budget, source owners and ASGI create. After its process exits, a
different PID opens the SAME database and accepts the next two turns. This proves
ordinary restart after completed work, not crash takeover at every phase.
Coverage count before/after startup is logged; no re-signing of all old coverage.
Neither C1 fallback nor mandatory-reader disabling was used.

Before capture, the oracle independently enumerates Home message/turn units,
forms the largest complete suffix under the declared 32-input and unchanged
wire/output/space rules, and checks all actual dictionaries (ID/version/role/
turn/time/order/body/metadata). It never uses received length or disclosure edges
to choose its expectation. Short 24/96-round runs and a 32-round mixed long/short,
three-message-burst run include repeated full-unit eviction. They prove these
finite synthetic shapes only, not arbitrary semantic continuity.

`tests/recent_work_meter.py` observes real SQLite connections during actual
entry, including synchronization, pending views, coverage callbacks and triggered
SQL. It preserves existing progress interrupts. Returned rows and UTF-8 value
bytes are counted; numeric/null bytes have a stated synthetic encoding. VM is a
100-op sampling counter (partial remainders can be missed), trace invocations
include trigger repetitions. These are NOT scanned rows, disk I/O, exact memory
allocation, provider tokens or money. Independent oracle reads are excluded;
wall seconds include instrumentation/oracle overhead. Idle/post-assertion reads
are excluded. Startup and first schema-reference construction are labelled;
warm/cold costs must not be silently compared.

Runtime `sql_vm` is now null, not a misleading zero. The actual measured values
are in raw V3 logs and exported structured measurements; no unmeasured counter
is advertised as an enforced comprehensive cost ceiling.

Final frozen-run samples (human round numbers; value bytes, not wire bytes):

| Path | seconds | sampled VM | returned rows | value bytes |
|---|---:|---:|---:|---:|
| short round24 | 0.9392 | 1,076,400 | 18,088 | 13,324,344 |
| short round96 | 1.2855 | 2,999,800 | 22,599 | 18,948,310 |
| new process, round98 | 1.2975 | 3,028,500 | 22,599 | 18,948,536 |
| mixed/burst round32 | 0.4845 | 645,300 | 7,312 | 7,040,773 |
| first actual legacy coverage (schema reference already warm) | 0.1602 | 58,400 | 1,454 | 1,031,244 |
| one restriction processing | 0.1519 | 48,100 | 1,102 | 770,224 |
| after that closure | 0.1573 | 63,400 | 1,445 | 1,013,724 |

Fresh-process startup at 96 existing strict coverages returned 426 rows /
243,881 value bytes, 18,700 sampled VM and 0.0431s; strict coverage count remained
96, rather than rebuilding it. No comprehensive restore/audit claim follows.

### Narrow fixes from genuine V3 failures

1. At `e232a3f`, the 24-round test failed on human round 20: 19 accepted replies,
   20 settled calls, no new reply on failure. Exact suffix still matched.
   Original denial was “Recent grant expired/revoked”; the original trace did
   not capture the precise heartbeat exception, so lock contention is an
   inference, not independently proven root-cause text. Reading the 31-item
   window on the preceding turn returned ~37 MB of repeated owner values.
2. `012a8e4` reuses immutable owner preimages only in one explicit checking
   transaction/scope, with a finite 128-entry cache. Any same-connection write
   invalidates it; outer scope exit clears it. The first INSERT callback always
   starts fresh and performs full validation. Current disclosure, time, mode,
   source lifecycle, fence and payload checks are NEVER cached. Current call
   sites do not cross commit/rollback inside the scope; this is not a portable
   cache API or cross-transaction certificate. Real V1 SQL negatives remain.
3. At `100908b`, two genuine tests showed 129 already-classified basis events
   and 129 already-closed restrictions blocking new Home work (zero dispatch).
   `ad6fad5` selects only truly pending A1/Home/lineage events, commits finite
   128-item synchronization pages, and queries relevant current restrictions
   and unclosed boundaries by existence. Closing more than one page now reports
   remaining work. No count/lease/budget/graph limit was increased.
   All 129 original reasons remain; no bulk release or history deletion.
4. A further real 129 non-basis lineage pending-page witness demonstrates
   progression and closure before clean supply. It is not an exhaustive
   >128-pending matrix for A1 and Home event types; those retain their small
   lifecycle, upgrade and negative witnesses. Larger pending frontiers can
   still conservatively hit the unchanged 256-page/30-second bound.

Global pending views, integrity queries and owner history reads still grow with
history. The fix is NOT O(1), an infinite-history guarantee, or a completed
general propagation system. The finite cost trend is delivered for external
review; no larger-scale usability/cost claim follows.

### Versioned evidence — raw failures retained, totals never spliced

| Commit / log | Actual result |
|---|---|
| `8953fd03` / v2-basis-red.log | 1 FAIL: explicit-basis ordinary conversation unavailable before protocol. |
| `7b47e843` / v2-basis-first.log | 1/1 same positive after narrow source protocol. |
| `9db6e44b` / v2-lifecycle-first.log | 29 run / 28 pass / 1 fixture ERROR: wrong expected exception class. |
| `18312e97` / v2-lifecycle-green.log | 59 run / 58 pass / 1 obsolete upgrade-fixture assertion FAIL. |
| `0b74115e` / v2-upgrade-fixture-green.log | Failed upgrade assertion only, corrected and 1/1; not a new 59/59. |
| `e232a3f3` / v3-24-first.log | 1 genuine FAIL on human round20; measured process output retained. |
| `012a8e49` / v3-preimage-regression.log | 29/29 V1/V2. |
| Same / v3-24-preimage-reuse.log | 1/1: 24 rounds + same-DB new-process2. |
| Same / v3-96-preimage-reuse.log | 1/1: 96 rounds + same-DB new-process2. |
| `100908ba` / v3-history-red.log | 2 genuine FAIL, already processed history miscounted as pending/current ceiling. |
| `ad6fad57` / v3-history-first-green.log | 31/31 limited history + V1/V2. |
| `25a2a9cb` / v3-cost-mixed-first.log | 5/5: lifecycle costs, cache scope, meter guard, synthetic timeout retention, real mixed32. |
| `49e321a90043efad911266ace057332a10b85730` / v2-v3-final-targeted.log | 39/39 in 248.445s, clean start/end SHA; 24+2, 96+2, mixed32 and all limited lifecycle tests included. |

The existing supported Python 3.12.14 / SQLite 3.53.1 and fixed environment were
used. Each log records exact command, clean SHA and UTC start/end. No whole
backend/frontend run, dependencies installation or real provider was used.
Earlier F2-4/C1 and original RD-V1 logs retain their own SHA/results; none are
relabelled as V2/V3 evidence.

### One readonly review and limited remediation

Einstein reviewed the narrow source protocol, same-TX preimages, V3 oracle/meter,
then only the concrete pending-query follow-up. No confirmed P1 or new authority
bypass. One P2: parent timeout discarded captured child evidence. `25a2a9cb`
prints captured stdout/stderr before rethrowing; a labelled synthetic timeout
test verifies retention. The same reviewer closed this P2 in a limited follow-up.
It preserves decoded text, not a claim of arbitrary binary byte-for-byte output.
Raw reports are exported without rewriting earlier “pending evidence” into
approval. Owner callback invocation in the small cache test is method-level;
the separate V1 suite provides actual SQL-trigger negative/positive evidence.

### Stop / remaining limits

Candidate awaits external review / NOT APPROVED; B1 PARTIAL; B2 NOT AUTHORIZED.
Only G0 recent disclosure is exercised, not G0→search→G1, final answer budget C2,
full C3, Current Context completion or production eligibility.
C1/H1/H2/M1/M2/M3 and old cold failure remain frozen. ContextCheckAudit remains
mandatory in the existing full recovery path; ordinary startup success does NOT
prove that path or resolve old C1 defects. Complete new-class audit/strict
inventory/encrypted restore/old-backup matrix and persistent per-call profile
binding remain unclosed; 0023 is a candidate migration, not a deployed recovery
format. No blanket unsupported-owner or current-use exemption is introduced.
No new F0 change this round; no 0001–0022 change; no production gate/config change.

production durable Active BLOCKED; Stage 2D INCOMPLETE;
D-1C deferred to Move-in Gate. Local commits only. No push, PR, merge, B2 or later
features. Final evidence docs only after frozen validation; export limited and
cumulative patches with tree-application check, exact files/state and hashes.

## 2026-10-03 original B1/B2 resumed — implementation in progress

Authority: `F2-4_近期披露V2V3复核与原包续工_2026-10-03.md` §6. This
supersedes the preceding V2/V3 stop, not the production or owner boundaries.
Start: clean `29582f88701d1cfa1f02a0d1017e5557264e0590`, same branch/worktree;
remote main read back as `676665600934ac2119db036c808d5a51ae338dfc`.
0001–0023 remain byte-identical. No new F0 changes in this continuation.

### Local cost/profile work

0024–0026 add targeted lookup/index affinity and authoritative pending registration;
they do not create an allowed-result cache. Same-transaction immutable owner
preimages are shared with existing 128-entry bound; writes invalidate that memo.
0027 binds the exact named recent-disclosure purpose per call. Historical NULL
remains the old protocol, never defaults to current profile. Both directions of
mid-execution profile drift are denied; spent usage still settles independently.

Original history17→82 baseline: sampled VM 740300→2467300, returned values
9.286→14.434MB, measured 1.4002→2.6124s. Equal-shaped warmed history49→146:
exact Context producer reads remain 384 / 7133184 bytes; expected-edge reads
5642 / 4474470 bytes; whole observed VM 580300→625600, returned values
17641245→17461468 bytes, 1.6593→1.6795s. Same31-message window; 48 warmup
on each prevents unequal startup-short producer preimages. This is finite
synthetic evidence, NOT O(1), peak memory, token cost or a hard overall work cap.
The whole-operation SQL/callback/read-allocation bound remains to be closed.

Supported runtime remains Python3.12.14 / SQLite3.53.1, fixed dependencies.
Pinned actual v23 runtime produces a nonempty temporary Home; 0024–0027 upgrade,
per-migration failure rollback/schema/checksum/replay and old NULL preservation
are tested. 0028 still needs its corresponding forward witness.

### Named G0 / search / G1 candidate

No-search remains one generation. Search output is a closed Context query,
not the old Recall independent-reply contract. The same Recall owner accepts
`context-recall-acceptance-v1`, performs one authorized paid page, then the same
Scene calls G1 on the original chain. Real controlled wire G0=959 bytes and
G1=1834 bytes in the first small fixture; original chain [4,100000,10000].
No private data, real model, new root, raised quota, C1 or legacy-provider bypass.

All original G0 refs persist even when G1 is later. The exact Recall page keeps
typed source/version, slices, ambiguity/omission/cursor metadata in its owner.
0028 derives additional Home disclosure influences from the actual adopted
Memory manifests, not excluded/previous premises. These index rows are not a
new Dependency manifest, causal root or independent semantic evidence. Final
search supply and G1 accept recheck current recipient disclosure and source use.
Old profile/Recall meanings remain unchanged. Unknown source/unsupported shape
refuses, not an empty successful search.

Recovery now independently reads G0/G1 + Recall + Budget + Home. Accepted query
before any search can continue the same Scene with a new legal fence, preserving
exact G0 inputs and reissuing only current scope, never a second G0. Unknown
search handoff and missing settled G1 result cannot be blindly retried. Previously
supplied page content is not resurrected from the historical audit as a read grant;
its explicit current paid continuation remains unfinished.

### Versioned evidence in this continuation (not additive)

Raw logs live in `f2-4-b1-b2-resume-20261003`; retained initial environment/fixture
errors are not disguised as product red tests. Each test runner records exact
command, clean start/end SHA, timestamps and exit code.

| Commit / log | Actual result |
|---|---|
| `8acf1da` / cost-before-supported.log | 1/1 measured original growing-history baseline. |
| `51f935d` / cost-local-first.log | 1 ERROR: not-yet-registered 0024 trailing-comment SQL parse. |
| `e15b38a` / cost-local-sql-corrected.log | 1/1, followed by indexed/capture iterations. |
| `00d97c3` / pending-owner-regression.log | 23 run /16 pass /7 obsolete fixture failures. |
| `c136da2` / pending-owner-corrected.log | 24/24. |
| `b86dd98`, `7ce6709` / equal-shapes, read-attribution | Each 1 FAIL; unequal underlying producing input shapes exposed and retained. |
| `baa56e12` / cost-profile-forward.log | 4/4, but child cleanup stderr failure retained, not clean subprocess evidence. |
| `2faf368` / cost-profile-adjacent.log | 34 run /33 pass /1 fixture SQL error. |
| `50369e82` / profile-reverse-red.log | 3 run /2 pass /1 genuine reverse profile-drift failure. |
| `f6526f6` / profile-reverse-green.log | Despite filename: 17 run /8 pass /9 FAIL, misplaced method fix. |
| `75c51565` / profile-reverse-corrected.log | 17/17, including nonempty forward history and original strict coverage. |
| `3b2ffa23` / g1-first-wire.log | 1 FAIL: missing current DecisionScope initialization. |
| `9d7675ed` / g1-scope-connected.log | 4/4, one real G0→S0→G1 plus3 profile checks. |
| `7da9b536` / g1-disclosure-targeted.log | 10/10:4 Context and6 existing Recall runtime checks. |
| `7f3c43e4` / g1-recovery-red.log | 3 run /1 FAIL /2 ERROR: missing G1/Recall readback and continuation. |
| `60c5dd6c` / g1-recovery-first-fix.log | 12 run /11 pass /1 FAIL: Scene committed whitelist missing Context. |
| `ee92b358` / g1-recovery-continuation.log | 12/12, limited deterministic same-process failure/retry, not real-process crash evidence. |

A readonly limited cost/profile review found one Medium reverse-profile bug;
same reviewer confirmed it closed at75c51565. This is not the planned final
whole-package prereview. Full B2, mandatory old C1 audit defects, whole-work
hard bounds, strict inventory/compatibility/encrypted recovery and final freeze
remain incomplete. C1 stays frozen; its reader is not removed. No whole-backend
run yet. NOT APPROVED / production durable Active BLOCKED / Stage2D INCOMPLETE.

## 2026-10-03 continuation checkpoint — cost/liveness FAILED; expansion stopped

This section supersedes the immediately preceding in-progress status, not its
historical results. Authority §6.2 explicitly requires a stop if local remedies
cannot establish acceptable finite behavior. That condition has been reached.
Frozen runtime/tests: `571fae12ab08f66121b52987f03b949873214c0a`; subsequent
changes are restricted to PROJECT_STATUS and this record. Same original
worktree/branch/base; no reset/stash/cleanup, quota/lease increase, C1 fallback,
production activation, push, PR, merge, or whole-backend run.

### Actual outcome, not a completed B1/B2

- Narrow SQL/range/pending work, per-call profile binding and a small genuine
  G0→paid S0→G1→Home path exist. The old Recall protocol is not silently renamed.
  Already-accepted query continuation is limited to the pre-S0-event case;
  settled/unknown effects are read back rather than blindly regenerated.
- Historical Context inputs are now independently reconstructed against the
  actual paid wire and exact pins. Tests first exposed a self-consistent altered
  refs/hash passing the former audit. Historical validity does not require
  present disclosure permission; current acceptance still does.
- Mandatory ContextCheckAudit checks closed fields, actual issued attempt/fence,
  immutable job fields across contiguous pages, nondecreasing root and no
  post-terminal continuation. This is NOT a replay proof of every frontier
  transition or closure of the frozen C1 H1/H2/M1/M2/M3/cold failures.
- A named owner-read byte/VM meter was added at final disclosure verification.
  Its 8MiB/4m-VM engineering bounds are per check, not a whole-operation bound.
  Capture/maintenance/accept-reply parts are not all covered. Returned payload
  bytes are not peak RAM, all SQLite allocations, provider tokens or billing.
  Stronger historical reads exposed the remaining cost/liveness problem.

### New evidence after the preceding table (results never added together)

| Commit / original log | Actual result and limit |
|---|---|
| `49fed7a2` / context-history-red.log | 2 run /1 pass /1 genuine FAIL: self-consistent refs/hash accepted without exact paid-wire proof. |
| `2e4ae688` / context-history-first-fix.log | 20/20, historical wire + adjacent scope. |
| `35a5d12e` / history-integrity-cost-forward.log | 2/2, 363.470s: same-window history49→146 and actual pinned-v23 nonempty upgrade through0028, failure rollback/schema/checksum/repeat. |
| `94707ed8` / bounded-owner-first.log | 10/10, 78.336s:2 historical+7 search+real24+new-process2. This precedes the later exact-pin/meter changes. |
| `66357fac` / context-legacy-audit-red.log | 4 run /2 pass /1 FAIL /1 ERROR: cross-page immutable-job mismatch accepted; meter cursor lacked rowcount. |
| `98c8f064` / context-legacy-audit-green.log | Misleading historical filename preserved:13 run /12 pass /1 missing-module loader ERROR, NOT13/13. |
| Same / bounded-cost-and-owner-regression.log | 12 run /11 pass /1 cost FAIL,98.981s. The11 strict-owner tests pass. |
| `ea86da52` / bounded-cost-denial-diagnostic.log | 1 FAIL; diagnostic itself used the fixture connection across threads and masked the original exception. Not cause evidence. |
| `857d33c3` / bounded-cost-denial-owned-connection.log | 1 FAIL,78.035s; observer uses the execution-owned connection:round25, pulse_lost, no new reply. |
| `571fae12` / bounded-cost-exact-preimage-reuse.log | **17 run /16 pass /1 FAIL**,166.977s;5 historical and11 strict-owner tests pass, cost test fails at round39. Clean start/end SHA identical. |

The final narrow change reuses exact historical Evidence preimages through the
existing same-transaction128-entry memo. It does not cache current authority;
writes invalidate it and first-INSERT callbacks still clear/recheck. It delayed
the failure from25 to39; this is NOT a fix or evidence of acceptable continuity.
No additional implementation or test run follows this stop.

### Concrete cost/liveness boundary

At857d33c3 round25: selected31; accepted Context replies24; last completed check
1290475 returned owner-payload bytes /256800 sampled VM; aggregate service meter
6158757 bytes /1221600 VM. At571fae12 round39: selected31; accepted replies38;
last check2086702 bytes /305600 VM; aggregate9405882 bytes /1357300 VM.
Both report `Recent grant expired/revoked`, `pulse_lost=true`,
`Context reply not accepted`; failing Home turn has no Silas message.
Turn timestamps span about5.426s and5.808s respectively. These are observations,
not a fixed maximum supported number of chat turns.

The precise underlying heartbeat exception was NOT captured. Static mechanism:
scene_runtime.py's existing supervisor wakes every5000ms, opens a separate
connection with0.25s timeout and attempts BEGIN IMMEDIATE/renew; any exception
sets lost. Complete owner preimages and wire reconstruction are reread at
multiple acceptance boundaries, some inside the writer transaction. Lock/busy
contention is a plausible hot-path explanation, **not a captured SQLITE_BUSY
or proven sole cause**. No Scene heartbeat/lease policy was changed.

Before these later changes, the35a5d12 equal-shape run did reach49/146: Context
reads930 /17275680 bytes at both; expected-edge reads5642 /4474470 at both;
whole observed VM1514300→1566200, returned values40119224→40213766 bytes,
5.0127→4.9451s. The final571fae12 run failed in its48-round warmup and never
reached that comparison. Old stable measurements cannot certify the new SHA.
Likewise94707ed8's24+2 and prior49e321a's39/39 remain only their own evidence.

### Limited readonly review and unfinished scope

The cost/profile limited review's Medium reverse-profile defect was fixed and
rechecked at75c51565. A further readonly check covered only94707ed..571fae12
historical audit/exact-pin/memo/meter changes; no confirmed new finding was
reported. Its raw report predates the final failing run and is preserved as-is,
with that timing identified in the export. Neither is the intended whole-package
prereview or performance approval; no full review is claimed.

Still incomplete:

1. Acceptable bounded cost/liveness in the strengthened final path; scope-wide
   SQL/callback/allocation accounting and final permissions under contention.
2. Paid current re-acquisition when an already supplied Recall body is lost;
   full G1 maximum-shape, omission/ambiguity/capacity and race matrix.
3. Real process exits at G0/S0/G1/acceptance boundaries; earlier same-process
   phase-hook recovery does not stand in for these.
4. New recent-disclosure classes' strict inventory/schema attestation and
   independent owner audit, proposed cumulative v13, actual encrypted restore/
   old-version quarantine matrix. Current recovery format remains v12.
5. Formal Context accepted-reply producer integration into all other consumers;
   snapshot alone is not claimed to be the complete input manifest.
6. Whole-package readonly prereview, remaining targeted acceptance, then the
   authorized frozen full backend. None may be inferred from small green suites.

0024–0028 nonempty forward evidence is at35a5d12, not a full recovery claim.
0001–0023 remain byte-identical to29582f88; no F0 or production configuration
change in this continuation. The main-based cumulative patch deliberately also
contains earlier unapproved Context/C1 experiments: it is not all new or approved.

Export: explicit continuation patch29582f88→final, cumulative patch6766656→final,
per-tested-version diffs including571fae12→final docs-only, raw commands/logs
including failures, readonly reports, exact file/state/hash manifest and patch
application/tree checks. No databases, secrets, dependency trees or private
history. **B1/B2 PARTIAL / NOT APPROVED; cost/liveness gate FAILED.**
production durable Active BLOCKED; Stage2D INCOMPLETE; D-1C deferred to Move-in
Gate. Stop for external review of the concrete blocker, not another feature.

## 2026-10-03: final-reply same-transaction limited checkpoint

Authority: `F2-4_成本活性诊断复核与同事务限定修补_2026-10-03.md`,
SHA256 `70b61fc100256fc752400b95dd14fb22eaf66426bbd002bab5e837f5d0da270d`.
Start `b8916301fea4777cf5ce9f96355df23d9b3d0870`; base remains
`676665600934ac2119db036c808d5a51ae338dfc`. This does not authorize full B2.

Only runtime files changed: context_runtime.py and recent_disclosure.py.
The two final reply guards share one bounded decoded-owner-preimage repository
and cumulative byte/VM meter in the same final transaction. No allowed/current
header/time/Scene/permission result is shared. Private savepoint lifetime rejects
commit/rollback followed by a new transaction before reuse. Any same-connection
write retains the original total_changes invalidation, 128-entry eviction and
first-INSERT fresh owner verification. Exit/exception clears the scope. Every
actual current read retains allocation preflight and metering. A second Home
guard's ordinary refusal commits necessary restrictions before the outer error;
it accepts no reply/use and does not refund settled consumption. SQLite errors
still roll back. No SQL, migration, contract, limit, grant, heartbeat/lease,
production setting or C1 fallback changed.

Versioned evidence (not summed; no full backend run):

| SHA / log | Actual scope and result |
|---|---|
| `77b917873db501732830e8dcbafd76e28d3f5e79` / a-first.log | 11/11: actual two-guard positive, no-share control, write/time/permission/pending/fence denial, rollback and exception cleanup, existing128 bound. |
| `0fc467f7739841436c4b57e4bb3e63a943d8747f` / b.log | 1/1,5.278s: original5000ms heartbeat/60000ms lease, actual renewal committed; same Scene/fence finishes and Budget settles. |
| Same / a-owner-g1-regression.log | 18 run /10 pass /8 loader ERROR due wrong class name in command. Includes existing profile/history/small G1 positive. This is not18/18. |
| Same / a-owner-exact-names.log | The8 previously unexecuted coverage cases,8/8. Missing/exception verifier, partial writes, quarantine, weak/filtered/corrupt preimages and legal parent-child controls. |
| `f95bb2ee2f67bcbd8f90c1cb99a3e6342e5a7760` / a-strengthened.log | 5/5 changed/new narrow tests: second guard itself invalidates after write; meter deltas sum exactly; commit/new transaction, changed assembled material and lowered test-only remaining allowance refuse. |
| Same / c.log | Original `test_same_window_unrelated_processed_history` once, unchanged146-round path/assertions:1/1,247.429s. No repeat. |

Runtime has not changed after77b91787. 0fc467f/f95bb2ee only add/strengthen
tests; final evidence closure afterf95bb2ee is this document only. The earlier
17run/16pass/1FAIL@571fae12 and native/observed48-round diagnostic retain their
original status. Two tests added here; no existing cost-test oracle was edited.

### Actual improvement AND the retained cost limitation

Small real Home shape: first/second final guard preimages3→0, bytes55773→167,
VM9600→3900; aggregate55940/13500. No-share control rebuilds3+3. Same-connection
write makes the second guard rebuild3, with the actual invalidation counter1.
Time crossing with no data write refuses; source restriction survives refusal;
already settled consumption is retained. Negative read_stats may remain the
last successful check; use service counter deltas, not stale last-success
read_stats, for failed-check accounting.

| Synthetic round | old observed two guards: preimages / preflights | new two guards: preimages / preflights | new memo evictions | old→new final TX seconds |
|---|---|---|---|---|
|24|23+23 /1794+1794|23+0 /1794+457|0+0|0.684736→0.519961|
|39|30+30 /2779+2779|30+0 /2779+513|0+0|0.976979→0.664683|
|48|45+45 /4100+4100|45+55 /4100+4892|1+2|1.365230→1.518404|

At48, actual second-guard hits1457 do NOT mean the optimization succeeds:
128-entry clearing causes55 historical rebuilds, MORE than the previous45.
Do not raise the bound or change eviction policy in this checkpoint. Long-shape
repeat-work improvement is **not established**. Largest measured final writer
transaction is1.628180s at146; this is machine/run-dependent and inclusive of
observation overhead, not a latency guarantee. No claim that the original
round39 liveness failure is fixed. Stop rather than expand the design.

The original cost oracle itself passes: at49/146,31 inputs each; Context call
reads554/10291104 returned bytes and expected-edge reads8277/6564195 are equal.
Whole observation is2602600→2648100 sampledVM and33203092→33028888 returned
value bytes;3.384666→3.617494s. These include extra test observation and are NOT
the formal owner meter, disk I/O, peak RAM or provider tokens. Inclusive timing
categories overlap and must not be added. This run uses the existing observer;
the old native/observed pair was NOT rerun. No causal overhead percentage inferred.

### Actual heartbeat evidence, not the old failure's root cause

B observes one normal original5s renewal transaction after provider wait,
about0.002081s held, then same Scene/fence accepts. No B exception. No forced
lock witness was run. In C, the original legacy-history middle segment uses
its existing30ms heartbeat/1000ms lease (not changed by this task). Its48
heartbeat transactions include5 successful renewals and43 captured first
exceptions: `SceneError: Home execution no longer pending`, all after the same
Scene's Home.complete returned applied=true. First at round50,3.7499ms after
that return. They do not erase the accepted reply. No SQLITE_BUSY captured;
no Context-segment renewal exception captured. This differs from oldround39
whose reply was not accepted and original exception remains UNKNOWN. Evidence
records actual branch execution without changing heartbeat success/refusal.

Independent sink readback:98 Context calls/uses,146 strict covered replies,
last two Home turns and Scenes completed with settled actual usage[1,6612,144].
This is selected owner readback, not full recovery audit. The diagnostic's null
chain cap/held/used/spent fields are unavailable fields, NOT zero balances.

Test-only external runner closes tracked creating-thread connections before
fixture cleanup; normal worker/heartbeat finally blocks remain unchanged.
No WinError32 appears in these runs. Foreign-thread close attempts are recorded
as unavailable, not proof all handles closed; successful temporary-directory
cleanup is the observed result. No old test data/evidence was deleted.

One readonly diff review plus test-only supplement found no confirmed new
blocker/high/medium; raw report kept. It is not full-package review. Earlier
savepoint rollback remains static reasoning rather than an explicit dynamic
case; exact byte-limit reason is logged though the test asserts broad refusal.
Offline measurement parser initially mismatched older field names; corrected
only the external parser, with no rerun or mutation of raw events.

Deliver limitedb8916301→final and cumulativebase→final patches, per-tested
diffs, raw logs including the loader error and original failure, borrowed
diagnostic source/old comparison events, read-only report and manifest/hashes.
**NOT APPROVED / pending limited external review. Cost improvement at the
larger shape remains unresolved.** Do not continue G1/B2/recovery, run full
backend, push/PR/merge or enable production. Stage2D INCOMPLETE; D-1C Move-in.

## 2026-10-03: bounded memo admission checkpoint — STOPPED, NOT APPROVED

Authorization: `F2-4_同事务修补复核与缓存取舍限定收口_2026-10-03.md`,
sections5–6. Start `5cd151e8189b46054250c12b31e7d6a7cbcb0748`, clean;
remote main reread at start remains `676665600934ac2119db036c808d5a51ae338dfc`.
Only existing transaction-local admission/eviction is changed; no SQL,
migration, F0, Context runtime, quota, timing, C1 or B2 change this round.

### Small implementation and limits

`recent_disclosure.py::_read_once` now retains expensive producer/historical-wire
preimages preferentially. A full dictionary evicts one least-recently-used
auxiliary entry; if all128 are expensive, an auxiliary miss is read normally
but not cached, or a new expensive entry replaces the oldest expensive entry.
Admission is checked AFTER the callback, including nested callbacks. There is
one dictionary, not a second protected cache. Scope cleanup and first INSERT
fresh owner verification are unchanged. No allowed/current time/header/Scene/
pending/fence/wire/Budget decision is memoized.

The red test also exposed a nested-write invalidation gap: a child could update
the shared change counter, allowing its parent to cache a prewrite value. The
parent now compares its own total_changes snapshot and clears on mutation.
This enforces the existing write invalidation rule; no new authority is added.

128 bounds retained entries, not Python peak RAM. Retained values are the
existing owner outputs: producer<=32 exact direct refs/expected rows;
historical call JSON<=64KiB and use<=4KiB (0019/current owner), completion
witness<=16KiB and accepted batch<=8; evidence memo retains the existing
historical-check result. The same OwnerReadConnection preflight and cumulative
8MiB payload /4M SQL VM limits remain, with the existing model material1MiB
bound and all row/field/schema checks. Decoded-object overhead is not measured
RAM; byte meters are not token fees. Cache hits do not replenish counters.

### Versioned evidence (not additive)

- `10a989a0f7098c9b31ef17e89800a659ade59d1d`, admission-red.log:
  3 FAIL, including nested capacity129, lost expensive entries, nested write.
- Runtime `60d6d822fba9cd97c327850281ace2365b0a78ad`,
  admission-and-scope-green.log:18/18, including the three repaired negatives.
- Final code/tests `18989c85e5921fc58c7489623d26c857b33c0ed0`,
  short-final-boundaries.log:21/21. Includes real Home earlier-savepoint loss,
  current time without writes, authority/cancel/fence, commit/rollback,
  exception cleanup, cumulative meter and first INSERT corruption/callback
  refusal. The18 and21 overlap; they are not39 independent tests.
- Same final SHA, saturated.log: **1 run /0 assertion failures /1 cleanup
  ERROR**,84.242s. Do NOT label this a passed saturation gate.

The saturation test makes47 real Home turns using the original short input,
policy and cadence, clones this same disposable history into two file DBs,
then executes each actual48th turn once with/without shared final scope. This
is not production backup restore. Exact complete messages (including body,
ID/version/turn/order) equal the prior15 complete pairs plus the new input.
Both guard checks execute, both Home sinks complete, one settled reservation
per new work has usage[1,6612,144], no legacy provider call, C1 forbidden.

|Observed actual guard|Producer rebuilds|Peak/evictions|Formal payload preflights|Payload bytes|VM|
|---|---:|---:|---:|---:|---:|
|Unshared outer|30|128/7|2898|2195834|321300|
|Unshared inner|30|128/7|2898|2195834|322100|
|Shared outer|30|128/7|2898|2195834|321300|
|Shared inner|0|128/1|515|6681|51700|

Both branches use the NEW admission policy; the old45/55 result is historical,
not this paired baseline. Shared cumulative payload2202515 and VM373000 equal
the two guard deltas. Independent timing hooks also count30/0 preimages and
2898/515 preflights. Final owned transaction held1.111273s unshared versus
0.742890s shared in this observed run; no guaranteed latency or causal walltime
percentage claimed. Whole-request returned-value observations23533220→20294271
bytes and sampledVM1827500→1557200 include observation overhead and repeated
values, not provider input or physical I/O. Actual provider usage is unchanged.

### Why stopped despite reduced rebuilds

All test-body assertions reached completion, but external observed_runner.py
postread cleanup uses `case.c` AFTER the test-added connection close cleanups
(unittest LIFO ordering). It raises `sqlite3.ProgrammingError: Cannot operate
on a closed database.` The separate post-shutdown summary has sinks=[]; it
does not prove absence. Runtime diagnostics contain0 errors/0 dropped events,
but those counters do not cancel this runner error. Test-body Home/Budget
assertions and raw events remain evidence, not a replacement successful run.

Per failure-stop instruction, no script/test repair or rerun was attempted,
and the unchanged original146-round cost test was **NOT RUN this round**.
Its blob remains `7af02e5aafca0be055453902f6a5c3164420d323`, identical to start.
The narrow next repair would be observer cleanup readback ordering/lifetime,
not runtime/limits/permissions. It needs continuation direction before any
new comparison/long run. The original5s heartbeat positive is reused only as
old evidence; no mechanical heartbeat rerun. No heartbeat transaction occurred
in this shorter paired run, so it provides no fresh renewal positive.

### E1 erratum to the preceding historical summary

The preceding C description of5 successful/43 failed heartbeat transactions
was incorrect. Recounting the unchanged original c/events.jsonl gives48 owned
heartbeat transactions: **4 success /44 SceneError**, with43 detailed first
exceptions. Round87 has SceneError after Home.complete applied=true, but no
detailed message; its cause remains unknown. The old id(heartbeat) dedup risks
address reuse; not proven as that event's cause. Raw logs are preserved. The
new external observer dedup keys SceneId/AttemptId/fence, with unchanged
exception behavior. No rerun was used to correct E1. The old failed round39
root cause remains UNKNOWN; neither these counts nor this memo patch closes it.

One existing readonly reviewer inspected5cd151e8..18989c85 statically and found
no confirmed new blocker/high/medium in runtime or paired oracle. It did not
execute the wrapper and does not erase the subsequent cleanup ERROR. Raw
report and actual results are separate. After18989c85 only this review record
changes; no further runtime/test edit following the stop.

Deliver limited start→final and cumulative main→final patches, all new red/
green/error logs, observer sources/metrics, prior E1 and original39 evidence,
manifest/hash and exact-tree patch verification. **Candidate pending external
review / NOT APPROVED; saturation run incomplete;146 NOT RUN.** No B2/full
backend/push/PR/merge. Production durable Active BLOCKED; Stage2D INCOMPLETE;
D-1C deferred to Move-in Gate.

## 2026-10-03 原包剩余 B1/B2 续工（不是实现终审）

本轮从 clean `b6806b9053f949ee4a9efd2c07f75863960128cf` 接回原工位；
远端 main 仍为 `676665600934ac2119db036c808d5a51ae338dfc`。未创建重复工位。
执行《缓存／观察脚本收口复核与剩余 B1/B2 续工》第3节；其解除的是缓存/runner
停点，C1 冻结实验不作为热路径或失败退路。此前章节是对应历史时点，不覆盖本节。

### LIMITED CACHE/RUNNER/COST CLOSEOUT（复用原证据）

原 `F2-4-runner-closeout-evidence.zip` SHA-256
`947e6ef338caada2f8b755e6f84bd33dbd5b3de24d008ca8024fd7d1bbde476d`，
1,736,013 bytes，37成员。@b6806b9：生命周期5/5、饱和对照1/1、原146请求
成本用例1/1（98 Context +48旧协议），不是146独立测试。相同47轮历史的第48轮
第二guard历史重建30→0，峰值128；不能外推任意大历史/零权限检查/生产性能。
54心跳事务10成功/44在Home完成后的SceneError不解释旧第39轮失败，旧因仍UNKNOWN。
本轮未机械重跑146或5秒见证，未覆盖旧红日志。旧C1/冷路径问题不因此关闭。

### 本轮迭代证据（继续施工，尚未收敛）

- `5af38048662dcf6931c3d923d6d5122908ba7e36`：真实Home已供给搜索正文丢失后
  retry红测1 FAIL，`search-resume-red.log`。
- `7344097a2f351e9b346ab91e73273b715d41eef6`：原查询/根链不变，当前付费精确
  重取原切片后G1，含相邻搜索回归8/8，`search-resume-first.log`。G0不重复，
  G0+原S0+重取+G1四次，原额度不变；unknown不允许此恢复。
- `d9310f2641274c64df87d7abc8fb0c20fc794741`：严格恢复清单v13及近期披露独立读回
  首轮7 run/5 pass/2 ERROR，新审计器缺连接字段，`recovery-first.log`原件保留。
- `eb0c15381a5a1f625e32b25144bbdcbc0f633d7e`：连接修正后2 run/1 pass/1 FAIL；
  第二项在age未配置时明确失败，未执行加密恢复。补原既有工具路径、不改运行代码后
  单项真实age恢复1/1，`recovery-configured-age.log`，恢复后新派发仍被quarantine拒绝。

新日志与runner在仓库外 `f2-4-final-resume-20261003`。v13增加9个已有近期披露表
的严格清单及独立历史读回；不新增迁移、不改0001–0028字节。历史审计不发许可、不
传播/补coverage。C1只修mandatory历史读回的伪done检查，不启用C1。

Context新producer显式引用真实use和全部阶段call，不把trigger manifest冒充完整
产生关系；旧协议仍原样。后续语义采用继续走原Dependency结构限额与当前源检查，
不是把近期披露许可升级为事实。待新正反例与完整范围预审，不能将上述小样本拼成
最终全量结果。状态仍 F2-4 NOT APPROVED / production durable Active BLOCKED /
Stage2D INCOMPLETE / D-1C deferred to Move-in Gate。无push/PR/merge。
## 2026-10-03 剩余 B1/B2 续工检查点（完整回归触发停点）

本节替代前面历史时点的“成本暂停/不得B2”作为当前状态；不删除或修改历史结论。
续工授权解除的是缓存/runner暂停，未授予 production。原工位/分支不变，
起点 clean b6806b9053f949ee4a9efd2c07f75863960128cf；main 基线6766656。

### 本轮实际接线

- context_search.py：原已接受查询在 S0 supplied 正文遗失后，通过当前授权下一次
  paid context_handoff resolver 重取精确原切片。原 request/query/G0输入及根链不变；
  G0/S0/reacquire/G1计四次真实调用，仍原4次链额度。未提高池、窗口、输出上限。
  resolver不重搜/重排、不从historical_wire免费取正文，不允许unknown盲重发。
- context_producer.py / reply_source / formation_lineage：已安装消费者按新Context
  producer显式读真实use、每阶段call和G1确切供给；完整G0影响不因G1较小而丢掉。
  历史表达路径保留causal_history；semantic_content继续原gate，expression-only
  不升级外部事实或独立原因。没有修改Dependency/Cause基础权限。
- RecentAudit独立审计已有9张披露表；严格inventory/private manifest/set显式v13，
  无新SQL或旧checksum变更。严格coverage从真实owner前像重验；合法pending允许，
  反向无owner pending拒绝；传播状态不冒充当前许可，不写coverage/清pending。
  Scene完成读回必须有真实Home接受、call/use和必要严格覆盖。
- ContextCheckAudit仅补必经历史伪done的精确root proof检查。C1仍冻结、非运行
  替代/失败退路，不据这个历史完整性修补关闭旧H1/H2/M1/M2/M3或冷失败。
- 无搜索一次G0；有搜索G0→S0→G1。最终wire、profile、当前时间、来源、取消/fence/
  mode/scope/预算仍在实际事务边界核验；外部调用不持SQLite长锁。
  G1后失权拒收回复不抹掉此前消费；Off/Shadow/blocked无旧enabled写权。

### 本轮新增与相邻验证（相互重叠，不加总）

|日志 / 被测提交|实际结果与归属|
|---|---|
|search-resume-red /5af3804|1 FAIL，真实Home供应正文遗失后恢复缺口|
|search-resume-first /7344097|8/8，付费精确重取及相邻搜索|
|recovery-first /d9310f2|7 run/5 pass/2 ERROR，新审计connection字段缺失|
|recovery-connection-green /eb0c153|2 run/1 pass/1 FAIL，age路径未配置；名字不是全绿声明|
|recovery-configured-age /eb0c153|1/1，配置既有age路径后真实加密恢复；未安装依赖|
|producer-consumers-first /ddc70fb|9 run/7 pass/2 ERROR：新qualified匹配及query夹具|
|producer-consumers-fixed /f8d15a9|18/18，完整producer实际消费者|
|process-boundaries-first /2d28e9d|1 test/3 subcase ERROR，夹具误查chain held而非pool|
|process-readback-fixed /453787a|3/3；其中一个测试8个os._exit断点|
|matrix-old-restore-first /d6de3d0|5/5，G1容量/歧义/空结果/失权/换payload及v12恢复|
|recovery-limits-first /52c07f3|4 run/2 pass/2 ERROR，WITHOUT ROWID夹具定位错误；最大形状及v23升级通过|
|recovery-limits-exact-target /ed3aa36|2/2，按实际turn精确定位|
|context-modes-first /d2262be|5 run/2 pass/3 FAIL，夹具把停用pending误期望为failed；原实际5秒心跳正例通过|
|context-modes-fixed /c9d93ce|10 run/9 pass/1 FAIL，仅作者权失效后的合法failed误期望recovery_required|
|context-targeted-regression /100180e|39 run/37 pass/2 loader ERROR，两个不存在的测试模块名，非运行缺陷|
|prereview-findings-red /97df88a|2 tests/3 failure assertions，两项预审问题真实复现|
|prereview-findings-fixed /1ebeb2c|31 run/30 pass/1 ERROR，full audit已拒绝但夹具误期望未包装异常|
|prereview-final-targeted /3d9685e|21/21，95.610s，修补/模式/进程/矩阵/恢复|
|pinned-v11-forward-restore /5d78a2b|4/4，30.210s，v11/v12固定runtime实际age及非空升级/回滚/约束|

全部原命令/环境/起止时间/完整SHA/失败日志在审查包logs和evidence index。
第一轮mode失败只改fixture，不改变pending/取消/消费语义；模块别名避免unittest
重复发现导入的TestCase，不删用例或skip。以上不拼成某个“新总通过数”。

### 恢复、进程和上界的准确含义

8个真实进程断点：queryaccepted/S0handoff/S0supplied/G1handoff/G1returned/
settled-before-reply/uncommitted-reply/completed；独立连接核对Home/Scene/Budget/
Context。合法继续保持同snapshot/query/root；unknown保留占用不重派，已结算但
输出遗失保守result_missing，不凭checkpoint空值补造回复。

G1返回时跨Off/Shadow/blocked保留原handed_off/pool占用/pending，不落新使用或回复；
仅Context作者权撤销且当前接账权限仍合法时，记录真实用量但拒绝回复。无Off扩权。

最大实际32直接输入及129条披露限制历史可通过真实本地age和独立owner读回；129不是
129次传播分页，原日志maintenance page=1。缺owner/边/完成证据均有负例。当前历史
扫描按记录有界并分owner流式读回；不宣称全库constant-time、无限量或最大RAM已测。

pinned main6766656（v11）真实生成旧Home/Scene回复、旧runtime加密备份/恢复，再以
本版显式升级0019–0028；旧Home/Scene/Budget/Evidence逐行保留。pinned b680（v12）
同样实加密恢复，SQL已28，显式当前v13严格读回；都保留quarantine，普通读回不是新
派发许可。v23真实非空历史→28及注入失败回滚沿既有test_context_forward_compat。
没有VM/USB/真实B2/D-1C演练，没有真实模型/私人聊天。

### 一次只读独立预审与限定复核

同一只读代理对累计base→d6de3d0并纳入ed3aa36测试审查：2 Medium，未确认
Blocker/High。历史表达Memory被强行SEMANTIC_CONTENT误拒；pending inventory
缺反向owner验证。@97df88a先红测，@1ebeb2c两处runtime窄修；异常包装fixture修正后
@3d9685e限定复核关闭两项，无新增确认的blocker/high/medium。
原始报告和跟进报告均保留，审查是静态+指定日志核对，不冒充审查者独立运行。

最后runtime提交1ebeb2c7e6ddf121602fbe413fd69e86e57cb3a6；最后测试提交
5d78a2be5a5e916a01cef2fbe2665d20833cb077，v11补证只改测试。0001–0028、F0、
前端/public协议/生产配置本次不动；累计前期实验不自动获得批准。本轮冻结完整回归
结果及未完成补证单列，不能将旧全绿替代本版。

### 未扩大与剩余边界

单查询/单搜索页/最多一次已供给精确重取；切片不足/metadata过大/资源不足诚实拒绝，
没有全文旁路、自动摘要、第二排序器、未来槽位假owner、Recall强化、自然浮现/
Attention/Thought。受控固定adapter仅证明协议与字节工程单位，不证明真实模型体验、
token/账单或任意大历史性能。全量包含冻结历史实验，失败必须单列而非过滤。
最新代码仅本地提交，最终状态 NOT APPROVED / pending external review。

### 冻结全量运行器的独立错误记录

首轮仓库外full_runner.py未加Windows spawn主入口保护。日志frozen-full-backend.log
@5d78a2b从12:43:02.827Z至12:56:20.111Z，Cause进程用例出现ERROR；核验本轮
venv launcher10100→Python11720→spawn子10708后仅终止该测试树。原退出码-1，
没有完整Ran汇总，不计为有效全量，也不将已打印的绿色片段拼为成绩。

原runner/script原字节另存before-spawn-guard。只修外部脚本__main__保护；
runner-spawn-smoke.log同SHA真实Cause进程用例1/1、3.552s，无runtime/fixture更改。
确认旧进程已停后才启动guarded日志的完整discovery；不并行两轮，不覆盖原失败。
最终完整结果以frozen-full-backend-guarded.log为准，不把runner错误归为已修业务bug。

### 冻结完整回归：真实停点，不是最终全绿

@5d78a2be5a5e916a01cef2fbe2665d20833cb077，clean起止。guarded完整discovery
从2026-10-03T13:00:22.3579630Z至14:14:09.4512583Z，982 run，
34 failure /12 error /1 skipped，4421.959s。原始日志SHA-256：
37a6f97b56830c762b6e2c50a85e6cb24526ae7218630779a28ec39e138abc31。
不是982/982；此前每组定向绿不覆盖本次失败。

**当前路线的阻点：** recent-disclosure真实96轮用例在0-based45（第46请求）失败，
尚未执行其后重启段。turn=8ec71ca3-9e00-4dfd-b24e-a6b292f8c7ae；
pulse_lost=true、pending=true；now1791035962132仍在grant
[1791035956747,1791036256747)内。预期/实际31项完整后缀一致、wire7407bytes；
controlled46、legacy0、settled46、Home Silas45，当前reply未接受，已消费未抹掉。
耗时5.5422s；计量value_bytes15905084、SQLVM采样1255800、trace28971、
rows33289。上述是原worker实际adapter和同库Home/Budget读回，不是新取证重跑。

_Heartbeat原实现捕获Exception仅置lost；该worker没有首异常观察器，因此底层首异常
**UNKNOWN**。日志足以证明接受前失权，不足以证明SQLite争用/具体语句/线程原因；
也不能把grant总括错误写成已过期。临时库已按夹具清理，未额外复制数据库；
保留原日志中对应sink，不声称存在未采集的独立事后DB或首异常。旧第39轮原因也未关闭。

依最新授权§2.4，遇到再次接受前失权后停止：未再跑96/146或全量，未放宽
lease/heartbeat/限额；未启用C1；没有在全量后修改runtime/SQL/tests。
静态准备的兼容夹具修正**未应用**，未执行offsite环境补验或pinned-v10补验。
只做既有日志核对、停点只读跟进、两份状态文档与证据导出。本包是完整已做工作/
失败证据检查点，不是“剩余B1/B2全部验证完成”的终审结论。

其余结果精确分类：

- 31 failure与3 error静态定位为当前迁移/恢复终点断言、临时迁移号冲突或一列表
  ORDER BY1,2等夹具不兼容；没有修正/补跑，不能据静态判断宣称后续约束通过。
- 9 error是cryptography.hazmat/exceptions或b2sdk.v3加载失败，未运行相关模块；
  无安装/换依赖，不拿历史176/176冒充这版补验。
- 另有冻结C1 96cold failure，仍OPEN，不修、不skip、不作为近期披露退路。
- 另有test_context_candidate_recovery旧0019非空前像用例在line91 seed Home
  failed，尚未到upgrade。**不能只归咎旧(20,)断言**；具体seed原因未核实。
- 1 skipped为未配置显式pinned-v10 runtime；不是恢复通过。新v11/v12专门恢复
  与旧v9本轮升级断言失败各自保留版本，不能互相代替。

原146请求成本用例、同次47→48饱和配对、原5秒实际心跳、24+2进程续聊、
32轮mixed、129限制/129待处理lineage、新搜索/恢复/模式/消费者定向在全量中
通过，不相加为一个新总成绩，更不外推96成功。进度消息曾将96的逐轮输出误读为
整项通过，已按最终FAIL明确更正；本记录和交接包以完整汇总为准。

整包预审两项Medium限定修补关闭是全量前的结果；本次新实际阻点覆盖任何
“无剩余问题”的过宽解释。保持 B1/B2 PARTIAL / NOT APPROVED / 待外部复核；
production durable Active BLOCKED；Stage2D INCOMPLETE；D-1C Move-in Gate。

## 2026-10-03 §5 limited failure triage — checkpoint, NOT APPROVED

本节取代上节“夹具修正未应用”的当前时态，不改写上节对应9ea4a7e时的事实。
本轮起点9ea4a7e8514a5407f691a6afc5aa9025225dc2d8，原工位/分支不变，
main/base仍676665600934ac2119db036c808d5a51ae338dfc。仅执行
《F2-4_完整回归失败复核与限定排障_2026-10-03》§5，未继续功能/B2。

### 运行差异与不变边界

唯一运行文件 scene_runtime.py：_Heartbeat续期循环的异常分支先保留原lost，
再尽力记录首异常的固定阶段、异常类、安全原因、SQLite code/name、Scene/
Attempt/fence及单调时刻。实例默认保存；warning与实际recent_v3_worker输出
可用，不依赖父进程猴补丁。失败处理不查DB，不输出聊天/SQL参数/wire/locals/
任意异常消息；日志失败不恢复权利。原return/finally-close不变。
阶段区分clock、connect_configure、begin_immediate、pending、renew、
home_extend、commit。初始线程时钟设置及finally关闭本身仍按原边界执行，
本补丁不宣称捕获所有进程/解释器级失败。

最后运行修补302b45cb64d2e0e4cd2618e137dd0d6aba424802；之后仅测试/文档。
lease60000ms、heartbeat5000ms、连接timeout0.25s以及预算/图/缓存上限不变。
0001–0028、F0、C1运行/冷测试、原test_recent_continuity.py均与本轮起点逐字节相同。
没有改生产连接策略、依赖、前端或公开协议，没有新增迁移。

### 精确补验，不相加为全量

|被测提交 / 原始日志|实际结果|
|---|---|
|302b45cb / heartbeat-mechanisms-first.log|7/7，38.029s；含原实际5秒正例。内部另有一个真实子进程，不另加总|
|cf717ef3 / actual-worker-diagnostic.log|1/1，7.816s；真实recent worker机制负例，child原完成断言失败/exit1为预期|
|0d901f67 / fixtures-targeted-first.log|35 run /34 pass /1 ERROR，41.334s；原34个前置失败均已走完原断言，新0019用例最后checksum处变量遮蔽错误|
|4ee76d76 / pinned-0019-fixture-fixed.log|仅修测试变量后1/1，2.586s；不是重跑35项|
|4ee76d76 / recent-96-restart-once.log|仅此一次原96+实际进程重启2，1/1，198.646s，clean起止|

机制见证包括：同步真实SQLITE_BUSY、pending失配、错误fence/suspended、
观察抛错仍失权、首条不可覆盖与无正文泄漏，以及实际child默认安装。
recent worker机制child PID26852在begin_immediate记录OperationalError/
SQLITE_BUSY(5)；controlled1/settled1/HomeSilas0，失败turn也0。
这是有意持锁的机制负例，不是原第46轮复现；未改原96的输入/断言/判绿条件。

唯一96运行：UTC15:00:42.7461223Z–15:04:03.3432417Z；
PID32552完成96，PID7704同库续接2；98次completed、98次精确后缀一致，
最终HomeSilas98/settled98、legacy0。所有heartbeat_first为null；
单轮最大2.2437秒，因此这轮不宣称实际触发了每轮5秒续期。
5秒活性另由原正例证明。原第46轮底层原因仍 **UNKNOWN / 此次未复现**；
不能因这次通过宣称已修锁竞争，不能从较快耗时归因性能修复。

### 测试前置、0019真实前像

21份既有测试只按逐项分诊调整精确0028/v13终点/集合、通用next0029/0030、
按实际列数的完整行排序、合法profile_json旧行NULL。原0016/17/18/20
故障注入、旧版本/坏版本/FK/不可变/回滚等拒绝断言保留。
补验34项包括真实本地age、SCN-R1 REPLACE保护及旧Memory/Formation/Recall迁移，
不是整组恢复或所有测试通过。

0019不再用当前七列writer给六列schema造数据：从固定
c128f232e76a24e456fe6643245aff3a76df9673导出backend到一次性临时目录，
由同一解释器的独立子进程使用旧Context/Home owners真实接受两轮；
日志记录实际旧writer路径、schema19、adapter2/legacy0。
当前migrator执行20–28；真实0020注入失败后schema/所有原表/登记完整回滚，
成功后旧列/JSON/digest逐值保留，新增profile=NULL，FK通过，
ContextCheckAudit=(2,2,0,0,0)，UPDATE/DELETE/REPLACE拒绝，重复升级为空，
LF/登记checksum及不匹配负例通过。未加生产writer降级。
0d901f67末尾变量sql被immutable循环覆写的测试ERROR原样保留；
4ee76d76只改循环变量，单项才完整通过。
不据这项旧历史兼容证明冻结C1冷路径成功。

### 导入预检与pinned-v10，仅声明实际做过的事

既有Python3.12.14/SQLite3.53.1/FastAPI0.139.2，同解释器、PYTHONPATH、
scoped_runner初始化及unittest discovery，不运行suite。
import-preflight-original.log保留九模块失败和观察脚本重复error关键字错误；
只修观察脚本后，两种执行上下文分别完整记录：

- original-context-complete @4ee76d76：包目录os.listdir拒绝，PermissionError/
  errno13/winerror5；cryptography/b2sdk被识别为无__file__的namespace，
  9个loader errors。不是已证明缺安装，也未诊断到具体Windows ACL配置。
- supported-context @0d901f67：同路径现有普通支持上下文能够读取真实__init__，
  实际SourceFileLoader和精确子模块__file__/spec/path均记录；
  discovery1156、loader errors0。只是加载，**不是1156测试通过**。

无安装/换包/修ACL/私改认证。支持wrapper沿既有非提升运行方式，仅进程内设
精确工位safe.directory以通过只读Git身份检查，不改global Git配置。
先前未提升Git检查曾在运行前因dubious ownership拒绝，没有测试/日志被覆盖。
九个offsite业务模块仍 **NOT RUN**，未启动176项或外部B2操作。

pinned-v10现有工位f2-2-memory-formation：
HEAD ebca514149a7b65691b1c597d5bfa5b9155b4d31，
tree d4db79f49a406fb7646cf5273b9a4d4095efc6e0，clean；固定contracts为v10、
迁移最大0017。仅wrapper显式HOME_RECALL_V10_CHECKOUT指向此处。
**本轮未运行该恢复测试**，不是以v11/v12替代；原SKIP仍保留。

### 交回与仍未关闭

检查点的46项索引逐条保留旧错误并附本次范围：34项前置已修/原断言补验；
0019修前像后单项通过；9项仅导入预检、业务未跑；C1冷例冻结未跑；
近期96此次通过但旧因UNKNOWN。另列v10原SKIP与本轮新测试/观察脚本错误。
不拼为982全绿，也不制造一个“新全量成绩”。

原982 run/34 failure/12 error/1 skipped、首轮spawn中止、旧39/46失败均保留。
没有新证据授权调心跳、等待、lease或限额；不提出凭时长增加容错。
当前最小下一步是外部复核这些前置补证与已安装诊断，再另行裁定未知活性风险、
C1冷例正式归属及未运行的offsite/v10范围；本轮不执行这些下一步。

最终仍 B1/B2 PARTIAL / NOT APPROVED / 待外部复核；
production durable Active BLOCKED；Stage2D INCOMPLETE；D-1C Move-in Gate。
未重复全量、146/48、未扩展B2，未push/PR/merge。

## 2026-10-04 剩余验收收口 — A通过，B/C阻断，仅九模块补验

执行Mori转交《限定排障复核与剩余验收收口》§4，未重新扩展功能。
开始main仍676665600934ac2119db036c808d5a51ae338dfc；原工位/分支，
HEAD57ec9239e6e4f10955d93665f8c0219f979c700b，
tree ac669a8bc9d9e668622b91b276f817877479921f，clean。
本节下列运行均绑定57ec9239，整个运行期间代码/测试冻结，起止clean。
本轮仓库唯一改变是本记录，runtime/SQL/tests/F0/迁移/配置未改；未调心跳或限额。

### A / B 的真实结果

同已有解释器、依赖路径与spawn-safe runner做一次导入/发现预检：
import-preflight.log：1156 discovered /1156 unique /0 duplicate /0 loader errors。
它不运行suite，不是1156/1156。六个实际依赖子模块路径/loader均记录，
没有安装、mock cryptography/b2sdk、改ACL或全局Git配置。

原pinned-v10测试只运行一次，pinned-v10-once.log：1 ERROR /0.395s/exit1。
第39行子进程git -C <原F2-2工位> rev-parse HEAD返回128；未到旧owner造库、
age或恢复。一次同解释器/同环境的只读Git诊断保存stderr，确切原因是
dubious ownership：现有wrapper进程safe.directory只列F2-4，没有列F2-2。
不是缺少旧对象、业务恢复失败或新SKIP。按§4B停止，没有改配置后重跑。
原受信用户只读核对旧工位仍ebca514149a7b65691b1c597d5bfa5b9155b4d31 /
tree d4db79f49a406fb7646cf5273b9a4d4095efc6e0，clean；不冒充测试子进程成功。
待授权最小处理是原runner进程配置精确包含两个核对过的工位，不需全局通配信任。

### C 的只读接线核对：不能仅排除旧96基准

明确recent=true的新G0/G1沿DisclosureService；profile_current拒绝执行中
true/false变化，G1恢复要求精确档案。持久新profile策略缺JSON也会拒绝。
但是**新执行初始就缺/false档案**与这些负例不同：

- SceneComposition.startup（scene_runtime.py:44–51）对受控Context只要求
  context存在且enabled；真实main/routes传入受信组合，不额外验证该档案。
- HomeSceneRuntime.execution:431–442选择ContextExecution；
  context_runtime.py:80–82捕获read_profile=None，:109–111 false==false成立。
- RecentReader（context_input.py:188–201）在原Subject/mode/Scene/授权合法时
  选择CheckService。无显式实验身份隔离；ContextEarly的相同create_app入口
  可构造这一组合。不只凭CheckRuntime被构造就推定执行，而是核对完整选择链。

这是固定源码的可达分支分析，本轮没跑新应用负例；不宣称HTTP caller可自授权，
更不宣称production已启用。也不存在已true绑定后异常被吞并转C1的证据。
最小隔离建议是正常受控组合启动/新执行要求命名近期档案，缺/未知先拒绝；
历史NULL档案仍可audit，旧实验/固定旧runtime需显式独立组合。
这需要运行策略变化，§4C不授权本轮改动，因此原测试发现未改、未做skip/xfail。

另有必经历史夹具：test_context_candidate_recovery.py:30–37仍借当前
ContextEarly.rounds(24)先生成proof/edges，再做真实age。它不能满足本轮
固定旧runtime真实owner造非空proof/进度/边的要求，不能靠删除整个恢复模块解卡。
只读确认ff0165ed9121497ed969e3b45c575e1988a9b728旧对象可用；未运行或宣称
其样本已被新audit接受。c128的0019两次调用无proof，不能替代此兼容义务。
后续应限定修改历史夹具起点并保留原严格读回、损坏拒绝、升级、加密/quarantine。

外部scope清单精确标出授权指定的旧96冷基准（历史FAIL/OPEN，本轮NOT RUN），
并列其余1155发现ID及必须保留的历史兼容。1155只是隔离尚未完成的待定清单，
不是批准后的支持范围。其它C1运行用例不笼统排除；缺初始档案拒绝仍缺实际见证。

### D：一次原九模块本地补验，不启动全量

A通过，B/C阻断，依§4D只运行不依赖上述阻点的原九模块。
offsite-nine-once.log：176 run /176 pass /0 FAIL /0 ERROR /0 SKIP，1635.401s；
UTC03:51:45.1656314Z–04:19:03.0442175Z，HEAD57ec9239起止clean。
模块数依序cli10、contracts11、discovery33、handoff9、producer25、
reconciliation27、supervisor16、transport34、transport_recovery11。
176唯一方法ID与原日志逐一保存。这是新成绩，不挪用旧176、发现1156或旧982。
真实依赖与本地合成adapter/loopback、一次性材料，不接真实B2/云端/私人数据。

仓库外原scoped_runner仅加显式--failfast，默认路径、__main__、连接清理与
退出码保留；原件/两处diff/hash附包。预检与v10单项runner哈希e694f29a…，
九模块4e0c3e97…；不是新建运行器。无失败后重跑。
证据整理脚本一次false字面量错误及一次只读Git所有权拒绝另留原件/记录，
不计业务失败，也没因此重跑测试；只在原用户上下文完成Git只读索引。

原46项标题/原因/上一轮状态保留，九项导入错误追加实际业务通过；原SKIP
单列并追加当前v10 ERROR。原982/34FAIL/12ERROR/1SKIP不改写，
前轮96+真正重启2成功归4ee76d76，旧39/46首因仍UNKNOWN。
本轮未启动完整回归、未单跑96/146、未复活C1、未扩B2。
当前候选NOT APPROVED / 待外部复核；production durable Active BLOCKED；
Stage2D INCOMPLETE；D-1C deferred to Move-in Gate。无push/PR/merge。

## 2026-10-04 C1入口隔离限定续工 — 新retry范围问题阻断，未启动全量

本次执行《验收检查点复核与C1入口隔离》§3–4；从bc10dfab起，main仍67666560。
只改3个运行文件的组合选择、必要测试/精确范围清单及本记录；F0/SQL/迁移、
心跳/预算/生产配置均未改。外部原wrapper仅增加继承安全的两个精确进程Git信任，
原runner未改，不写global/system/local配置、不安装依赖。

- bc10dfab同子进程Git/真实依赖/age预检通过；原pinned-v10恢复1/1、7.866秒，
  固定ebca5141真实owner、age恢复、前向当前28与quarantine实际通过。
- a6a9d83入口红测3方法/6failures（含4配置subtest）：缺/false/未知初始配置未拒绝，
  移除档案仍可实际完成，正常组合仍构造C1。
- 4ebe576窄修后11 run/10pass/1 loader ERROR（命令G1名字拼错，原日志保留）。
  正确实际G1与同请求恢复另2/2，不拼成11/11。移除CheckRuntime构造/CheckService
  回退，None不再因false==false允许；正常G0和现有会计语义保持局部证据。
- 960cb59固定ff0165ed真实旧owner10轮接受：9proof/81edge/16progress(6pending/
  10done)，21–28升级保留原行/JSON/digest、profile新增NULL，当前audit1/1。
- eab13f3前置有限组7run/6pass/1ERROR，failfast停止。5入口检查通过，旧NULL
  pending真实进程退出后HTTP409、11次settled保留、零新派发/回复/C1运行；但
  该拒绝来自已有result_missing，不能作为新增claim护栏的独立证据。
- 第7项损坏测试删除被引用child被真实FK阻止，未到reader；后续missing-page/
  changed-job/wrong-digest、非空C1真实age、T1/T2等均未在该轮运行。
  e340932只把该分支改为明确FK拒绝，不关闭FK；收到新retry阻点后不再运行修正。

唯一独立限定复核对象bc10..eab，4项P2：
1. OPEN：新claim要求既有Scene有非空同profile calls，误拒绝当前正常近期协议在
   sealed后、首次bind_call前准备异常的retry。这是静态真实路径，不冒称已跑反例。
2. FK前置ERROR已作测试修正但未验证，不标CLOSED。
3. OPEN：精确冻结第8项的替代遗漏同内容Home REPLACE也必须推进revision的义务。
4. OPEN：旧pending负例未到新增claim，且未锁定具体拒绝，需要真正命中边界的样本。

按停止条件不再扩修、不启动全量。新增guard在未批准分支保留，不能作为已验收修补。
最小后续问题不是恢复C1，而是首次call前档案绑定：现有Scene声明固定通用形状，
call profile要到bind_call才写入；空calls不能区分新准备失败和旧未绑定历史。
可评估现有Scene接受/封存的版本化精确profile及兼容读回，未经复核不偷偷添字段、
补旧NULL或另造权限平台。REPLACE义务与被截断历史恢复测试仍必须补齐。

范围整理为8个完整ID（保留原方法/ff0165ed明确实验命令），其它未知新测试默认支持；
不笼统过滤candidate/recovery。e340932仅导入发现1156 unique/0loader error，组成是
原1156-8+5入口+3历史，不是旧1156执行成绩。范围表仍PROVISIONAL，第8项缺口
已明示；当前完整回归NOT RUN，冻结C1冷实验原OPEN/NOT RUN并列。
原176/176@57ec不重复；旧39/46首因UNKNOWN、982全量失败历史和单独SKIP均保留。

交回F2-4-c1-entry-isolation-checkpoint.zip：精确Git状态、有限/累计及已测后patch、
原红绿日志、预检、逐测试范围/原46项索引、限定审查及manifest/hash；无数据库/秘密。
最新业务测试eab13f3，此后e340932测试only未跑，之后本记录only，不挪用先前成绩。
F2-4 NOT APPROVED；production BLOCKED；Stage2D INCOMPLETE；D-1C Move-in Gate。
未push/PR/merge，未跑新长测、改心跳/限额或开始F3。

## 2026-10-04 首次claim绑定与四项P2 — 限定证据闭合，条件全量遇v9 Git前置停止

执行Mori转交《C1入口隔离复核与派发前重试修补》§3–5，从
c7b2a70f5e0ef4b64eb2324964503b2d49de788d / tree e5951624d7aef55e6781de812e572d73d3a91e96
的原工位clean起步。main只读核对仍676665600934ac2119db036c808d5a51ae338dfc。
本轮不是F2-4整包批准，不修复/复活冻结C1，不扩G1/B2功能。

### 最小运行差异与协议兼容

只改scene.py、scene_repository.py、scene_runtime.py、context_runtime.py、
context_repository.py五个运行文件；另八个测试/夹具/精确范围文件及本记录。
F0、SQL、0001–0028、迁移/恢复格式、心跳/lease、额度/生产配置均未改。

受信Home composition签发typed ContextEntry；Scene owner在首次claim原事务中接受
闭合home-context-scene-v2 / context-entry-v1：Subject、Scene、turn、work、configuration
与精确context-call-profile-v1近期档案。早于seal/bind_call，不钉死首次Attempt/fence。
同事务回滚不留半份事件/投影；首次claim事件锚点及完整历史回放分别核对。
未知/额外/缺失字段、foreign范围、call与入口档案冲突拒绝。

绑定只证明初次协议，不替代当前权限/配置/披露/用途/时间/fence、Budget或实际wire。
snapshot和实际发出格式没有为本轮额外塞入内部事件。已有home-scene-v1按旧形状原样
回放，旧状态不补字段、不改command/state/digest；历史NULL-profile也不变当前许可。

- 当前正确绑定、尚无call：按真实prepare/sealed分类恢复原Scene/turn、原触发/封存批次；
  已存在预算根不换，没有根时不虚报已经存在。Attempt/fence依法前进。
- 当前绑定且有call：精确profile/wire/真实阶段核对，不重复完成步骤。
- 原近期真实非NULL call但无新绑定：命名兼容读回，未追补首次绑定。
- 旧C1或无绑定无call：历史仍可审计，执行在具名协议边界拒绝；开关true不补历史身份。
- unknown/handed_off/result_missing：原禁止盲重派与会计语义保持，不因新绑定退款或抹消费。

### 四项P2与限定复核

P2-1真实Home红绿覆盖首次claim后seal前、seal后bind_call前两处准备异常。
红测两项HTTP409、零adapter/预留；修后同Scene/turn/批次、合法新fence、唯一回复/结算。
另含真正sealed子进程exit73、新进程同库恢复；绑定回滚、闭合decoder、档案错配、
初始无/false/未知档案及当前失权、正常G0/小G1/同query恢复均有对应定向证据。

P2-2现已运行e340932的FK oracle：missing-child真实FK拒绝且历史不变；
missing-edge/page、changed-job、wrong-digest核对实际修改行数并由reader拒绝，回滚恢复；
伪done/缺root保留。ff0165ed真实owner非空样本10次接受、9proof/81edge/16progress
（10done/6pending），升级21–28、严格inventory/schema/audit及真实age/quarantine通过。
不是让当前入口先跑旧24/96，也不是关闭FK伪造合法旧样本。

P2-3独立Home同内容REPLACE测试回到当前支持范围：真实已接受Silas message原样替换，
revision推进、正文/身份/接受关系不变，近期audit通过，零C1；精确混合职责映射更新。

P2-4固定ff旧owner首call前sealed退出，真实sink先确认sealed/无blocker，随后命中
“Context unbound/legacy execution unsupported; history retained”，明确409领域拒绝，
零新C1/adapter/legacy，历史消费不变。原已付费result_missing另作409/11settled保留见证，
不再拿它替代新隔离边界。

一次独立只读预审@f899无blocker/high/medium。追加旧recent兼容观察器@6155有P2：
request线程使用另线程建立的SQLite连接；原日志缺首异常，不能断言是失败唯一原因。
仅改hook在当前线程建立只读连接、closing后exit73，不改旧runtime/全局连接策略。
@140a限定跟进关闭观察问题，无新增blocker/high/medium。reviewer只读源码/日志，
未独立跑Home或完整回归，报告原文附包，不冒称整包外审APPROVED。

固定c7b2旧recent runtime真实接受query后退出，当前同Scene/原链只续一次G1，
无新G0/C1/legacy、无补写entry_protocol。旧事件前缀/snapshot/G0原始行保持；
query比的是owner解码对象，不冒称单独原始SQL行逐列比较。

### 分版本原始证据（不相加）

|日志|被测SHA|真实结果|
|---|---|---|
|pre-dispatch-red.log|f2cd9726b1c6f196d17eeff2286fb70e504c1295|2 FAIL|
|pre-dispatch-first-green.log|3dd9e7aefbba25cbce6e9be5ae36b96fbaa5b8e8|9/9，5.218s|
|binding-boundaries.log|f8995964ca1086ecee6eef261357d0281166b24d|16/16，7.730s|
|pinned-history-obligations.log|同f899|11/11，46.844s，含真实age|
|old-recent-compat.log|6155d4755e9597ffaaf1f33984cac7a0279db8f9|1 FAIL，3.826s；观察前置错误保留|
|old-recent-observer-fixed.log|140a2f5132902f95e396ed8912cde9e5407e5ef4|1/1，4.432s|
|supported-preflight.log|同140a|1164唯一发现，0重复/loader；不执行业务|
|supported-full-once.log|同140a|450 run /449 pass /1 ERROR /0 FAIL /0 SKIP；1183.414s，exit1|

最后运行代码f899；其后仅两份兼容测试/观察器，最后代码/测试为140a，
tree 050fc70304277e7e9bc7e70f3260788e79c670af。全量UTC07:53:40.1151082Z–
08:13:26.5698363Z，起止同140a/clean，原spawn-safe runner/解释器/依赖，failfast一次。
运行后只追加本记录，无新的未跑runtime/SQL/test修改。

### 新停止点：pinned-v9尚未进入恢复

首ERROR为test_formation_recovery.FormationRecoveryTests.
test_pinned_v9_encrypted_restore_then_explicit_forward_migration，test_formation_recovery.py
:74→34/32的旧F2-1工位git rev-parse HEAD返回128。pinned-v9-readonly-diagnostic.log
以同解释器和原两处精确进程Git配置重取该只读命令stderr，明确dubious ownership。
当前只信任核实过的F2-4/F2-2；本轮没有追加F2-1路径，不改全局/系统/local配置或ACL。
该项旧owner、age、升级和quarantine未执行，不能归为恢复业务已通过或已失败。
不临时信任任意路径、不重跑该项/全量；任何下一步精确环境扩展需另行核对/授权。

本次1164发现=原1156+六项claim/binding+旧unbound+旧recent兼容；714尚未执行。
8个冻结实验逐完整ID保留原方法/ff0165ed显式命令及旧OPEN，不skip/xfail，不过滤整个
candidate/recovery。九个offsite业务模块176及dependency_locks五项在清单中但尚未执行；
不拿旧176@57ec补这次成绩。96/真正重启长测尚未执行，未在失败后单跑补数。

原146成本用例在此次完整发现中已通过：49/146两点均31来源；两项producing查询的
返回量各自相同[324,6018624]、[4712,3736920]，总sampled VM1597600/1649900、
rows43760/43883、value bytes23689004/23765462，不等于provider token/磁盘读。
此用例背景历史区段有42条home_not_pending诊断，原每轮completed断言通过；留痕原样保留，
不据此推断旧39/46首因，也没改心跳/lease或以重跑换绿。

交回F2-4-claim-binding-review.zip含有限/累计及各已测后差异、真实红绿/停止日志、
支持/冻结双清单、原46项逐条新状态与单独SKIP、独立限定报告、manifest/hash。
前一完整ZIP原样嵌入，SHA256 c125c7f1f9f78b343ad58e0abcb5e7740afbd53917188a46f3a526f79c7ae478。
整理时修正offsite派生分组前缀为实际test_recovery_offsite_，不改原日志、不跑业务。
累计patch准确base可应用性/最终tree及ZIP逐成员哈希由导出脚本验证，现场结果随包。

原982失败、旧46条、单独SKIP、C1冷96 OPEN、旧39/46自然失权UNKNOWN均保留归属，
不能将本轮449或历史各组拼成全量成功。四项P2已有本地限定证据，整包仍NOT APPROVED。
production durable Active BLOCKED；Stage2D INCOMPLETE；D-1C deferred to Move-in Gate。
本地证据提交后停止，无push/PR/merge/生产启用/F3。

## 2026-10-04 runner-only 精确715项续验 — 完成，仍待外部终审

本节为最新现场；上方各检查点（包括首段的当时阻点）及所有红测保留其版本归属。
依据《F2-4_首次绑定复核与剩余验收续跑》§4执行，不修产品代码或测试。
授权ZIP 110385 bytes，SHA256
daa8a8700cf6a002a9d974b8e33193aab3cab3eeb23360bf73987dda08906c1b；
9项清单成员逐项验证。其外部复核已关闭四项P2及旧recent观察器问题，
不是整包APPROVED。本轮未另跑预审、449项、176项、96/146或完整1164。

### 精确版本、环境与选择

- main起止仍676665600934ac2119db036c808d5a51ae338dfc。
- 原分支agent/whole-mind-f2-4-current-context-20261002，原隔离工位未切换。
- 续跑起止HEAD e842261f173abe0d4495f8be5a9c87b58729598b，tree
  8a662a08c291500af07a7d7deaf96eb36abb61b1，起止clean。
- 相对原已测140a2f5132902f95e396ed8912cde9e5407e5ef4仅本记录不同；
  两者backend树均04f2290170eaee8f161c7fd313fa355ee7ce6087，包含运行代码、
  SQL/迁移、测试/范围及固定依赖。续跑前后331个受跟踪backend文件的长度与
  原始SHA256逐项一致；原cleanup、断言、心跳、额度、C1隔离不变。
- 同一Python3.12.14、SQLite3.53.1、原可读依赖路径、age1.3.2、spawn-safe runner。
  仅进程环境补入精确v9 safe.directory及HOME_FORMATION_V9_CHECKOUT；
  保留继承键和原F2-4/v10项，不写Git配置文件、ACL、认证，不信任父目录或通配符。
- v9固定191cc67998d89fc93c64d4d5ad13de1b621ec798/tree
  7044755f3c951edd4b5d54b9b7ca7d887386581f，v9/SQL16、clean；v10固定
  ebca514149a7b65691b1c597d5bfa5b9155b4d31/tree
  d4db79f49a406fb7646cf5273b9a4d4095efc6e0，v10/SQL17、clean。
  同测试子进程实际导入/只读Git和age前置通过，不生成前置业务库。
- 715项所用其它固定Git对象b9ffff6e、57f843a0、7e3fb938及其迁移blob已核对；
  未发现需要扩大真实目录信任。故意缺旧程序的负例不加入信任。

仓库外仅原configure-exact-git.ps1、full_runner.py、run-full.ps1作执行增量。
准确选择器先按原discover('tests')得到同内容/同顺序1164唯一ID，再保留原
第450项ERROR及714项NOT_RUN，保留原测试对象、嵌套suite、fixtures、cleanup和
failfast，不改断言。715与449成功及8冻结实验不相交。标准库假suite见证
原对象/顺序/类及模块fixtures/cleanup/故意失败后的failfast，业务执行数为0。

resume-preflight.log为零业务dry-run，精确715清单SHA256
96516f7d108ca2fa173823632f2fa86783b2bbfc4eb1a2b6daf5844f55b40582，
与包内原件一致；无重复、漏项、额外项或loader error。
runner/wrapper/Git环境脚本的dry-run与实际运行指纹相同，原scoped_runner未变。

### 唯一一次实际续跑

命令为原run-full.ps1 -FailFast -ResumePlan <包内remaining_715.json>
-ExpectedHead e842261f173abe0d4495f8be5a9c87b58729598b；完整解释器/路径/参数见日志。
UTC 08:50:12.6287198Z–09:38:39.8936735Z；unittest耗时2898.510秒。
resume715-once.log：715 run /715 pass /0 FAIL /0 ERROR /0 SKIP，exit0。
SHA256 6ca0ddb6b6cbbc1d526d11a134787033572a37a54b4e1c6008afc8b701fc3db5。

第一项pinned-v9在同一runner内真实旧owner造库、age恢复、前向升级/quarantine通过，
随后才继续714项；未先单跑它。原96＋真正重启2用例也在本次清单内一次通过。
九个offsite模块实际数量：cli10、contracts11、discovery33、handoff9、producer25、
reconciliation27、supervisor16、transport34、transport_recovery11，共176；
另dependency_locks5项实际执行。不是借用旧176或用导入发现充当业务成绩。

证据解析的首次辅助脚本误取日志中子进程的“Ran 1 test in 5.504s”，
与已逐项解析的715个结果不符而拒绝输出。只修仓库外日志摘要选择，使用末尾外层
“Ran 715 tests in 2898.510s”，并核对715个原序ID/结果；原脚本另存，原日志未改，
没有重跑业务或更改运行器。该整理错误不记成业务失败，也不隐藏。

### 严格分段口径与剩余边界

原supported-full-once.log@140a仍450 run /449 pass /1 ERROR /0 FAIL /0 SKIP，
1183.414秒，ERROR原因为v9 Git身份前置；原始日志另原样保留，不改成绿。
本次@e842后端等同140a，715/715是另一段实际执行。449成功＋715续验覆盖现行
1164个唯一ID，**不是一个连续进程的1164/1164完整回归**，不证明全部共享进程交互。
是否足以整包通过由外部终审决定，本轮不为总数再跑完整回归。

原46条FAIL/ERROR、单独SKIP、准备红测、旧recent观察红测、8条冻结实验和
39/46自然失权UNKNOWN均原样保留归属。逐项coverage-map与历史failure-index
追加本次结果；冻结实验本轮NOT RUN/旧OPEN，不算skip或通过，不复活C1。
原完整审查包1918621 bytes，SHA256
8c4149328b3cf0b99fc05cee87805accd24f084c45febfad5b6fe2248e2c7492，
作为累计代码/全部旧证据的精确引用；本次不再次嵌套整包。

导出F2-4-remaining715-review.zip，仅含本轮输入/只读前置、原runner前后差异、
原450/本次715日志、完整清单/机器逐项结果、版本/原始文件哈希、唯一记录和
docs-only已测后差异；无数据库、密钥、环境文件、依赖或整工作区。
运行后仅追加本记录，本地提交；无新的未跑runtime/SQL/test修改。
F2-4 NOT APPROVED /待外部终审；production durable Active BLOCKED；
Stage2D INCOMPLETE；D-1C deferred to Move-in Gate。无push/PR/merge/生产启用/F3。

## 2026-10-04 外部终审通过 — APPROVED FOR PR CLOSEOUT／待合并

本条承接 Mori 转交的《受控工程范围终审结论与 PR 收尾》。外部复核关闭本次受控工程范围的提交阻点，不是生产许可、已合并、F2整体完成或F3开工授权。此前全部历史章节、红测、错误及停止记录保留原版本归属，不回写为绿。

### 固定版本与证据定位

- main/base：`676665600934ac2119db036c808d5a51ae338dfc`；原分支 `agent/whole-mind-f2-4-current-context-20261002`，原工位 `.worktrees/f2-4-current-context`。
- 外部终审的最终 HEAD：`d27253db132d4348e5e5f34d26aa7e55a5d6e1be`；tree：`2404d55a1a6c536bf0e7fa7d1faa06a5222ff3eb`。
- 最后运行代码：`f8995964ca1086ecee6eef261357d0281166b24d`；原段已测代码/测试：`140a2f5132902f95e396ed8912cde9e5407e5ef4`；715续段被测：`e842261f173abe0d4495f8be5a9c87b58729598b`。
- 两段 backend tree 均为 `04f2290170eaee8f161c7fd313fa355ee7ce6087`。已测版本至终审 HEAD 仅本记录变化；本轮收尾仅允许本记录与 `PROJECT_STATUS.md`，没有新增 runtime/SQL/迁移/tests/依赖/限额变更。
- `F2-4-remaining715-review.zip`：570469 bytes，SHA-256 `457e4cb657319f080dc348f9f07e174b0b05a59fa6a00709efe40c42fbb4d44e`。含精确715清单、原450与续715日志、coverage-map、起止backend文件哈希、runner差异与本轮版本证据。
- 完整实现及前段引用 `F2-4-claim-binding-review.zip`：1918621 bytes，SHA-256 `8c4149328b3cf0b99fc05cee87805accd24f084c45febfad5b6fe2248e2c7492`。保留累计patch、四项P2红绿与限定复核、历史失败及当前/冻结范围清单。原证据和Dropbox权限不改。

### 最终执行证据：明确分段，不拼造一次全绿

| 实际执行 | 被测提交 | 结果及边界 |
| --- | --- | --- |
| `supported-full-once.log`／原样 `original450-unchanged.log` | `140a2f5132902f95e396ed8912cde9e5407e5ef4` | 450 run /449 pass /1 ERROR /0 FAIL /0 SKIP，1183.414s；v9 Git前置ERROR保留，后714项当时未执行。 |
| `resume715-once.log` | `e842261f173abe0d4495f8be5a9c87b58729598b` | 715 run /715 pass /0 FAIL /0 ERROR /0 SKIP，2898.510s，exit0；从原ERROR项续跑，未重复原449项。 |
| 现行支持范围 | 相同 backend tree | 449与715不相交，并集恰为1164个唯一ID，每项均有成功证据；不是一次连续进程1164/1164，不能证明全部同进程交互。 |
| 冻结实验 | 精确8个旧实验ID | 单列未运行／原历史状态，不计通过或skip；当前替代安全义务及非空旧历史兼容仍在支持验收内。 |

v9由固定 `191cc679` 旧owner实际造库、age恢复、前向升级及quarantine；pinned-v10真实恢复另有对应版本证据，不再是“仅Git预检”。九个offsite业务模块176项与dependency-locks5项在续段实际执行，不借用旧成绩。96轮加新进程2轮为一个测试：PID19276完成0–95，PID21624完成96–97，98次精确后缀核对及接受、Home回复/settled均98；此样本无自然first_failure，不替代5秒续期正例，也不证明任意长历史恒时。

外部复核接受上述同实现、同范围、未改断言的精确分段覆盖；本轮纯文档不重跑449、715、96、146、176或全后端，不运行迁移/模型。原46项FAIL/ERROR、单独SKIP、原450的ERROR、冻结C1失败与第39/46轮UNKNOWN均保留。

### 通过范围、关闭项与未授予能力

获准的当前输入、连续完整近期原话、范围/遗漏说明进入实际受控生成；普通近期披露与正式事实/语义采用分开，Context不成为Memory或独立事实源。具名owner核对来源版本、完整影响关系及当前撤回/披露限制，不能凭旧回复或历史标签绕过。

无搜索G0与一次有界G0→S0→G1，最终生成实际消费获准Recall切片；同query/Scene/预算根有限恢复、付费精确再取，不重演已接受结果或安装自动工具循环。首次claim绑定当前入口协议，合法派发前失败可续行；旧未绑定/NULL-profile实验不能借当前配置换轨，已完成历史仍按原字节/协议审计。四项P2（重试绑定、FK/历史损坏覆盖、Home同内容REPLACE义务、旧未绑定隔离负例）均已限定关闭。

同事务历史前像复用仅降低重复工作，容量、写入失效、退出清空保持；当前权限、时间、fence、披露及实际wire仍校验。逐调用G0/G1完整来源、预算、进程退出、旧版升级、严格清单/独立读回及本地age恢复有对应证据。C1不作当前入口/恢复/错误退路；非空proof/edge/pending/done历史安全义务未随冻结实验移除。

限制：第39/46轮自然失权首因仍UNKNOWN；后来成功和受控锁竞争不倒推旧因已定位/根治，风险留到Move-in/真实使用验收。受控替身、合成数据及有限支持形状不证明真实模型记忆体验、全部歧义理解、任意长历史成本或线上长期可用。自动capsule、自然浮现、Attention/Thought、心理域、通用工具循环、任意全文扩展、多前端任意接入、真实生产模型均不在本次范围。

### 本轮文档与 PR 收尾边界

仅更新两份现有状态文档，核对clean、远端main、docs-only差异、backend tree及 `git diff --check` 后提交文档、普通push原分支并创建或更新main PR。PR保持Open，禁止自动合并；最终文档提交及实际GitHub CI状态在交回中报告，不拿本地分段测试冒充CI。

F1有限工程COMPLETE；F2-1/F2-2/F2-3已合并；F2-4 **APPROVED FOR PR CLOSEOUT／待合并**，尚未写入main或宣称COMPLETE。F2整体未完成、F3未开始；production durable Active BLOCKED；Stage 2D INCOMPLETE；D-1C deferred to Move-in Gate。完成本轮后停止，等待Mori单独授权合并。


## 2026-10-04 PR #43 已合并 — F2-4 / F2 合并后收口

PR #43（`F2-4: bounded current context and recall-backed replies`）已于 2026-10-04 合入 main。merge commit 为 `0c8006641676339fdb5f26dcd6ab0bcba629cfef`；PR head 为 `4e35f55a2d206ae8458724bce54820544b1085b8`，base 为 `676665600934ac2119db036c808d5a51ae338dfc`。

本条只做合并后事实收口，不新增或改变任何运行能力。PR #43 已外部终审通过的受控工程范围、分段测试口径、四项 P2 关闭结论、C1 冻结边界、旧失败／ERROR／SKIP／第39/46轮自然失权首因 UNKNOWN、以及受控替身与有限支持形状的限制全部原样保留。合并事实不能倒推这些历史问题已经定位或把旧证据重写为一次全绿。

合并后状态：

- F2-1 Memory Core：已合并；
- F2-2 Memory Formation / Recognition：已合并；
- F2-3 Recall / Active Search：已合并；
- F2-4 Current Context：已合并，并在外部终审批准的有限工程范围内 COMPLETE；
- 因而 **F2｜Memory + Recall + Current Context 的有限工程范围 COMPLETE**；
- F3｜Current Cognition / Motivation 尚未开始，下一步先做开工前 challenge review，不由本次文档收口自动授权施工；
- production durable Active 继续 BLOCKED；Stage 2D 继续 INCOMPLETE；D-1C 继续 deferred to Move-in Gate；
- C1 不作为当前入口、恢复或错误退路；Move-in／真实使用验收仍需面对已保留的 UNKNOWN 与线上长期可用性风险。

本次合并后收口只允许更新本记录与 `PROJECT_STATUS.md`。不修改 runtime／SQL／migration／tests／依赖／限额／heartbeat，不重跑本地分段测试或完整后端，不启用模型／生产，不开始 F3。历史“APPROVED FOR PR CLOSEOUT／待合并”“F2整体未完成”等文字继续作为当时版本的历史记录，由本条覆盖当前状态而不回写历史。
