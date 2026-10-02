# Whole Mind F0 Typed Interfaces Contract

> Status: first review draft · semantic interface contract, not runtime schema
> Parent: [F0 Implementation Contract](F0_IMPLEMENTATION_CONTRACT.md)
> Identity/owner authority: [F0_IDENTITY_OWNERSHIP.md](F0_IDENTITY_OWNERSHIP.md)
> Transactions/recovery: [F0_TRANSACTIONS_RECOVERY.md](F0_TRANSACTIONS_RECOVERY.md)

## 1. Purpose and limits

This document fixes the semantic handoff boundaries that later Whole Mind stages and donor-assisted components must use. It prevents a donor field, temporary payload, score, or UI projection from acquiring canonical authority by implementation convenience.

Each interface family below locks only:

- semantic role and stable identity where architecture requires one;
- canonical owner and permitted proposer;
- `SubjectId`/`SceneId` scope where applicable;
- source/provenance;
- typed, version-pinned dependencies and causal roots where applicable;
- current validity/lifecycle;
- target authority and Subjective Commit eligibility;
- explicitly forbidden authority;
- fields that MUST exist semantically.

It does **not** choose SQL columns, table names, Pydantic class names, UUID versions, score ranges, psychology taxonomies, provider payloads, or UI shapes. F2–F5 DDL and algorithms remain deferred.

## 2. Shared interface header

Every candidate, record, projection, review packet, or action material MUST expose or carry a resolvable shared header appropriate to its role:

| Semantic field | Requirement |
|---|---|
| Type and contract version | Identifies the interface family and interpretation; unknown versions fail closed where authority-sensitive |
| Stable identity | Required for canonical records and logical operations; candidates/projections require a stable trace identity where replay/recovery can occur |
| Subject scope | `SubjectId`; never inferred from `session_id` |
| Scene scope | `SceneId`/`AttemptId` when the material arose in a subjective Scene; absence must be explicit for non-Scene reality ingress |
| Producer/proposer capability | Authenticated/authorized capability, not a caller-supplied role string |
| Target owner | The sole canonical owner being asked to read, validate, or commit |
| Source/provenance | Actor, ingress/source type, source references, timestamps/versions, and derived/imagined/shadow distinctions |
| Dependencies | Typed, version-pinned edges using the roles in the transactions contract |
| Causal roots | Inherited roots and scoped `CauseReceiptId` values when independent support matters |
| Validity/lifecycle | Current eligibility, lifecycle, revalidation, and effect-force dimensions as applicable |
| Authority request | Read, proposal, review, Subjective Commit eligibility, resolution, action, or presentation; never implied by type alone |
| Trace/recovery | Stable logical identity, relevant fences, feature snapshot, and budget chain where replay/recovery may occur |

Omission of a field that is not applicable MUST be typed as not applicable, not silently overloaded into another field. A generic metadata object MUST NOT become a second fact center.

## 2.1 SceneContract

`SceneContract` is the typed, auditable contract for what one Scene may consume and do. It does not create a durable psychological domain and does not own any domain truth.

| Semantic field | Contract requirement |
|---|---|
| Subject and Scene | `SubjectId`; `SceneId`; Scene kind/profile |
| Ownership | Scene owner; owner epoch; fence |
| Liveness | Lease/heartbeat policy reference |
| Frozen input | `SceneInputSnapshot` reference |
| Budget | `BudgetChainId`; applicable `BudgetEnvelope` reference |
| Context declarations | Required, optional, and authority-critical `ContextSlot` declarations; the roles remain distinguishable rather than collapsing into one priority score |
| Capability boundary | Allowed capability and side-effect surfaces; absence from this declaration is not implicit authority |
| Configuration | Feature/config generation used to admit and execute the Scene |
| Recovery | Recovery/checkpoint policy and applicable continuity references |
| Escalation | Escalation policy, permitted requester/approver boundary, and typed `EscalationReason` requirement |

The SceneContract decides which typed slices and capabilities are required or allowed for this Scene. It does not own or rewrite Memory, Emotion, Desire, Goal, Self, Person, Relationship, or any other domain fact. A Context Assembler may consume only currently eligible typed slices that satisfy the SceneContract; it may not replace the SceneContract with a whole-mind semantic judgment.

