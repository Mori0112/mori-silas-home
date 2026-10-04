# Whole Mind F0 Transactions and Recovery Contract

> Status: first review draft · conceptual/typed contract, not DDL
> Parent: [F0 Implementation Contract](F0_IMPLEMENTATION_CONTRACT.md)
> Identity and authority: [F0_IDENTITY_OWNERSHIP.md](F0_IDENTITY_OWNERSHIP.md)
> Cross-stage shapes: [F0 Typed Interfaces](F0_TYPED_INTERFACES.md)

## 1. General transaction rules

Whole Mind MUST use Home's authoritative SQLite and explicit migration/repository discipline. Application startup validates datastore readiness, migration continuity/checksum, and expected schema version; startup MUST NOT apply migrations or auto-upgrade schema. Schema change remains an explicit migrator/upgrade operation.

All future write paths MUST obey these rules:

1. SQLite transactions are short and contain only local validation and canonical writes.
2. Model generation, network calls, provider/tool calls, and other external side effects occur outside an open SQLite transaction.
3. Work that crosses a transaction boundary carries a stable logical identity, relevant owner/version/epoch/fence, authorization snapshot, dependencies, and idempotency state.
4. The accepting transaction uses compare-and-commit. Stale candidates and stale owners are rejected; they are not silently rebased.
5. Retry is idempotent for the same logical operation and MUST NOT mint a new subjective occurrence, independent cause, budget, or Action merely by changing an Attempt/request/work ID.
6. A coordinator may atomically coordinate multiple owner-approved effects, but MUST NOT invent their semantics or gain permanent ownership of them.
7. Commit failures roll back local writes. They cannot roll back an external event that may already have happened; that path enters `unknown` and reconciliation.

## 2. Boundary map

| Operation | Short accepting transaction | Outside transaction | Required post-boundary behavior |
|---|---|---|---|
| Raw Evidence admission | Deduplicate logical occurrence; record provenance, source roots, validity/version lineage | Source acquisition or remote verification | Preserve occurrence; corrections append typed lineage |
| Scene/Attempt claim | Check Subject, one-active-Scene invariant, epoch/lease/fence; create/advance Attempt | Provider/model work | Compare current fence before any commit or action |
| Subjective Commit | Validate Scene/fence, snapshot, dependencies, causes, budget; record commit result and authorized owner effects atomically | Generation that proposed reply/effects | Materialize idempotently by commit identity; never infer effects from reply |
| Cause Admission | Validate trusted issuer, roots, scope, lineage; write scoped receipt | Semantic/source inspection | Dependents inherit roots; revoked/invalid roots remain auditable |
| Budget reservation | Atomically reserve against canonical chain before dispatch | Provider/tool dispatch | Reconcile actual usage; unknown remains conservatively debited |
| Decision/Intent acceptance | Validate Subject/Scene, dependencies, scope, freshness generation/fence | Capability planning | Revalidate operation-relevant minimum before execution |
| Action/Outbox acceptance | Atomically persist stable Action, authorization, outbox obligation, idempotency key, applicable constraint, and local cancellation boundary state | External provider/tool side effect | Record local execution state separately from provider acceptance, effect commitment, delivery evidence, failure-before-effect, or unknown; reconcile without false collapse |
| Outcome admission | Link observed provider/world evidence to Action/Outbox | Provider query or external observation | Preserve happened fact; expose as material, not Satisfaction |
| Speech act acceptance | Atomically persist speech act/outbox and scope-limited provisional constraint | Delivery | Delivery/effect state and constraint evolve through audited transitions |
| Recovery claim | Claim current Scene/Action work under epoch/fence; read checkpoint and canonical sinks | Reconciliation or resumed external work | Never recreate uncommitted inner narrative; compare sinks before retry |

## 3. Raw Evidence admission

A Raw Evidence admission MUST record or reference:

- `SubjectId` whose reality model receives the occurrence;
- actor and source identity;
- source time, ingest time, and provenance kind;
- stable logical occurrence identity and idempotency basis;
- source roots and any known derivation lineage;
- content or a canonical content reference;
- validity status and version;
- revision, withdrawal, supersession, or historical-only relationship when applicable.

