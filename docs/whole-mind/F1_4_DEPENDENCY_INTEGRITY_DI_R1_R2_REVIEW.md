# F1-4 Dependency Integrity — DI-R1 / DI-R2 remediation

2026-09-26 final closeout: 第二小包已完成并通过最终终审 / APPROVED for merge closeout.
At the time this repair record was written, its review status was pending; this
line records that earlier handoff state. F1-4 overall remains incomplete.
Production durable Active remains blocked. CauseReceipt not started.
Stage 2D remains INCOMPLETE; D-1C deferred to Move-in Gate.
No push, PR, merge, production activation, or third-package work.

## Exact scope and revisions

- Branch: `agent/whole-mind-f1-4-dependency-integrity-20260926`.
- Canonical base: `59d4862c35c8080e37001a6e0220d54777394000`.
- Reviewed handoff / remediation parent: `973f8840db2edde4d7ca5e939049a170ec7c1dbe`.
- Repaired code and tests: `2872cd40e74b02c8279322909276d97aa7c3b7bd`.
- Later closeout changes only this record, the implementation record's follow-up
  link, and PROJECT_STATUS. Final HEAD, history and exact changed files are in
  the accompanying `git-state.json`; patches include both incremental remediation
  from 973f8840 and full cumulative second-package changes from canonical base.

This round changes only dependency_gate.py at runtime and adds
test_dependency_final_review.py. No schema, migration (0001–0010), F0 contract,
first-package/A1 implementation, recovery contract, dependency lock, frontend,
runtime flag or ingress change. Migration 0010 retains SHA-256
`3520e7415b8b54da67ceacd49d123c1e7fd777157fe9bc2d5f664cb7a4715bae`.

## Original failures preserved and reproduced first

The supplied supplement remains unchanged in Downloads; an exact local copy and
its four original members are retained under `outputs/di-r1-r2/original/`.
Supplement ZIP SHA-256:
`b4061ab21ef267da2dfc589405f1d7b6e0fd2660e81762e83e962977373d1c22`.
Its synthetic-port `local_probe.log` is not claimed as a Home integration run.

Before changing runtime code, the supplied three tests ran at 973f8840 using the
existing supported Python **3.12.14 / SQLite 3.53.1** and disposable real Home
fixtures. Result: 3 tests, 4 failed assertions/subtests, 0 errors (0.413s).
DI-R1 reproduced for depth, nodes and edges: default retry of the SAME target
version was rejected by the newly persisted obligation. DI-R2 reproduced:
foreign Evidence changed CURRENT → FINGERPRINT_MISMATCH despite subject denial.
The legitimate same-subject complete-quarantine control passed.
Evidence: `original-supported-reproduction.log`; the original supplied test is
retained separately from the extended test committed in backend/tests.

## DI-R1 — operation refusal is not dependency invalidity

Typed internal resource refusal distinguishes depth/node/edge/Python work
exhaustion from structural denial. SQLite execution errors also fail closed for
the operation without inventing dependency invalidity. `_inputs` returns a
restriction ordinal only for a denial warranting a durable obligation; otherwise
its result marks revalidation `undetermined`, not a finding of invalidity or an
authorization. `_use` persists an obligation only with such an ordinal.

No limits are increased or bypassed. No existing obligation is deleted, waived,
or migrated, including historical resource-caused records from older code.
Retry is a fresh final-transaction check, never reuse of cached permission.
Confirmed A1 quarantine/direct restrictions and ancestor invalidity remain
durable. SQL corruption still fails closed; lack of a newly persisted obligation
cannot authorize use because every final gate traverses again.

Regression evidence covers default allowed → reduced budget denied → SAME
identity/version default retry allowed, with immutable manifests and unchanged
durable snapshots. Python work exhaustion and real SQLite SQLITE_INTERRUPT in
ancestor readback are exercised separately. A SQLite authorizer-induced read
failure tests non-interrupt execution refusal. Check/use paths are covered for
work and SQL failures; no database repair, new target or obligation deletion is
used to make a retry succeed.

