# F2-4 Current Context — implementation / review record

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
