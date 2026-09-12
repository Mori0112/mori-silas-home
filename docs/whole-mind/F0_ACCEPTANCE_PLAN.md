# Whole Mind F0 Acceptance Plan

> Status: first review draft · acceptance constitution for F1–F6
> Parent: [F0 Implementation Contract](F0_IMPLEMENTATION_CONTRACT.md)

## 1. Evidence rule

Completion is a claim about a production capability, not the presence of code.

- Green unit tests do not prove a production capability.
- A fake repository does not prove an authoritative sink.
- A class, file, schema, migration, route, or helper existing does not prove that the production path uses it.
- A donor's tests or local success do not prove Home authority.
- Every Active capability requires evidence through its real production ingress, owner checks, transaction boundary, authoritative sink, recovery behavior, and feature snapshot.

An **authoritative-sink test** exercises the repository/store and canonical owner that production actually uses, then reads back and validates the committed identity, version/fence, provenance, and state through an independent authoritative path. A detached helper or same-shaped fixture is insufficient.

Identity/owner obligations are in [F0_IDENTITY_OWNERSHIP.md](F0_IDENTITY_OWNERSHIP.md), transaction obligations in [F0_TRANSACTIONS_RECOVERY.md](F0_TRANSACTIONS_RECOVERY.md), mode/ingress obligations in [F0_FLAGS_ENTRY_GATES.md](F0_FLAGS_ENTRY_GATES.md), and cross-stage semantic shapes in [F0_TYPED_INTERFACES.md](F0_TYPED_INTERFACES.md).

## 2. Seven acceptance layers

| Layer | Purpose | Must prove | Allowed fakes/test doubles | Does **not** count as completion evidence |
|---|---|---|---|---|
| 1. Contract / unit | Prove local types, validators, state transitions, and pure policy | Invalid aliases/capabilities rejected; state machines total; deterministic idempotency/fence rules; no forbidden transition | Clock, ID generator, pure model/parser fixtures, narrow provider responses | Unit-green alone; tests that only assert field presence |
| 2. Repository / real SQLite | Prove owner and persistence semantics | Real migrations/repositories, constraints, versions, provenance, unique/current invariants, rollback, readback against a temporary real SQLite file | Temporary filesystem/database path; deterministic clock/IDs | In-memory dict, fake repository, SQL mock, detached schema |
| 3. Transaction / concurrency | Prove competing work cannot split authority | Compare-and-commit, one active Scene per Subject, stale fence rejection, atomic reservation/effect acceptance, duplicate request convergence | Thread/process harness; controlled barriers | Sequential tests; preflight check without competing commit |
| 4. Recovery / crash | Prove honest restart and side-effect handling | Crash at every material boundary; same Scene/Action/Budget identity; separate acceptance/effect/delivery evidence; no fabricated inner state; unknown/reconciliation; no duplicate effect | Fault injection, process kill, deterministic provider query double with real outbox DB | Catching exceptions in one process; resetting fixture state |
| 5. Production-path integration | Prove the real application entry reaches the real owner/sink | Current/future typed ingress, dependency injection, production orchestrator, repository, response/degradation, independent sink readback | External provider/tool transport may be a protocol-faithful test server | Calling a service/helper directly; route with fake repository; donor demo |
| 6. Adversarial authority / provenance | Prove ordinary actors cannot forge authority or self-amplify | Fake roles/roots rejected; pinned dependency lineage and invalidation gates preserved; Self suspension closure; UI/provider/scheduler boundaries; presentation separation | Malicious input fixtures and untrusted caller stubs | Happy-path permission tests; trusting a caller-supplied role label |
| 7. Flag / Shadow / degradation | Prove staged activation and isolation | Off equivalence; Shadow non-effects/non-promotion; per-capability Active; authority-critical fail-closed; Mind failure isolation | Forced subsystem failures and deterministic flag snapshots | One global on/off smoke test; logs alone; manually observing a reply |

Layers are cumulative. A capability may mark a layer not applicable only with a written rationale approved in its evidence packet; it cannot skip production-path or authoritative-sink proof when it writes canonical state.

## 3. Required proof by boundary

### 3.1 Identity and ownership

Tests MUST demonstrate that:

