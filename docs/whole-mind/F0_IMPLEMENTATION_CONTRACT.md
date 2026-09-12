# Whole Mind F0 Implementation Contract

> Status: first review draft · 2026-09-11
> Baseline: `Mori0112/mori-silas-home` at `8d7e7894e9fdb13a20e50076f552bde20f88bbd2`
> Stage: Whole Mind F0 · contract-only

## 1. Purpose and status

F0 turns the frozen Whole Mind architecture and the approved foundation/donor selection into contracts that can be implemented and tested inside Home. It defines typed identities, authority, transaction boundaries, feature gates, production ingress, recovery rules, and acceptance evidence.

F0 does **not** implement psychological effects. This package adds no migration, runtime, provider integration, or F1 capability. In particular, it creates no Memory, Emotion, Desire, Thought, Self, Relationship, Agency, Background, or Action state.

The key words **MUST**, **MUST NOT**, **SHOULD**, and **MAY** are normative within this package.

## 2. Normative precedence

When sources disagree, the following order applies:

1. **Whole Mind v0.2.5** is the frozen architecture foundation.
2. **Whole Mind Foundation / Donor final selection v1.0 (2026-09-11)** is the construction-selection foundation.
3. **This F0 package** instantiates the first two sources as Home-specific interfaces and acceptance contracts. It MUST NOT silently change a v0.2.5 invariant.
4. Historical design documents and donor summaries are reasoning, evidence, and implementation references only. They do not override the frozen architecture.
5. Current `main` code is engineering reality. A conflict between that reality and the frozen architecture MUST be reported as an explicit architecture conflict; F0 MUST NOT alter the architecture merely to accommodate existing code.

If later implementation or production evidence shows that a frozen contract is not viable, that evidence triggers a separate architecture review. It does not authorize an incidental v0.2.6 inside F0.

## 3. Scope

F0 locks the contract boundaries for:

- Home-native typed identity;
- canonical ownership, proposal authority, read authority, write authority, and resolution authority;
- Subject, Scene, Attempt, and Subjective Commit;
- Raw Evidence, provenance, dependency, validity, revision, withdrawal, and supersession;
- scoped Cause Admission and inherited causal roots;
- `BudgetEnvelope` and canonical `BudgetChainId` behavior;
- Decision freshness and separation of Decision, Intent, Action, Outbox, Outcome, Satisfaction, and Attribution;
- authority-bearing speech acts and scope-limited provisional constraints;
- feature modes, shadow isolation, typed production ingress, and production-entry gates;
- crash/restart/recovery boundaries;
- authoritative-sink acceptance evidence;
- cross-stage typed candidate, record, projection, review, and action-material interfaces;
- donor adoption and production-path gates.

Concrete contracts are divided among:

- [Identity and ownership](F0_IDENTITY_OWNERSHIP.md)
- [Transactions and recovery](F0_TRANSACTIONS_RECOVERY.md)
- [Flags and entry gates](F0_FLAGS_ENTRY_GATES.md)
- [Acceptance plan](F0_ACCEPTANCE_PLAN.md)
- [Typed interfaces](F0_TYPED_INTERFACES.md)

## 4. Explicit non-goals

F0 does not decide:

- psychological algorithms or maturation heuristics;
- an Emotion taxonomy or Desire/Drive taxonomy;
- recall ranking, exact context ranking, or semantic-oracle behavior;
- provider vendor, model, tokenizer, or final cost/token calibration;
- Life View layout or detailed UI behavior;
- Dream or Diary prose style;
- Todo product design;
- Memory Explorer UI;
- F2–F6 database tables or storage layout;
- which exact inner states Mori may see, or a public/private/summary product model;
- concrete lease durations, wake cadence, decay constants, or retry timing.

## 5. Core invariants

### 5.1 Reality and history

- Raw Evidence is the authority for what was observed, by whom, through which source, and when. It does not by itself prove that an observed claim is true.
- Derived state MUST NOT rewrite, erase, or impersonate source history.
- Historical occurrence and current validity are distinct. Withdrawal, revision, supersession, historical-only status, and revalidation affect current use without fabricating a different past.
- A business fact has exactly one canonical owner. Duplicate views are permitted; duplicate sources of truth are not.

### 5.2 Subjective authorship

