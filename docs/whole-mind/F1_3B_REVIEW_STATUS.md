# F1-3B review status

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