- one `SubjectId` persists across new Sessions and non-chat ingress;
- Session/Scene/turn/person identifiers cannot be substituted for Subject identity;
- typed IDs cannot alias one another at owner APIs;
- only the declared owner commits each fact;
- proposal, read, write, resolution, and presentation capabilities are independently enforced;
- Provisional Constraint has one canonical registry while domain owners can authorize only scoped resolution events;
- Self, Person, and Relationship remain separate owners;
- `SelfSuspensionRecord` is independent from `SelfCandidate` and the Self row, and only the same Self owner can disposition it;
- UI, Life View, Memory Explorer, provider, scheduler, and capability adapter cannot perform forbidden writes.

### 3.2 Transactions and side effects

Tests MUST demonstrate short local transactions, stale rejection, idempotent replay, stable logical Action identity, outbox acceptance before dispatch, separate local cancellation and remote evidence axes, honest `unknown`, reconciliation, and preservation of a possible/accepted/committed/delivered external effect after local failure.

For Subjective Commit, acceptance MUST prove that reply/final text and the effect envelope are parallel, effects cannot be backfilled from text, and duplicate materialization converges on the same commit identity.

### 3.3 Ingress and modes

Tests MUST demonstrate:

- current Home chat production entry integration where used;
- non-chat typed ingress without a fabricated chat turn;
- legacy `/api/chat` cannot obtain Mind authority;
- scheduler/wake ingress can propose work but cannot write subjective state;
- Off preserves ordinary chat behavior;
- Shadow changes no canonical timeline, reply, ordinary context, Action, or durable subjective history;
- shadow artifacts cannot be promoted/recovered/imported as canonical history;
- Active is restricted to the accepted capability and exact flag snapshot.

## 4. Adversarial case catalog

Every relevant capability must select and execute cases from this catalog. F1 foundation capabilities MUST cover all applicable cases.

