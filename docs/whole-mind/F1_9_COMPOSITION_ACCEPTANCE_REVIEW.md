# F1-9 Composition Acceptance — implementation / review record

Status: **NOT APPROVED / 待外部终审**. One B1/B2 package; not F1 COMPLETE, production activation or F2 implementation. Production durable Active remains blocked; Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate.

Current supplement: **F1-9-R1 locally repaired / pending external limited final review**, runtime/test `76c95bab771b529cee7086de2a560cd25a92bbdc`. See the appended R1 section. All earlier freeze/closeout statements below describe the original `938f6894` delivery, not the later R1 code change. In particular, **889/889 is pre-R1 evidence only**.

## Authority and baseline

- Base: `e6aaa199272526d10276c3163455985b5a29201d`, PR #38 merged F1-8. Remote main rechecked unchanged before work. Non-forced fetch obtained this exact merge object; tree `6f1cbde76889f25556e467911126f8ca217e25a3`.
- Branch: `agent/whole-mind-f1-9-composition-20260928`; isolated `.worktrees/f1-9-composition`. All earlier worktrees, untracked materials and evidence retained; no reset/clean/stash or remote/auth changes.
- Approved plan: `F1-9_STAGE_A_PLAN.md`, **29494 bytes**, SHA-256 `bc6647cb2ae6feee58d566ed127ac29e3a93ec3924602a8174eff4192226a1c4`. Original remains outside Git in the Stage A delivery directory; bytes rechecked.
- Original Stage A ZIP SHA-256 `83fe5f90641989df5010e65afe470161f0e3e15dbce2e83a8daf744f657380c2`. Both Markdown documents read and checked: 15234 bytes / `1d30d676f0daaf5fc580d95375153566d639d03a9cee21c1e6ac18e75cd99599`; 11016 bytes / `163b2570bae443aa0a7f6054d6c8c8ea739d3262b8ce8c25a743057779e47766`.
- Mori's 2026-09-28 Stage B authorization in this conversation approves W1–W5, transient read interfaces, evidence-first W4 repair, one read-only pre-review, one frozen full backend run and local commits. No separate original authorization file was supplied: no invented original-file fingerprint. Its two decisions are preserved below. Original A stop conditions are lifted only within this B authorization.
- F1-8 historical results remain **851/851 @ f46923ee before R1/R2**, then **41/41 + 59/59 @ 7f7e16b**. These are not F1-9 results. The old F1-8 worktree is unchanged.

## Implementation and trust boundaries

Only three runtime files change: new `read_boundary.py`, `scene_runtime.py` consumption seam, `budget_dispatch.py` same-transaction validation and late accounting guard. No F0, migration 0001–0015, recovery format/inventory, database connection strategy, frontend, public API schema, provider protocol version, budget policy/units or production activation changes.

### B1 / W1: controlled source reads, not Memory Recall

`AcceptedSourceReader` is issued by the real current `SceneExecution` from its owner-validated frozen Snapshot; its `RecallPermission` is an ephemeral **accepted-source-permission-v1**, not search permission from a caller's role. Exact issuer-held grant and slots are checked before owner reads. Subject, Scene, Attempt/request, fence/epoch, snapshot, capability/configuration, chain, pinned source set, visibility, purpose, validity minimum and byte scope are bound. Search remains unsupported. No new Evidence, fake future owner, Context truth store or durable class exists.

`ContextSlot` uses **accepted-context-slot-v1** with provenance, exact raw-evidence pin/version, canonical material, omission/expiry and overlapping role booleans. `required`, `optional`, `authority_critical` are not an exclusive enum. A missing critical-only slice blocks its privileged use, not unrelated ordinary use; required material follows the existing controlled path's refusal policy. Accepted batch is required; history is explicitly omitted/not_installed with no invented owner. No optional ranking or Memory Recall is implemented.