An existing `message_id` or `turn_id` may be a provenance reference, not the Evidence identity itself. A duplicate delivery of the same logical occurrence MUST converge; an actually distinct occurrence MUST not be collapsed because text is equal.

Withdrawal or correction changes current-use validity according to typed dependencies. It does not delete the fact that the original observation occurred. Missing lineage MUST NOT be treated as independent evidence; authority-critical consumers fail closed or mark revalidation required according to their domain contract.

## 4. Dependency invalidation

### 4.1 Edge contract

Every Dependency edge MUST be typed and version-pinned. It MUST identify the dependent identity/version, source identity/version, dependency role, capture/audit provenance, and current edge/revalidation state. At minimum, the role vocabulary MUST preserve:

- `evidential_support`;
- `decision_reason`;
- `authorization_prerequisite`;
- `causal_history`;
- `semantic_content`.

These roles are not interchangeable. In particular, invalidating a reason does not erase that a Decision occurred; invalidating an unexecuted authorization prerequisite MUST fail closed the dependent privileged operation; causal history remains historically true even when it no longer supplies current-use support.

### 4.2 Source change and lineage

The contract MUST distinguish source `withdrawal`, `revision`, `temporal_supersession`, and `branch_retirement`. A replacement creates a new identity/version lineage. An existing dependency edge MUST NOT be silently repointed from the pinned source/version to its replacement; a dependent that uses the replacement must record a new edge and pass revalidation.

After a source change is accepted:

1. direct dependents immediately enter quarantine/current-use restriction;
2. while propagation remains incomplete, authority-sensitive Context, Recall, Agency, and new durable writes MUST execute a recursive pinned-dependency gate. As a specifically approved F2-4 C1 exception, only the explicitly enumerated accepted Context G0 producer chain and installed legacy-provider-to-admitted-Mori-Evidence leaf profiles may use bounded compositional structural validation. It MUST establish complete direct-input coverage; exact source versions, roles and purposes; same-transaction invalidation barriers covering every supported change; current temporal validity; and barrier consistency at final acceptance. An incomplete recheck grants no current use. Missing proof or reader, unknown coverage, clock discontinuity, or loss of runtime/restore continuity forbids reuse. This exception does not extend automatically to G1, Recall, Memory, Action, or any other owner/profile. Actual historical graph depth and per-operation work MUST be recorded separately; the existing recursive path and its GateLimits remain unchanged;
3. a lagging descendant cannot enter an authority-sensitive path merely because its cached label has not refreshed;
4. completion of graph propagation does not mean semantic revalidation succeeded.

Every dependent MUST keep these dimensions separate:

- historical existence;
- current-use eligibility;
- revalidation state;
- current effect force.

A Decision, Action, Outcome, or delivered speech act that actually occurred remains historical even if a premise later becomes invalid. Its current meaning, eligibility, or effect force may change only through the typed owner contract; history is not deleted.

### 4.3 Revalidation

Revalidation MUST create a new validation event/version that records the pinned premises considered and which were accepted or excluded. Success MUST NOT erase the earlier invalid/quarantined interval. Failure removes the dependent conclusion from current use while preserving its historical record and audit trail.

### 4.4 Missing dependency boundary

The dependency graph can invalidate only recorded edges. Every authority-critical path MUST preserve or reference its actual input manifest or a dependency-capture audit sufficient to test completeness for that operation. An absent edge MUST NOT be interpreted as proof that no dependency existed. Missing or unverifiable authority-critical inputs fail closed or require explicit revalidation.

C1 structural validation records supplement, but never replace, current read, disclosure, dispatch, or execution authorization. They do not alter canonical ownership, dependency roles, source identities, causal support, or semantic revalidation duties. Equivalence concerns the supported source/version/purpose/current-eligibility judgment under the declared integrity and change-coverage assumptions; it is not a claim to reread every ancestor byte, preserve the old depth-limit rejection, or complete propagation for the whole database. Completeness, invalidation coverage, failure/recovery, and bounded work require independent acceptance evidence. Until the candidate is validated and separately accepted, it MUST remain confined to controlled verification; where equivalence cannot be established, the affected path remains fail closed. Successful structural revalidation MUST NOT clear the canonical owner's semantic revalidation obligations.

