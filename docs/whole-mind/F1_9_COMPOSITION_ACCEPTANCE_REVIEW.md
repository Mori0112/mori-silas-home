# F1-9 Composition Acceptance — implementation / review record

Status: **NOT APPROVED / 待外部终审**. One B1/B2 package; not F1 COMPLETE, production activation or F2 implementation. Production durable Active remains blocked; Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate.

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

F0 verdict vocabulary stays NOT RUN / FAIL / SHADOW ONLY / ACTIVE ELIGIBLE. Current package is awaiting external review, not a production ACTIVE ELIGIBLE decision. Controlled READY fixtures are not deployment grants. No front-end run is planned: public Home schema and frontend files are unchanged, existing backend Home protocol regressions apply. One frozen full-backend run is required after pre-review because shared composition code changed.

## Independent pre-review and final freeze

One read-only independent agent (Kepler) reviewed cumulative base→`82fdd9d58e5cc324ae897b36f3f6fdc08606d057`, affected contracts and test fixtures; no edits/tests/private-data access. Two P2 findings were returned and preserved verbatim in `independent-pre-review.md`:

1. New read slices incorrectly used Budget command's default 64 KiB decoder rather than the existing finite Scene Snapshot limit. Real Home multibyte input and the pre-existing maximum Scene encrypted-restore fixture confirmed it. Both decoding sites now explicitly use `MAX_SNAPSHOT_BYTES`. Existing byte-scope/final request limits still apply; no policy or budget increase. The 100000/60000 limits in the paired tests are explicitly controlled configurations, not production allocations.
2. Python container equality accepted JSON number→boolean changes (`1 == True`) in final messages. Canonical type-sensitive comparison now binds messages, scope pins, issuer-held permission and slots; Scene fence requires an actual integer. Real adapter mutation tests assert refusal with zero reservations and zero dispatch; permission/slot type aliases reject before owner access.

The same reviewer completed bounded follow-up of these changes at `a5cd8db366ad8310b2733154c355ca51b27f961a`, not a second broad review. Both P2 closed; no remaining blocker/high/medium found in this limited scope. Reviewer also read the actual 47/47 log and its clean identical start/end SHA; result preserved verbatim in `independent-limited-review.md`. All red logs remain, including fixture errors and the 118-test partial failure. Runtime/code/tests are frozen after this minimal repair; full-backend validation is still pending at this checkpoint.

Full-backend result and final per-file differences: pending at this evidence checkpoint. Historical tests above remain tied to their own commits. No push, PR, merge or production activation is authorized.