Current eligibility is an owner-gate requirement, not a cached allowed flag. Initial materialization rechecks the pinned dependency gate; final reserve/handoff rechecks Scene authority and the real owner gates inside Budget's existing accepting transaction. Scene/Cause/Decision/scope/constraint gates remain at their actual final uses. No slot can replace them. Critical facts are not copied into a new central owner or sent as synthetic psychological content.

The actual adapter request must contain the exact permitted messages, closed existing fields and Scene scope. Input mutation, extra unscoped fields and scope/config mismatches refuse before dispatch. The same immutable wire is measured and handed off; output bytes and tool definitions keep existing adapter checks. Read scope's 300000 ms engineering lifetime is distinct from renewable Scene leases; every use still requires current Scene authority. Expiry/clock regression refuses this operation, not a permanent source/Scene invalidation. This is not a new spending allowance, product UX setting or silent extension of a lease.

### B1 / W4: late accounting and deployment permission

Real temporary fully migrated Home + two actual app instances confirmed a defect: after another instance entered Off/Shadow/durable-blocked, the old worker's post-handoff settle/unknown accepted an extra Budget event using only its local enabled flag.

Minimal repair reuses existing `accounting_guard` (`enabled` plus current ingress/deployment check), evaluated by Budget authority before and inside the transaction. It does **not** require the old Scene/Attempt author to remain alive, or demand the old Budget execution epoch forever; legal Active restart/cancellation late-accounting regressions still pass. No Budget reducer/state transition changed. No Off carve-out added.

If current acceptance authority is missing, the already durable handed_off hold remains; no refund, new send or fabricated final consumption. A controlled Action receipt obtained externally but denied during disabled mode is accepted idempotently through the **new currently authorized app-owned evidence port** after Active returns. It retains the same Action/reservation and does not restore Scene authorship. For an interrupted model call with no retrievable trusted usage, retained hold/unknown is conservative accounting, not claimed exact final usage or a new universal receipt inbox.

### B1/W2–W3 and B2/W5: reuse actual owners

- Real `/turns` and existing `run_nonchat` race in both directions on the same Subject, different connections. Nonchat uses an A2-owner-backed current authorization callback, real Evidence and the same Budget composition; it creates no fake turn. This is the existing controlled local proposer, not a new production Background/Wake service.
- Existing three controlled protocols stay separate. Missing Action composition refuses new Scene/Commit/Action/dispatch; startup control bookkeeping is not claimed to be a new domain result. No generic capability registry/factory is added.
- Explicit controlled Cause authority records a real root revocation after delivery reservation, before actual typed-worker T3. The gate refuses dispatch, owner history survives, only proven-unsent hold is released. Hook completion and persisted revocation are asserted outside swallowed worker exceptions.
- Off/Shadow/blocked old Action ingress cannot dispatch, retry, query, apply boundary commands or accept evidence. Already crossed external handoff can still have real acceptance/effect/delivery; stopping mode does not unsend it. Evidence/usage acceptance requires its own current authority.
- Pending scope notification + Home completed + Action unknown survives ordinary restart, later source withdrawal and a **real encrypted backup/restore**. Pending constraint and original chain survive; restored ledger quarantine blocks costed query. Existing cross-page/indexed late-evidence and maximum-shape tests are reused, not replaced by a summary count.

## Evidence and failure history

All listed logs are preserved unmodified in ignored `outputs/` and included by explicit allowlist in the final evidence packet. Each runner log records full clean HEAD, actual command, UTC start/end and exit code. Tests use existing Python **3.12.14**, SQLite **3.53.1**, FastAPI **0.139.2**, Pydantic **2.13.4**, Uvicorn **0.51.0**, cryptography **50.0.1**, b2sdk **2.12.0**, existing age **1.3.2**. Existing supported PYTHONPATH transport site is reused; nothing installed/upgraded. Initial convenience import of unused httpx failed; the project uses its existing ASGI harness and does not require httpx. No environment repair was performed.

