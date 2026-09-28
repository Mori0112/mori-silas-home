# F1-8 Action / Outbox / Outcome — implementation and review record

Status: **COMPLETE / APPROVED / merged via PR #38** at `e6aaa199272526d10276c3163455985b5a29201d`. This is one B1/B2 package, not production activation. Historical NOT APPROVED, local-only and pending-merge stop points below retain their original version context and test evidence.
Production durable Active remains blocked; Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate. F1-9 is now separately authorized for local B1/B2 implementation, NOT APPROVED / awaiting external review; this does not reopen F1-8 acceptance.

## Authority, baseline and preserved work

- Base: `2e96e4242a8bb31e6ae823b728e46c5226dc425d` (PR #37 merged F1-7). Remote main rechecked unchanged at initial work and after donor pause.
- Branch: `agent/whole-mind-f1-8-action-runtime-20260928`; isolated `.worktrees/f1-8-action-runtime`. Old worktrees preserved.
- Approved Stage A plan: 33762 bytes, SHA-256 `b9ec63240b5bcb970a4ac8328f25f13aad630ec080b5e8dee0c3cdcf5f069b8b`; actual local bytes rechecked.
- Stage A ZIP: user-supplied SHA-256 `8243ed4e84ccbcc9cacce2abe0e5e0e17b8f98dc4494d5e666da4bd6dbbae340` (original package also checked during A).
- B authorization supplied in this conversation; user identifies its original file as 12737 bytes, SHA-256 `4bef49f34767bddb88a00930c1ef320f218a8d4ef2a420ea0baf93bea375c479`. This run does not claim an independent byte check of that unprovided original file.
- Explicit decisions: narrow `announce_scope_restriction`; exact persisted Scene-to-delivery delegation survives normal Scene completion, never current revocation. No F0 contract changes.
- Work paused at Mori's request, preserving 6 modified tracked files and 8 untracked implementation/migration/test files; no stash/reset/clean. Donor continuation instruction then explicitly lifted that pause.

## Implemented shape and scope

Versioned `controlled-action-v1`, `controlled-action-output-v1`, `controlled-action-commit-v1`, `home-action-decision-v1`; original three capabilities/contracts retain their meanings. Same Commit/Decision owner dispatches versions. One optional action per accepted Scene, two closed operations, no free-form operation DSL. The action-bearing ordinary Home acknowledgment is a fixed controlled fixture sentence; high-authority notice is delivered only through its bound Action.

T1 accepts Commit/Decision/Intent/Action/Outbox plus pending scope effect/constraint atomically. Intent directly pins Decision; Action directly pins Intent through existing Dependency manifests. Named scope, Action permission generation and Budget configuration are explicit owner-specific authority input pins. Intent/Action do not mint independent cause roots.

T2 reserves on the original `home-turn` chain. T3 checks current worker fence, deployment, exact payload, cancellation, current Decision/dependencies/Cause, scope/constraint and budget on the same accepting connection. Public Budget execute remains standalone; its private transaction entry reuses owner validation, event reducer and replay. Network is outside transactions.

Typed app entry `ActionIngress` exposes bounded delivery page, query/reconcile, boundary command, explicit safe retry and evidence acceptance. No anonymous Action HTTP endpoint. An independent immutable Action permission snapshot defaults to no permissions; runtime must additionally satisfy the existing Active/READY/A2 deployment boundary. The injected controlled provider is test-only and is not installed by production configuration.

Current query permission authorizes observation of the exact historical action, including after cancellation or source restriction; it does not authorize execution of the stale Intent. Dispatch still needs current intent eligibility. Evidence/necessary accounting have separate permissions and retain late facts without restoring authorship. Old-backup quarantine blocks all spending, including query.

Outbox lifecycle and provider observations are separate: provider acceptance, effect and recipient-inbox delivery have distinct evidence dimensions; false/unobserved flags do not prove nonoccurrence. Only durable terminal rejection or local cancellation with no handoff ever is terminal absence. Delivered does not mean Mori read. Trusted partial facts can be stored without usage; unknown debit remains until late trusted usage. Conflicts retain original facts and a bounded conflicting-evidence event, block new execution and do not silently resolve constraints.

`publish:<target>` and `notice:<ActionId>` have distinct version histories. Pending restrictions immediately block conflicting new publish operations. The precise originating notice can deliver under its separate current grant. Delivery atomically activates the owner restriction and records the unique registry resolution; reliable terminal absence resolves only its reason. Other boundary restrictions remain. No grant/consent/Commitment/Self/Relationship owner is implied.

## Storage, bounds and recovery

New unreleased migration 0015, LF fixed in `.gitattributes`; merged 0001–0014 unchanged. Eight tables represent immutable Intent, Action, Outbox events/attempts, Outcome, scope history, pending effects, constraint and resolution. All are WITHOUT ROWID, guarded against UPDATE/DELETE and every declared unique REPLACE collision. Current state is derived from indexed latest immutable events, not a separately mutable projection.

Strict recovery manifest/set v8 adds all eight authority classes. v7 recovery requires its pinned runtime then explicit forward migration; v8 does not accept v7 by weakening parsing. Owner audit streams every event. Foreground history pages are at most 128 entries and advance an explicit version cursor; late evidence/usage uses indexed exact reservation bindings and does not wait for history pagination. Worker pages inspect at most 32 actions and perform at most one external call. Worker lease 30 seconds; controlled provider call timeout 5 seconds. Wire 64 KiB, evidence 16 KiB, journal unit 128 KiB; original dependency GateLimits remain in place. Integer counters use the existing safe integer bound.

Scene recovery separately reports subjective/Home stage and delivery stage/continuation; Home completed can coexist with Action unknown. Checkpoints do not override real sinks. Restart issues new budget epoch and worker fence; unknown handoffs are not replay permits. Official old-backup restore remains quarantined; removing restore receipts or out-of-band filesystem rollback remains a trusted deployment limitation, not a solved external exactly-once guarantee.

## Donor contrast (Mori's supplied review; no new donor audit by this worker)

- WrenWen `b987ae0ae9154f782920062358ea693e8388d6a0`: design documents, code not public. Adopt current final boundary and distinguish new choice from delivering an accepted obligation; no shopping/wake/UI policy.
- AionsHome `aeaa3fd57272817e22e3534c4d87c24cddd811e1`: cancellation and local-cache failure separation. Do not import process-local cancellation as durable fence or failure-triggered diary/behavior.
- Wake-Trace `d05bab1dd155d93252bc25222bb3eaec8430dc84`: evidence source distinction and failure-window comparison. Do not import send/bool/trace as Outcome proof or MCP wake.
- Nocturne `161ed5868898a6bf232b607b2e152beccfca4275`: Intent candidate differs from execution/Outcome. No drive/fatigue/Satisfaction updates.

Actual coverage: `DeliveryRuntime.run/report` returns stable Action/Outbox/reservation references, this attempt's not-handed-off/handed-off stage, policy refusal versus transport uncertainty versus unusable evidence, independently proven fact scope and the existing continuation entry. No ETA is invented. `test_action_boundaries` and `test_action_process` cover cancellation order, independent provider crash points, accepted/effect/delivery separation and same-action recovery. No donor source, dependency or service was introduced. The donor instruction was pasted in this conversation; export includes a normalized local `donor-instruction-receipt.json`, SHA-256 `446eeb21ce307ff7a9f16c72585f44d03d761bc1624a3032f2f9b051d9d303e5`. This fingerprints the explicitly labeled receipt, not the unavailable original instruction file or verbatim chat bytes.

## Development evidence and failures (not final acceptance)

- Before pause: `outputs/b1-first.log`: 13 run, 3 errors (test callback used a cross-thread connection; SQLite context manager did not close fixture connection). Preserved. Fixture corrections then `b1-second.log`: 20/20; later runtime changes mean this is not final-version evidence.
- After resume: `b-resume-01.log`: 13/13 (new path and existing subjective regression).
- `b-boundaries-01.log`: 16 run, 1 error; test expected false but a cancelled/cleared exact reservation properly raised a binding rejection. Corrected assertion; removed duplicate imported test-class discovery.
- `b-process-boundaries-01.log`: 13/13, including one test enumerating nine real Home process-exit points and twelve boundary tests. Independent provider subprocess exits are also covered.
- Development results above ran on uncommitted snapshots; they are not attributed to the later final implementation commit. Final targeted/recovery, independent review and frozen full backend results will be appended with exact commits.

## Independent pre-review and narrow remediation

One read-only reviewer, Volta (`01a0e709-8f51-7ae3-badd-afb0cbfeae7f`), statically reviewed `6fc616da9f8ef6624c9f5ddafe8e6b2fc3884e19` against base. No reviewer edits, tests, network or private-data access. Findings:

| Finding | Severity | Narrow correction / witness |
| --- | --- | --- |
| Known effect could become terminal absence | High | Both effect/delivered conflict with terminal absence; original fact and pending protection retained, conflicting receipt and accounting recorded |
| Retry grant only checked at T2 | High | Frozen retry declaration; T3 independently rechecks retry permission and current transport idempotence |
| Query handoff polluted unsent Action state | Medium | Query debit/handoff remains real accounting but is not effectful dispatch; absent query preserves prepared state; cancellation proves absence using dispatch-only history |
| Process recovery fixture ignored reports | Medium | Assert successful evidence acceptance, final fact, independent provider counts and exact Budget dispositions at every branch |

`bdbfab21961e986c9d026206e2c5e421261809a4`: four red witnesses, all four fail as predicted (`b-prereview-red.log`). `407e769a8b43ccce940a8970eca9c7beff7bf73a`: bounded corrections; same reviewer limited follow-up closed all four. Subsequent `13f2e739ec86f84b4230c27c7993e601bbca576b` only fixes a legacy schema assertion and strengthens the true two-process fixture; included in limited follow-up, no additional finding. This closure is not external final approval.

## Commit-bound tests before full freeze

- `6fc616d`: `b-checkpoint-targeted-01.log` **25/25** in 38.228 s, including real encrypted maximum-record restore and nine real Home exit points. This first log lacks an embedded header; the run followed the clean checkpoint, and subsequent logs include HEAD/command/start/clean fields.
- `6fc616d`: `b-existing-regression-01.log` **50 run / 41 pass / 5 failures / 4 errors**. Two errors are nonexistent module names in the command, not tests; the other seven failures/errors are obsolete migration fixtures (next synthetic version collided with new 0015, table list/counts still old). Actual loaded Budget/Scene/Subjective paths passed. The command and original log are preserved.
- `af5e539f6a7ea7cb0b8d245da2664cdea462fa25`: only migration fixture correction; no runtime change.
- `407e769`: `b-prereview-fix-01.log` **61 run / 57 pass / 4 failures** in 52.122 s. All Action/review witnesses, migration tests and BUD-R1 pass. Four SCN-R1 tests stopped at the same obsolete schema-version-14 assertion, not a new REPLACE loss; fixed to 15 without changing probes or old SQL.
- `13f2e739`: `b-prereview-fix-02.log` **33/33** in 39.019 s, including stronger process recovery, simultaneous independent-process worker claim, SCN-R1 real encrypted restore, BUD-R1 and prior Budget/Scene review regressions. No runtime changes after `407e769`.

The one necessary full backend run follows these targeted checks and reviewer closure, with code/SQL/tests frozen. Frontend files and existing public Home protocol are unchanged; real Home create/retry/complete regression is covered, so unrelated frontend is not rerun. All test datastores, provider keys and recovery identities are temporary and excluded from Git/export. No production or real life service is installed.

## Final frozen run and post-run fixture-only evidence

- Frozen `f46923ee133a0aadaa86a3938ebbdd07e91fe4c0`: **851/851**, no skips, 2329.232 seconds, `b-full-backend-frozen.log`. This is the single full backend run; it includes BUD-R1, SCN-R1, CR-R1 and F1-7 history/recovery regressions. Existing offsite tests use controlled fake/local providers, not real B2 or a renewed D-1C device exercise. Worktree remained clean throughout.
- Final bound inspection found a separate controlled-provider **fixture** gap: a fixed 512-byte threshold did not include a 128-character UTF-8 provider identity; the largest closed response is 567 bytes. Initial read-only construction probes were corrected for canonical encoding/unit and are recorded separately; they did not invoke a provider.
- After full completion, `b199be394938be781ba90f1da934ef023e8d39a9` added two real Home witnesses: **2 run / 1 pass / 1 failure** (`b-fixture-output-bound-red.log`). The refusal case reached one external call instead of zero; the 567-byte positive case passed. Red log preserved.
- `70a3aaefa7e0310ac1ee3737714cefd01434aafb` changes only `backend/tests/action_test_support.py`: measure the exact closed response with its request-bound identity/call/action and all-false (longest) booleans before dispatch. Together with the preceding two tests, these are the only post-full non-document changes. **No runtime, SQL, migration or F0 changes after full testing.**
- `70a3aaef`: **39/39**, no skips, 34.785 seconds (`b-final-fixture-targeted.log`): all Action tests, process boundaries/competition, maximum-record real encrypted restore, both new UTF-8 cases and existing Budget dispatch regression. The same read-only agent inspected only these two changed fixture/test files and identified no remaining issue. No second broad review or full run.
- Final HEAD after `70a3aaef` changes only this record and `PROJECT_STATUS.md`. The export includes exact per-file diffs against every key tested checkpoint, especially `f46923e` and `70a3aaef`. **Do not relabel 851/851 as a final 853-test result or say the entire post-full diff is docs-only.**

## Acceptance map and remaining limits

| Boundary | Actual path / evidence |
| --- | --- |
| Real Home T1 and closed operations | `test_action_runtime`: actual create/replay, one accepted group; owner exception rolls back; notice protection exists before network |
| Current authority and final T3 | `test_action_boundaries`: cross-Subject before write, changed payload/gate, source withdrawal after reserve; `test_action_review_findings`: retry grant revoked between T2/T3 |
| Worker identity and crash windows | `test_action_process`: two independent processes/one epoch/one holder; nine Home exits from T1 through T4, exact same Action/chain, independent provider counts and debit dispositions |
| Cancellation, unknown and external facts | `test_action_boundaries` plus review witnesses: before/after T3, accepted/effect/delivery separated, query-only unsent cancellation, conflicts preserved, no implicit resend/refund |
| Scope and unique pending protection | Named publish vs notice pins, other-target isolation, terminal nonoccurrence, actual delivery conversion, conflicting effect evidence never clears pending protection |
| Long history and late evidence | Indexed settlement after more than 128 events; advancing history pages; partial usage then late trusted settlement; full audit streams supported history |
| Strict recovery and immutability | `test_action_recovery`: eight v8 classes, real age restore/quarantine, semantic rehash corruption, UPDATE/DELETE/REPLACE/all unique collisions/hidden-rowid negatives, 0015 LF/fresh checkout/checksum |
| Existing mode and consumer boundary | New Action Off/Shadow/blocked tests plus frozen full existing Home/API/Scene/Budget regressions; actual production gate remains blocked |

The implemented consumer is controlled Home chat plus typed bounded delivery/query/evidence/boundary entry. Non-chat Agency, scheduler/daemon, live mailbox/calendar/social/device/model adapters, user consent/commitment owners and F1-9 are not implemented. Fixed ordinary acknowledgment and two explicit operations are not a general natural-language high-authority classifier. Query cannot send; no-match observation is not terminal absence. Outcome delivery is the controlled inbox boundary, not human read or Satisfaction. Recovery cannot establish global exactly-once after an unannounced filesystem rollback; official old-backup quarantine remains enforced. The new provider proves only this closed byte protocol, not real token/price/billing behavior.

0015 remained unpublished throughout local development; its checkpoint hashes are exported, with no registered checksum relabeling and merged 0001–0014 unchanged. Complete cumulative patch, original failed/passed technical logs, commands and commit bindings, review conclusions and manifest/hash are exported; temporary data/credentials/dependencies/probes are excluded. Old workstations and prior review materials remain intact.

Stop: **F1-8 NOT APPROVED / 待外部终审**; local commits only. No push, PR, merge, production activation or F1-9. Production durable Active blocked; Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate.

## External final review R1/R2 — targeted repair, 2026-09-28

This section supersedes only the current-version claims above, not their historical evidence. Submitted HEAD was `503cc54919c9d9b84035f13b58b6fde9d0937607`, on the same clean `agent/whole-mind-f1-8-action-runtime-20260928` worktree. Remote main was read back as `2e96e4242a8bb31e6ae823b728e46c5226dc425d`; no fetch/reset/stash/rebase or replacement workstation. Input repair ZIP SHA-256: `a3f4c55f07e79cc50934e96d4f3818dae62b0b0049fbd598c8ecfb6560e67310`. Every declared member length/hash and all five supplied source blobs match the submitted Git bytes. The five proposed Home tests were byte-identical at the red checkpoint; the reviewer had not run those tests in the supported Home environment.

Supported runner remains Python 3.12.14 / SQLite 3.53.1 / FastAPI 0.139.2 / uvicorn 0.51.0 / pydantic 2.13.4, Windows, age v1.3.2. No installation or dependency change. Tests use fully migrated temporary Home SQLite, real app-composed typed ingress and Budget owner, and the existing independent controlled inbox process; no personal data or real life provider.

| Finding | Reproduction and minimum correction |
| --- | --- |
| R1 / P2: lease crosses deadline during final recursive gate; Outbox records expired holder handoff | Real gate completes, trusted test clock advances to the deadline, original handoff returns true. After gate success the runtime now samples one final logical acceptance instant, rechecks current holder/fence/lease there and uses that identical instant in the Outbox event. Budget and Outbox remain one short transaction. The owner reducer independently rejects handoff at/after deadline, matching the unchanged historical audit. A false dependency gate still returns normally so its restriction synchronization can commit. |
| R2 / P2: first busy or item-denied Action aborts page without cursor | Both original real ingress cases throw before the execution try block and never visit the second Action. Only a typed pre-claim busy/item refusal becomes a structured report plus advancing cursor. Global dispatch/pump/deployment permission remains mandatory; canonical readback/source validation is required before the skip report. No broad exception catch, permission bypass, holder release or fact change; SQL/corruption/global denial propagate. The page still does at most one external call. |

R1's instant is a logical in-transaction acceptance point **after** the recursive gate, not a backdated early check and not a promise that wall time cannot advance before SQLite COMMIT/network. The separate witness crosses the deadline during Budget bookkeeping after that instant: history records the checked instant, a subsequent holder check denies, and authenticated late usage/Outcome still settle without restoring worker authority. Gate-crossing expiry instead produces no Budget/Outbox handoff or external call; proved-unsent occupation remains available to the existing authorized recovery path. No automatic unknown refund was added.

R2's `not_handed_off` describes this page invocation, not a declaration that the Action never had a prior attempt. The existing canonical `evidence_scope` remains separate. Busy does not mean terminal failure; a later sweep may revisit it. Item denial is skippable only while a global operation grant exists; missing global authority is a hard refusal. This is continuation plumbing, not a scheduler, retry policy or new delivery authority.

### Commit-bound red/green evidence

- `d6104de05cc42252badbf01db46fb69de952ea3e`: original five proposed tests, **5 run / 2 pass / 1 failure / 2 errors**, `final-r1-r2-red.log`. R1 gate-crossing test fails on unsafe acceptance; R2 busy and item-only denial raise their actual errors. Early-expired and live-gate controls pass. This checkpoint changes tests only relative to submitted runtime. The original reviewer probe log is preserved separately and remains a narrower extracted-method witness, not Home acceptance evidence.
- `7f7e16b4612faf116f306405c59672063c5c2949`: **41/41**, no skips, 36.401 seconds, `final-r1-r2-green-01.log`. Nine new final-review tests plus all existing Action runtime/boundary/process/recovery/review tests; includes original five green, reducer bypass expiry rejection, exact acceptance instant/late evidence, held unsent reservation preservation, first-item structured reason/cursor, global Off/Shadow/blocked and grant denial, SQL/mandatory-owner failure propagation. Existing tests cover cancellation order, lost worker/takeover, T3 Budget+Outbox rollback, source withdrawal, pending restrictions, nine real process exit points, two-process claims, long history and real encrypted maximum-record restore/quarantine.
- Same commit: **59/59**, no skips, 42.202 seconds, `final-r1-r2-related.log`: existing Budget dispatcher/BUD-R1 and Budget review, Scene dispatcher/review/SCN-R1, Subjective Commit/freshness/recovery. Includes further real encrypted restore and public Home composition regression. Commands, HEAD and clean checkpoint are embedded in each new log.
- No 851-test rerun or frontend run: runtime impact is confined to Action handoff/claim/page and its unchanged owner/consumer dependencies, which the targeted selections cover. No SQL/migration/checksum, recovery manifest v8, F0, Budget or Scene implementation changes; budget amounts unchanged. The old **851/851 @ f46923ee** and **39/39 @ 70a3aaef** remain historical pre-R1/R2 evidence, **not** post-repair full-suite claims.

Only runtime files `action.py` and `action_runtime.py`, new `test_action_final_review.py`, and the two existing status/review documents differ from submitted HEAD. Final evidence export includes submitted-to-final repair patch, full base-to-final patch, exact file lists/stats, all original failed/passed logs and review records, new raw logs/commands/environment, and checkpoint-to-final differences. Original ZIP and logs are retained; only allowlisted technical materials are exported, never databases, provider keys, env/dependencies or standalone temporary probes.

One limited read-only review by the same Volta agent (`01a0e709-8f51-7ae3-badd-afb0cbfeae7f`) inspected the three changed code/test files at `7f7e16b` and necessary adjacent interfaces. No remaining blocker/high/medium finding in R1/R2: final logical time agrees with owner audit; same-transaction Budget/Outbox remains atomic; only pre-claim typed item refusal becomes continuation; held reservations and late trusted usage are retained. The agent did not edit, execute tests, access private files or perform another broad review. Its verbatim conclusion and evidence limits are exported as `final-r1-r2-limited-review.txt`. The two completed regression logs above are primary-executor evidence, not tests independently rerun by the reviewer.

Final HEAD after `7f7e16b` changes only this record and `PROJECT_STATUS.md`; export verifies that exact docs-only difference and both patches against their precise bases. Remains **NOT APPROVED / awaiting external re-review**; production durable Active blocked; Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate; no push, PR, merge or F1-9.

## External approval and docs-only PR closeout — 2026-09-28

Mori supplied the final approval package (ZIP SHA-256 `c6e52461876da0fd798240ee33fe7893469074ffe876ab7716a7f1a71bae2797`); both Markdown members match their declared lengths and hashes. External review approved F1-8 and closed R1/R2 at delivered HEAD `4da0501f65821831a710335eb2c326c944e9c686`. It checked the original red evidence, 41/41 + 59/59 logs, the limited review, all 67 manifested repair-package members, and statically inspected the three changed Python files. This records the external review's stated scope; it does not claim another independent Home test run.

At closeout the original branch is `agent/whole-mind-f1-8-action-runtime-20260928`, the checkout was clean, and remote main remained `2e96e4242a8bb31e6ae823b728e46c5226dc425d`. All 43 cumulative changed files match the delivered review manifest. Runtime/SQL/tests remain exactly as reviewed at `7f7e16b4612faf116f306405c59672063c5c2949`; only `PROJECT_STATUS.md` and this record differ after that commit. No F0, migration 0001–0015, dependency, provider or budget change is authorized or made by this closeout.

Preserve the precise evidence boundary: **851/851 @ f46923ee133a0aadaa86a3938ebbdd07e91fe4c0** is pre-R1/R2 full-backend history; **41/41 + 59/59 @ 7f7e16b4612faf116f306405c59672063c5c2949** is the post-repair targeted/related evidence, including real encrypted restore. Original pre-review findings, fixture failures, R1/R2 red tests and fixes remain above and in the unchanged review artifacts. Pure status-document closeout requires diff-check and repository/version hygiene, not another backend or frontend run.

Current outcome: **APPROVED FOR MERGE CLOSEOUT / 外部终审通过，待 PR 合并**. This authorization permits one docs-only local commit, push of the existing construction branch and one PR to main, **not automatic merge**. Production durable Active remains **blocked**; Stage 2D **INCOMPLETE**; D-1C deferred to Move-in Gate; F1-9 **NOT STARTED**. No real life provider, natural-language authority classification, real-provider exactly-once, human-read claim, new donor or device exercise is implied. Stop after PR handoff.