## DI-R2 — validate scope and source binding before mutable sync

Inside the existing short final transaction and work budget, the gate first
reads canonical Evidence through read-only get_by_id, checks Subject, immutable
source binding and non-future pin versions, then permits mutable A1 current-use
synchronization. Historical pins are not repointed: exact current-version and
eligibility checks remain after synchronization. The existing source-sync
savepoint remains intact; no blanket rollback of ordinary denials was added.

The foreign fixture is real admitted Evidence for an explicitly test-only
Subject and has an existing dependent. A source mismatch followed by a canonical
Subject proposal is rejected without changing any A1 head/history, lineage,
dependency table or owner/use row. Forged source reference/fingerprint/future
versions similarly cannot trigger synchronization. The same-subject control
still commits complete quarantine and direct obligations, then restricts a stale
descendant on demand. Prior savepoint/trigger and concurrency regressions pass.

## New verification evidence

Logs and exact supported-runtime/module invocation: `outputs/di-r1-r2/RUN.ps1`.
All test databases and injected identities are disposable controlled fixtures;
no private database, account, provider or production owner was used.

| Suite | Result | Log | Revision correspondence |
| --- | --- | --- | --- |
| New DI final-review tests + existing dependency suite | 40/40, 9.297s | targeted-03.log | Exact code/test files subsequently committed as 2872cd40 |
| Source lineage, A1, 3B, readiness, disablement, crash recovery | 153/153, 17.487s | regression-01.log | Same implementation and test files as 2872cd40 |
| Migration and Subject identity | 49/49, 3.414s | migration-01.log | Clean 2872cd40 |
| Lineage recovery, audit, contracts, real encrypted service/restore | 41/41, 167.004s | recovery-01.log | Clean 2872cd40 |

Total: **283 passing tests** across these non-overlapping selected modules.
The 33 dependency tests include concurrent invalidation/commit/revalidation,
process crash/restart, file SQLite backup/restore, same-transaction use, bounded
traversal, corruption, role impacts and blocked capability boundaries.

Intermediate evidence is retained: targeted-01.log records an IndentationError
introduced while extending the new test file (no tests executed). That test
editing error was repaired before targeted-02.log (40/40). Final test assertions
and transient-result annotation were then verified in targeted-03.log (40/40).
No failed run is relabeled as successful or discarded.

Full backend is not repeated: unlike the original implementation, this repair
does not change migration/schema/recovery inventory or application wiring. The
selected suites cover the affected gate, callers' source state, transaction/race
boundaries and restore, while avoiding unrelated long-running offsite tests.
Old **656/656 belongs only to 26771ff6**, not to this repair. No frontend/build
claim is made. git diff --check passes; final closeout is documentation only.

## One independent read-only diff review

Reviewer `Boyle` / `01a0dc1c-2274-7a41-9603-a86260737b6a` inspected only this
remediation delta and its fixture/evidence boundaries after targeted convergence.
It read the supplied instructions and original/new logs, did not modify files,
run new tests, commit, push or access private data. It confirmed the reviewed
gate delta was unchanged when HEAD advanced to 2872cd40.

Result: **no actionable findings**. It confirmed the separation of temporary
resource/SQL refusal from durable invalidity, read-only Subject/source binding
before sync in the same transaction, and retention of legitimate quarantine and
direct obligations. It also confirmed real temporary Home `/turns` → A2 → A1
fixtures and actual SQLite interruption. Controlled owner, foreign Subject and
fault injection remain test-only; this is not production-owner acceptance.
The reviewer did not independently execute 40/40; that evidence is the main
agent's run. Related regressions above were performed by the main agent.

DI-R1 and DI-R2 are locally reproduced and repaired, ready for final review.
The earlier independent P1/P2 findings and remediation remain in the original
independent-review record, unrewritten. Second-package approval is NOT granted
by this repair or by a clean diff review. First-package semantics remain frozen;
CauseReceipt and production activation remain out of scope.
