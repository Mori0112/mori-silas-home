# F1-5 Canonical Budget Runtime — implementation / review record

Status at the original implementation handoff: LOCAL IMPLEMENTATION / NOT APPROVED.
Current status: COMPLETE / APPROVED for merge closeout; this PR merge is pending.
Production durable Active remains blocked.
Implementation, directed validation and independent pre-review remediation are
complete locally; the later BUD-R1 review and final approval are recorded below.
Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate. F1-6 not started.
Base: c0454294f60625e70fbeeaff4c0bfe0447e5b3bc.
Branch: agent/whole-mind-f1-5-budget-runtime-20260927.

## Challenge survey and implementation

KEEP: F0 sole Budget owner; stable work admission and ancestor/shared ceilings;
reserve before external handoff, unknown conservatism, final aggregate measurement,
immutable facts, controlled expansion and strict recovery. Source Lineage,
Dependency Integrity and CauseReceipt are already complete via PR32/33/34.
Their local GateLimits/_Traversal remain engineering checks, not persistent quotas.

SIMPLIFY: one package, two internal steps (ledger then dispatch). Four logical
concepts use two physical SQLite tables: append-only events and checked object
heads. Pools, immutable chains, reservations and deployment control are closed
versioned record kinds, not a policy DSL or universal ownership graph.
The SQL append trigger applies all head updates atomically; replay reconstructs
them in scratch SQLite and compares every durable head. No daemon/propagator.

CONFLICT: no F0 relaxation. Six F0 contracts and migrations 0001–0011 unchanged.
No original chat-plan reconstruction or historical Spike work was required.

The trusted WorkAdmissionAuthority resolves an exact typed operation, Subject,
scope, inputs and authorization before and inside BEGIN IMMEDIATE. BudgetRuntime
alone issues chain identities. Home composition derives work from canonical turn
ID, excluding attempt number; children preserve parent/root and inherited pools.
New independent turns still share Home/window ceilings. Background descendants
cannot drop their background restriction. Pools are deduplicated: one settlement
fact updates multiple projections, not multiple fees.

## Units, boundaries, state

Contract: home-budget-v1. Unit:
canonical-utf8-input-output-bytes-and-dispatch-count-v1.
Vectors are [dispatch count, canonical UTF-8 input bytes, output bytes].
Integers are nonnegative, non-boolean, at most 2^53−1; no tokens/money/SQL mixing.
Engineering maxima: depth 8; at most 10 unique applicable pools; 20 changed
objects/event; 64KiB command/result, 128KiB changes, 16KiB/object; prepared request
at most 1MiB. Replay uses the same transition and shape limits, not live allowance.
Whole recovery input also retains the existing bounded recovery envelope.
These are supported engineering shapes, not approved production spend amounts.

reserved -> handed_off -> settled / unknown; reserved -> cancelled_unsent.
Unknown retains at least the original hold or larger known floor. A trustworthy
late final settlement records all consumption including an overrun; it is never
clipped to a cap. Settlement is independent of spend allowance. Same operation
replay is idempotent; payload/evidence conflicts cannot overwrite settled facts.
Cancel/handoff linearize in a short transaction using object versions; dispatch
occurs outside the transaction, only for a newly consumed (not replayed) handoff.

Each startup advances a persisted fence without erasing chain/pool consumption.
Old handed-off attempts are never sent again with their old permit. The only
installed controlled dispatch contract is fixed-provider generation; no unknown
tool effect is automatically retried. A new budget reservation is not action
retry permission. Provider errors/invalid responses do not prove non-consumption.

The existing pre_provider_gate retains Evidence admission. Budget measurement
occurs after provider_context and adapter assembly. The frozen canonical bytes
include messages/metadata, tools, output ceiling, capability, configuration and
unit; final handoff rechecks the exact object/binding. Actual API create/retry
reach the real ledger and dispatcher. Failures never fall back to old generate.
Ordinary Off/Shadow and blocked paths do not acquire budget access. No production
composition or real model is installed.

## Restore trust boundary and limits

Recovery private manifest / authoritative set are explicitly v5, adding budget
events and projections. Old v4 artifacts require their pinned old runtime for
restore, followed by explicit controlled upgrade/restore admission; v5 does not
silently accept v4 inventory. Migration 0012 is LF-pinned and forward-only.

The supported restore path publishes a private target-bound deployment receipt
BEFORE publishing the restored DB. A restored ready ledger/config/new process ID
does not authorize spending. Startup sees the receipt and preserves quarantine;
normal subsequent startup cannot clear it. Only a newly authorized, scoped
verified-no-post-snapshot-spend assertion is supported for clearing this gap.
Unknown holds remain after that assertion. Other spending gaps remain blocked;
no external reconciler exists. Normal same-store startup needs no manual Mori
unlock, preserves history and advances the execution fence.

