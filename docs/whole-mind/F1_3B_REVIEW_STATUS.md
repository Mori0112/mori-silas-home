# F1-3B review status

Status: WIP / NOT APPROVED / production Active blocked
Date: 2026-09-25
Review target: e620111aba057b9055c915e5615f1bda85e873bc
Main base: 4acbbe33570b96c9acd253b3a748ebd27160a0a4

This file records an interim code review, not a new normative contract or proof of F1-3B completion. F0 and the approved A1/A2 boundaries remain in force. Stage 2D remains INCOMPLETE; D-1C is deferred to Move-in Gate. No VM, second USB drive, additional remote recovery exercise, real provider integration, or production private-data activation is authorized by this patch.

## Bounded safety correction in this patch

The normal environment parser no longer converts `WHOLE_MIND_PRIVATE_DURABLE_ACTIVE_GATE=ready` into READY. It returns `blocked` with `acceptance_pending_effective_blocked`; a requested configuration is not an accepted capability or recovery proof. READY snapshots in disposable integration-test fixtures are explicitly synthetic and injected through the existing server-side application factory. They are not an operator activation procedure. A future production activation path still requires separate review and the applicable acceptance/recovery evidence; this patch does not implement it.

## Executed evidence and limitations

- The original `durable_activation.py` and `runtime_gate.py` were copied from the pinned GitHub revision and verified against Git blob hashes `5711b899140880c88d041ad520af13af2cc9254d` and `441ae13a66ebda878089292c397f17709b01a18e`.
- A standard-library-only diagnostic executed the original modules: `ready` produced READY without an acceptance record; Active -> Off -> Active reproduced the same configuration generation. Determinism is correct for configuration identity; using it as admission-episode identity is the concern.
- Nine tests from `test_whole_mind_durable_activation.py` passed on Python 3.13.5 using an isolated loader for the exact modified module. Minimal namespace packages were supplied solely to resolve its import. No Home app, ASGI route, SQLite admission chain, external service or private database was exercised. This is supplementary module-level evidence only.
- All three changed/new Python files passed AST parsing.
- The existing accepted-occurrence tests were changed to use synthetic READY fixtures, and one real-route negative test was added. These integration tests have NOT run in the supported project environment.
- Full regression and independent final review have NOT run. Engineering Bridge returned an MCP SSE 404; the chat container does not match the repository's pinned dependency environment. No packages were installed or dependency versions weakened to conceal this limitation.

## Open findings: do not merge as accepted

### 1. Admission-window identity and Off-interval recovery

`accepted_occurrence_admission.py` derives the epoch key solely from the combined deterministic configuration hash. No Off transition fences that epoch in this draft. The required database/route regression is: prepare an obligation while Active; stop before Home begin; accept the same request in Off; return to Active with identical configuration; run recovery. The Off-accepted occurrence must NOT become a newly admitted Mind occurrence. The hash reuse has been executed; the complete database scenario remains unexecuted and unrepaired. Do not fix F1-2 by randomizing its configuration hash. Distinguish admission episode, same-episode restart, stale continuation and historical settlement replay under A2.

### 2. Replayed Home result skips settlement

`TurnOrchestrator.create` and `retry` return immediately when `begin.started` is false. The draft's settlement callback only runs inside `_execute`. A matching prepared obligation can therefore remain unsettled when an existing Home occurrence is replayed; repeated HTTP replay is not a proven repair path. Reconcile admission without re-invoking the provider or inventing a new occurrence. Preserve pending/unknown and attempt isolation.

### 3. Continuation fence before Home acceptance

The draft prepares the obligation and then calls Home begin separately. The prepared continuation/fence check occurs during settlement, after Home has already accepted the batch. Exercise supersession/disable between prepare and begin; prove the accepted occurrence is attributed to the correct authority interval. Do not catch a stale fence as ordinary out-of-scope history or silently downgrade an authority failure to success.

### 4. Bounded recovery must make progress

`recover_matching_prepared(limit=100)` repeatedly selects the first page. Earlier unresolved or unrelated records can starve later recoverable work; one settlement exception also aborts the sweep. Keep recovery bounded, with an explicit progress/continuation strategy and per-item isolation where safe. Do not introduce an unbounded startup scan or a new daemon merely to hide the gap.

### 5. Preserve scope and failure semantics

Verify request-hash conflicts retain the proper conflict classification instead of becoming an undifferentiated 503; accepted Mori messages must remain distinguishable from provider failure. Test submit/retry/regenerate scope consistently. Do not claim that evidence admission is the future Subjective Scene's read receipt: F1-3B has not implemented Scene, typing grace, read-batch UI, or the recent product decisions about editing/interrupting.

## Next execution boundary

Use the existing supported local Codex/Python environment. Read the actual branch, F0, A1/A2 and this review; add failing route/database cases first, repair the smallest coherent F1-3B scope, then run targeted and required regressions. Keep production Active blocked. Do not mark this branch approved, merge it, or resume D-1C merely because these nine isolated tests passed.
