# F1-3B review status

## R1/R2 final-review follow-up (2026-09-25)

Status: **APPROVED FOR MERGE / production Active blocked**.

- Review input: user-supplied `F1-3B_终审补充材料_2026-09-25.zip`; only R1 and R2 were authorized.
- Verified starting branch: `agent/whole-mind-f1-3b-scoped-admission-20260925`, clean HEAD `bb0e12e11988da2cc13265624fba774328866170`.
- New implementation and tested HEAD: `7f6d0b8908705f623779dc0b969fc6f51fea9173`.
- The subsequent report-only commit changes this document, not the tested production code or tests.
- PR #31 is open on the verified construction branch. No main merge, production activation, new migration, model/provider integration, private-database access, VM/USB/B2 drill or next-stage feature occurred before final merge review. Stage 2D remains INCOMPLETE.

### Final read-only merge review (2026-09-25)

PR #31 was re-read from GitHub against base `4acbbe33570b96c9acd253b3a748ebd27160a0a4`. The branch is nine commits ahead and not behind; the cumulative diff is exactly 22 files. The tested code/test commit `7f6d0b8908705f623779dc0b969fc6f51fea9173` differs from the pre-closeout PR head only by one documentation-only commit changing this review-status file. The PR is mergeable and had no review comments or commit status contexts. The previously identified R1/R2 findings are closed; no new blocker/high/medium finding was found. Approval is for merge of F1-3B only. Production Active remains blocked and F1-4 remains unstarted.

### R1 response: isolate candidate decoding without inventing authority

The supplied review correctly identified a coverage gap. In the supported existing Windows Python 3.12.14 environment, six new tests failed before the fix with uncaught `ValueError` at page construction. These tests used fully migrated disposable databases with CHECK and foreign-key enforcement enabled, not the package's minimal-schema isolated probe. The failure also propagated through actual Active lifespan and ASGI request paths. The original 579-test result remains valid historical evidence; it did not cover this branch.

The scan cursor now carries only an ephemeral SQLite row position. It is not an AdmissionObligationId, durable checkpoint, accepted occurrence or authority token. Candidate selection does not decode canonical UUID/time fields. Each still-prepared row is loaded and passed through the unchanged strict `_obligation_from_row` decoder inside the per-item error boundary. Unreadable candidates appear separately in `decode_failed` with their scan position, never as invented canonical IDs or successful settlements. Normal decoded failures retain their typed ID in `failed`. Diagnostics contain the scan position, not bad row content.

Recovery never rewrites, deletes, guesses replacements for or settles the damaged row. Existing canonical validation, current fence, matching Home acceptance proof and atomic A1/A2 settlement still control every valid item. A row settled by another worker is no longer a prepared candidate. Keyset continuation advances by the last scanned row position even when that row is unreadable, and the repository rejects recovery page limits above 100. End-of-sweep reset and later-sweep retries remain unchanged.

This is local process recovery, not a persisted cursor contract across restore/compaction or arbitrary database repair. Whole-page SQL failures and invalid engine scan positions still propagate as global errors to the existing fail-closed recovery boundary. The new fault-injection test verifies query failure is not reported as an empty/successful page.

Eight new regressions cover malformed length-valid UUIDs, fractional stored timestamps without coercion, each corruption at the 100-item page boundary with a valid bound item on the next page, real Active startup and request isolation, replay without provider re-execution, retrying a transient failure on a later sweep despite a bad candidate, and propagation of global page-query failure. Tests assert damaged rows remain unchanged and prepared, valid evidence appears once, and provider counts do not increase for recovery/replay.

### R2 response: clarify the existing Off-mode section only

Nine lines were added to the existing F1-3B carve-out in [F0 flags/entry gates](F0_FLAGS_ENTRY_GATES.md). Off is an engineering mode for development/testing, maintenance, fault isolation or rollback, not periodic shutdown during normal life together. Accepted/enabled capabilities normally retain their normal configuration after Move-in; same-mode restart uses recovery rather than disablement. No everyday Mind-off button or global switch is added, and independent capability/ingress gates do not require unimplemented, unaccepted or unneeded capabilities to be Active. The previously approved revocation carve-out and production blocking rule are unchanged.

### New execution evidence (not recycled from the previous package)

