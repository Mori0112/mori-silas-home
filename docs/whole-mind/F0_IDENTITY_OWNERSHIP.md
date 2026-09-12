# Whole Mind F0 Identity and Ownership Contract

> Status: first review draft · contract-only
> Parent: [F0 Implementation Contract](F0_IMPLEMENTATION_CONTRACT.md)
> Typed shapes: [F0 Typed Interfaces](F0_TYPED_INTERFACES.md)

## 1. Authority model

This document assigns semantic identities and authority roles without choosing DDL, concrete classes, or a universal manager.

- **Canonical owner** maintains the one authoritative source of truth for a fact.
- **Proposal authority** may submit a typed candidate; it cannot make the candidate true.
- **Read/reference authority** may consume a typed view under visibility and validity rules.
- **Commit/write authority** may accept a canonical change only through the owner's contract and applicable gates.
- **Resolution authority** may submit or authorize a typed resolution/revocation event. It does not become owner of the record it resolves.
- **Presentation authority** may construct an approved projection for a specified audience. It has no canonical write authority.

An orchestrator MAY coordinate lifecycle and transactions. Coordination MUST NOT implicitly grant it domain interpretation or universal write authority. No `MindManager`, God Context, or universal owner is permitted.

## 2. Subject identity contract

`SubjectId` is the Home-native canonical identity of the continuing subjective actor.

- It remains stable across Session, Chat Scene, Background Scene, Dream, Recovery, and Action.
- `session_id`, `scene_id`, `turn_id`, and `person_id` are not `SubjectId` and MUST NOT alias it.
- A new Session MUST NOT manufacture a new Silas Subject.
- A Background or Recovery Scene without a chat Session MUST still resolve the same Subject explicitly.
- Session, Scene, scheduler, frontend, provider, donor, and ordinary caller MUST NOT mint a new Subject.
- Even if v1 contains exactly one Silas Subject, its identity MUST be explicit. “The current/default session means Silas” is forbidden.
- F0 fixes the semantic contract, not the physical representation. F1 MUST select and test a deterministic singleton, a registry, or another representation; this document does not require a `subjects` table.

Every `SceneId`, `AttemptId`, `SubjectiveCommitId`, `DecisionId`, `IntentId`, `ActionId`, `SelfSuspensionId`, `BudgetChainId`, and `ProvisionalConstraintId` MUST be traceable to a `SubjectId` through canonical typed references. Records that describe another person still belong to the subject's knowledge domain; `PersonId` identifies the described person, not the experiencing Subject.

## 3. Typed identity catalog

An identity's textual encoding and generator are implementation choices unless the table says otherwise. A random UUID, deterministic identifier, database integer, or compound key MUST NOT be selected merely by naming habit; the issuer, scope, stability, collision behavior, and recovery behavior require F1 acceptance.