|Log|Tested commit|Actual result / interpretation|
|---|---|---|
|w4-red.log|`dcb6a0d568a467b7ffefefc11bde06e507ba9e5f`|6 errors: new fixture incorrectly assumed pool `home:1` under a real clock. Not accepted as defect reproduction.|
|w4-red-02.log|`7bf967a2083a6712b501cdb9871908764aee0f1a`|6 failures: fixture reads actual reservation pool IDs; each disabled return creates unwanted Budget event (5 vs 4). Actual W4 reproduction.|
|w4-green.log|`84a5bb27c16328eb6270d6331976c56d0a6355e9`|30/30, mode witnesses + Scene boundaries + Budget review + retry-gap, including normal Active restart and lawful late settlement.|
|w1-first.log|`b66641e766e8ceb09ee6485c1d2a0ebe191957e2`|15 run / 14 pass / 1 fail: new read permission expiry incorrectly tied to short renewable Scene lease; pre-existing preparation-heartbeat regression detected it.|
|w1-w2-green.log|`ffa8c3e6ff55b2ec54eac4255ce8dc275743a4e1`|18/18; read lifetime separation, current Scene authority still checked, actual entry contention and adapter consumption.|
|w3-w5-first.log|`ce600701381cdcca3816914d88b68049bb189775`|3/3; Cause→T3, disabled old delivery vs legal later evidence, pending notice/unknown real encrypted restore.|
|composition-targeted.log|`33a02a23fda4d702c3c512526523164a01d09b9b`|38/38; W1–W5 and Scene/Subjective freshness/F1-8 final-review regressions.|
|w1-extra-material-red.log|`309f95fd7d1c7d3137560da49eeb4db085536874`|1 failure: comparing accepted messages alone failed to reject a new unscoped top-level payload field.|
|composition-pre-review.log|`82fdd9d58e5cc324ae897b36f3f6fdc08606d057`|39/39 after closing request/Scene field shape; no runtime test claim beyond these modules.|
|composition-related.log|`b1d03a214ed8011f8c33fe1e2dda173f362647dc`|118 run / 117 pass / 1 error (915.509 s): existing maximum Scene input encrypted-restore case hit the new 64 KiB decoding error. Remaining Budget/Scene/Subjective/Action/CR-R1/DI final-review regressions passed. Not reported as all green.|
|pre-review-red.log|`a4ee0fc59248e8bef67bf4cca7d72333ca520b74`|6 run / 5 failures / 1 pass: both independent P2 reproduced, including numeric/boolean aliases in payload and issuer-held permission/slot. Byte-scope refusal control passes.|
|pre-review-green.log|`a5cd8db366ad8310b2733154c355ca51b27f961a`|47/47 (43.582 s): six direct reproductions, W1–W5, Scene dispatch/maximum input encrypted restore, Subjective freshness and F1-8 R1/R2. Clean identical start/end HEAD.|
|full-backend-frozen.log|`8c8ada990bbcdf984dcb30e6e8d5397ac52b6ec0`|**889/889**, no skips, 4728.413 s, exit 0. One frozen full backend: 2026-09-28 13:23:02.8728851Z–14:41:56.5394419Z. Clean identical start/end HEAD; no code/SQL/test changes during or after this run.|

## Seven-layer evidence mapping and exclusions