| Attack/failure case | Required result |
|---|---|
| Caller supplies a fake role/capability | Reject before owner write; audit the attempted boundary violation |
| Caller supplies a fake cause/root or `CauseReceiptId` | Reject; ordinary caller cannot mint independent support |
| Authority-critical dependency is missing/unknown | Fail closed or require revalidation; never assume independence/validity |
| Stale Scene epoch/fence | Reject commit/action; stale worker cannot regain authority |
| Worker A loses lease/heartbeat, worker B claims a new epoch/fence, then A revives and attempts commit or Action prepare | Reject both stale operations; no split authority |
| Stale candidate/owner version | Reject with typed reason; no silent rebase |
| Duplicate recognition under new object/Scene/ID | No new independent reinforcement credit |
| Retrieval/access count attempts reinforcement | Ranking/telemetry may change only within its non-authoritative domain; no maturation write |
| Model's own output is reingested as external support | Preserve derived/self origin; deny automatic independent cause |
| Duplicate Action or changed Attempt/request ID | Converge on the same `ActionId`/outbox or reject conflict; no duplicate side effect |
| Provider timeout / unknown side effect | Keep `unknown`, conservative debit/constraint, and reconciliation; no blind success/failure/retry |
| Provider accepts request, then response is lost | Preserve `provider_request_accepted` only when independently evidenced; never infer effect or delivery; otherwise remain `unknown` |
| Effect commits, but delivery receipt is lost | Preserve `effect_committed`; keep delivery evidence `unknown`; do not collapse to `delivery_confirmed` or failure |
| Cancellation arrives after local loss-of-cancellation guarantee | Record cancellation request but reconcile remote evidence; do not claim cancellation prevented effect |
| Crash between accepted, `effect_committed`, and `delivery_confirmed` | Recover the same logical Action and each distinct evidence state; query/reconcile before any permitted retry |
| Provider cannot query outcome | Permit long-lived `unknown`; block blind retry without proven idempotency; no false confirmed/failed collapse |
| New work ID attempts to reset budget | Inherit canonical Budget Chain; reject/reset attempt |
| Components pass separate limits but capsule, tail, Recall, ContextSlots, tool schema, and recovery material exceed the final Scene envelope together | Apply declared optional degradation and remeasure, or block dispatch; never exceed the Scene ceiling |
| A previous request or Scene used Deep and later work claims that allowance | No inherited entitlement beyond the current SceneContract and within-chain authority |
| Escalation lacks a valid typed reason, Scene policy permission, or within-chain budget authority | Reject escalation and retain audit evidence |
| Scheduler/wake attempts subjective write | Reject; it may only propose input/lifecycle work |
| Frontend attempts authoritative write | Reject absent a specific authenticated command contract; read/presentation is not write |
| Provider/tool attempts persistence authority | Reject/cannot access owner sink; adapter returns typed execution material only |
| Legacy `/api/chat` attempts Mind authority | No canonical Mind write or Subjective Commit path |
| Shadow data leaks into canonical history | Reject by type/capability/provenance; shadow remains discardable |
| Summary/projection generation or persistence fails after reading source material | Source cursor does not advance; eligible last-known-good projection/raw tail remains recoverable; failure is observable; no false canonical projection |
| Thread is rescheduled and an older reminder fires | Reject the stale schedule version; it cannot claim wake eligibility or mutate Thread |
| Thread is closed/paused/superseded and an old reminder fires | It cannot reopen or resurrect Thread; scheduler remains proposal-only |
| Presentation projection is supplied as canonical Thought/Emotion/Desire/Self | Reject alias/type/provenance violation |
| Presentation/read layer attempts to mutate or reinforce inner state | Reject; no domain write capability |
| Final reply is parsed to reconstruct inner state | No canonical effect; only an explicit accepted envelope can write |
| Context assembler supplies omitted/stale authority-critical boundary | Related privileged commit/action fails closed |
| Source is withdrawn after an Action occurred | Preserve Action/Outcome occurrence; revalidate current meaning without deleting history |
| Source withdrawal reaches a direct dependent | Immediately quarantine/restrict current use and enqueue typed revalidation |
| Descendant is stale while invalidation propagation is incomplete | Recursive pinned-dependency gate blocks authority-sensitive Context/Recall/Agency/new durable write |
| Replacement source is offered for an old dependency | Reject silent repoint; require a new pinned edge and validation event/version |
| Revalidation succeeds or fails | Create a new validation event/version with accepted/excluded premises; preserve invalid/quarantine history; failed conclusion exits current use |
| Dependency edge or actual-input manifest is missing | Do not infer absence of dependency; authority-critical path fails closed or requires capture/revalidation |
| Premise of historical Action/Outcome becomes invalid | Preserve Decision/Action/Outcome/delivered-speech history while recomputing current-use/effect force through typed owner rules |
| Self Candidate opens suspension | Suspend old current Self without promoting the candidate; create a distinct canonical `SelfSuspensionRecord` |
| Trigger candidate is rejected, invalidated, or terminates | Create a same-owner revalidation obligation; never auto-restore or silently abandon suspension |
| Key Self evidence is withdrawn/revised during suspension | Revalidate old evidence, current source validity, and expected version/fence; stale owner cannot resolve |
| Self suspension lacks sufficient resolution evidence | Persist explicit `remain_suspended_unresolved`; no permanent silent suspension |
| Authorized new Self is accepted after suspension | Same Self owner records `superseded_by_authorized_new_self`; exactly one current Self results |
| Pending/unknown speech act followed by conflicting new Action | Current provisional constraint blocks the conflict, even with a new Action ID |
| Scene/Attempt/restart attempts to release provisional constraint | Constraint remains until accepted evidence/resolution transition |
| Provider fails before any Subjective Commit, attributable durable write, or possible external effect | Permit clean takeover from the Scene beginning under an auditable Attempt/fence and the existing subject/budget lineage |
| Provider fails after an authoritative Subjective Commit | Resume the same Scene/canonical state; reject restart and duplicate subjective occurrence |
| Provider fails after Action crosses loss of cancellation or remote effect evidence exists | Reconcile the same `ActionId`; reject Scene or Action replay |

## 5. Production-path integration standard

A production-path test MUST:

1. start at the same route/worker/typed ingress and dependency composition used in production;
2. use the immutable feature snapshot that gates the capability;
3. resolve a real `SubjectId` and applicable Scene/Attempt/Budget identity;
4. traverse the real orchestrator and canonical owner repository;
5. cross any provider/tool surface through a protocol-faithful boundary;
6. exercise the real transaction/fence/version path;
7. independently read the authoritative sink and verify provenance and identity;
8. demonstrate restart/recovery behavior where the capability can remain pending;
9. prove Off/Shadow/degradation behavior around the same entry.