The explicitly installed G0 `recent-conversation-disclosure-v1` candidate is
declared by trusted Scene composition, never by HTTP/provider fields. Its
eligibility is `disclosure-for-this-use`, distinct from factual eligibility and
historical existence. It conveys no Memory/Decision/Action, commitment,
authorization or other high-authority speech eligibility.

Required material is necessary for the declared Scene path and its absence follows the declared degradation, refusal, or termination policy. Optional material may be omitted only through declared degradation. Authority-critical material is required for the named privileged commit or action and its absence or invalidity fails that operation closed. These roles may overlap where explicitly declared, but must not be inferred from rank, size, or retrieval score. Concrete SQL, class, and enum representations remain deferred.

## 3. Memory and continuity interfaces

| Interface | Semantic role and MUST-exist fields | Owner / proposer | Explicitly forbidden authority |
|---|---|---|---|
| `MemoryRecord` | `MemoryId`; Subject; canonical owner/version; memory kind; source/provenance; typed pinned dependencies; causal roots; validity/lifecycle; created/updated lineage; presentation eligibility reference | Memory owner / only accepted Memory commit or authorized import may create | Cannot replace Raw Evidence, Goal, Commitment, Thread, Self, Person, or Relationship |
| `MemoryCandidate` | Candidate identity; Subject/Scene; proposed memory meaning; source refs; dependencies/versions; roots; proposer; target Memory owner; lifecycle; commit eligibility | Subjective process, evidence-backed review, or authorized import proposes / Memory owner decides | Candidate is not Memory; retriever, donor, final output, and UI cannot promote it |
| `ContinuityProjection` | Projection identity/version; Subject; source Memory/Thread/Goal/Commitment refs; validity snapshot; time horizon; omission/selection provenance; expiry | Continuity projection provider / reads eligible owner views | Ephemeral/read model only; cannot own or mutate its sources |
| Subject-selected `Quote` | Quote identity; exact quoted Evidence/content ref; Subject selection event/commit; reason or scope if recorded; source/version; validity; presentation permission kept separate | Sole Quote owner, assigned within the future Memory-domain contract, under Subjective Commit | The selected Quote is not new Raw Evidence and does not make quoted semantic content true |

Raw Evidence preserves that an actor said/did or a source emitted something. A subject-selected Quote additionally preserves the Subject's authorized act of selecting/keeping it. The two events retain distinct identities and authority.

Thread, Goal, and Commitment MUST NOT be encoded as Memory layers. A Memory may reference them; their canonical lifecycle remains with their own owners.

## 4. Recall and Current Context interfaces

Recall is a pipeline of separate jobs. Relevance is not validity, validity is not ambiguity resolution, and none of them is Attention or subjective authority.

| Interface | Required semantic output | Authority boundary |
|---|---|---|
| `RecallPermission` | Subject/Scene/request scope; permitted source classes; privacy/visibility limits; purpose; maximum scope/budget; validity minimum; feature snapshot | Authorizes search scope only; does not rank, validate, attend, or reinforce |
| `RecallCandidateEnvelope` | Candidate trace ID; source canonical ID/version; provenance; retrieval method; raw relevance signals; dependency/root refs; eligibility unknown/current snapshot | Candidate only; retrieval/access does not reinforce or commit Memory |
| Broad Retrieval result | Bounded candidate set plus query/scope, indexes searched, omissions/failures, cursors, and retrieval trace | Finds candidates; cannot decide truth/current validity/Attention |
| Rerank result | Ordered/scored relevance judgment with model/method trace and candidate IDs only where possible | Relevance only; cannot override validity or create importance/maturation |
| Validity decision | Source/dependency versions checked; current-use eligibility; quarantine/revalidation state; reasons | Validity owner/gate only; does not rank relevance or select Attention |
| Ambiguity decision | Competing interpretations/entities, unresolved status, chosen scope if authorized, and evidence | Must preserve uncertainty; cannot fabricate identity merge or truth |
| `AttentionNominee` | Eligible candidate; nomination reason; Subject/Scene; source/dependencies/roots; validity snapshot; proposer; expiry/lifecycle | Nomination only; Attention admission remains separate and creates no durable state by itself |
| Accepted one-request recall evidence | Request/Scene identity; exact recalled source IDs/versions; pipeline decisions; material actually supplied; exclusions; feature/budget trace | Audit evidence for one request; not a Memory reinforcement event or new independent cause |
| `ContextSlot` | Slot type; source owner/reference/version; provenance; current eligibility; SceneContract declaration as required, optional, and/or authority-critical; omission/summary status; expiry | Typed read slice only; no owner/write authority |
| Current Context | Subject/Scene/request projection; SceneContract reference; ordered eligible slots; assembly trace; missing-critical status; final assembled payload measurement; budget/config generation; expiry | Ephemeral projection; Context assembler cannot interpret all domains or write any canonical domain |