### F2-4 limited recent-disclosure candidate (authorized 2026-10-02)

For the explicitly installed G0 `recent-conversation-disclosure-v1` profile only,
current disclosure-for-this-use may be checked without recursively rejudging
every ancestor's factual eligibility, provided complete actual influence records
and all applicable disclosure changes have verifiably closed. Missing coverage,
pending propagation, or a missing reader grants no use through stale labels.
The source owner must explicitly distinguish basis-only changes from disclosure
restrictions; ambiguous legacy changes retain conservative restrictions. A change
of name, a historical label, or provider classification cannot grant disclosure.

All actual inputs, exact versions and original roles remain auditable. Propagation
completion is not semantic revalidation. Strong factual/authorization uses retain
their recursive gates and unchanged GateLimits; disclosure cannot authorize
Memory, Decision, Action, commitment or other privileged effects. This candidate
does not extend the C1 compositional exception and cannot fall back to C1.
G1, B2 and production activation remain outside this authorization. Home-only
change witnesses must not perform Mind access in Off/Shadow; the A2 carve-out
is unchanged. Candidate evidence, not this authorization, must establish bounded
acceptance, complete influence coverage, time/concurrency safety and readback.

## 5. Scene and Attempt

- At most one active subjective Scene may exist for a `SubjectId`.
- Scene ownership is acquired and continued under an epoch/fence. A stale worker cannot commit subjective state or cross an Action boundary.
- A long-running Scene cannot rely on a fixed, unrenewed lease alone. Its claim MUST support a lease/heartbeat policy together with epoch/fencing.
- A heartbeat extends only the current legitimate owner's claim. It does not create a new owner, Scene, Subjective Write Authority, or side-effect authority.
- After lease/heartbeat expiry and a successor claim under a new epoch/fence, a revived old worker MUST be rejected at both authoritative commit and Action/side-effect preparation boundaries.
- Scene identity remains stable across retry and recovery. Attempt identifies execution tries within that Scene.
- A retry creates or advances an Attempt; it does not create a new Subject or automatically create a second Thought, Feeling, Decision, or other subjective occurrence.
- Chat, Background, and Dream compete for the same subjective Scene authority. Recovery resumes/settles the existing Scene rather than creating a recovery Subject.
- An ingress or scheduler can propose a Scene but cannot grant itself the claim.

Exact lease duration and heartbeat interval are F1 implementation/calibration choices. F0 requires the liveness semantics and fencing behavior, not numeric values.

### 5.1 Scene Input Snapshot

The Scene Input Snapshot freezes the one-time materials that caused or framed the Scene. It MUST include typed references and versions sufficient to distinguish the originally admitted input from later arrivals. Recovery MUST NOT substitute “latest now” for the original trigger.

The snapshot does not freeze reality forever. Before authority-critical commits or actions, current cancellation, validity, constraints, owner versions, and relevant authorization MUST be reread.

## 6. Subjective Commit

### 6.1 Conceptual envelope

A `SubjectiveEffectEnvelope` contains, at minimum, the following concepts. Names and storage representation are deferred to F1.

| Concept | Requirement |
|---|---|
| Subject | `SubjectId` and proof that the Scene belongs to it |
| Scene | `SceneId`, current owner epoch/fence, Scene lifecycle state |
| Attempt | `AttemptId` when execution-attempt provenance is relevant |
| Commit | Stable `SubjectiveCommitId` and idempotency identity |
| Input | Scene Input Snapshot/version references and any current reread refs |
| Dependencies | Typed dependency identifiers, roles, and versions |
| Causes | Inherited causal roots and applicable `CauseReceiptId` values |
| Budget | Canonical `BudgetChainId` and relevant reservation state |
| Effects | Typed proposed effect set, each with target canonical owner and expected version |
| Result | Accepted/rejected state, committed owner versions, or typed rejection reason |

The envelope MUST NOT contain raw hidden chain-of-thought. It may carry concise structured rationale, provenance, decision records, and review material when a domain contract requires them.

