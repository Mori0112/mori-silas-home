# F1-4 CauseReceipt — construction and review record

Status: 第三小包施工中 / NOT APPROVED. Source Lineage and Dependency Integrity
are complete and merged (PR #32 / #33). F1-4 remains incomplete. Production
durable Active blocked; Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate.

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

Final code commits, results, failures, review conclusions and handoff metadata
will be recorded here and in the explicit review ZIP; no production acceptance
or F1-4 completion is inferred from fixture-only consumers.
