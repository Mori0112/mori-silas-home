# F1-4 Dependency Integrity — implementation and review record

Status: 第二小包已完成并通过最终终审 / APPROVED for merge closeout (2026-09-26). F1-4 overall incomplete.
Production durable Active remains blocked. Dependency Integrity only;
CauseReceipt not started. Stage 2D remains INCOMPLETE; D-1C deferred to Move-in Gate.

## Final-review supplement follow-up (2026-09-26)

DI-R1 / DI-R2 were reproduced in the supported real Home environment and locally
repaired in `2872cd40e74b02c8279322909276d97aa7c3b7bd`. New selected verification:
40 dependency/final-review + 153 related + 49 migration + 41 recovery tests pass;
one read-only diff review found no actionable findings. Full backend was not
rerun; 656/656 below remains evidence only for the earlier 26771ff6 implementation.
Original failures, intermediate runs and scope limits are retained in
[DI-R1 / DI-R2 remediation](F1_4_DEPENDENCY_INTEGRITY_DI_R1_R2_REVIEW.md).
Status remains pending final review / NOT APPROVED, production Active blocked.
The original implementation/review history below is preserved, not rewritten.

## Challenge survey (2026-09-26)

Base: `59d4862c35c8080e37001a6e0220d54777394000` (remote main verified).
Read current A1 validity, merged source lineage/gate and R1 review, six F0
contracts (especially Transactions/Recovery §4 and Typed Interfaces headers).
The old A–E plan was chat-only historical rationale; per user clarification it
is neither reconstructed nor treated as authority over current contracts/code.

- KEEP: typed identities, five dependency roles, immutable direct version pins,
  actual owner-approved input manifest, direct restriction/obligation, bounded
  final-transaction recursive gate, owner-version compare-and-commit, retained
  historical occurrences and explicit new-version revalidation.
- SIMPLIFY: no closure table, eager recursive propagation, daemon, universal
  provenance graph, Mind owner, semantic evaluator, or product ingress. Owners
  expose narrow local capture/readback/commit/use ports; no production domain
  owner is added. Controlled owners live only in tests.
- CONFLICT: none found in the current authority set. A1 denial can synchronize
  validity/quarantine: commit that denial evidence rather than raise inside and
  accidentally roll back its restriction. First-package purpose/time semantics
  and migrations 0001–0009 remain unchanged.

## Implementation boundary

Dependency infrastructure owns manifests, direct edges, restriction obligations
and revalidation results, not the referenced domain state. Owner capture is an
exact server-resolved operation, not caller-asserted completeness. The owner
must bind the manifest digest to its own canonical version. No default owners
or production activation wiring are supplied. Empty capture is not accepted as
proof of independence in this package.

Recovery inventories and reads back these structural authority records. It does
not turn restored references into authority or interpret absent future owners;
current use still requires a registered owner and final recursive gate. Future
owners must add their own durable class, recovery readback and entry acceptance.

## Evidence

- Implementation candidate: `d0e4dab1a12c549db73809b032e81ba1e717820a`.
- Additional revalidation crash/race tests and strict recovery-v3 assertions:
  `dbf7d4e1387d2389678080db3c219b781e247968` (no runtime/SQL change).
- Initial 27 dependency / 49 migration / 153 source-lineage+A1+3B regression
  passed; expanded dependency set 29 passed. Initial recovery run: 40 passed,
  1 failed on the old hard-coded v2 assertion (not a data-restore failure).
  Corrected explicitly to v3, also testing rejection of v1/v2 and missing classes.
- Independent review identified P1 A1 partial-write error handling, P2 depth
  deduplication and P2 acceptance-trigger work accounting. All three have local
  targeted repairs and real file-SQLite regression tests; 32 dependency tests
  pass. Same reviewer verified and closed only those three repairs. Full finding history is
  in `F1_4_DEPENDENCY_INTEGRITY_INDEPENDENT_REVIEW.md`.
- The pre-remediation full backend run was deliberately interrupted after these
  findings. Its partial log is preserved and is **not** a full-suite success.
- Final implementation / test commit:
  `26771ff6f18f8fd23dbea2f297161a3a696b2b82`. Final new targeted suite: **33/33**
  (`outputs/dependency-final.log`, 8.005s; identical code/tests committed here).
  Full backend on this clean commit: **656/656, OK, no skips**, 1,417.893s
  (`outputs/backend-final.log`). This includes migration, first-package
  source-lineage/A1, real encrypted dependency recovery, process crash, Home API,
  admission and Off/Shadow/blocked gate regressions. No previous package count
  is evidence for this version; the earlier interrupted full run is not counted.
- Environment: existing supported Python 3.12.14 / SQLite 3.53.1, pinned age
  1.3.2; no installation, dependency change or downgrade. Reproduction command:
  `./outputs/REPRODUCE.ps1 dependency` or `./outputs/REPRODUCE.ps1 backend`.