### 4.1 Authority-critical minimum and degradation

For that named recent-disclosure profile, ContextSlot/Current Context must keep
disclosure eligibility, factual eligibility and historical attributes separate.
Actual source versions and influence are preserved; complete disclosure-change
coverage and a current grant are required at supply and final acceptance.
Missing/pending coverage is not permission. A readable old expression is neither
a new fact nor a new cause; consumers cannot promote the profile to a strong use.
This is a limited candidate contract, not production acceptance or G1 authority.

Each ingress/capability MUST declare its operation-specific authority-critical minimum. It includes all current identity, Scene/fence, authorization, active Commitment, provisional constraint, dependency/validity, Decision freshness, and budget facts needed for the proposed commit/action.

Degradation MUST occur in a declared order:

1. discard optional diagnostics and presentation enrichment;
2. reduce or omit lower-priority **eligible** broad-recall material;
3. use approved bounded/compressed projections while preserving their provenance and omissions;
4. if the authority-critical minimum still cannot be assembled, fail closed the affected authoritative commit/action.

Degradation cannot convert ineligible material into eligible material, erase uncertainty, or permit a Context assembler to become a God Context. Exact ranking among optional material is deferred.

### 4.2 Escalation and final assembled payload

The active subject process may request more context or budget when material needed by the current Scene is missing. The request MUST carry a typed `EscalationReason` recording the `SubjectId`, `SceneId`, identified material gap, requested context/budget change, affected operation or capability, current `BudgetChainId`/`BudgetEnvelope`, applicable fence and config generation, and the auditable approval or rejection. A request is not self-authorization: escalation remains inside the current Scene budget lineage and hard ceiling and must pass the SceneContract escalation policy.

Use of a Deep or otherwise expanded profile in an earlier request or Scene grants no entitlement to repeat it. Immediately before provider dispatch, the runtime MUST calculate or measure the final assembled payload against the current envelope and chain. The total includes capsule, recent tail, Recall material, all ContextSlots, tool schema, and applicable checkpoint/recovery material. Separate components passing their own limits does not permit their aggregate to exceed the Scene ceiling.

If the aggregate exceeds the ceiling, only optional, currently eligible material may be reduced according to the declared degradation order, followed by a fresh final measurement. Authority-critical minimum material MUST NOT be silently removed to make the dispatch fit. A payload that still cannot fit MUST NOT be dispatched. Concrete provider token/cost values remain calibration work, not an F0 constant.

### 4.3 Summary, derived cache, and cursor failure

If an implementation uses a summary, derived projection, cache, or cursor, failure to produce or persist the new projection MUST NOT advance the source cursor as though projection succeeded. The default eligible degradation is the last-known-good projection together with still-valid raw/recent tail, subject to current permission and budget.

The failure and selected fallback MUST be observable. A stale or failed summary is not a new canonical source or new Context truth. If the fallback cannot satisfy the SceneContract authority-critical minimum, the related privileged commit or action fails closed. F0 does not select a summary algorithm or cache product.

## 5. Cognition and motivation candidates

The following share the candidate header and remain non-canonical until accepted by the named owner through the required Subjective Commit path.

