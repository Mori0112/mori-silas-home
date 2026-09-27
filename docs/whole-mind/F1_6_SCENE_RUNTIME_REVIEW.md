# F1-6 Scene Runtime — implementation / review record

2026-09-27. **NOT APPROVED / 本地实现待终审**. F1-5 COMPLETE (PR #35); production durable Active blocked; Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate; F1-7 NOT STARTED.

## Authority, baseline, organization

Approved package: `F1-6_施工任务包_2026-09-27.zip`, two Markdown instructions/approved plan read. Plan hash supplied by approval: `fc2ed09220c642e650f8c83dce0bbd3267049fb7f8be836a3fbc8b4f6f407ab5`. Remote main verified before work at `7e3fb938390e341cd52008198b61016487b33d71`. Branch `agent/whole-mind-f1-6-scene-runtime-20260927`, separate `.worktrees/f1-6-scene-runtime`. Existing worktrees/material untouched. No push/PR/merge/production changes authorized.

One package, internally (1) owner/lease/recovery/Home delegation, then (2) sealed inputs/actual API/Budget/Dependency acceptance and restore. Focused tests were run during implementation, not after building every component. No new service, scheduler, background queue, Scene tree, Context ranking, domain state, Subjective Commit or Action/Outbox.

KEEP: six F0 contracts unchanged; distinct identities; sole active Subject author; current authority in accepting transactions; original inputs/chain; unknown debit and historical occurrence retention. SIMPLIFY: three Scene tables (append events, verified head, immutable input), attempts in event history; Home-owned protocol marker, no message copy as new Evidence. CHANGE: only explicitly injected controlled Active path replaces live session context and fixed Home TTL with sealed batch and joint lease. CONFLICT: no F0 relaxation. Durable Scene/control records count as canonical writes under §13.2; recovery is continuation, not clean restart. Non-chat remains controlled composition without a production revocation/scheduling claim.

## State / transaction boundaries

| Boundary | Accepted state / authority |
|---|---|
| Home begin | `scene-v1` delegation atomically with turn/messages/A2 Home acceptance; legacy Home cannot complete/fail/retry/cancel it without composed guard. Waiting is not read or claimed, consumes no budget. |
| Scene claim | trusted entry/key/work/Subject/config/capability; deterministic Scene UUID, independent Attempt UUID per monotonic fence; unique active Subject includes preparing. Busy returns recoverable Home failure, preserves accepted messages, no automatic queue. |
| preparation | preparing claim already supervised; original Budget `home-turn-v1 / home-turn:<id>` admission. No dispatch before seal. |
| seal/read admission | exact Home batch (1–16 independent Evidence), version/body/order, real A2 refs; dependency capture and immutable snapshot in one transaction; optional history explicitly not installed. |
| reserve/handoff | Budget owner transaction, live Scene/Home/epoch checks plus recursive pinned dependency checks on the same connection; source scope preflight precedes synchronization. Normal dependency denial commits restrictions but not spend/target effect. |
| provider | exact measured FrozenRequest, including Scene/Attempt/fence/snapshot/config refs. No SQLite transaction while calling the controlled adapter. |
| reply | Home complete and Scene finish/release same transaction; stale author cannot write. Credible usage settlement stays independent of current Scene permission. |
| retry | Home retry and Scene replacement claim share accepting transaction; same stable work/chain/snapshot, new attempt/fence. Unknown/result_missing requires explicit retry of the sole approved controlled-provider contract; old permit never resent. |
| cancel/expire | cancellation and handoff linearize at SQLite write transactions. Release/suspend is not refund. Dead holder cannot renew; finite lease/new deployment epoch allows legal continuation. |
| recovery | named actual Scene/Home/A2/Evidence/Budget readback, not checkpoint absence. Bounded startup/request pages never call provider. Missing required future owner reader => blocked. Completed Home readback can close lagging lifecycle without regenerating. |

S1 process fixture exits after Home acceptance, A2 settlement, claim, seal, reservation, handoff, return, before reply and after completed transaction. Legacy direct owner paths and mode downgrade cannot execute delegated turns. S2 starts heartbeat from preparing claim, includes material preparation and external call, advances Scene/Home deadlines together with an independent SQLite connection, stops/joins helper on completion/failure. Ordinary Off protocol unchanged; Off/Shadow/blocked don't scan Scene.

## Bounded formats and trust premises

- `home-scene-v1`: canonical UTF-8 JSON, typed UUID Scene/Attempt distinct from Subject/Home. Immutable parentless stable entry/key/work/config/capability bindings; no caller-selected authority.
- Defaults: 60s lease, 5s heartbeat; supported lease 10–300000ms, heartbeat <= lease/3. Trusted wall time plus monotonic discontinuity detection in actual supervisor; durable last accepted Scene time rejects rollback. Clock is trusted injection, not HTTP input. A clock anomaly fails the operation; no indefinite lease extension.
- Inputs <=16, captured message JSON <=1MiB, dependency manifest uses existing v1/limits. Event <=2MiB+128KiB; current head <=64KiB; checkpoint <=32KiB / 32 refs, structured next step only. Checkpoint records no psychological fact or hidden reasoning.
- Foreground page <=64 Scene-managed Home entries, indexed key cursor; full audit streams all events via scratch SQLite and checks historical Subject uniqueness. Page is not total history limit.
- Foreground effect lookup and acceptance share 129 attempts (128 prior); attempt overflow refuses local continuation, retains history/unknown, permits unrelated work after release. Does not raise F1-5 limits or permanently invalidate Scene/source/cause. Non-chat uses typed attempt IDs and the same budget cancellation state/CAS core, not fake Home attempts.
- Normal restart advances existing Budget execution epoch. Trusted same-store assertion and target-bound official restore receipt are inherited from F1-5; restored databases remain quarantined without continuity evidence. Arbitrary out-of-band rollback with erased receipt is not detectable by SQLite alone. No normal-start daily Mori unlock introduced.
- Only `controlled-provider-v1` is accepted; it has no domain/Action writer. Those named readers are not_applicable only for this scope. Explicit requests needing such readers fail closed when missing/unsupported/incomplete; production F1-7/F1-8 require real entry-to-sink testing later.
- Optional history/context, typing/grace/read UI, batching across submits, draft access, automatic next turn and cancellation/regeneration UX are not implemented. Read admission never adds/backfills Evidence or undoes historical read on failure. Controlled unsupported session/regenerate is rejected; no protected fallback to old generate.

## Migration and recovery

0013 only; 0001–0012 original bytes/checksums retained. New SQL fixed LF. Home delegation and Scene event/head/input/attempt inventory extend private manifest/recovery-set v5→v6 explicitly; envelope stays v1. Old v5 must use its pinned old runtime for restore, followed by explicit forward upgrade and existing restore admission; new runtime does not silently parse old inventory or automatically migrate. Immutable constraints cover UPDATE/DELETE/REPLACE and hidden keys; owner audit replays history independently, compares projections and actual sink associations. Audit/settlement do not consume live spend quota.

## Development evidence (not final frozen-commit evidence)

All tests use existing supported Python 3.12.14 / SQLite 3.53.1 / FastAPI 0.139.2 and pinned age 1.3.2, disposable fully migrated Home only. No dependency installs, real provider, private DB or key access. Raw commands/runtime versions/status retained in `outputs/*.log` (not Git).

- scene-targeted-01: 6 passed; scene-dispatch-01: 40 passed (included duplicate discovered budget fixture; not 40 unique Scene tests).
- scene-dispatch-02: 11 Scene tests passed, requested nonexistent `tests.test_budget_retry_recovery` caused loader failure; preserved verbatim, corrected actual module `test_budget_retry_gap_review`.
- scene-related-03: 44 passed including migration/Budget/BUD-R1.
- scene-process-01: process recovery succeeded, fixture incorrectly assumed `home:1` with live clock; two assertions errored. Fixed test to inspect actual window projections; no budget/runtime change to match fixture.
- scene-boundary-01: 9 passed including nine process exit subcases and competing processes.
- scene-focused-04: 28 passed, including actual A2 readback and atomic Home/Scene retry.
- scene-protocol-05: 17 passed including non-chat, late settlement after epoch revocation, max attempt/readback and checkpoint protocol.

These are development working-tree runs based on the baseline, not falsely attributed to a clean final implementation commit. Frozen-commit targeted/restore evidence, independent pre-review findings/remediation and one necessary full backend run will be appended below. Frontend unchanged; no frontend suite planned. Do not treat this intermediate record as final acceptance.