Trust premise: the local controlled deployment port attests same-store continuity
and preserves the supported restore receipt. Arbitrary out-of-band rollback plus
receipt deletion cannot be detected from the rolled-back SQLite alone; this is
not global exactly-once. Production deployment admission is not installed.
Accounting/restore ports do not grant Off-mode general writes or widen A2.

## Evidence history (development; final commit evidence to be appended)

Supported existing Python 3.12.14 / SQLite 3.53.1 / FastAPI 0.139.2 and pinned
age 1.3.2; no dependencies installed, real provider or private Home used.
All test Home databases/keys are disposable fixtures and excluded from delivery.

- budget-targeted-01: initial environment probe included unavailable optional
  httpx (not a project dependency); removed that probe. Ledger test fixture also
  failed cleanup due to an unclosed connection; fixed fixture, preserved log.
- budget-targeted-02: 12 passed.
- budget-dispatch-01: 19 passed.
- budget-process-01: 22 passed, including actual process exits before external
  call and after response but before settlement, and competing processes.
- budget-migration-01: 56 run, 2 stale expected-migration-count failures; updated
  assertions for 0012, without changing older SQL.
- budget-boundaries-01: 87 run, 1 test-only cross-thread SQLite connection error
  in the external-lock probe; probe now opens its connection on the dispatch
  thread. Original failure preserved.

These development runs used a dirty worktree at the base and are NOT claimed as
clean implementation-commit evidence. Final targeted, recovery, independent
pre-review and frozen full-backend evidence identify their actual commits.
No frontend change or unrelated frontend/full recovery deployment drill planned.

## Independent pre-review and local remediation

Reviewer: one authorized read-only agent (Jason), candidate
53e3ec6f48d338cce0731f972dc09ac582361baa; static code/fixture review, no full test rerun.
Four substantive findings, all reproduced before remediation:

1. P1: a prior Active instance could dispatch after another Off/Shadow/blocked
   startup disabled its admission epoch. Reserve/handoff now use the existing
   current admission fence/disablement owner readback inside their transaction
   guard. No new Off writes or changes to F1-4 semantics.
2. P2: a reservation could hand off after another settlement/unknown floor put an
   applicable pool into debt. Handoff now checks all held+used projections against
   caps again, in the same transaction.
3. P2: final pre-send validation failure leaked known-unsent holds. The Active
   dispatcher attempts version-checked cancellation; lost authority or competing
   handoff retains the hold. A legitimate retry can reclaim its immediate prior
   durably reserved/unsent attempt, including after a process exit. Handed-off and
   unknown attempts are never refunded this way.
4. P2: injected budget composition broke blocked-mode regenerate/retry, which was
   intentionally outside admission. Binding now follows the same durable READY
   condition as startup. An admitted Active budget failure still has no fallback.

budget-review-red: 4 tests, 9 subtest/assertion failures and 1 error on the original
candidate; all four reachable findings confirmed. Original log retained.
budget-review-fix-01: 35 passed; budget-review-fix-02: 37 passed, adding actual
process-exit/retry reclaim, unsupported-history-version rejection and expanded
post-failure retry checks. These runs precede the remediation commit.

Candidate clean-commit evidence: budget-candidate-targeted-02 69/69, including
real encrypted restore; budget-existing-regression-01 137/137;
budget-entry-recovery-regression-01 116/116. All correspond to 53e3ec6, not the
later remediation. Earlier budget-candidate-targeted-01 failed 20 provenance
checks because Git index permissions prevented the preceding commit; it is
retained, not counted as a successful implementation run.

Same-agent difference review of fb2cd2c4fed1242af17235c9ab84db0a27ba8fdd closed the
original four paths but found one additional P2: initially disabled injection was
incorrectly treated like an admitted budget failure. Reproduced in
budget-review-disabled-red (2 tests, 1 error). Startup now records whether budget
admission actually happened; initial disabled uses the existing ordinary path,
while post-admission loss still fails closed. budget-review-disabled-fix: 14/14.
fb2cd2c clean targeted/recovery evidence is 75/75 (budget-final-targeted); it does
not cover the final startup-admission correction.

## Final verified implementation and delivery

Final runtime/code/SQL/tests:
83a36de901c81af0641761093d504c0a00663f58.

| Evidence | Exact revision | Result |
| --- | --- | --- |
| budget-final-targeted-v2.log | 83a36de901c81af0641761093d504c0a00663f58 | 77/77, 32.128s, no skips |
| budget-backend-final.log | 83a36de901c81af0641761093d504c0a00663f58 | 739/739, 1857.936s, exit 0, no skips |
| Same-agent final narrow review | 83a36de901c81af0641761093d504c0a00663f58 | Last P2 closed; no substantive new issue in the limited correction |