- Red stage: six new tests, six errors matching the reported page-construction `ValueError`; `outputs/r1-red.log`.
- First focused stage: 107 tests passed; `outputs/r1-r2-focused.log`.
- Final focused A1/A2/identity/gates/entry/turn/migration group: **276 passed**, 26.414 seconds; `outputs/r1-r2-targeted-final.log`.
- Final full offline backend regression at clean **7f6d0b8**: **587 tests passed, 0 failures/errors, 0 skipped; OK; exit 0; 2484.800 seconds**. Log: `outputs/r1-r2-backend-7f6d0b8.log`.
- Current-HEAD frontend regression: **130 passed, 0 failed, 0 skipped**; `outputs/r1-r2-frontend.log`. Vite build passed with **52 modules**; `outputs/r1-r2-build.log`.
- Existing supported interpreter and all 11 locked dependency wheels/installed members reverified; no install, downgrade or replacement. Python compileall and `git diff --check` passed.
- Only one new final full backend run was launched, after the focused tests and independent review passed. Old logs and `F1-3B-final-review.zip` remain untouched snapshots of the earlier delivery.

Commands use the unchanged environment/interpreter defined in the historical record below. From `backend`:

```powershell
& $f13bPython -B -m unittest -v test_whole_mind_accepted_occurrence test_admission_disablement test_whole_mind_durable_activation test_whole_mind_runtime_gate test_whole_mind_ingress test_turn_api test_database_readiness test_database_migrations test_evidence_admission_identity test_evidence_admission_epoch test_evidence_admission_obligation test_evidence_admission_reconciliation test_evidence_admission_crash_recovery test_evidence_admission_migration test_raw_evidence_identity test_raw_evidence_repository test_raw_evidence_fingerprint test_raw_evidence_validity test_raw_evidence_migration test_subject_identity
..\outputs\REPRODUCE.ps1 -Step backend
..\outputs\REPRODUCE.ps1 -Step compile
```

From checkout root: `node --test tests/*.test.js`, `.\node_modules\.bin\vite.cmd build`, `git diff --check bb0e12e HEAD`.

### Independent review and exact changed files

A separate ephemeral read-only reviewer inspected actual `7f6d0b8` versus `bb0e12e` and surrounding source/tests/callers. It reported no actionable R1/R2 findings; this is **not approval**. Observed runtime: Codex CLI 0.155.0-alpha.16.4, model gpt-5.6-luna. It did not run the full suite or treat old logs as current verification. Prompt, final conclusion and process record: `outputs/r1-r2-review-request.txt`, `outputs/r1-r2-independent-review.txt`, `outputs/r1-r2-independent-review-process.log`.

Changes relative to the reviewed starting HEAD:

1. `backend/app/whole_mind/evidence_admission.py` — ephemeral scan cursor, no canonical identity weakening.
2. `backend/app/whole_mind/evidence_admission_repository.py` — bounded scan and strict per-candidate loading.
3. `backend/app/whole_mind/accepted_occurrence_admission.py` — isolate decode failures and preserve continuation.
4. `backend/tests/test_whole_mind_accepted_occurrence.py` — eight targeted regressions and disposable-DB helpers.
5. `docs/whole-mind/F0_FLAGS_ENTRY_GATES.md` — R2 usage paragraph only.
6. `docs/whole-mind/F1_3B_REVIEW_STATUS.md` — this follow-up evidence record.

Reviewable local repair diff: `outputs/F1-3B-R1-R2.patch` (`git diff bb0e12e HEAD --binary --full-index`). No migrations, normal startup/route wiring, durable/runtime gates, frontend files or dependency pins changed in this follow-up. Production Active remains blocked; no human approval, arbitrary-database-repair guarantee, cross-platform acceptance or next-stage readiness is claimed.

---

## Historical continuation record through bb0e12e (retained, not current R1/R2 evidence)

Status: **WIP / NOT APPROVED / production Active blocked**
Continuation date: 2026-09-25
Branch: `agent/whole-mind-f1-3b-scoped-admission-20260925`
Continuation base: `1e0862560b8a696c7b8e848e777ffa99bd44924f`
Tested code/test HEAD: `788b0e099e96dc8d329b65ac31e743f0838bb0b3` (production code identical to `2c9fb22e6922518a6050e6883e8041050f3d3373`)
Verified remote main: `4acbbe33570b96c9acd253b3a748ebd27160a0a4`

