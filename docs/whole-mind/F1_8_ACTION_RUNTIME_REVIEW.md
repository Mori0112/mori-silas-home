# F1-8 Action / Outbox / Outcome — implementation and review record

Status: **NOT APPROVED / 待外部终审**. This is one B1/B2 package, not production activation.
Production durable Active remains blocked; Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate. F1-9 NOT STARTED.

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