| Identity | Semantic meaning | Issuer / generation authority | Stability and scope | Allowed references | Forbidden aliasing | Earliest implementation |
|---|---|---|---|---|---|---|
| `SubjectId` | Continuous subjective actor | Home Subject Identity Authority | Stable across all Scenes, processes, and ingress | All subject-scoped objects | Session, Scene, turn, message, person | F1 substrate |
| `RawEvidenceId` | One canonical observed occurrence/version lineage | Raw Evidence owner or trusted evidence ingress under owner contract | Stable for the occurrence; revision creates typed lineage, not silent replacement | Session/message/turn source, actor, provenance, dependencies | `message_id` alone; Memory; interpretation | F1 |
| `SceneId` | One bounded subjective authorship interval | Scene lifecycle authority for an existing Subject | Stable across Attempts and recovery | Subject, input snapshot, budget, commits, actions | Subject, Session, turn, Attempt | F1 |
| `AttemptId` | One execution try within a Scene | Scene/Attempt lifecycle authority | Stable for that try; retry creates a new/advanced Attempt reference | Scene, provider dispatch, checkpoint | Scene, turn, subjective occurrence | F1 |
| `SubjectiveCommitId` | One logical subjective acceptance operation | Subjective Commit coordinator after Scene/fence validation | Stable across idempotent materialization/recovery | Subject, Scene, Attempt, effects, causes, budget | Reply/message/turn, effect record | F1 |
| `MemoryId` | One canonical Memory record or version lineage | Memory owner | Stable across retrieval; lifecycle changes are versioned | Raw evidence, causes, subjects, related domain refs | Evidence, message, Thread, Self | F2 |
| `GoalId` | One canonical Goal | Goal owner | Stable across lifecycle/version changes | Subject, evidence, decisions, Threads | Desire, Commitment, Thread, Todo | F3 or later |
| `CommitmentId` | One canonical undertaken obligation | Commitment owner | Stable across status/effect changes | Subject, speech act, decisions, actions | Goal, provisional constraint, message | F3 or later |
| `ThreadId` | One canonical ongoing unresolved/continuing matter | Ongoing Thread owner | Stable across Sessions and reminders | Subject, evidence, goals, commitments, actions | Todo, Memory layer, Session | F2 or later |
| `SelfId` | One canonical Self record/version lineage | Self owner | Stable per record/version; current uniqueness enforced by owner | Evidence, counterevidence, review, supersession | Person, Relationship, user statement, Self Candidate | F4 |
| `SelfSuspensionId` | One canonical suspension lifecycle for a specific Self version | Self owner | Stable from suspension opening through an explicit disposition | Suspended Self/version, trigger candidate/evidence, revalidation obligation/result | `SelfId`, candidate state, bool on a Self row | F4 |
| `PersonId` | One canonical model of another person | Person owner | Stable per represented person with explicit merge/split rules | Evidence, statements, Relationship | Subject, Self, Session | F4 |
| `RelationshipId` | One canonical relationship state/version lineage | Relationship owner | Stable for the typed relation and participants | Subject, Person, evidence, review | Person, Self, interaction count | F4 |
| `DecisionId` | One committed choice | Decision owner | Stable across execution; freshness is versioned | Subject, Scene, dependencies, Intent | Intent, Action, provider request | F1 substrate; semantics later |
| `IntentId` | One operation-oriented candidate from a Decision | Intent owner under Agency contract | Stable through one evaluation/execution lineage | Decision, capability, Action | Decision, Action, scheduler request | F1 substrate; semantics later |
| `ActionId` | One stable logical real-world/external action | Action owner | Stable across retries, dispatches, and reconciliation | Intent, Outbox, Outcome, constraints | Attempt, provider request ID, Outcome | F1 |
| `OutboxId` | One canonical execution/delivery obligation | Outbox owner | Stable until terminal/reconciled state | Action, provider idempotency, delivery state | Action, provider request ID | F1 |
| `OutcomeId` | One canonical reconciled outcome observation | Outcome owner/trusted outcome ingress | Stable for an observed outcome; revisions keep lineage | Action, Outbox, provider evidence | Action, Satisfaction, provider success string | F1 |
| `CauseReceiptId` | One scoped admission decision for causal roots | Cause Admission authority | Stable and auditable within declared scope/version | Root evidence/outcome, dependents | Evidence root, truth certificate, new UUID | F1 |
| `BudgetChainId` | One canonical resource-accounting lineage | Budget Runtime | Stable across child work, retries, recovery | Subject, Scene, Attempt, reservations, usage | Work ID, request ID, Scene | F1 |
| `ProvisionalConstraintId` | One canonical scope-limited uncertain-effect restriction | Provisional Constraint authoritative registry at speech-act/outbox acceptance | Stable through timeout, recovery, and source invalidation until resolved | Subject, Action/Outbox, effect/delivery state, fences, resolution events | Commitment, Outbox, domain-owner record | F1 |

Existing `message_id` and `turn_id` MAY be referenced as interaction provenance or canonical Home message/turn authority. They MUST NOT be reused as generic Mind object identities. A Raw Evidence record can point to a message; it is still a separate business object because it adds provenance, actor/source semantics, validity, and dependency lineage.

## 4. Canonical ownership matrix

Role names below are semantic authorities, not required class, module, or table names.