This is a continuation evidence record, not branch approval, a production activation procedure, or a new general authority contract. The final documentation-only commit does not change the tested code. No push, PR, merge, production Active, private-database access, real Home model/provider call or real B2 drill was performed. Stage 2D remains INCOMPLETE; D-1C remains deferred to Move-in Gate.

## Actual checkout and preserved boundaries

The initial workspace was on `agent/memory-recovery-docs-20260822` at `facb2896180f9dad7a6348245899e5624471070a`, with pre-existing untracked review/document/spike work. It was not reset, cleaned, stashed or switched. The verified existing `github` remote points to `Mori0112/mori-silas-home`; only the named construction branch was explicitly fetched. Work continued in the isolated `.worktrees/f1-3b` checkout. Remote branch verification still returned the continuation base; main was not modified.

The original production safety fix remains intact: normal configuration `ready` resolves to `blocked / acceptance_pending_effective_blocked`. READY in disposable integration fixtures is synthetic and injected through the existing app factory, not an operator procedure. F1-2 configuration fingerprints remain deterministic. Frozen migrations 0001–0006, runtime/durable gate implementations, dependency pins and frontend sources are unchanged.

## Findings repaired

| Finding | Repair and evidence boundary |
| --- | --- |
| Configuration hash reused as episode identity | Separate UUID epoch identity; restart of the same valid episode reuses it. Startup Off/Shadow/Blocked appends immutable disablement of existing epochs. Returning Active gets an independent epoch. Tests cover transitions, same-episode restart, process death before/after revocation commit and concurrent activation. |
| Prepared Active request could be accepted in Off then promoted | New A2-owned immutable obligation-to-Home-turn binding is committed in the same immediate transaction as fenced new Home begin. Settlement/recovery requires this acceptance proof. A replay or reply retry cannot mint it. Tests include a still-running old Off instance overlapping the new Active instance. |
| Home replay skipped settlement | Matching create/retry replay reconciles admission without executing the provider again or duplicating Home messages/Evidence. Completed/pending Home state remains authoritative when admission fails. |
| Fence checked only after Home begin | Check before Home acceptance and binding inside the same transaction; check again during atomic settlement. App continuation remains pinned to its original epoch and cannot acquire a successor's authority. |
| First-page recovery starvation / item failure abort | Bounded keyset pagination on `(created_at_ms, id)`, at most 100 candidates per startup/request, with per-item failure isolation. No daemon or unbounded startup scan. |
| Failed recovery items never retried after cursor advanced | Independent review found this medium issue in the first fix. A failing regression preceded repair. End-of-sweep resets the cursor for a later Active ingress; failed items retry on later sweeps while later items remain reachable. A per-app nonblocking lock prevents concurrent cursor regression. |
| Conflict/scope/failure semantics | Request payload conflicts retain HTTP 409 classification; authority failures fail closed. Submit, reply retry, regenerate and non-default sessions are separately exercised. Provider failure does not erase accepted Mori input. Admission is not a Subjective Scene read receipt. |

### Explicitly authorized minimal contract carve-out

The user explicitly authorized the 2026-09-25 carve-out in [F0 flags/entry gates](F0_FLAGS_ENTRY_GATES.md): only at the startup boundary entering Off/Shadow/Blocked, invalidate already-existing admission epochs using control-plane metadata. The operation cannot create epochs/obligations, read/admit new Raw Evidence, run subjective processing, or produce Memory/Appraisal/Emotion/Desire/Decision/Action. It grants no general disabled-mode Mind read/write capability. Failed revocation prevents that startup from accepting requests as disabled. A SQLite authorizer test verifies the revocation path only accesses the control plane.

Migration 0007 owns immutable disablement records; 0008 owns immutable Home acceptance bindings. Both are A2 operational authority, not subjective content or a new Evidence identity. Existing 0006 databases upgrade additively; old migrations are untouched. Missing acceptance proof on an unsettled legacy draft obligation remains unresolved, not permission for historical backfill. Already-settled historical replay remains replay-only.

## Verification environment

