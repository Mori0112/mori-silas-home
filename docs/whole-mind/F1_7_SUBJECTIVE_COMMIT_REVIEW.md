# F1-7 Subjective Commit / Decision Freshness — implementation and review

2026-09-27. **NOT APPROVED / local implementation awaiting external review.** Production durable Active blocked; Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate. No F1-8, push, PR or merge.

## Approved plan, authority and baseline

Stage A completed read-only against main `e45ecdf8fb9c7134f3673e4318a40c1b3ce1a3e7`, tree `0ed5510b27aad33a161e2d04b7ce9a9404bbf778`. Stage B authorization: `F1-7_阶段A核对通过_阶段B施工授权_2026-09-27.md`, SHA-256 `712be9477349dd2b9f89f1d7c65d176c3c87c857d8b4d2c54957266f4a786eea`. Original three-Markdown instruction package remains authoritative; this approval only lifts the Stage A stop. Remote main rechecked unchanged before work. Separate branch `agent/whole-mind-f1-7-subjective-commit-20260927`, worktree `.worktrees/f1-7-subjective-commit`, based on the actual merge commit, not the old F1-6 checkout. Existing worktrees and untracked materials preserved.

Approved plan summary, retained here rather than requiring screenshots again:

- KEEP existing Subject, Scene/fence/snapshot, Dependency/Cause, BudgetChain and authoritative Home SQLite. SIMPLIFY to one real Decision owner, Commit acceptance evidence and bounded named scope generations. No F0 conflict identified.
- Actual create/retry composition produces a versioned reply plus optional structured effect; trusted Scene/owner composition supplies authority, not JSON roles. Empty effects legitimate; no keyword extraction from prose.
- One stable Subject/Scene/declared-step identity; Commit, Decision, required dependencies and versions atomically accepted. Internal same-connection ports preserve public standalone boundaries. Optional independent ordinary reply may survive effect refusal; explicit Decision-dependent or high-authority output cannot discard its dependency and downgrade.
- New `controlled-subjective-v1`, leaving `controlled-provider-v1` unchanged. Mandatory real Commit/Decision readback and committed continuation; no generation after committed output loss, no blind retry of unknown dispatch.
- Required named scope generations, including initially empty restrictions, are fixed before generation and measured in the actual request. Final Home reply acceptance rechecks current author, pins, causes and scopes on its accepting connection. Lifting restriction does not revive old Decision.
- One package: B1 owner/entry/atomicity, B2 use/recovery/audit. New 0014; strict recovery manifest/set v6→v7; targeted tests, one read-only pre-review and local remediation, then one frozen full backend regression. No unrelated frontend work.

## Actual representation and boundaries

Four immutable WITHOUT ROWID tables: Commit acceptance evidence, Decision records, scope events, Home Decision-use receipts. No second mutable domain projection. Decision is one explicit `decision-v1` effect per Scene/declared step, version 1; later genuinely new Scene choices have new issued identities. No automatic new choice/revalidation; no full Agency, Thought/Emotion/Desire/Self/Relationship, Intent/Action/Outbox or shared-effect speech. Supported local cancel/restrict/supersede inputs advance named use-scope generations; they do not erase an old choice or implement future domain cancellation semantics.

`controlled-subjective-output-v1`: exact fields contract/reply/effects/reply_basis/speech; zero or one explicit Decision with choice/reason. Unknown fields/types or non-ordinary speech refuse the whole output. This is a controlled structured protocol, not arbitrary-language high-authority detection or subjective sincerity verification. A dependency-bearing reply cannot remove its reference on failure. Existing public Home response shape remains unchanged; ordinary Off chat uses its original fixed provider. No production configuration installs the new capability; the durable activation builder still cannot yield READY.

Only trusted local composition issues proposals. `DecisionScopeRepository.execute` resolves a typed, exact event through an installed authority; there is no user-facing scope mutation route. Mandatory scopes are `home-reply` and `home-reply:<canonical turn id>` for this Decision-qualified operation. These restrict use and grant no permissions. Original Budget work identity and byte units are retained. Current ownership and spending are separate from historical readback and necessary late accounting.

Commit evidence saves the accepted structured output, original Attempt/fence, sealed input digest, original chain/reservation and target/manifest/cause references. This is bounded accepted recovery material, not a repository of uncommitted thoughts. Cause Admission derives the existing Evidence roots and issues only scoped receipts; new receipt identity is not a new independent cause. Public Dependency/Cause APIs remain standalone; internal composition joins the accepting transaction. A failed effect savepoint cannot leave partial Decision/manifest/receipt records. Normal source restrictions survive denial; SQL transaction loss aborts acceptance.

### Supported bounds and recovery

Output canonical UTF-8 <=65536 bytes; choice/reason <=4096 characters each; Commit <=131072 bytes; Decision <=65536 bytes; two required scopes, scope event <=4096 bytes, reason <=256 characters, monotonic generation <=2^53-1; use receipt <=16384 bytes. Existing Scene batch <=16, Dependency input <=32 and GateLimits remain. Indexed Scene/Decision/Attempt lookups avoid full-history foreground scans. Existing foreground Scene work limits remain separate from full streaming owner audit. Resource denial is not permanent invalidity.

New writer requires actual built-in Commit/Decision readers; omitted optional reader arguments cannot make it not_applicable. Complete accepted material resumes the same Scene under a new valid fence and original chain, without provider dispatch. Missing/corrupt material blocks. Home completion and Decision-use reference are atomic; checkpoint never substitutes for a sink. Old provider-only capability and its retry rules remain distinct.

0014 only; 0001–0013 bytes/checksums unchanged. New SQL pinned LF. v7 inventory includes Commit/Decision/use/scope histories and independent owner readback. v6 restores require their pinned v6 runtime, followed by explicit forward upgrade; v7 parser does not silently accept v6. Existing normal-restart versus official-old-backup quarantine trust boundary remains; SQLite cannot detect an arbitrary out-of-band rollback with erased deployment evidence. No new everyday Mori unlock or external service is introduced.

## Development evidence (dirty worktree, not frozen final results)

Existing supported Python 3.12.14 / SQLite 3.53.1 / FastAPI 0.139.2 and pinned age 1.3.2; no installs, private DB, actual model or external action. Existing launcher PYTHONPATH and tools reused. A direct bundled interpreter check lacked FastAPI; no environment repair attempted, supported existing launcher used successfully.

- `subjective-targeted-01.log`: 14 run, two failures; imported fixture class also ran five existing tests. Two new scope hooks incorrectly used the main-thread SQLite connection inside the API worker, causing hook failure rather than real scope transitions. Original evidence retained. Fixed fixture to open an independent connection and assert the durable scope generation; removed duplicate class discovery.
- `subjective-targeted-02.log`: 9/9 new real-entry tests, including same-Scene committed continuation without generate and restriction removal not reviving old Decision.
- `subjective-boundaries-03.log`: 85 run, 83 pass; two old migration assertions omitted new 0014. New 16 tests and existing dependency/cause runtime tests passed. Exact old expectations updated to include 14, not weakened.
- `subjective-process-04.log`: 26 run, four failures/two errors, all old migration fixtures using 0014 as an extra migration or expecting 13 total. New process/boundary tests passed, including seven real os._exit boundaries, atomic rollback after temporary writes, and no redispatch of handed-off/result-missing work. Fixture next-migration examples moved to 0015/0016; negative scenarios preserved.

Raw commands, environment, HEAD/dirty status and output remain in `outputs/run-subjective-tests.ps1` and uniquely named logs, never Git. Frozen-commit recovery/targeted evidence, pre-review and complete regression results will be appended below; no final acceptance is claimed here.