| Interface | Required semantic fields | Target owner | Forbidden shortcut |
|---|---|---|---|
| `AppraisalCandidate` | Subject/Scene; appraised material; interpretation; source/provenance; dependencies/roots; uncertainty; lifecycle; proposer | Appraisal/cognition contract for the Scene | Event type cannot directly become authoritative meaning |
| `EmotionCandidate` / Active Feeling candidate | Subject/Scene; candidate feeling/current-state meaning; source Appraisal/Evidence; dependencies/roots; lifecycle; expected owner version; commit eligibility | Emotion owner | Event classifier cannot directly apply an Emotion delta |
| `DesireCandidate` / Drive candidate | Subject/Scene; candidate motivation; source experience/Appraisal/Evidence; dependencies/roots; lifecycle; expected owner version; commit eligibility | Motivation owner | Retrieval, recognition, tick, score, or repeated ID cannot supply reinforcement authority |
| `ThoughtCandidate` | Subject/Scene; candidate thought content/type; source material; provenance; dependencies/roots; lifecycle; target owner; commit eligibility | Thought owner | Final text, diary, monologue, or donor residue is not Thought |
| Topic candidate | Subject/Scene; candidate topic; trigger/source; dependencies/roots; relevance/expiry; target Attention/Thought path | Topic/Attention contract if retained | Topic is not durable importance, Thought, Goal, or mandatory action |

Real material still enters as a Candidate. Candidate existence does not prove subjective acceptance. Donor taxonomies, scores, and field names have no authority to promote or mature these candidates.

## 6. Life continuity interfaces

| Interface | Candidate/record contract | Sole owner and boundary |
|---|---|---|
| Goal candidate/current record | `GoalId` when canonical; Subject; candidate/current distinction; source/dependencies/roots; lifecycle/version; decision links; satisfaction/closure evidence kept typed | Goal owner; Goal is not Desire and cannot be written by motivation ranking |
| Commitment candidate/current record | `CommitmentId` when canonical; Subject; undertaking/scope; speech-act/Decision source; dependencies; lifecycle/effect force; resolution authority | Commitment owner; Commitment is not Goal and is not a provisional constraint |
| Ongoing Thread candidate/current record | `ThreadId` when canonical; Subject; unresolved/continuing matter; source refs; lifecycle/version; related Goal/Commitment/Action refs; revisit policy reference | Thread owner; Thread is not Todo and cannot live canonically in a reminder or Memory container |
| Scheduling/revisit reference | Target `ThreadId`/owner version; schedule identity/version; due/opportunity semantics; supersession reference; cancellation/current-state refs | Scheduling layer proposes wake/input only; cannot mutate, reopen, or force the lifecycle of Thread, Scene, or Action |

A new revisit schedule supersedes the previous schedule version. Before claiming work, a worker MUST compare both the Thread current lifecycle/version and the current schedule version; a stale reminder or schedule then loses eligibility without a cleanup race. Closing, pausing, or superseding a Thread invalidates incompatible older reminder eligibility. A reminder or scheduler may only propose a wake/input candidate and may never reopen or mutate the Thread.

## 7. Self, Person, and Relationship maturation interfaces

| Interface | Required semantic fields | Owner / authority boundary |
|---|---|---|
| `SelfCandidate` | Candidate ID; Subject; proposed Self proposition/scope; evidence and counterevidence refs; dependencies/roots; lifecycle; expected Self version; proposer; review eligibility | Self owner decides; candidate cannot promote itself or directly replace current Self |
| `PersonCandidate` | Candidate ID; Subject; `PersonId` target/provisional identity; statement kind; evidence/counterevidence; dependencies/roots; lifecycle; expected owner version | Person owner; must preserve `explicit_fact`, `observed_pattern`, `subjective_impression`, and `open_hypothesis` as distinguishable semantic kinds |
| `RelationshipCandidate` | Candidate ID; Subject; `PersonId`/`RelationshipId` scope; evidence/counterevidence; dependencies/roots; lifecycle; expected owner version | Relationship owner; expression/action and current relational state do not self-validate durable Relationship |
| `MaturationReview` | Review ID/version; target owner/object/version; reviewer/authority; evidence and counterevidence search scope; accepted/excluded premises; missing/insufficient-search status; dependencies/roots; disposition/reasons | Target domain owner accepts the result; review infrastructure does not become universal owner |
| `SelfSuspensionRecord` | `SelfSuspensionId`; Subject; suspended `SelfId` and version; trigger candidate/evidence refs; Self owner; `opened_at`/lifecycle time; expected Self-domain version/generation; current disposition; revalidation obligation refs; resolution event/version | Independent canonical object owned only by Self owner; never a bool on Self and never owned by trigger candidate |
| Same-owner revalidation obligation/result | Obligation ID; `SelfSuspensionId`; trigger event/type/version; old Self evidence snapshot refs; current source validity; expected version/fence; reviewer/owner; accepted/excluded premises; result event/version | Same Self owner only; result distinguishes restore, unresolved suspension, or authorized supersession |