Reused existing supported Python 3.12.14, FastAPI 0.139.2, Pydantic 2.13.4 and Uvicorn 0.51.0. Existing recovery dependencies include cryptography 50.0.1 and b2sdk 2.12.0. All 11 existing Windows dependency wheels were checked against repository lock SHA-256 values, and installed files were compared with their wheel members. Existing age 1.3.2 was checked through repository verification (archive SHA-256 `f48d8f8f9ebe903ab5027ed067652f2cc1db94bc206976430133b905dcd8e8c7`, executable `2821a4ed191da07372acd302e5f6feae7a7985e285e1417765ebe74025af45f0`). No backend reinstall or dependency weakening occurred.

Frontend runtime: Node 24.19.0, pnpm 11.19.0, locked Vite 8.1.4. The `pnpm install --offline --frozen-lockfile` attempt missed cached Vite and failed; the subsequent `pnpm run test:frontend` wrapper unexpectedly installed 19 locked packages over the network before running tests. This was disclosed; it is not described as an offline dependency installation. Package/lock files remain unchanged. Generated node_modules/dist and a task-created parent-workspace `.pnpm-store/v11` cache remain local; no existing user files were removed.

### Exact reproducible commands

PowerShell, from this construction checkout's `backend` directory:

```powershell
$f13bPython = 'C:\Users\颂燃\.codex\visualizations\2026\09\09\01a0865b-f7e9-73f0-8f8c-d718814a73e8\f1-1-subject-identity\backend\.venv\Scripts\python.exe'
$env:F13B_DEPENDENCY_SITE = 'C:\Users\颂燃\.codex\visualizations\2026\09\09\01a0865b-f7e9-73f0-8f8c-d718814a73e8\worktrees\stage-2d-d1b-i1\backend\data\i2-transport-review\site'
$env:PYTHONPATH = "$PWD;$PWD\tests;$env:F13B_DEPENDENCY_SITE"
$env:HOME_RECOVERY_AGE_DIR = 'C:\Users\颂燃\.codex\visualizations\2026\09\09\01a0865b-f7e9-73f0-8f8c-d718814a73e8\tools\age-v1.3.2\extracted\age'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONIOENCODING = 'utf-8'
& $f13bPython -B ../outputs/verify_environment.py
& $f13bPython -B -m unittest test_whole_mind_accepted_occurrence test_admission_disablement test_turn_api
& $f13bPython -B -m unittest discover -s tests -v
& $f13bPython -X pycache_prefix=../outputs/pycache-final -m compileall -q app tests
```

The checked local `outputs/REPRODUCE.ps1` implements environment/backend/compile commands. Full regression runs against clean code/test HEAD 788b0e0 because existing recovery tests require exact committed source. From construction checkout root:

```powershell
node --test tests/*.test.js
.\node_modules\.bin\vite.cmd build
git diff --check 1e086256 HEAD
git diff 1e086256 HEAD --binary --output=outputs/F1-3B-fix.patch
```

### Executed results

- Final complete offline backend regression at clean HEAD **788b0e0**: **579 tests, 0 errors/failures, 0 skipped; OK; exit 0; 1980.471 seconds**.

- Admission/disablement/turn group after the production-code fix: 55 passed.
- Readiness/migrations/admission/disablement/turn group after the final test-fixture fix: 92 passed (`-m unittest test_database_readiness test_database_migrations test_whole_mind_accepted_occurrence test_admission_disablement test_turn_api`).
- The complete run on 2c9fb22 executed 579 tests in 1982.236 seconds with one error: an old unknown-migration fixture hardcoded version 7, now known. It failed during fixture insertion, before the intended startup assertion. 788b0e0 changes only this fixture to insert `MAX(version) + 1`, retaining the rejection assertion. This full run is **not a pass**; its log is `outputs/backend-2c9fb22.log`.
- Earlier targeted A1/A2/Home run: 174 passed; additional earlier focused runs are supplementary, not substitutes for the final full regression.
- Frontend: 130 passed, 0 failed, 0 skipped. Build passed, 52 modules.
- Python compileall and whitespace diff checks passed.
- Two earlier full-suite runs were deliberately stopped after new defects were found and superseded. `outputs/backend-full.log` and `outputs/backend-full-final.log` are interrupted runs, **not passes**.
- Final full log: `outputs/backend-788b0e0.log`; frontend/build: `outputs/frontend-final.log`, `outputs/build-final.log`; earlier targeted log: `outputs/focused-final.log`. These are local ignored artifacts, not committed production evidence.