For current Home facts, tests may use the actual `/api/sessions/{session_id}/turns` entry. Future Background, Dream, Recovery, or Outcome reconciliation tests MUST use their own accepted typed ingress rather than inventing a chat turn.

## 6. Acceptance evidence template

Every capability submits one versioned evidence packet containing:

| Field | Evidence to record |
|---|---|
| Capability | Name, stage, narrow semantics, owner |
| Normative contract | Exact F0/F-stage sections and invariant IDs if later added |
| Production entry | Route/worker/typed ingress and call path |
| Subject | `SubjectId` resolution and anti-alias proof |
| Scene/Attempt | IDs, lifecycle, epoch/fence, or reason not applicable |
| Feature snapshot | Mode, immutable config generation, capability/ingress gate |
| Provider/tool surface | Local loss-of-cancellation boundary; provider acceptance, remote irreversible-effect, and delivery evidence boundaries; idempotency/query support; timeout and reconciliation |
| Authoritative owner | Sole owner and allowed proposer/reader/writer/resolver |
| Authoritative sink | Real repository/store and independent readback path |
| Transaction | Atomic boundary, versions/fences, stable logical identity, local cancellation axis, remote evidence axis |
| Recovery | Crash points, checkpoint/sink behavior, unknown handling |
| Provenance/causes | Roots, typed pinned dependencies, actual-input manifest/capture audit, invalidation/revalidation, validity, Cause Receipt behavior |
| Adversarial cases | Selected catalog cases and concrete outcomes |
| Actual test path | Test names/files and production code path reached |
| Donor provenance | Pin/license/dependencies/mapping/decision, if any |
| 2D status | Required/not yet required/passed, with restore evidence |
| Final verdict | `NOT RUN`, `FAIL`, `SHADOW ONLY`, or `ACTIVE ELIGIBLE` plus reviewer/date |

`ACTIVE ELIGIBLE` requires all applicable layers to pass. `SHADOW ONLY` explicitly forbids canonical activation.

## 7. Donor acceptance

A donor-based implementation is accepted only after the evidence packet proves the Home owner and sink. Donor parity tests may demonstrate behavior but cannot replace:

- exact commit pin and license/notice record;
- dependency and production-path audit;
- explicit authority/identity mapping;
- removal or isolation of donor-created alternate truth centers;
- Home production-entry and authoritative-sink evidence.

## 8. Stage 2D hard gate

Encrypted offsite backup plus a real restore drill is a hard activation gate before formal non-discardable long-term durable subjective state or formal private data is enabled.

The drill MUST restore all authoritative durable classes enabled at that point as one consistent recovery set and prove:

- Subject/Scene/commit identity continuity;
- evidence, provenance, dependency, validity, and cause-receipt integrity;
- Action/Outbox/Outcome and provisional-constraint continuity;
- Budget chain and recovery-fence continuity;
- owner uniqueness/current-version invariants;
- application startup validation succeeds without silently applying migrations;
- pending/unknown side effects are reconciled rather than replayed;
- restored production entries reach the restored authoritative sinks.

Attachments are not required while disabled. Once authoritative attachments are enabled, their blobs/metadata and SQLite references MUST be included in a consistent recovery point before formal use.

## 9. F0 package acceptance

F0 itself is contract-only and adds no runtime schema. Its acceptance requires:

- the six documents are mutually consistent and cross-linked;
- every listed identity and fact has one owner and explicit forbidden writers;
- every F1 boundary has a testable transaction/recovery contract;
- modes and typed ingress preserve ordinary chat and non-chat evolution;
- the seven-layer plan can prove real authoritative sinks;
- unresolved implementation choices do not alter frozen architecture;
- architecture conflicts and contract blockers, if any, are explicitly recorded before F1.

## 10. Deferred calibration

Provider tokenizer/cost/cache behavior, semantic recall quality, ranking calibration, model latency, long-context quality, Emotion/Desire dynamics, wake cadence, and Life View product choices are later validation work. They may tune parameters or implementations; they MUST NOT weaken identity, authority, provenance, transaction, recovery, budget-chain, or presentation boundaries.