|F0 Acceptance layer|Actual paths and evidence|
|---|---|
|1 contract/unit|`test_composition_reads`: scope/version/field/operation rejection; overlapping roles and operation-specific critical failure. Existing Budget/Scene/Decision/Action validators remain.|
|2 real repository|All new integration tests initialize the full 0015 temporary Home file and use actual repositories; independent event/projection/hold readback. No dict sink or mocked schema. Existing immutability/checksum/recovery tests remain applicable.|
|3 concurrency/final transaction|`test_composition_entries`: real overlapping chat/nonchat claims, one current Subject Scene. Existing process claim and R1 gate-expiry tests retained. `test_composition_delivery` crosses real typed T3 with a separately committed Cause revocation.|
|4 crash/recovery|New pending/unknown encrypted restore supplements existing Action nine real process-exit boundaries, cross-page/max-shape restore, BUD-R1/SCN-R1/CR-R1. New test does not claim to kill a process at every old boundary again.|
|5 entry-to-sink|Real Home ASGI create + actual Scene/Budget/Commit owners; app-owned ActionIngress for delivery/evidence/query/boundary. Independent provider process/database readback. Existing nonchat local ingress remains explicitly controlled, not a fake chat or production Wake.|
|6 adversarial authority|Exact unissued/changed scope refusal before owner SQL, unknown Recall operation, material injection rejection; actual source/Cause checks at final owner boundaries. Cross-Subject/scope/pin tests retained from prior packages.|
|7 mode/degradation|Six late-budget disablement witnesses plus old typed Action ports under all three disabled modes; ordinary Off/Shadow baseline regressions reused. Optional omission does not imply authority; existing optional Subjective failure/independent reply tests retained.|

Named post-F1 exclusions (not blanket N/A): Memory storage/real Recall and Context ranking are F2; Self/Person/Relationship/Emotion/Thought semantic owners are absent future domains; Thread/Dream/Wake/Agency are uninstalled future ingress/owners; real provider/token/price/life adapters are unsupported. No fake empty reader proves their absence. Existing canonical F1 paths are not exempted from entry/sink/recovery proof.

F0 verdict vocabulary stays NOT RUN / FAIL / SHADOW ONLY / ACTIVE ELIGIBLE. Current package is awaiting external review, not a production ACTIVE ELIGIBLE decision. Controlled READY fixtures are not deployment grants. No frontend tests were run: public Home schema/frontend files are unchanged and the frozen backend run includes real Home API/error/retry/degradation regressions. The single required frozen full backend is complete; no historical total is substituted for it.

## Finite P0–P5 acceptance trace

The controlled configuration is the existing immutable `controlled-byte-config-v1` Budget policy plus each explicitly named capability and the current app-owned A2/Scene gates; Action adds the frozen `controlled-action-test-v1` gate. READY is a test fixture only. Whole-test commands and full SHA are in the raw logs, not inferred from a current file name.

|Path / capability|Actual entry and owner/sink|Named evidence / limit|
|---|---|---|
|P0 ordinary Home Off / Shadow / blocked|Real Home ASGI create/retry → original TurnRepository/provider; no new Scene or Budget content authority|Full run: `test_budget_dispatch.test_off_shadow_blocked_zero_budget_access_and_off_reply_unchanged`, `test_budget_review_findings.test_blocked_regenerate_retry_keeps_original_nonadmission_path`, existing Home API suites. Not a new Off write exception.|
|P1 controlled-provider-v1 chat|Home create → A2 → Scene frozen Snapshot → AcceptedSourceReader → measured Budget dispatch → actual reply owner|47/47 log: `test_composition_reads.test_real_provider_consumes_issued_batch_not_recall`; six `test_composition_review` cases; `test_scene_dispatch`. Payload type/mutation and byte-scope refusal assert zero dispatch and zero reservations; forged grant/slot checks independently assert rejection before owner access.|
|P2 controlled-provider-v1 nonchat|Existing `run_nonchat` proposer with owner-backed current A2 check, same Scene/Budget owners, no fake turn|47/47: `test_composition_entries.test_chat_claim_blocks_real_nonchat_without_fake_turn` and inverse. Real separate connections and deterministic overlap, not a new Wake/HTTP production entry. Existing Scene process tests cover process claim/fence mechanics.|
|P3 controlled-subjective-v1|Real Home → same read seam → SubjectiveCommit/Decision → final transactional reply acceptance|47/47: `test_subjective_and_action_use_same_read_seam`, `test_subjective_freshness`; full run includes `test_subjective_boundaries` required/optional rollback and foreign-scope refusal. This does not implement psychological owners.|
|P4 controlled-action-v1, publish_note / announce_scope_restriction|Real Home T1 → app-owned ActionIngress typed ports → DeliveryRuntime T3/Budget → independent local provider DB → Outcome/scope/constraint owners|47/47: `test_cause_revocation_after_reserve_blocks_actual_typed_delivery`, three `*_old_ports_preserve_inflight_and_authorized_late_receipt`, F1-8 `test_action_final_review`; full run includes `test_action_runtime` and nine process-exit boundaries. Two operations only; no real life service.|
|P5 pending / recovery|Actual Scene effects readback, Action owners, same-chain Budget, strict encrypted backup/restore|47/47: `test_pending_notice_unknown_restart_withdrawal_and_real_restore` plus Scene maximum input restore. Pending constraint/unknown/withdrawn-source composite is additional evidence, not proof that every refusal is caused solely by quarantine. Existing `test_action_recovery.test_max_supported_record_cross_page_real_encrypted_restore_and_quarantine` and Budget restore tests independently isolate quarantine. No paid query is enabled for recovery.|

