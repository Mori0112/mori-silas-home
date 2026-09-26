# F1-4 CauseReceipt — construction and review record

Status: CauseReceipt and CR-R1 final review **APPROVED for merge closeout**;
the third-package PR is pending merge. Source Lineage and Dependency Integrity
are complete and merged (PR #32 / #33). This PR merge completes F1-4 as a whole.
Production durable Active remains blocked; Stage 2D INCOMPLETE; D-1C deferred to
Move-in Gate; F1-5 has not started.

## Baseline and short challenge survey

Remote main verified at `7286a9b912a315f5272f6a1dc99d36a28d63e43f` before work.
Independent branch `agent/whole-mind-f1-4-cause-receipt-20260926`, worktree
`.worktrees/f1-4-cause-receipt`; existing worktrees and uncommitted files preserved.
Read PROJECT_STATUS, ROADMAP, six F0 contracts, first-package/R1 and dependency
implementation/DI-R1/R2 records, actual source/A1/A2/3B, dependency and recovery
paths. Historical NOT APPROVED text is evidence for its own revision, not a
reversal of the verified merge approvals. No reconstruction of old A–E planning.

- KEEP: existing actual-input manifests and direct edges, typed pins and five
  roles, same-transaction acceptance, source-sync savepoint, read-only identity
  checks before synchronization, transient resource refusal without poisoning,
  immutable history and strict independent recovery readback.
- SIMPLIFY: no candidate queue, second dependency engine, transitive graph,
  cryptographic signing, background propagation or new production ingress.
  The real input manifest is the inheritance binding; a receipt records its
  deduplicated admitted Evidence roots, not a second copy of intermediate edges.
- CONFLICT: none. A narrow optional cause-use requirement on trusted dependency
  owners allows the final gate to verify a receipt in its own transaction.
  Ordinary dependency operations remain ordinary. Shared traversal counters
  cover read-only preflight, current checks, cause checks and final owner use.

## Implementation choices and acceptance limits

Only existing Home-admitted Mori text/link Evidence can terminate a verified
root path. A proposed receipt names an existing canonical owner version and its
exact input-manifest digest; the server-authorized proposal cannot supply its
own root list. Even a single newly admitted Evidence candidate uses that exact
owner adoption manifest. Receipt identity, request identity, authorization event,
owner version and source occurrence identity remain distinct. Reissues require
explicit prior-receipt lineage within a stable owner/object/purpose scope.

Cause Admission owns only receipts and revocations. Trusted local request ports
authorize exact requests; only the admission service writes receipts. No such
request adapter or psychological owner is installed in production. Outcome and
Review roots are unsupported and fail closed, pending their actual owner and
lineage contracts. A receipt does not count support, certify content, recognize
real-world identity, or write a domain conclusion. It preserves the boundary
for a future authorized semantic Review without implementing that Review.

Scoped receipt revocation and stable root/scope restrictions are distinct.
Revocation is append-only and does not remove a happened occurrence. Explicit
new authorization may re-admit after receipt-only revocation with prior lineage;
it cannot evade a live root/scope restriction. New legitimate owner versions
using B and explicitly excluding restricted A inherit only their actual inputs.

New forward migration 0011 is fixed LF from creation; 0001–0010 stay unchanged.
Recovery manifest/set advance v3 → v4 for the new closed authority inventory.
Old v1/v2/v3 packages require their pinned old runtime, then an explicit forward
migration; startup never upgrades and recovery never activates an owner.

## Verification plan

Reuse the existing supported Python 3.12.14 / SQLite 3.53.1 environment, fixed
dependencies and age tool. Develop with targeted real SQLite/authority/race/
crash tests, then one read-only reviewer and targeted remediation. Because the
new migration and closed recovery format affect new databases and restore,
run one complete backend regression after convergence while code is frozen.
No unrelated frontend rebuild, network installation, private data or real model.

Results below and the explicit review ZIP retain the implementation, failures,
review and remediation evidence. Fixture-only consumers imply neither production
acceptance nor overall F1-4 completion.

## Implemented shape and trusted interfaces

- `cause_receipt.py`: closed canonical request/revocation encodings, distinct
  receipt identity, target/Subject/purpose scope and state-version use requirement.
- `cause_admission.py`: independently resolved exact-operation approvals, bounded
  read-only preflight followed by current-source checks and immutable issuance
  inside one short transaction; no caller-provided root projection.
- `cause_repository.py`: strict manifest/root/history binding and owner readback.
  Root identity is the admitted Evidence occurrence, not its text, receipt or
  request UUID. Diamond paths deduplicate; equal-text occurrences stay distinct.
- Optional `cause_requirement(operation, pin)` on trusted dependency owners:
  only declaring operations compose `CauseReceiptGate`; its prepare/final checks
  and owner acceptance run within the existing `BEGIN IMMEDIATE`. No transportable
  allowed token and no nested final-gate transaction. The request adapter and
  target owner remain separate trusted ports; neither is supplied by request JSON.
- Two immutable WITHOUT ROWID tables: receipts and append-only revocations.
  Receipt-only restriction does not globally invalidate a root. Root/scope and
  root-global restrictions key the stable root, not a replaceable receipt/version.
  The schema guards all unique-key REPLACE paths, UPDATE/DELETE and hidden rowid.
- Recovery inventory v4 adds exactly two durable authority classes. Historical
  readback never grants current authority, synchronizes sources, or reissues a
  receipt. Unknown future domain owners remain unusable in the live gate.

Online limits remain the dependency gate's existing finite profile: default
64 nodes / 256 edges / depth 16 / 4096 work, configurable only within the existing
hard ceilings 128 / 512 / 32 / 8192. A cause composition shares the same counters
across preflight, current traversal, purpose checks, SQL and final owner use.
Historical readback uses the fixed hard ceiling so a supported larger live
profile is not made unrecoverable by a smaller recovery default. This is not F1-5.

## Independent pre-review and local remediation

One authorized read-only agent (Boole) reviewed candidate
`776e577966a5471b6e8e1f3a2abe19279c67ae43`; it changed no files. It ran 10 selected
tests and an independent disposable-data reproduction, but not a full suite or
encrypted restore. Original request/conclusion are preserved in the review ZIP.

One verified **P2**: receipts accepted with a supported depth above 16 could fail
historical readback/recovery because that path constructed default gate limits.
No other verified finding was reported. This record does not erase the finding.

- Red-test commit `3093a57ee0c30c96c91299c37fc5601e2cd810e4`: both focused tests fail
  as expected, one at owner readback and one at backup's actual recovery audit.
  Original `cause-review-P2-red.log` retained.
- Minimal fix `a2d2cc6717074eb54061dea39fb06a24d0506726`: only historical readback
  receives the existing hard-ceiling profile. Runtime defaults/authority do not
  change. Regression includes 17/32-level admission/use/readback and max-depth
  encrypted restore. The 41-test focused run passes on that clean commit.
- Main-agent localized diff review: one repository change plus the two test
  changes; no source-lineage, SQL, F0, activation or psychological semantics change.
  No second broad review cycle; no open verified finding after this remediation.

## Test evidence and retained development failures

Supported environment: Python 3.12.14 / SQLite 3.53.1, existing fixed dependency
site and pinned age 1.3.2. No dependency installation or lock-file change.
`run-cause-tests.ps1` in the ZIP records exact interpreter paths, environment,
suite command, HEAD, dirty status, UTC timestamps and exit status in each log.

| Evidence | Tested state | Result |
| --- | --- | --- |
| cause-targeted-01 | precommit development tree | 16 passed |
| cause-targeted-02 | precommit development tree | 83 run; 4 failures + 1 error |
| cause-targeted-03 | precommit development tree | 114 run; 1 failure + 1 error |
| cause-targeted-04 | precommit development tree | 46 passed |
| cause-candidate-regression | 776e5779 | 225 passed |
| cause-recovery-01 | 776e5779 | 19 passed, including actual encrypted restore |
| cause-review-P2-red | 3093a57e | 2 expected errors; finding reproduced |
| cause-review-P2-green | a2d2cc67 | 41 passed |
| cause-backend-final | a2d2cc67 | 693 passed; 1435.703 seconds; exit 0 |

Development failures were not runtime acceptance claims: the cycle fixture used
the wrong SQL column name, migration fixtures initially retained old inventory
assertions, and one invocation named a nonexistent source-lineage review module
(its R1 tests are in `test_source_lineage`). These were corrected; the original
logs remain intact. Precommit runs are not presented as exact final-commit tests.
Previous packages' 656/656 and 283 results are not this package's test evidence.

The complete backend run is justified by migration 0011 and the closed recovery
format change. It ran once after review remediation, with tracked files frozen.
No frontend build/tests, live B2/5GB/VM/USB drill, private database or model access.
Expected child-process failures printed by fault-injection tests remain in the
raw full log; the unittest summary/exit status determines the overall result.

Migration 0011 SHA256 is
`339b72fdf8c82ebd1d448328aec6154a6f38a3423b85f45c5d4bbf297394f17e`.
Actual SQLite migration registration and both `core.autocrlf=true/false` checkout
exports match these LF bytes. Frozen migrations 0001–0010 and F0 bodies have no
base-to-final changes; `git diff --check` passes.

## Handoff boundaries

Final branch/base/HEAD, cumulative changed files, stat, full patch, review-fix
patch and tested-to-final per-file delta live in the ZIP's independent metadata,
not a self-referential SHA inside this document. The exporter checks the full
patch against an isolated index at the exact baseline and compares the resulting
tree to final HEAD; ZIP member list, CRC and SHA256 contents are verified.

Only PROJECT_STATUS and this record may change after the tested implementation.
Existing worktrees and their original uncommitted files are preserved. No outputs,
logs, ZIP, private data, databases, credentials or dependencies are committed.

Third package is **pending final review / NOT APPROVED**, not merged or production
accepted. First two packages remain complete and merged. F1-4 overall is not yet
closed; production durable Active blocked; Stage 2D INCOMPLETE; D-1C deferred to
Move-in Gate. No push, PR, merge, production activation or F1-5 work occurred.

## CR-R1 final-review supplement — 2026-09-26

This section supersedes only the earlier “no open verified finding” handoff
assessment; it preserves the original P2 depth finding, fixes and test history.
CR-R1 was independently reported as P2/MEDIUM with real Home reachability not
yet established. It is now **confirmed on real temporary Home data** and locally
remediated, pending final review / **NOT APPROVED**.

### Reachability and retained failure evidence

Incoming clean handoff: `00db045020cbcb5279e0db7e2fbf0af6d93df1b8`.
Supported Python 3.12.14 / SQLite 3.53.1 and the existing pinned age 1.3.2
environment were reused; no installation or private Home data was involved.

- The supplied real-Home 30-second probe reached 224 legal lineage rows with no
  failure; the 60-second withdrawal-only measurement reached 320 rows / 827
  work. Both are **inconclusive time-limited probes**, not exclusion evidence.
- A bounded 900-second / 1200-row probe used actual `/turns → A2 → A1`, two real
  occurrences, exact controlled source-change approvals, future-scoped semantic
  revisions, and existing Home recall/soft-delete APIs followed by A1 validity
  synchronization. No fabricated SQL lineage, source mock, disabled trigger,
  production adapter, or manually appended validity event.
- At 576 lineage rows this shape measured 3876 work; at 640 it measured 4307.
  With 640 legal revisions and three validity events on each source, an
  8192-profile ROOT revocation was accepted and persisted, but the unchanged
  default recovery audit failed with `sqlite3.OperationalError: interrupted`.
  The same database audited successfully as `(0, 1)` under a read-only
  maximum-profile control, with zero writes. Probe completed in 397.03 seconds.
  640 is a verified reproducing sample, not a claim of the global minimum.
- Test-only red commit `2bac3e719e5d23126ba6b70578b23ae1a60d603b` adds a real
  canonical Home fixture with an earlier issued receipt/manifest (TEMP owner
  only). Its measured root work was 4308. Five tests ran in 393.321 seconds:
  two passed; ROOT audit, ROOT_SCOPE audit and real encrypted backup's
  authoritative audit failed at the expected root-history traversal.
  The encrypted path failed before restore; this is not presented as a
  successful pre-fix restore.

Original probe logs, original red traceback log, and the earlier review ZIP are
retained unchanged. The new review ZIP includes this turn's probes and logs;
the supplied synthetic 4100-row probe was not used as real-Home proof.

### Minimal remediation and unchanged boundaries

Runtime/test commit: `c1a41aa5d6c9bcdb5c11bf42da821a531987f859`.
Only `cause_repository.py` changes runtime behavior: historical receipt readback
and ROOT/ROOT_SCOPE recovery audit now share one immutable existing supported
ceiling profile: nodes 128, edges 512, depth 32, work 8192. The receipt path
already used those limits; the root-revocation audit no longer silently falls
back to 4096. Work remains bounded, including SQLite progress-handler work.

Normal live defaults remain 64/256/16/4096. No admission/use authority, source
binding, root/scope revocation meaning, current-use eligibility, owner semantics
or history is rewritten. No source-lineage/dependency infrastructure changes,
SQL/migration changes, recovery-v4 format changes, F0 edits or production
activation. Recovery validation does not issue a receipt or grant current use.

### CR-R1 verification and delta review

| Evidence | Exact code/test commit | Result |
| --- | --- | --- |
| cr-r1-red.log | 2bac3e719e5d23126ba6b70578b23ae1a60d603b | 5 run, 2 passed, 3 expected errors; 393.321 seconds |
| cr-r1-green.log | c1a41aa5d6c9bcdb5c11bf42da821a531987f859 | 5/5 passed; 448.996 seconds; exit 0; measured work 4309 |
| cr-r1-regression.log | c1a41aa5d6c9bcdb5c11bf42da821a531987f859 | 158/158 passed; 142.047 seconds; exit 0 |

Both passing runs started on the same clean implementation commit. The work
counter varies slightly with SQLite statement progress accounting (4307 probe,
4308 red fixture, 4309 green fixture); all measurements are within the actual
4096–8192 mismatch interval. Neither success was synthesized or skipped.

The new tests cover both root kinds, read-only audit and close/reopen, retained
receipt/revocation history, scope/global restrictions and denial of authorized
use, insufficient/default work budgets without partial mutation or poisoned
recovery, disabled/default authority without SQL, and actual pinned-age
encrypted backup/restore containing both revocation kinds.

The 158-test related run covers existing CauseReceipt (including 17/32-level
receipt readback), dependency integrity/final-review regressions, source lineage,
recovery service/audit/contracts, runtime gates and durable activation.
Full backend 693/693 remains evidence for `a2d2cc67`, **not** CR-R1. No full
backend or frontend rerun: this patch changes one historical budget selection,
with no schema, format, contract or frontend change.

One independent read-only delta reviewer (Heisenberg,
`01a0dcce-1396-7ff3-95c4-2dd4944ff113`) reviewed incoming handoff through
`c1a41aa`: **no concrete findings**. It confirmed supported historical ceilings,
real Home reachability, restrictions/atomicity, unchanged live defaults and the
158-test evidence. No edits or extra test execution by the reviewer.

At its final read the costly five-test green run was still pending; that
limitation is preserved verbatim in the review result, not rewritten as an
independent witnessed pass. The main agent subsequently verified all five
passed (including actual encrypted restore), exit 0, on unchanged `c1a41aa`.
No second broad review or semantic changes followed. The reviewer notes that
work measurements are SQLite-runtime-specific, recovery remains bounded by
8192, and the encrypted fixture restores both root kinds together while
scope-sensitive behavior is checked separately.

Final HEAD may differ from the tested implementation only in PROJECT_STATUS and
this review record. The new ZIP contains incoming-handoff-to-final incremental
patch, original-main-to-final cumulative patch, exact git state, tests, failures,
review result, hash inventory and isolated-index cumulative-patch verification.
No database, key, dependency directory, private material or full workspace export.

CauseReceipt and CR-R1 are **APPROVED for merge closeout**, with the third-package
PR pending. First two packages are complete and merged; merging this PR will make
F1-4 overall COMPLETE. Production durable Active remains blocked; Stage 2D
INCOMPLETE; D-1C deferred to Move-in Gate; F1-5 has not started. At the time of
this reviewed branch state there has been no push, PR, merge, production
activation or F1-5 work.