## Independent read-only review

A separate ephemeral Codex CLI reviewer (0.147.0, model **gpt-5.6-luna**) reviewed the first coherent fix at 36e1e64 against 1e086256 in read-only mode. It found one medium recovery-cursor retry issue. After the regression and fix in 2c9fb22, it reviewed that delta and surrounding authority paths, confirmed the finding closed, and reported no further actionable findings. It did not rerun the full suite or approve the branch. A final separate narrow read-only review of 788b0e0 versus 2c9fb22 confirmed that the dynamic unknown-migration fixture reaches the real missing-migration validation and does not weaken the test; no actionable findings were reported. Its result is `outputs/independent-review-readiness.txt`.

Local review artifacts: `outputs/independent-review-r1.txt`, `outputs/independent-review-final.txt`, corresponding process logs and `outputs/review-request.txt`. An initial reviewer transport attempt failed and was retried; it is not counted as review evidence. This is independent agent review, not formal human approval.

## Changed files relative to 1e086256

- `backend/app/api/routes.py` — pinned admission context, atomic acceptance hook, bounded retrying recovery, 409/503 handling.
- `backend/app/main.py` — startup revocation/activation and bounded recovery.
- `backend/app/turn_service.py` — pre-begin/acceptance transaction hooks and replay settlement.
- `backend/app/whole_mind/accepted_occurrence_admission.py` — independent epochs, replay, receipt enforcement, atomic settlement, keyset recovery.
- `backend/app/whole_mind/evidence_admission.py` — conflict type and typed prepared-obligation cursor.
- `backend/app/whole_mind/evidence_admission_repository.py` — revocation/receipt persistence, fences, recovery audit and paging.
- `backend/app/db/migrations/0007_admission_epoch_disablement.sql`.
- `backend/app/db/migrations/0008_admission_home_acceptance.sql`.
- `backend/tests/test_admission_disablement.py`.
- `backend/tests/test_whole_mind_accepted_occurrence.py`.
- `backend/tests/test_database_migrations.py`.
- `backend/tests/test_database_readiness.py` — keep the unknown-version rejection fixture ahead of known migrations without weakening its assertion.
- `backend/tests/test_evidence_admission_migration.py`.
- `backend/tests/test_message_authority_migration.py`.
- `backend/tests/test_raw_evidence_migration.py`.
- `backend/tests/test_subject_identity.py`.
- `docs/whole-mind/F0_FLAGS_ENTRY_GATES.md`.
- `docs/whole-mind/F1_3B_REVIEW_STATUS.md` — this evidence update.

Local reviewable diff: `outputs/F1-3B-fix.patch`, or `git diff 1e086256 HEAD`. Local implementation commits: f88b680 (episodes/replay/recovery), 36e1e64 (exact Home acceptance), 2c9fb22 (retrying sweeps), 788b0e0 (unknown-version test fixture only). The following documentation-only commit records results; use `git rev-parse HEAD` for its final identity.

## Remaining limitations / stop boundary

- Production durable Active remains blocked. Synthetic READY tests are not deployment acceptance or Move-in Gate evidence.
- No real provider, private database, real B2 service/5GB disaster exercise, VM or second USB was used. The repository's existing offline recovery/fault tests use disposable artifacts and instrumented substitutes; running them does not reopen Stage 2D.
- Recovery is bounded and demand-driven, not a new background service. Unresolved failures need later Active ingress/startup to be retried. Legacy prepared obligations without acceptance proof are intentionally not retroactively admitted.
- Windows supported-environment evidence only; no cross-platform acceptance claimed.
- Scene/read receipts, draft/edit locking, typing grace, interrupt UX, real model integration, background life, F1-4 and frontend redesign remain outside this branch.
- Stop at reviewable local state: **NOT APPROVED**, no push/PR/merge/next-stage work.

## Historical evidence, not the current acceptance result

Before continuation, the review target was e620111, and 1e086256 preserved the production blocking correction. Only nine isolated standard-library durable-gate tests on Python 3.13.5 and AST parsing had run. That earlier record did not exercise Home/ASGI/SQLite or prove admission completion. The five original open findings are addressed above; the current supported-environment tests and independent review supersede the earlier “not run” statements without retroactively upgrading those nine tests to full acceptance.