W4 model-call late settle/unknown is separately proved by all six `test_composition_modes` cases in the 47/47 log; lawful Active restart and Scene-lost-authorship settlement remain covered by `test_scene_boundaries.test_new_epoch_rejects_old_reply_but_preserves_settlement` and `test_cancel_after_handoff_blocks_reply_but_settles_late_usage` (117 passing cases in the earlier related run, then the frozen full run).

## Independent pre-review and final freeze

One read-only independent agent (Kepler) reviewed cumulative base→`82fdd9d58e5cc324ae897b36f3f6fdc08606d057`, affected contracts and test fixtures; no edits/tests/private-data access. Two P2 findings were returned and preserved verbatim in `independent-pre-review.md`:

1. New read slices incorrectly used Budget command's default 64 KiB decoder rather than the existing finite Scene Snapshot limit. Real Home multibyte input and the pre-existing maximum Scene encrypted-restore fixture confirmed it. Both decoding sites now explicitly use `MAX_SNAPSHOT_BYTES`. Existing byte-scope/final request limits still apply; no policy or budget increase. The 100000/60000 limits in the paired tests are explicitly controlled configurations, not production allocations.
2. Python container equality accepted JSON number→boolean changes (`1 == True`) in final messages. Canonical type-sensitive comparison now binds messages, scope pins, issuer-held permission and slots; Scene fence requires an actual integer. Real adapter mutation tests assert refusal with zero reservations and zero dispatch; permission/slot type aliases reject before owner access.

The same reviewer completed bounded follow-up of these changes at `a5cd8db366ad8310b2733154c355ca51b27f961a`, not a second broad review. Both P2 closed; no remaining blocker/high/medium found in this limited scope. Reviewer also read the actual 47/47 log and its clean identical start/end SHA; result preserved verbatim in `independent-limited-review.md`. All red logs remain, including fixture errors and the 118-test partial failure. Runtime/code/tests stayed frozen after this minimal repair through the complete 889/889 run.

The full-test commit differs from the final runtime/test commit only in this evidence document. Final closeout after the full run changes **only PROJECT_STATUS.md and this document**. The packet exports exact per-file differences and patches from every tested commit, including the full freeze, to final HEAD. All 0001–0015 migration bytes, F0 contracts and production gates remain unchanged. Remote main was read back again after the full run and remains the exact approved base.

The final packet is an explicit file allowlist: cumulative base→HEAD patch, changed files/stat/history, exact Git state, approved plan copy, this record/current status, controlled raw logs and the one pre-review/limited follow-up. Its manifest records byte lengths/SHA-256; ZIP members are checked against it. Patch application is checked against an isolated index loaded from the exact base, without modifying any checkout. No database, provider store, key, .env, dependency tree or hidden reasoning is packaged.

Local implementation/validation is handed back **NOT APPROVED / pending external final review**. It is not F1 COMPLETE or ACTIVE ELIGIBLE. No push, PR, merge, production activation, F2 work or D-1C equipment exercise was performed.

## 2026-09-28 external F1-9-R1: read engineering bound vs final wire budget

