# F1-7 Subjective Commit / Decision Freshness — implementation and review

Current status — 2026-09-28: **COMPLETE / APPROVED / merged by PR #37**, main merge `2e96e4242a8bb31e6ae823b728e46c5226dc425d`. F1-8 is separately authorized and remains local NOT APPROVED. Production durable Active blocked; Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate. The earlier pending-merge / not-started wording below describes the historical closeout, not the current merged baseline; findings and evidence are unchanged.

Original implementation status — 2026-09-27: **NOT APPROVED / local implementation awaiting external review.** Production durable Active blocked; Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate. No F1-8, push, PR or merge.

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

## Commit-bound targeted evidence

- `aa40df845e5f6064d6fd1b1de27dd56acbcae859`: initial B1/B2 implementation. `subjective-clean-recovery-05.log`: 53 run / 52 pass / one maximum-output fixture failure. Includes old Scene encrypted restore, 0014 migrations, BUD-R1 and SCN-R1 regressions. The new maximum-output case failed before dispatch, not during restore.
- `subjective-max-diagnostic-06.log` records the original error with a test-only exception capture: `BudgetError: Aggregate request limit`. The test had explicitly raised the output reservation to 65536 but omitted the aggregate request limit. No runtime allowance changed. Original failing evidence preserved.
- `dfd1f53e8e5c5e0e1757ade2bd75f2770e033d66`: fixture-only aggregate limit correction and diagnostic assertion. `subjective-clean-recovery-07.log`: **19/19**, covering all new entry, atomicity, process and recovery tests. Includes exact 65536-byte accepted output, 65537-byte rejection, real age encryption/restore, official-restored Budget quarantine, independent owner readback, LF/fresh-checkout/checksum checks, strict v7 inventory negatives and seven real process-exit boundaries. Controlled test quotas do not configure production spending.

No full backend result is claimed for these revisions. Earlier red tests are not combined with later targeted results into a fictitious all-green full run.

- `subjective-freshness-08.log`: four added real-entry witnesses, three pass/one fixture error (incorrect restriction table name in a postcondition). The underlying refusal already occurred. Corrected the assertion to inspect the actual durable `mind_dependency_obligations`, without modifying runtime or loosening the expected result.
- `subjective-freshness-09.log`: 4/4 dirty development follow-up: source withdrawal before atomic acceptance leaves no partial owner group and preserves restriction obligations; source withdrawal after acceptance rejects final reply but keeps Commit/Decision; cause-root revocation independently blocks the actual Home consumer; deliberately corrupted accepted material blocks retry without generation. Corruption injection drops a guard only in the disposable test DB, never in runtime.

### Acceptance evidence map and explicit limits

| Boundary | Actual witness |
|---|---|
| Real proposal/owner/consumer | API create/replay, one persistent Decision/Commit/use; empty-effect prose creates no Decision; exact payload replay converges |
| Atomicity and ownership | Two real SQLite connections compete; stale fence refused; SQL failure rolls back manifest/Decision/Cause/Commit together; optional independent reply survives |
| Freshness | Scope race during generation and after commit; unrelated scope unaffected; lifting restriction does not revive old version; source and root revocation at actual final use |
| Recovery | Seven process exits spanning dispatch/transaction/commit/reply; same Scene/chain, no old permit or generation; actual mandatory owner reader; corrupt material blocks |
| Storage | Immutable UPDATE/DELETE/REPLACE/rowid probes; exact migration/checksum/LF; strict new inventory and actual encrypted restore/readback |
| Modes | Actual Off/Shadow/blocked entry produces no new owner/scope records; legacy provider capability retains its contract |

The Decision manifest conservatively pins the entire actually sealed batch; this is structural completeness, not a claim that every item semantically caused the choice. New independent roots are not minted by Commit. Recursive ancestor/cycle/version/role and root-dedup rules remain owned by the existing Dependency/Cause gates and their regressions; this package does not add arbitrary derived-domain inputs or a psychological reason selector. Production authority, natural-language classification, external Action delivery and F1-8 remain unimplemented/blocked.

## Independent pre-review and narrow repair