| Fact/domain | Sole canonical owner | May propose | May read/reference | May commit/write | Explicitly forbidden | Revalidation / resolution authority |
|---|---|---|---|---|---|---|
| Subject identity | Subject Identity Authority | Trusted Home bootstrap/administration contract | All authorized subject-scoped services | Subject Identity Authority only | Session, Scene, scheduler, frontend, provider, donor | Same authority; representation changes require migration/identity continuity proof |
| Raw Evidence / validity | Raw Evidence & Validity owner | Trusted interaction/evidence/outcome ingress; authorized correction command | Domain owners, Context providers, review, audit | Evidence owner only | Model output parser, UI projection, retriever, donor | Evidence owner accepts withdrawal/revision; dependent owners revalidate their own state |
| Scene / Attempt | Scene Lifecycle owner | Typed production ingress, scheduler/wake as lifecycle candidates | Subjective runtime, budget, domain owners, recovery | Scene Lifecycle owner only | Provider, frontend, Context assembler | Scene owner resolves lifecycle/fence; not domain truth |
| Subjective Commit | Subjective Commit coordinator/registry | Active Scene owner with valid envelope | Target owners, recovery, audit | Coordinator records acceptance; target owners atomically materialize only authorized effects | Final-text parser, scheduler, provider, maintenance worker | Target owners resolve their domain effects; coordinator preserves commit result |
| Memory | Memory owner | Subjective process, evidence-backed review, authorized import | Context/recall, other domain owners, Life View projection | Memory owner via accepted commit/import contract | Retriever ranking, UI, message table, donor | Memory owner revalidates/supersedes with evidence lineage |
| Current Emotion / Active Feeling | Emotion owner | Appraisal/subjective candidate path | Context provider, Agency, review, permitted projection | Emotion owner via Subjective Commit | Event classifier, provider, UI, scheduler | Emotion owner according to future F3 lifecycle |
| Desire / Drive | Motivation owner | Appraisal, subjective process, evidence-backed candidate | Agency, Context provider, review | Motivation owner via Subjective Commit | Fixed event mapping, retrieval count, scheduler, UI | Motivation owner; no independent reinforcement from reread/tick |
| Goal | Goal owner | Subjective process, authorized user request as evidence/candidate | Agency, Thread/Commitment owners, Context | Goal owner via Subjective Commit | Desire owner, Todo/UI, scheduler | Goal owner resolves lifecycle and freshness |
| Commitment | Commitment owner | Decision/speech-act path, authorized review | Agency, Action gate, Context, Thread | Commitment owner through accepted effect/resolution | Provisional registry, UI, provider | Commitment owner resolves obligation; history remains |
| Ongoing Thread | Thread owner | Subjective process, evidence/action/recovery candidates | Context, Memory, Goal/Commitment, Life View | Thread owner via commit/typed command | Todo UI, Memory owner, reminder scheduler | Thread owner; reminder only proposes wake/input |
| Self | Self owner | Evidence/counterevidence review, subjective candidate | Context, Agency, permitted presentation | Self owner via maturation/revalidation commit | User statement directly, Person/Relationship owner, UI | Self owner alone manages suspension/current/supersession |
| Self Suspension | Self owner, through a distinct `SelfSuspensionRecord` | Self candidate/evidence reaching the suspension threshold; invalidation/rejection/termination events create revalidation obligations | Self review, Context validity gate, audit, permitted projection | Self owner alone opens and dispositions the suspension | Candidate owner promoting itself; a bool on Self; cleanup/timeout auto-restore | The same Self owner revalidates the suspended Self against current evidence, validity, and expected version/fence |
| Person | Person owner | Raw Evidence, explicit statements, observations, subjective impressions as typed candidates | Context, Relationship, review, presentation | Person owner via its review contract | Self/Relationship owner, UI, provider | Person owner; statement/observation/impression remain distinguishable |
| Relationship | Relationship owner | Interaction evidence, subjective candidate, Person/Self references | Context, Agency, review, presentation | Relationship owner via its review contract | Person/Self owner, expression/action count, UI | Relationship owner; its own outputs/actions are not independent proof |
| Thought | Thought owner/typed subjective occurrence owner | Active Scene subjective process | Context where eligible, review, permitted presentation | Thought owner only through Subjective Commit | Final text, diary/monologue, provider, UI | Future cognition owner; no reconstruction from output |
| Decision / Intent | Separate Decision owner and Intent owner under Agency contract | Active Scene/Agency candidate path | Capability gate, Action owner, recovery, audit | Each owner writes only its own type through valid commit | Scheduler, capability provider, UI; either owner writing the other | Decision owner revalidates freshness; Intent owner resolves candidate lifecycle |
| Action / Outbox / Outcome | Separate Action, Outbox, and Outcome owners within Reality/Action boundary | Current Intent proposes Action; delivery worker advances Outbox; trusted outcome ingress proposes Outcome | Agency, Commitment, recovery, audit | Each owner writes only its own record/state | Provider writing canonical DB; Action erasing Outcome; Outcome writing Satisfaction | Action/Outbox owner resolves execution state; Outcome owner reconciles observed effect |
| Satisfaction / Attribution | Subjective cognition owner | Outcome/evidence as material; later subjective appraisal | Agency, review, Context where eligible | Cognition owner through a later Subjective Commit | Provider, Outcome owner, capability adapter | Cognition owner; invalidation follows typed dependencies |
| Budget Chain | Budget Runtime | Named-work authority requests a chain/reservation | Scene, dispatch gates, recovery, audit | Budget Runtime only | Caller-provided work ID, provider, scheduler resetting budget | Budget Runtime reconciles usage/refund/unknown debit |
| Provisional Constraint | **One Provisional Constraint authoritative registry/owner** | Speech-act/outbox acceptance creates; target domain owner may submit/authorize resolution event | Relevant action/commitment gates, recovery, audit | Registry alone changes canonical constraint state | Target domain copying the constraint, timeout worker, Scene/Attempt cleanup, source invalidation | Target domain owner may authorize a resolution/revocation event; registry validates and applies it without duplicating truth |