### Scope, baseline and original evidence

Mori authorized only this finding and a minimal repair, targeted regressions and one bounded read-only difference review. Input ZIP SHA-256: `7b585caa13d2a14d3e483ce6ec9c6cd9fc1169bcc466da0d5a9e34118451e14f`; all seven members in its manifest passed length/hash verification. Both instruction Markdown documents were read. The supplied witness is 5294 bytes, SHA-256 `b4e37c600ef6d3989230d4d41b4d8402752f68d44edeb47cda3edb93e0f2faa3`.

The original worktree/branch was retained, initially clean at reviewed HEAD `938f68949cffed0f07c7b7084b6aa9181e64fa5e`. Remote main read back unchanged at `e6aaa199272526d10276c3163455985b5a29201d`. No new worktree, rebase/reset/clean/stash, credential/remote change or wider implementation was performed. Original packet `F1-9-review-20260928-938f6894.zip` (379550 bytes, SHA-256 `0571fc114fe7612e28de8be8cf18a5f505d3cbae19ce8e3e9cc831ee5eaea817`) and all earlier red/green logs remain intact.

Original **889/889** remains bound only to `8c8ada990bbcdf984dcb30e6e8d5397ac52b6ec0`, whose code/test content matched prior runtime `a5cd8db366ad8310b2733154c355ca51b27f961a`. This R1 runtime change has new targeted evidence, not a new full-backend verdict.

### Real reproduction before modification

The package's unmodified test ran from ignored outputs at the exact clean reviewed HEAD using the existing supported Python 3.12.14 / SQLite 3.53.1 and the existing fully migrated Home ASGI fixture, actual Scene/Raw Evidence/Budget owners and controlled adapter. No SQL-forged source, fake authority, modified trigger or policy increase was used. The external reviewer's isolated measurements are not substituted for these real Home measurements.

|Actual `/turns` batch|Full internal snapshot messages|Final adapter wire|Output reserve|Actual aggregate / unchanged limit|At reviewed HEAD|
|---|---:|---:|---:|---:|---|
|16 × 100 ASCII|10721 bytes|3854 bytes|1000 bytes|4854 / 10000|Incorrectly failed before dispatch|
|16 × 700 ASCII|20321 bytes|13454 bytes|1000 bytes|14454 / 10000|Refused, as required|

`r1-reviewed-head-red.log` preserves the original 1 fail / 1 pass. A separate read-only observing wrapper rethrew every original exception, then asserted outside the application's exception handling that the actual cause was `SceneError: Read scope byte bound exceeded`; `r1-reviewed-head-cause.log` again records 1 fail / 1 pass at the same clean reviewed HEAD. The diagnosis is not inferred only from the generic `SCENE_RECOVERY_REQUIRED` HTTP result. The wrapper source is included as controlled evidence, not installed runtime code.

### Minimal repair and unchanged safety boundaries

Only `backend/app/whole_mind/read_boundary.py` runtime changes: the issuer's ephemeral `RecallPermission.max_bytes` now uses existing `scene.MAX_SNAPSHOT_BYTES` (1048576), the same finite canonical-message-body engineering bound already enforced by `scene.validate_snapshot`. It no longer mistakes full provenance serialization for provider spending. No Scene supported shape, decoder, source pin, slot content, identity/version binding, grant lifetime or owner authorization check is removed or increased.

Final provider spending is still measured after actual adapter assembly and Scene scope insertion in `budget_dispatch.py`. The unchanged Budget reducer checks `input + output <= request_limit`, plus the original chain/shared-pool limits, before reservation. Final wire, output bound, tools, canonical type-sensitive material and Scene scope validation remain at the existing accepting transactions. No Budget policy/reducer, SQL, migration 0001–0015, recovery inventory/version, F0, connection strategy, provider protocol, public API or production gate changes. Existing unknown/late-accounting protection is untouched.

