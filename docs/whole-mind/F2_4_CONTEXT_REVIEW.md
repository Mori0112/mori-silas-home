# F2-4 Current Context — implementation / review record

## 2026-10-02 C1 candidate authorization (in progress, NOT APPROVED)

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