Full backend command: python -B -m unittest discover. Exactly one full run;
code stayed frozen/clean throughout. It was warranted by migration, strict
recovery-format evolution and shared turn/API paths. Existing offsite tests use
instrumented fakes/local fixtures, not a real B2 account or a reopened deployment
drill. No frontend code changed, so no unrelated frontend test/build was run.
There was no real provider, actual billing calibration or production activation.

The final status-only commit changes PROJECT_STATUS.md and this file, not the
above tested implementation. Exact final HEAD, all cumulative paths/stat/patch,
post-test per-file diff, original command logs and independent-review records are
exported in git-state.json and the review ZIP. Failed logs remain originals.
ZIP CRC/member hashes and application of the cumulative binary patch to the
exact base (result tree equal to HEAD) are verified during export.

### Acceptance trace and explicit scope

| Boundary | Concrete evidence |
| --- | --- |
| Identity, exact approval, no foreign writes | budget_runtime subject/disabled authority; budget_boundaries final-transaction revocation |
| Atomic shared ceilings, children, window/CAS | runtime concurrent connections/children/window; process last-capacity competition; boundary maximum 8 ancestors/10 pools |
| Retry/replay, unknown, cancellation | runtime replay/floor/late settlement; review cancel/refund/retry; process real exits |
| Final aggregate payload, output ceiling, no fallback | dispatch actual API/create/retry, aggregate/output tests; boundaries payload/tools mutation and outside-transaction lock probe |
| Concurrent handoff/cancel and debt | boundary two-connection race; review overrun and unknown-floor block already-reserved work |
| Expansion and no domain ownership | runtime approved/denied expansion; only budget-owned objects are mutated |
| Normal restart versus older backup | process/review actual restart/retry; recovery real encrypted restore and persistent quarantine |
| Immutability, corruption, version, migration | runtime UPDATE/DELETE/REPLACE/rowid negatives; boundaries deleted projection/unknown version; recovery clean checkout LF/checksum/0011 upgrade/repeat/negative |
| Off/Shadow/blocked and old Active | dispatch mode tests; review dual-instance disablement at reserve/handoff, blocked regenerate/retry, initial-disabled versus lost-admission |
| Prior packages | full 739-test backend includes Source Lineage, Dependency Integrity, CauseReceipt and CR-R1 recovery regressions |

Future Scene/Context/tool consumers have only the exact-operation authority,
ledger and controlled dispatch protocol. There is no real Scene identity,
Context ranking/degradation, tool-effect retry owner, provider tokenizer, pricing
or external reconciliation implementation. Initial absent/disabled budget
composition keeps the prior fixed-provider path; only an admitted controlled
budget path is budget-protected, and that path cannot fail back to old generate.
This is not a production allowance or proof of real token/money hard caps.

Final status: F1-5 local implementation pending final review / NOT APPROVED;
production durable Active blocked; Stage 2D INCOMPLETE; D-1C deferred to Move-in
Gate. No push, PR, merge, F1-6 work or additional governance package.

## BUD-R1 — non-adjacent proved-unsent retry recovery (2026-09-27)

External final review: NOT APPROVED, one medium finding BUD-R1. This section
supersedes the earlier final-delivery description only for this narrow repair;
the original 1 P1 / 4 P2 findings and all earlier results above remain history.
Input delivery: b9d0052878502c42dae7d2a9fbe982d74e34dfa8; original implementation
83a36de901c81af0641761093d504c0a00663f58. The 77/77 and 739/739 results above are
PRE-BUD-R1, not results for this repair. Remote main was read-only rechecked at
c0454294f60625e70fbeeaff4c0bfe0447e5b3bc; the existing isolated branch is retained.

Confirmed in the existing Python 3.12.14 / SQLite 3.53.1 / FastAPI 0.139.2
environment, full migrations, temporary file Home, actual ASGI create/retry and
actual child process exit before handoff. Attempt 2 failed in provider_context,
before budget dispatch; attempt 3 completed but left attempt 1 reserved, Home
held [1,343,1000], used [1,343,68]. The replay audit passed despite the stranded
hold. The attachment's proposed HTTP 200 assertion was corrected to Home's actual
202 pending/recovery response BEFORE this runtime failure was confirmed.
budget-bud-r1-red.log preserves that fixture mismatch; budget-bud-r1-red-confirmed.log
preserves the actual failure on the unchanged delivered runtime.

Minimal runtime change: MeteredDispatcher probes exact canonical reservation IDs
for ALL supported earlier attempts in this Subject/Home-turn chain, not just the
adjacent attempt. Each record must match Subject, chain, attempt and known state.
Only reserved records pass to the existing Budget owner cancel transaction, with
current pending Home attempt/admission authority plus reservation version/state
CAS. Each cancellation has its own operation identity; all applicable pool
projections change atomically through the unchanged reducer/event trigger.
Already cancelled records are skipped. Handed-off/unknown/settled records retain
their facts/debits; a losing CAS refuses that dispatch, never forces a refund.
Completed cancellations survive later failure and are not repeated on retry.