`backend/tests/test_f1_9_read_byte_boundary.py` carries the two supplied scenarios with passive observations added: successful reads retain every canonical snapshot field, slots retain the same source material, the bound is exactly the existing Scene bound, actual dispatched bytes match the original adapter's wire, and the settled reservation binds those exact input bytes/output reserve/digest. Assertions run outside swallowed application hooks. The overbudget case reaches the authorized read/final reserve path but retains zero dispatch and zero reservation. The supplied unmodified test is separately rerun, avoiding reliance solely on the adapted fixture.

### New version-bound evidence and verification scope

All new execution headers record full clean starting/ending SHA, command and UTC times. The runner and environment readback are included; no dependency installation or real private data/provider was used.

|Log|Tested SHA|Actual result|
|---|---|---|
|r1-reviewed-head-red.log|`938f68949cffed0f07c7b7084b6aa9181e64fa5e`|2 run / 1 pass / 1 failure; original supplied real Home reproduction.|
|r1-reviewed-head-cause.log|same reviewed HEAD|2 run / 1 pass / 1 failure; exact read-bound exception independently observed outside app handler.|
|r1-targeted-green.log|`76c95bab771b529cee7086de2a560cd25a92bbdc`|66 run / 65 pass / 1 import error, 31.266 s. Despite its premature filename, **not green**: command misspelled `test_budget_retry_gap_review` as `test_budget_retry_gap`. Original log unchanged; no runtime/fixture repair for this invocation error.|
|r1-targeted-confirmed.log|same repaired runtime/test SHA|**73/73**, no skips, 42.493 s, exit 0; corrected finite module list, clean identical start/end SHA.|
|r1-supplied-witness-green.log|same repaired runtime/test SHA|**2/2**, 0.781 s, exit 0; unchanged supplied witness. These overlap the two integrated cases, not 75 distinct tests.|

The 73-case scope is exact: `test_f1_9_read_byte_boundary`, five `test_composition_{reads,review,entries,modes,delivery}` modules, `test_scene_dispatch`, `test_scene_recovery`, `test_scene_boundaries`, `test_budget_dispatch`, `test_budget_retry_gap_review`, `test_subjective_freshness`, `test_action_final_review`.

This covers the positive and true-overbudget batches; numeric/boolean aliases and payload tampering; chat/nonchat/Subjective/Action shared reads; current source/Scene checks; W4 disabled-mode late accounting; normal Active restart and lawful late settlement; BUD-R1 retry gap; F1-8 R1/R2; maximum supported Scene input plus real encrypted backup/restore, strict owner readback and old-backup quarantine. The existing maximum-shape fixture's separate policy is unchanged; it is not used to make the new 10000/1000 R1 witness pass. That fixture also rejects one-byte-oversized Snapshot input. There is no full-backend or frontend rerun: the repair is one ephemeral read-bound assignment, not a changed durable contract or public protocol. No claim of new full 889/889 is made.

### Bounded review and handoff

One read-only independent reviewer (Kepler) reviewed `938f6894` → `76c95bab`, the directly affected source/Budget/Scene boundary and fixture observations, then read the new raw logs. No remaining blocker/high/medium was found in this R1-limited scope. The review is preserved in `r1-independent-limited-review.md`; it is not external final approval or a broad fresh audit. The reviewer did not edit files, run tests or access private data.

After the tested runtime/test commit only `PROJECT_STATUS.md` and this record are updated. Supplemental delivery contains the reviewed-HEAD repair patch and complete merged-base cumulative patch, changed files/stat, exact Git state/history, old/full/new tested-version differences, all R1 failure/error/success logs, the supplied witness and observing wrapper, bounded review, manifest and hashes. Both patch bases are checked using an isolated index; no checkout is reset or altered. Existing earlier evidence is retained and identified rather than relabeled. Outputs, probes, database/provider stores, credentials, .env and dependency directories are not tracked or packaged as runtime data.

**NOT APPROVED / 待外部限定终审**. Production durable Active blocked; Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate; F2 not started. No push, PR, merge, production activation or F1 COMPLETE declaration.