### 6.2 Acceptance boundary

The accepting boundary MUST atomically:

1. validate active Subject/Scene ownership and fences;
2. validate dependencies, cause receipts, budget, target owners, expected versions, and capability;
3. reject any stale, unauthorized, malformed, or owner-ambiguous effect;
4. record one commit result under `SubjectiveCommitId`;
5. apply or enqueue only the target-owner effects that belong to the same declared atomic set.

Idempotent replay returns the recorded result. It MUST NOT duplicate effects.

The natural-language reply and `SubjectiveEffectEnvelope` are parallel proposed outputs. A reply may be delivered with no committed inner effects, and an accepted inner effect must be traceable through the envelope. No component may reconstruct missing Thought, Emotion, Desire, Self, Decision, or Satisfaction from final text.

## 7. Cause Admission

- Only a trusted evidence/outcome ingress or an explicitly authorized domain owner may request independent cause admission for an eligible root type.
- The Cause Admission authority issues a scoped `CauseReceiptId`; it does not declare universal truth, validity, or maturation.
- Every derived candidate inherits known causal roots. Transforming, summarizing, rereading, retrieving, ticking, moving to a new Scene, or assigning a new UUID does not create a new independent root.
- A model's own output or own action is not automatically independent support. Truly new external Outcome evidence must retain the action/policy lineage that helped cause it.
- Repeated recognition may update a current observation only where its domain contract permits; it cannot increase independent support merely by repetition.
- Revocation or invalidation of a root preserves the receipt and history while removing or restricting current-use credit according to typed dependencies.
- Unknown/missing lineage MUST remain unknown and cannot be promoted to independence by default.

## 8. Budget contract

`BudgetChainId` is issued by the Budget Runtime, never accepted from an ordinary caller as proof of a new budget.

A conceptual `BudgetEnvelope` accompanies budgeted dispatch and MUST identify the canonical chain, Subject/Scene scope, parent chain when present, named-work authorization, capability/provider surface, reservation identity, estimated units/cost, hard remaining limits, configuration/calibration generation, and settlement state. It is an accounting/authorization envelope, not a psychological state or a caller-mintable budget. Exact fields and units remain an F1 implementation choice.

- Scene, Attempt, recovery, next wake, provider/tool dispatch, and child work inherit the canonical chain unless a named-work authority approves a genuinely independent chain.
- Parent/child relationships MUST be acyclic, immutable after dispatch, and auditable across process boundaries.
- Reservation is atomic and occurs before dispatch.
- Settlement records estimated/reserved and actual/reconciled usage; provider uncertainty remains a conservative `unknown` debit until resolved.
- A new request, Attempt, Scene helper, worker, or work ID MUST NOT reset limits.
- Hard Scene/chain limits and shared background quota prevent recursive Light→Standard→Deep escalation and repeated new-chain escape.
- Optional work degrades gracefully. Authority-critical minimums do not disappear to save cost; the affected privileged operation fails closed.

Context or budget escalation requires a typed, auditable `EscalationReason`, permission under the current SceneContract, and authority within the same `BudgetChainId`/`BudgetEnvelope`. A previous request or Scene using a Deep profile does not authorize another Deep allocation.

Immediately before provider dispatch, the runtime MUST calculate or measure the final assembled payload and atomically confirm or reserve sufficient within-chain budget. Capsule, recent tail, Recall, ContextSlots, tool schema, and applicable checkpoint/recovery material count toward the aggregate ceiling; separate component limits do not override it. If the aggregate is too large, only optional eligible material may be reduced in the declared degradation order, followed by a fresh measurement. Authority-critical minimum material cannot be silently removed, and an over-ceiling payload MUST NOT be dispatched.

F0 does not fix token, currency, wake-frequency, or provider-specific numeric values. Any v0.2.5 prototype ceilings remain architecture evidence/defaults rather than production calibration. Real token/cost/cache calibration, including deferred 05-B evidence, occurs later without weakening chain identity or reservation semantics.

## 9. Decision → Intent → Action