One read-only reviewer, Hume (`01a0e379-8a4c-7822-a022-80a546599d77`), reviewed the cumulative implementation and fixtures. **1 P1 + 2 P2**, not rewritten as an initially clean review:

- P1: actual Home recall legitimately replaces visible reply text and retains original_content, but Decision audit compared the display with original accepted text and refused backup. Fixed historical comparison without deleting/recreating Commit or changing recall semantics.
- P2: use receipt did not validate its actual finishing Attempt/fence or actual sink metadata. Added exact schema/type and indexed completed-history binding, plus normalized metadata comparison. A later legal recovery Attempt can consume an earlier Commit; equality with original Attempt is intentionally not required.
- P2: original accepting Attempt and reservation were separately valid but not cross-bound. Added verified historical running-state lookup, exact Home attempt/issued reservation/epoch/configuration binding. The versioned protocol atomically creates its first cause receipt at initial version 1; readback now verifies that initial version while allowing later revocation history.

`subjective-prereview-red-10.log`: all five reproductions failed as expected on pre-fix runtime (one error/four failures). `subjective-prereview-fix-11.log`: 26/26 dirty targeted after owner-only fix. `subjective-prereview-fixtures-12.log`: 12/12 after adding missing-field/invalid-cause/wrong-recalled-original negatives and independent withdrawal postconditions. No SQL/F0/connection-policy change for these fixes. Semantic corruption fixtures use canonical JSON plus matching digest and restore original immutable guards; the strict full-v7 test verifies rejection is due to semantic binding, not missing-trigger attestation. Actual recalled maximum-output encryption/restore is included in the next clean-commit verification.

Detailed independent findings, reproduction and limited follow-up are preserved in the review ZIP's `evidence/independent-pre-review.md`; no external approval is implied.

`70e2a786de04c7a509c4c37ef6f86835ac98075e`, `subjective-prereview-clean-13.log`: **32/32** new tests, including actual recall followed by maximum-output encrypted restore and complete strict-v7 audit. Same-agent limited review closed all three runtime findings. It retained a **P2 fixture issue**: withdrawal assertions inside a hook could be swallowed by the Scene failure path. Corrected only the test: the hook records completion after successful return; the test body then independently asserts that marker and reads durable lineage generation/restriction. `subjective-review-fixture-followup-14.log`: **4/4**. The earlier 32/32 result is retained but is not used to dismiss the subsequently identified fixture gap.

## Final frozen verification and handoff — 2026-09-28

The same reviewer subsequently closed the remaining fixture P2 after inspecting only that correction. No unresolved local pre-review findings remain; this is **not external final approval**. Runtime repairs are at `70e2a786de04c7a509c4c37ef6f86835ac98075e`; final fixture correction and review record are at **`e444d8046dd988bbbc60f0084f90448e54b15250`**.

Exactly one complete backend run was executed after convergence, with tracked files clean and frozen throughout:

| Evidence | Revision | Actual result |
|---|---|---|
| `subjective-prereview-clean-13.log` | `70e2a786de04c7a509c4c37ef6f86835ac98075e` | 32/32 targeted, including real encrypted restore; fixture caveat above retained |
| `subjective-review-fixture-followup-14.log` | dirty fixture-only delta from `70e2a786` subsequently committed as `e444d804` | 4/4; same-agent limited verification closed fixture finding |
| `subjective-full-backend-15.log` | `e444d8046dd988bbbc60f0084f90448e54b15250` | **821 run / 821 pass / 0 failures / 0 errors / 0 skipped; 2344.354 seconds; exit 0** |

Full command: `python -B -m unittest discover -s tests -v`, using the supported environment recorded at the top of each log and in `run-subjective-tests.ps1`. UTC interval: 2026-09-27 15:42:36–16:21:44 (local completion 2026-09-28). Includes all new tests, actual encrypted restore/strict owner readback, and existing BUD-R1, SCN-R1 and CR-R1 regressions. Existing offsite fault-injection tests use controlled local transports; no actual B2 account, private database, real provider, D-1C device drill or production activation was used.

No frontend files or public Home response schemas changed. The new output envelope is internal to the explicitly installed controlled capability; real create/retry and legacy Off/API compatibility are covered in backend tests. No unrelated frontend build/test was run.