Engineering bound: at most 128 prior attempts per foreground recovery invocation.
Attempt 129 is supported; attempt 130 refuses BEFORE budget mutation or provider
dispatch. This is an explicit local work bound, not a new invalidity state or
spend cap; retries beyond it require a future separately authorized recovery
path and do not automatically reclaim older holds. No global scan, daemon,
cursor/migration or unrestricted cleanup service is added. No budget increase,
unit/configuration change, weaker unknown rule, Off carve-out, F0 change or
Source/Dependency/Cause semantic change. Production activation remains absent.

New regression file: test_budget_retry_gap_review.py. Eight cases cover the real
gap/crash, several blank attempts at a one-call chain cap, handed-off and unknown
protection, multiple same-work reservations versus an unrelated chain, idempotent
replay/reopen, inclusive/exceeded lookup bounds, and a second-connection handoff
winning between scan and cancellation CAS with subsequent partial-cleanup resume.
The last case deterministically interleaves real owner transactions; the existing
budget_boundaries suite separately races two concurrent connections. Its first
new fixture incorrectly opened SQLite on the ASGI caller thread; the connection
is now created on the dispatch worker. budget-bud-r1-boundary-race.log preserves
that fixture-only failure; corrected run: 8/8, 8.547s. Development green logs are
dirty-worktree evidence at b9d0052, not clean-commit evidence.

Verification scope: rerun budget runtime/dispatch/process/boundaries/prior findings,
new retry-gap tests, migration/strict audit/real encrypted recovery, and affected
Home turn/accepted-occurrence/runtime gate/ingress/activation regressions. Do not
rerun 739 or frontend: only retry-recovery dispatch lookup and its tests changed;
SQL, reducer, transaction machinery and recovery format are unchanged. Clean
commit results and the one read-only difference review are recorded below.
The then-current status was pending final review / NOT APPROVED; the final
approval and merge-closeout state are recorded at the end of this document.

### Clean repair-commit validation

Runtime/code/tests commit: dc2b3b3188b6e69886ebb39ad9fb80fa7331080f.
Both runs began clean and the implementation stayed frozen throughout:

| Raw log | Result | Scope |
| --- | --- | --- |
| budget-bud-r1-final-targeted.log | 85/85, 41.867s, exit 0, no skips | Existing budget runtime/dispatch/process/boundaries/findings + 8 BUD-R1 cases; migration, strict recovery audit/contracts, Source Lineage recovery and real encrypted budget restore |
| budget-bud-r1-entry-regression.log | 107/107, 12.337s, exit 0, no skips | Real Home turn API, accepted occurrence, runtime gate, ingress, durable activation, admission disablement and epochs |

These are directed repair/regression results, not a new full-backend result.
Commands, exact commit headers and original stdout/stderr are in the logs.
No backend dependency, real model, private database or production gate changed.

### One read-only difference review and final repair delivery

Reviewer Maxwell (01a0e117-3542-7f53-bcba-1322afaf85e1) reviewed
b9d0052878502c42dae7d2a9fbe982d74e34dfa8 ->
dc2b3b3188b6e69886ebb39ad9fb80fa7331080f, including fixtures and relevant unchanged
authority/owner paths. No substantive findings; bounded recovery/refusal, scoped
CAS cancellation and unknown protection judged consistent with this repair's
authorization. Static review and inspection of actual logs only; the reviewer
did not execute tests or change files. Original conclusion is included in the
ZIP. No additional remediation was needed after this review.

Limits explicitly noted: rejection beyond the lookup bound occurs before BUDGET
mutation/dispatch; Home retry and Evidence admission may already have occurred.
No new dedicated gap test injects a foreign Subject or mid-cleanup Home authority
revocation; existing owner tests and inspected current-attempt guards support
those boundaries. There is no automatic beyond-bound recovery path in this fix.

Final commit after dc2b3b3 changes only this record and PROJECT_STATUS.md. The
ZIP supplies exact final HEAD/clean status, incremental patch from b9d0052,
cumulative patch from c0454294, accurate path lists/stats, final-vs-tested patch,
original external review/probe evidence, all red/green raw logs and this one
independent difference review. Each patch is applied to its exact base in an
isolated Git index and its resulting tree compared with final HEAD; ZIP member
hashes/CRC are also checked. Original logs and prior review ZIP are not replaced.
F1-5 Canonical Budget Runtime and BUD-R1 are COMPLETE / APPROVED for merge
closeout; this PR merge is pending. The preceding findings and their original
red tests remain part of the evidence history. Production Active remains blocked;
Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate; F1-6 NOT STARTED.
