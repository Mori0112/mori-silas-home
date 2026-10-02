# F2-4 Current Context — implementation / review record

Status: B1 IN PROGRESS / NOT APPROVED. No production activation.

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