- Each `SubjectId` has at most one active subjective Scene. Subject identity remains continuous across Chat, Background, Dream, Recovery, and Action.
- Scene is not Attempt. Retry or recovery may advance an Attempt without creating a new subject or silently creating a new subjective occurrence.
- Scene ownership grants lifecycle coordination, not ownership of all subjective truth.
- Authoritative subjective state can be accepted only through a valid Subjective Commit to the target canonical owner.
- A generated reply and a subjective-effect envelope are parallel outputs. Final natural-language output MUST NOT be parsed back into inner truth.
- A Subjective Commit records structured effects and authority evidence, not hidden chain-of-thought.
- Appraisal, Thought, and Agency are processes or typed occurrences where legitimately committed; they are not mandatory always-on organs.
- Current Context is an ephemeral runtime projection. It is not a durable domain and has no independent truth or write authority.
- Background/Wake is not automatically Agency. Scheduler, wake controller, retriever, summarizer, maintenance worker, and cheap/fallback models do not receive Subjective Write Authority by performing coordination.
- Quiet, postpone, refuse, ask, observe, and unresolved are legitimate outcomes where the relevant contract permits them.
- Dream is a low-authority Background Scene. Dream/imagined material MUST preserve that provenance and cannot masquerade as external reality.

### 5.3 Domain separation

- Goal, Commitment, Desire/Drive, and Ongoing Thread have separate owners and semantics.
- An Ongoing Thread is not a Todo item and MUST NOT become one through storage or UI convenience.
- Self, Person, and Relationship have separate canonical owners and maturation/revalidation paths.
- Suspending an old current Self and promoting a new Self are separate decisions; suspension is a distinct canonical lifecycle, not a Self-row flag.
- Retrieval, reading, ticking, repeated recognition, a new record identifier, a model's own output, and a model's own action do not mint independent reinforcement authority.
- Donor final text, diary, monologue, residue, score, or layer does not automatically become Thought, Emotion, Desire, Self, or any other Home state.

### 5.4 Decision and external reality

- Decision and Intent are distinct from Action.
- Action is distinct from Outcome.
- Outcome is distinct from Satisfaction and Attribution.
- Capability/provider adapters report execution facts; they MUST NOT write Satisfaction, Self, Person, or Relationship.
- `unknown` is neither success nor failure.
- An external model, network, provider, or tool call MUST NOT occupy a long SQLite transaction.
- A side effect that actually occurred MUST NOT be erased by local rollback or source invalidation.
- Stable logical action identity, idempotency, compare-and-commit, current fences, and reconciliation MUST remain expressible.

### 5.5 Presentation and operation

- Canonical existence is not automatic presentation. Presentation/read projection authority is separate from domain ownership and write authority.
- Presentation projections MUST NOT manufacture or mutate canonical inner truth.
- Life View and Engineering View remain separate concerns.
- Whole Mind failure MUST be isolatable from ordinary server-authoritative chat, except that an authority-critical dependency failure MUST fail closed for the affected privileged operation.

## 6. Contract vocabulary

| Term | Contract meaning |
|---|---|
| Subject | The continuous Home-native subjective actor whose identity and authorial continuity survive changes of Session, Scene, Attempt, process, and ingress. |
| `SubjectId` | The canonical typed identity of a Subject; never an alias for session, scene, turn, or person identity. |
| Scene | One bounded interval of subjective authorship for a Subject, with an owner, lifecycle, input snapshot, budget chain, epoch/fence, and recovery identity. |
| Attempt | One execution try within a Scene. Attempts may fail or be retried without multiplying the Scene's subjective occurrence. |
| Raw Evidence | An immutable or versioned record of an observed event plus actor, source, time, provenance, and validity lineage. |
| Subjective Candidate | A proposal that has not acquired authoritative subjective state. It may be rejected, expire, or remain unresolved. |
| Subjective Commit | The only acceptance boundary through which authorized, dependency-checked subjective effects are committed to their canonical owners. |
| Canonical Owner | The sole authority responsible for the canonical source of truth of one business fact or domain record. |
| Proposal Authority | Permission to submit a candidate for review; it never implies write authority. |
| Write Authority | Permission to commit a canonical change after all applicable gates and owner checks pass. |
| Read Authority | Permission to read or reference a typed view; it does not imply proposal, presentation, or write authority. |
| Dependency | A typed, versioned relationship that states which source or state a candidate, decision, or effect relies upon and how invalidation affects its use. |
| Cause Receipt | A scoped receipt issued by an authorized cause-admission boundary, recording admitted causal roots without declaring global truth. |
| Budget Chain | A runtime-issued canonical chain that carries reservation, inheritance, settlement, and recovery accounting across parent/child work. |
| Decision | A committed subjective choice with scope, reasons/dependencies, freshness requirements, and version/fence. |
| Intent | An operation-oriented candidate derived from a current Decision and authority scope; it is not execution. |
| Action | A stable logical attempt to cross an external or irreversible capability boundary. |
| Outbox | The authoritative delivery/execution obligation and state machine for an Action or authority-bearing speech act. |
| Outcome | Reconciled evidence about what occurred at the provider/tool/world boundary. |
| Satisfaction | A later subjective assessment formed only by an authorized cognition/subjective owner through Subjective Commit. |
| Provisional Constraint | A canonical, scope-limited conservative restriction created with an uncertain authority-bearing speech act; it restricts conflicts but grants no new permission. |
| Production Ingress | A typed, authority-managed entry into Whole Mind work. Ingress access does not confer domain write authority. |
| Authoritative Sink | The actual canonical owner/store used by the production path, including its transaction, version, and recovery semantics. |
| Shadow Mode | A diagnostic mode whose outputs cannot change reply/context, canonical history, external action, or durable authoritative subjective state. |