- Final handoff changes after the tested implementation are status/evidence
  documentation only. `git diff --check` passes. Final branch/HEAD, cumulative
  file list/stat and full base-to-HEAD patch are exported under ignored
  `outputs/F1-4-dependency-integrity-final-review/` and the adjacent ZIP.
- Same reviewer closed its three findings; no finding from that review remains
  open. This is **not** user final approval: 第二小包待终审 / NOT APPROVED.

## Structural behavior and limits

- Four durable classes: manifests (actual accepted inputs + capture/audit event,
  configuration and target pin), direct edges, obligations, revalidation results.
  Append-only `WITHOUT ROWID` tables guard all declared unique REPLACE identities.
- Direct invalidation is synchronous with canonical A1 head or source-lineage
  acceptance, using indexed one-hop SQL triggers; it never traverses descendants.
  A Home source mutation not yet synchronized to A1 is reread at the gate, and
  A1 synchronization plus direct obligations is one savepoint-protected unit.
  No extra Off-mode Home route or Mind write is added.
- A new owner version similarly restricts its direct consumers. The accepting
  transaction budgets the trigger too; insufficient work allowance rejects the
  entire acceptance, not a partially propagated version.
- Default limits: 64 visited `(pin, role)` nodes, 256 traversed edges, depth 16,
  4,096 work units. Hard configurable maxima: 128/512/32/8,192. A work unit is
  one counted traversal/history step or at most 100 SQLite VM instructions;
  manifest bytes <=65,536; inputs/exclusions <=32 each. Shared subtrees cache
  remaining height, so depth checks cannot depend on input order. Owner ports
  are trusted bounded local functions; they cannot make network/model calls or
  end the transaction. This is not a general sandbox for untrusted Python.
- Gates are standalone `BEGIN IMMEDIATE` operations. No outer transaction or
  reusable allowed token is accepted. The owner consumes the checked state in
  the same transaction. Execution errors roll back an atomic unit; ordinary
  denial preserves complete A1 quarantine and restrictions.
- Five roles retain distinct restriction impacts: support review, reason
  review, authority blocked, history only, content review. None erases an
  occurrence or grants/changes domain effect force. Historical causal/reason
  records remain readable as history, not proof of current privileged authority.
- Successful owner reconstruction advances its canonical version, explicitly
  partitions old premises between accepted and excluded, records new inputs
  and a revalidation result, and preserves old restrictions. Excluded history
  is checked for existence/binding, not treated as a new current dependency.
  New versions inherit only their own actual inputs, not an old poisoned cache.
  Infrastructure cannot declare a psychological conclusion true or false.

## Recovery and acceptance boundary

Private recovery manifest and authoritative-set contracts advance v2 → v3;
envelope, receipt and cryptographic tool contracts stay unchanged. v1/v2 are
rejected by this runtime: recover with the matching pinned old runtime, then
explicitly migrate. Inventories remain exact, not permissive supersets.

Nonempty structural records undergo the dependency repository's own canonical
readback (digest/edge alignment, pinned historical references, prior/new result
links, obligations and intervals). File-SQLite backup/reopen tests preserve a
durable fixture owner and prove old denial/new-version use after restore.
The real encrypted recovery test uses a TEMP controlled owner to keep the
canonical production schema unmodified: it proves the four structural classes
survive encryption/restore and that absent owners remain blocked. It does NOT
prove a future psychological owner's recovery or authorize production use.

Controlled capture is an exact pre-approved operation/digest fixture. Actual
future owner input instrumentation, domain semantics/effect force, additional
owner recovery classes and production ingress acceptance remain future work.
This limitation cannot be represented as production acceptance.

## Verification scope decision

One complete post-remediation backend run is warranted because every fresh
Home database includes migration 0010 and the closed recovery inventory version
affects the backup/offsite chain. Targeted tests were run first. No frontend
files, dependencies, visual behavior or build configuration changed, so frontend
tests/build are not repeated. No network account or production database is used.

First package source-lineage/A1 implementation, migrations 0001–0009 and six F0
contracts remain unchanged; old tests change only migration/version inventory
expectations. Third package CauseReceipt remains unstarted. No push, PR, merge,
production activation or second-package approval is implied by these records.

## Handoff integrity

Branch: `agent/whole-mind-f1-4-dependency-integrity-20260926`.
Base: `59d4862c35c8080e37001a6e0220d54777394000`.
Local history preserves candidate → added race tests → review remediation →
docs-only evidence closeout; no squash or remote write.

Migration 0010 SHA-256:
`3520e7415b8b54da67ceacd49d123c1e7fd777157fe9bc2d5f664cb7a4715bae`;
Git index and working copy both LF, `.gitattributes` pins LF.
Migration 0009 retains its reviewed SHA-256:
`905c1271ecf0863967a46b0789beeced0c56cffb4967fb98d7463bf55c2a8708`.
No old migration, F0 contract, frontend, dependency lock, first-package runtime,
production configuration, database or credential file is changed or packaged.