1. A Decision is committed with `DecisionId`, Subject/Scene scope, dependencies, reasons, owner version, and freshness generation/fence.
2. Intent is a separate candidate with `IntentId`; candidate selection does not itself authorize execution.
3. Capability evaluation checks whether the requested operation is possible and permitted. It does not choose subjective truth.
4. Before the irreversible boundary, the Action gate rereads the operation-relevant minimum: current Decision/Intent, cancellation state, owner versions/fences, authorization scope, active Commitment, provisional constraints, delivery/effect state, validity, and budget.
5. Stale or incomplete authority-critical state blocks the Action. The gate may return refuse, postpone, ask, observe, unresolved, rest, or quiet rather than forcing execution.
6. A canceled or superseded Decision does not erase an Action that already happened.

## 10. Action, Outbox, and Outcome

### 10.1 Required logical objects

- `ActionId` identifies one stable logical action across Attempts and retries.
- `OutboxId` identifies the canonical execution/delivery obligation.
- Provider request IDs and transport attempts are references, not Action identity.
- The outbox stores or references the idempotency key, authorization snapshot, current fence, requested operation, provider/tool surface, and reconciliation data.

### 10.2 Two-axis execution and remote-evidence contract

The Action/Outbox contract MUST NOT compress local dispatch/cancellation state and remote effect/delivery evidence into one enum.

**Local execution/cancellation axis** MUST at least distinguish:

- locally prepared and still cancellation-guaranteed;
- dispatch handoff begun / local loss-of-cancellation-guarantee crossed;
- locally settled or awaiting reconciliation.

The **local loss-of-cancellation-guarantee point** is the capability-specific local boundary after which Home can no longer guarantee that cancellation will prevent the provider from accepting or performing the request. Each capability contract MUST name the exact handoff/fence and atomically record crossing it before or with dispatch. Cancellation after this point is only a cancellation request or reconciliation input; Scene/Attempt end cannot masquerade as remote cancellation.

**Remote effect/delivery evidence axis** MUST preserve at least:

- `provider_request_accepted`: reliable evidence that the provider accepted the request, without claiming the effect occurred;
- `effect_committed`: reliable evidence that the defined remote effect irreversibly occurred;
- `delivery_confirmed`: reliable evidence that the defined delivery/recipient boundary was reached;
- `failed_before_effect`: reliable evidence that no effect occurred before terminal failure;
- `unknown`: the relevant provider/effect/delivery fact cannot currently be determined.

The **remote irreversible-effect point** is the capability-specific evidence boundary at which Home can confirm the defined effect has irreversibly occurred. It is normally represented by `effect_committed`, but a capability contract MUST map provider semantics explicitly; provider acceptance alone MUST NOT imply it. `delivery_confirmed` is a further distinct fact and MUST NOT be inferred from either acceptance or effect commitment.

`prepared` and `pending` MAY remain as local lifecycle names. Exact enum/schema spelling is an F1 choice, but the two axes and evidence meanings are mandatory. A provider response, receipt, or query result MUST carry the evidence type and scope it actually proves.

Timeout or a lost response is not failure. `unknown` may remain `unknown` indefinitely when the provider cannot be queried. External execution occurs outside the database transaction; local rollback, source invalidation, Scene end, or recovery cannot erase a possible or proven remote effect. Automatic retry from `unknown` is forbidden unless the capability contract proves safe idempotent retry using the same `ActionId` and provider identity. Without reliable query/idempotency, blind retry is forbidden.

Outcome admission links external evidence to Action/Outbox and records its confidence/source. Outcome owner does not write Satisfaction.

## 11. Satisfaction and Attribution

Outcome, provider success, delivery receipt, and tool response are objective/operational material. Satisfaction and Attribution may be formed only by the authorized subjective/cognition owner in a later legitimate Subjective Commit, with dependencies on the relevant Outcome and context.

A provider, tool adapter, delivery worker, Outcome repository, scheduler, or UI MUST NOT infer or persist “Silas is satisfied,” a changed Self, or a changed Relationship.

## 12. Authority-bearing speech acts and provisional constraints