After the frozen run, **only `PROJECT_STATUS.md` and this review document changed** to record outcomes. No runtime/SQL/test change follows the tested revision. The final review ZIP records exact branch/base/final HEAD/clean status, cumulative binary patch and 35-file list/stat, each recorded revision's delta to final, raw command/test logs including failures, reviewer findings/remediation and SHA-256 manifest. Export verifies the cumulative patch against the exact base index and verifies every ZIP member's hash. Files are explicitly selected; no database, credentials, `.env`, dependency directory or probe is included. Controlled logs passed the secret-marker screen; originals were not overwritten.

Stop state: **F1-7 local implementation awaiting external final review / NOT APPROVED**; production durable Active blocked; Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate; F1-8 NOT STARTED. No push, PR or merge. Existing workstations remain untouched.

## External final approval and docs-only closeout — 2026-09-28

The subsequent supplied final-review package concludes **APPROVED FOR MERGE CLOSEOUT**, with no new substantive blocker. It supersedes the historical awaiting-review stop state above, not the recorded findings or failures. Implementation and external review are complete; merge is still pending and is not authorized in this turn.

- Base and remote main rechecked at closeout: `e45ecdf8fb9c7134f3673e4318a40c1b3ce1a3e7`.
- Frozen tested commit: `e444d8046dd988bbbc60f0084f90448e54b15250`; externally reviewed handoff HEAD: `e59e4a041b93c772f8ef7a5d6e2fd64b58dfb214`.
- Original `F1-7-review-2026-09-28.zip` SHA-256: `f97ef6cca558e5e740f925d796dc812fb2302cdfe737dddca60488896f37b1f9`; reviewed cumulative change: 35 files, +1583/-54. Only this document and `PROJECT_STATUS.md` differ from the tested commit.
- Supplied `F1-7_终审通过与收尾包_2026-09-28.zip` SHA-256: `b869d0def23b926f6888b9a2a1436285c14af58469bbc76715f4f5ef75fa8b4a`. Its conclusion and evidence are the external approval source; its probes are not installed or executed as part of this documentation closeout.

The external reviewer verified all 32 material members of the original 33-member ZIP, the 35-path patch/list/metadata agreement, unchanged F0 and migrations 0001–0013, exact reconstructed blobs for 12 new files (10 new Python files parsed), document postimages and reverse docs-only delta to the tested revision. It inspected the exporter's exact-base patch-application evidence; it did **not** independently apply the entire 35-file patch in a full base checkout. It verified the original **821/821 at e444d804** raw log without rerunning that suite, age/encrypted restore, real models or B2.

The external supplementary **15/15** checks used exact `decision_scope.py` and 0014 SQL with minimal parent tables and a Subject-registry double, Python 3.13.5 / SQLite 3.46.1. They are bounded supplemental scope/DDL evidence, **not** supported Windows/Home/ASGI/full-recovery acceptance or a new 821-test run. The original supported-environment tests and actual encrypted-restore evidence retain their recorded commits and limits.

Closeout rechecked the clean reviewed branch, unchanged remote main, original ZIP SHA-256, both packages' complete manifest hashes/lengths, cumulative path list and original full-log revision/result. Only these two status documents are updated; no runtime, SQL, migration, test, F0 or production gate changes. Validation is repository hygiene, exact docs-only comparison and `git diff --check`, with no backend/frontend rerun. The original review ZIP and failed logs remain unchanged; its historical NOT APPROVED metadata is not rewritten.

Approved limitations remain: one Decision v1 per Scene/step, no general Decision editing or semantic revalidation; ordinary Home consumer only, no F1-8 Action/delivery/high-authority speech or natural-language classifier; whole sealed-batch dependency pinning is conservative structural completeness, not semantic causation; accepted recovery material is not an archive of all uncommitted thought; the capability remains controlled-only. F1-8 requires a later focused product/authority-boundary review and is **NOT STARTED**. Production durable Active remains **blocked**, Stage 2D **INCOMPLETE**, D-1C **deferred to Move-in Gate**. Stop after branch push and PR creation; do not auto-merge.