The minimum Self revalidation results are `restore_old_current`, `remain_suspended_unresolved`, and `superseded_by_authorized_new_self`; exact enum spelling is deferred. Candidate rejection/invalidation/termination and key evidence withdrawal/revision create obligations. They do not auto-restore or auto-promote.

`CurrentRelationalState` is an ephemeral Scene/runtime projection of presently relevant relationship material. It is not the durable `Relationship` record and cannot write or mature it.

## 8. Agency and action interfaces

| Interface | Required semantic role/material | Authority boundary |
|---|---|---|
| `AgencyResult` | Subject/Scene; considered candidates; applicable commitments/constraints; chosen disposition and reasons; dependencies/roots; Decision proposal or explicit no-action result | Agency proposes/chooses within its contract; scoring or `pickIntent` remains candidate input |
| Intent | `IntentId`; Subject/Scene; source `DecisionId`; operation/scope; dependencies; freshness generation/fence; lifecycle; target capability | Intent owner; not Action or execution authority |
| Capability evaluation | Capability ID/version; proposed operation; authorization/availability/safety assessment; required inputs; idempotency/query support; limits; result/reasons | Determines whether/how execution is possible/permitted; no subjective truth or Satisfaction authority |
| `ActionIntent` | Stable proposal trace; Subject/Scene; `IntentId`; target capability; operation parameters by typed reference; authorization snapshot; dependencies; constraints; budget; expected fences | Candidate for Action owner; not a provider payload or proof of execution |
| Outbox | `OutboxId`/`ActionId`; stable idempotency identity; authorization/fence snapshot; local cancellation axis; remote evidence axis; provider references; reconciliation state | Outbox owner only; provider response cannot write canonical state directly |
| Outcome | `OutcomeId`; Action/Outbox refs; observed evidence/provenance; remote acceptance/effect/delivery scope; validity/confidence; reconciliation/version lineage | Outcome owner/trusted ingress; not Satisfaction or Attribution |
| Attribution | Subject/Scene; Outcome/evidence refs; candidate causal interpretation; dependencies/roots; uncertainty; lifecycle; target cognition owner | Subjective candidate only until legitimate Subjective Commit |
| Satisfaction | Subject/Scene; Outcome/Attribution refs; subjective assessment; dependencies/roots; lifecycle; expected cognition-owner version | Cognition owner through later Subjective Commit; never provider/Outcome-owned |

Agency MUST permit pursue, postpone, refuse, observe, ask, unresolved, rest, and quiet as distinct legitimate semantic results where applicable; exact enum spelling is deferred. The Action/Outbox/Outcome state machine is defined only in [F0_TRANSACTIONS_RECOVERY.md](F0_TRANSACTIONS_RECOVERY.md) and is not duplicated here.

## 9. Background and recovery interfaces

| Interface | Required semantic fields | Authority boundary |
|---|---|---|
| `WakeSeed` / wake opportunity | Subject; source/opportunity identity; provenance; requested profile/capability; dependencies/roots; scheduler version; budget request; expiry/cancellation | May propose a Scene/input only; Wake is not Agency and never mandates Action/message |
| `ActivityChain` | Subject/Scene; stable chain identity; activity steps/status; parent/child refs; committed effects/actions only by canonical refs; budget and fences | Recovery/scheduling index; not a new subjective or reality owner |
| Attempt | `AttemptId`; `SceneId`; execution try number/identity; provider/work refs; start/end/recovery status; current fence | Scene lifecycle owner; Attempt does not multiply subjective occurrence |
| `SceneInputSnapshot` | Subject/Scene; frozen trigger/input refs and versions; admission provenance; config/budget refs; created time | Recovery input truth for the Scene trigger; not a frozen replacement for current authority checks |
| Checkpoint | Subject/Scene/Attempt; committed refs; Decision/Intent/Action/Outcome refs; Budget Chain; constraints; next step; epoch/fence; side-effect/idempotency state | Recovery index only; cannot fabricate lost inner process or override authoritative sinks |
| Carryover | Carryover identity/version; source Scene; target Scene/profile eligibility; provenance; typed layer; referenced canonical facts; omissions/expiry | Projection/reference only; never a new canonical truth center |