An authority-bearing speech act includes language whose possible delivery would create or communicate a permission, refusal, promise, commitment, cancellation, or other scope-changing effect.

The speech-act/outbox acceptance and its scope-limited `ProvisionalConstraintId` MUST be atomically persisted in the same local acceptance boundary. There is exactly one canonical Provisional Constraint registry/owner, as specified in [identity and ownership](F0_IDENTITY_OWNERSHIP.md).

- `pending` or `unknown` delivery/effect creates a conservative restriction against conflicting operations; it grants no new consent, permission, authority, or expanded scope.
- Timeout, Scene end, Attempt end, process restart, Recovery, or source invalidation MUST NOT automatically release the constraint.
- The constraint may release or transform only after reliable `failed_before_effect`, explicit non-occurrence evidence, or a resolution/revocation event authorized by the relevant target-domain owner and accepted by the canonical registry.
- Domain resolution authority does not copy or own the constraint record.
- Before an authority-critical Action becomes irreversible, the gate MUST reread current constraint state, delivery/effect state, relevant domain version, and Action/Scene fences.
- A new Action with a different ID cannot evade a constraint attached to the applicable semantic scope.

## 13. Recovery

### 13.1 Current Home boundary

At the baseline, Home startup validates the existing datastore, opens it without creating/upgrading schema, and recovers expired pending chat turns to a terminal interrupted failure state. That rule is valid for the current turn protocol and fixed provider stub.

### 13.2 Future Whole Mind boundary

The current “pending turn → failed/INTERRUPTED” behavior MUST NOT be copied to an Action that may already have crossed the local loss-of-cancellation-guarantee point. Its remote evidence remains `unknown` until reconciled unless reliable evidence proves `failed_before_effect`, `provider_request_accepted`, `effect_committed`, or `delivery_confirmed` at the correct scope. Recovery MUST NOT collapse those distinct facts.

Recovery claims work under a new/current epoch/fence and reads authoritative sinks before acting. A fallback provider MAY perform a clean takeover and restart the Scene from its beginning only when that Scene has produced NONE of:

- an authoritative Subjective Commit;
- a durable canonical write attributable to that activity;
- a real external side effect, or an Action that has crossed the boundary after which such an effect may already have occurred, including the local loss-of-cancellation-guarantee point.

Even a permitted clean takeover does not mint a new Subject, causal root, or budget chain; its Attempt and owner fence remain auditable.

Once any listed effect exists or may exist, a fallback/new provider may only resume under the same `SubjectId`, `SceneId`, canonical state, and budget lineage. It MUST NOT replay the Scene, manufacture a second Thought/Feeling/Decision occurrence, or prepare a duplicate Action. A possible or confirmed external effect resumes through the same stable `ActionId` and Outcome reconciliation path. Recovery completion is proven by the authoritative sink and, for Actions, reconciled Outcome evidence—not by provider completion text or an ended Attempt.

### 13.3 Checkpoint contract

A checkpoint is a recovery index, not subjective truth. It MUST be able to reference:

- `SubjectId`, `SceneId`, and applicable `AttemptId`;
- Scene Input Snapshot and current epoch/fence;
- accepted Subjective Commit/domain references;
- Decision/Intent references where applicable;
- Action/Outbox/Outcome references and side-effect/idempotency state;
- canonical `BudgetChainId`;
- applicable provisional constraints;
- next structured step and ownership/claim state.

Recovery resumes Activity and committed state. It MUST NOT fabricate lost inner narration, raw chain-of-thought, uncommitted Thoughts/Feelings/Decisions, or a historical subjective event that has no accepted commit.

The authoritative sink, not checkpoint freshness, decides whether an effect completed. Recovery MUST reconcile sink/outbox/provider evidence before retry.

## 14. Deferred implementation decisions

F1 must choose and test concrete repository/state representations, fence/lease mechanics, exact state-enum spelling, provider idempotency capabilities, reconciliation adapters, checkpoint serialization, and budget measurement fields. Those choices MUST satisfy [feature/entry gates](F0_FLAGS_ENTRY_GATES.md) and the [acceptance plan](F0_ACCEPTANCE_PLAN.md); none may weaken the boundaries above.