The Provisional Constraint row deliberately separates **record ownership** from **resolution authority**. Multiple target domains may be authorized to resolve scopes they own, but there remains one canonical constraint record and state transition history.

## 5. Self suspension closure

A Self Candidate MAY cause the Self owner to suspend an old current Self when evidence is sufficient to conclude that the old Self is no longer safe to use as current truth. Suspension of the old Self is not promotion of the candidate.

Suspension MUST be represented as an independent canonical `SelfSuspensionRecord`, not as a boolean column/flag on a Self record. Its semantic shape is defined in [F0_TYPED_INTERFACES.md](F0_TYPED_INTERFACES.md) and MUST include the suspended Self identity/version, trigger candidate/evidence, Self owner, lifecycle opening time, expected domain version/generation, and current disposition.

Each of the following events MUST create a revalidation obligation for the same Self owner:

- trigger candidate rejected;
- trigger candidate invalidated;
- key evidence withdrawn or revised;
- candidate terminates for any reason.

Same-owner revalidation MUST reread the old Self's current evidence, source validity, and expected owner/domain version or fence. It produces an explicit result of at least:

- `restore_old_current`;
- `remain_suspended_unresolved`;
- `superseded_by_authorized_new_self`.

Exact enum spelling is deferred. Insufficient evidence MUST remain explicitly unresolved. Candidate disappearance MUST NOT auto-restore the old Self; suspension MUST NOT remain permanently silent; and opening a suspension MUST NOT auto-promote its trigger candidate.

## 6. Proposal, commit, and read rules

1. A candidate MUST carry its proposer identity/capability, SubjectId, target owner, provenance, typed dependencies, causal roots/receipt where required, and relevant versions/fences.
2. A target owner MUST reject unknown types, unauthorized proposers, stale fences, missing authority-critical dependencies, and owner mismatch.
3. Read access MUST return typed views with provenance/version/validity sufficient for the consumer's decision. A reader MUST NOT infer write authority from database access.
4. Cross-domain changes MUST be coordinated through explicit envelopes/events. One owner MUST NOT update another owner's table as an implementation shortcut.
5. Presentation, search, summarization, scheduling, and recovery components remain consumers/coordinators unless a separate narrow command contract grants them a specific proposal role.

Transactional enforcement belongs to [F0_TRANSACTIONS_RECOVERY.md](F0_TRANSACTIONS_RECOVERY.md); ingress capability and flags belong to [F0_FLAGS_ENTRY_GATES.md](F0_FLAGS_ENTRY_GATES.md).

## 7. Visibility and presentation boundary

F0 preserves a future visibility/privacy choice without selecting a product model:

- Canonical existence does not imply automatic Mori-facing presentation.
- Canonical owner/write authority and presentation/read-projection authority MUST be separately representable and auditable.
- A canonical Thought, Dream, Diary, Emotion, Desire, Memory, Self, or other subjective state does not automatically authorize its full text or raw form for Life View.
- Frontend, Life View, Memory Explorer, and Engineering View MUST NOT obtain presentation authority merely because they can query a database or API.
- Life View may display only an explicitly permitted projection for the audience and purpose.
- A presentation projection MUST NOT mutate, reinforce, mature, or otherwise write canonical inner state.
- An explanation, summary, label, or visualization generated for display MUST carry its own type and provenance. It MUST NOT impersonate the underlying Thought, Dream, Emotion, Desire, or Self.
- Engineering traces MUST remain distinguishable from lived/presentation views and MUST respect later privacy/authorization contracts.

F0 does not choose a public/private/summary tier model, exact organ visibility, Dream/Diary visibility, or page layout. Those decisions are deferred to product/Life View design.

## 8. Representation decisions deferred to implementation

F1 must choose and acceptance-test, without changing the semantics above:

- the physical representation of the single initial `SubjectId`;
- the encoding and collision/recovery strategy for each F1 typed ID;
- concrete repository/module names for semantic owners;
- storage/index shapes for owner-enforced uniqueness and fences;
- the command/authentication mechanism for trusted ingress and owner resolution;
- presentation projection capability representation.

No deferred choice authorizes aliasing, duplicate truth, or a universal owner.

See [acceptance requirements](F0_ACCEPTANCE_PLAN.md) for proof obligations and [feature/ingress gates](F0_FLAGS_ENTRY_GATES.md) for caller capabilities.