Carryover MUST preserve three distinguishable layers:

1. internal timeline / committed internal continuity;
2. public footprint / externally happened facts;
3. next-Scene carryover.

Combining these layers into one summary MUST NOT merge their authority. A wake opportunity may end in quiet; Background Scene ownership still follows the one-active-Scene rule.

## 10. Foundation interfaces defined primarily elsewhere

This file summarizes, but does not duplicate, these primary contracts:

| Interface | Typed summary | Primary normative source |
|---|---|---|
| `CauseReceipt` / inherited causal roots | Receipt identity, issuer/scope, admitted root refs/versions, inherited lineage, validity/revocation state; never a universal truth certificate | [Transactions §7](F0_TRANSACTIONS_RECOVERY.md) |
| `BudgetEnvelope` / `BudgetChainId` | Runtime-issued chain, parent authorization, reservation/settlement/unknown debit, Subject/Scene/capability scope; caller work ID cannot reset it | [Transactions §8](F0_TRANSACTIONS_RECOVERY.md) |
| `SubjectiveEffectEnvelope` | Subject/Scene/Attempt, commit identity, fences, inputs, dependencies, causes, budget, target-owner effects, result; no hidden chain-of-thought | [Transactions §6](F0_TRANSACTIONS_RECOVERY.md) |
| `ProvisionalConstraint` | Single canonical registry record, speech-act/outbox scope, delivery/effect evidence, conservative restriction, resolution events | [Transactions §12](F0_TRANSACTIONS_RECOVERY.md) and [ownership](F0_IDENTITY_OWNERSHIP.md) |
| Feature mode / Shadow | Off/Shadow/Active, immutable startup snapshot, capability/ingress granularity, non-promotion | [Flags and entry gates](F0_FLAGS_ENTRY_GATES.md) |
| Production ingress | Typed ingress identity/kind, Subject resolution, caller capability, provenance, requested capability, Scene/Cause/Budget/flag/fence refs | [Flags and entry gates](F0_FLAGS_ENTRY_GATES.md) |
| Authoritative sink evidence | Capability, production entry, owner, real sink, transaction/fence, recovery/adversarial evidence, verdict | [Acceptance plan](F0_ACCEPTANCE_PLAN.md) |

## 11. Donor and implementation gate

A donor may produce or consume one of these interfaces only after commit pinning, license/dependency review, production-path audit, and explicit mapping to the Home owner/authority contract. Matching a donor field name does not satisfy the interface. Donor payloads, scores, schemas, and taxonomies cannot mint Home identity, authority, validity, reinforcement, or presentation rights.

Concrete implementation may split or combine transport objects for efficiency, but it MUST preserve the semantic distinctions and authoritative boundaries above and prove them through [the seven-layer acceptance plan](F0_ACCEPTANCE_PLAN.md).

## 12. Cross-document index

- [F0_IMPLEMENTATION_CONTRACT.md](F0_IMPLEMENTATION_CONTRACT.md): precedence, scope, invariants, activation, donor rule.
- [F0_IDENTITY_OWNERSHIP.md](F0_IDENTITY_OWNERSHIP.md): typed identities, sole owners, proposal/read/write/resolution/presentation authority.
- [F0_TRANSACTIONS_RECOVERY.md](F0_TRANSACTIONS_RECOVERY.md): atomic boundaries, dependency invalidation, remote evidence, recovery.
- [F0_FLAGS_ENTRY_GATES.md](F0_FLAGS_ENTRY_GATES.md): Off/Shadow/Active, production ingress, failure isolation.
- [F0_ACCEPTANCE_PLAN.md](F0_ACCEPTANCE_PLAN.md): proof layers, hostile cases, authoritative-sink evidence.
