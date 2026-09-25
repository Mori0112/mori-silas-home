# F1-4 Dependency Integrity — implementation and review record

Status: 第二小包待终审 / NOT APPROVED. F1-4 overall incomplete.
Production durable Active remains blocked. Dependency Integrity only;
CauseReceipt not started. Stage 2D remains INCOMPLETE; D-1C deferred to Move-in Gate.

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

Implementation, targeted tests and independent review pending. No previous
package test count is evidence for this version.