Identity issuers and authority roles are defined in [F0_IDENTITY_OWNERSHIP.md](F0_IDENTITY_OWNERSHIP.md). Transactional meanings are defined in [F0_TRANSACTIONS_RECOVERY.md](F0_TRANSACTIONS_RECOVERY.md).

## 7. Stage activation gates

### 7.1 F0 completion and F1 entry

F1 drafting or implementation MAY begin only after:

- all six F0 documents are approved as one internally consistent contract package;
- every F1 identity, owner, write path, transaction boundary, ingress, feature mode, and authoritative sink has an acceptance route;
- unresolved representation choices are explicitly assigned to an implementation decision and cannot change an architecture invariant;
- no unresolved architecture conflict or contract blocker remains;
- F1 can start disabled and can run in non-authoritative Shadow mode without altering ordinary chat.

Passing this gate authorizes F1 work only. It does not activate a real provider or later psychological domains.

### 7.2 2D durable-state gate

F1 contract/prototype and non-authoritative Shadow work MAY precede Stage 2D. Before Whole Mind stores or carries **formal, non-discardable long-term durable subjective state or formal private data**, encrypted offsite backup plus a real restore drill is a hard activation gate.

The recovery set MUST include every authoritative durable data class enabled at that time, including SQLite/Whole Mind state and its identity, provenance, dependency, action, and recovery continuity. Attachments are not an F0/F1 prerequisite while disabled. If authoritative attachments are enabled later, they MUST join the same consistent recovery point before their formal use.

## 8. Donor integration rule

No donor receives schema, identity, owner, or authority because code already exists. Every proposed donor use MUST pass this sequence:

1. pin the exact donor commit;
2. inspect and record LICENSE/NOTICE obligations;
3. audit dependencies and runtime surface;
4. trace the donor's real production path;
5. map each donor input/output/write to Whole Mind canonical ownership and authority;
6. record a copy, modify, wrap, or rewrite decision;
7. prove behavior through the Home production path and Home authoritative sink.

Failure at an authority mapping demotes the donor to contract/reference status. Ombre, LMC, Tidal, AionsHome, WakeTrace, and all other external projects remain donors/references, never a mother repository or alternate fact center.

## 9. Known Home boundary and conflict rule

At the baseline, Home already supplies authoritative SQLite, explicit migrations, repositories, message/turn authority, short transactions, a fixed provider stub, turn retry/cancel/recovery, and local SQLite backup primitives. Application startup validates datastore readiness and migration continuity; it does **not** apply migrations or upgrade schema automatically.

Current code does not yet implement Whole Mind identities or owners. That absence is an expected F1 implementation gap, not permission to alias Mind facts to `session_id`, `message_id`, `turn_id`, or generic message metadata. Any future implementation that cannot satisfy this package MUST raise a contract or architecture conflict explicitly.

## 10. Cross-document index

| Document | Sole primary responsibility |
|---|---|
| [F0_IDENTITY_OWNERSHIP.md](F0_IDENTITY_OWNERSHIP.md) | Typed identity, canonical owners, proposal/read/write/resolution authority, presentation boundary. |
| [F0_TRANSACTIONS_RECOVERY.md](F0_TRANSACTIONS_RECOVERY.md) | Atomic boundaries, state machines, fences, side effects, provisional constraints, crash/recovery. |
| [F0_FLAGS_ENTRY_GATES.md](F0_FLAGS_ENTRY_GATES.md) | Off/Shadow/Active, flag ownership, typed ingress, production gates, failure isolation. |
| [F0_ACCEPTANCE_PLAN.md](F0_ACCEPTANCE_PLAN.md) | Seven-layer evidence requirements, adversarial cases, authoritative-sink proof, 2D activation evidence. |
| [F0_TYPED_INTERFACES.md](F0_TYPED_INTERFACES.md) | Cross-stage semantic interface families and the authority that each interface explicitly does not carry. |
