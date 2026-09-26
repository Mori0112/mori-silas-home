# F1-4 Dependency Integrity — independent review / remediation

Status: 第二小包待终审 / NOT APPROVED. Production durable Active blocked.

One user-authorized read-only reviewer (`Turing`, agent
`01a0da5c-ecae-7231-99ea-3be1cbfe72b5`) reviewed candidate `d0e4dab` and
test-only successor `dbf7d4e`. No reviewer edits, commits, push or private data
access. Its three probes used real SQLite in memory with repository migrations;
main-agent regression fixtures below use disposable real file SQLite.

## Original findings (retained, not rewritten as a clean initial review)

1. **P1 — partial A1 synchronization could commit on SQL error.** A1 inserted a
   validity event before updating the head. An ABORT in the direct-obligation
   trigger rolled back only the UPDATE; gate caught the exception and committed
   the preceding event. Reviewer reproduced head=1/history=[1,2], then canonical
   read failed. Repair: complete A1 synchronization + direct obligations inside
   a savepoint; execution failure rolls back that unit, ordinary denied use
   preserves the complete synchronization. File-SQLite regression injects the
   trigger failure for check/use/capture, then verifies normal quarantine still
   persists after removing the injected failure.
2. **P2 — shared-node deduplication bypassed depth limits.** A→Evidence, B→A,
   root [A,B] passed depth=2 although [B,A] failed. Repair: cache subtree height
   and validate depth+remaining-height on every revisit. Both orders now fail at
   2 and a fresh equivalent root passes at 3.
3. **P2 — accepting SQL trigger was outside the work budget.** Reviewer observed
   ~1,311 hundred-VM-instruction units at work=100 while advancing a version with
   1,500 consumers. Repair: append, trigger, owner commit/readback and final use
   participate in the same traversal budget, with atomic rollback on exhaustion.
   File-SQLite test creates all 1,500 consumers through the real gate: budget 100
   leaves no new version/result/partial obligations, budget 8,192 commits all.

Local repaired suite at closure: 32/32 dependency tests. The SAME reviewer then
verified only these repairs, and explicitly closed all three findings against
the uncommitted remediation diff on `dbf7d4e`. It read code/logs, did not rerun
tests and did not conduct a second broad review. No open finding from that review.

The closure noted two narrow coverage limits (depth=3 only one input order, and
no separate partial owner-use write/budget failure). Main agent subsequently
added both test cases, without changing the reviewed implementation: both
depth=3 orders are accepted, and an owner-use INSERT followed by a budget-exceeding
recursive SQL query must roll back the partial use. The high-fanout test also
asserts that the failing low-budget run really reached manifest acceptance.

Final implementation/test commit: `26771ff6f18f8fd23dbea2f297161a3a696b2b82`.
Main-agent verification after those test additions: 33/33 targeted and 656/656
full backend (1,417.893s, no skips). This final run includes the reviewed
remediation. The reviewer was closed after the scoped follow-up; no additional
agent or broad review cycle was used. Final closeout is docs-only; still pending
user final review, with production durable Active blocked.

## Test-fixture review boundaries

- Exact controlled capture lookup verifies operation binding and immutable
  digest alignment, not future production-owner instrumentation completeness.
- Five typed roles and impacts are preserved and passed to the Evidence purpose
  gate; no test claims real psychological-domain effect-force semantics.
- TEMP-owner encrypted restore proves structural authority-class restoration
  and unknown-owner denial, not restoration/activation of a domain owner.
- New crash/revalidation competition tests were read; reviewer did not repeat
  full test suites. Earlier v2 assertion drift was handled by the main agent,
  separately from the three implementation findings.
- No new central Mind owner, CauseReceipt or production entry was found.
