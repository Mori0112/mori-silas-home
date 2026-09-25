# Whole Mind F0 Flags and Entry Gates Contract

> Status: first review draft · contract-only
> Parent: [F0 Implementation Contract](F0_IMPLEMENTATION_CONTRACT.md)
> Acceptance evidence: [F0_ACCEPTANCE_PLAN.md](F0_ACCEPTANCE_PLAN.md)

## 1. Feature modes

Every Whole Mind capability/ingress must operate under an explicit mode snapshot.

| Mode | Permitted behavior | Forbidden behavior |
|---|---|---|
| **Off** | Ordinary existing server-authoritative chat continues without Whole Mind participation | Mind reads/writes, context changes, reply changes, Actions, background work |
| **Shadow** | Bounded observation and diagnostics with typed shadow provenance and discardable storage/trace | Changing canonical timeline, ordinary-chat context or reply; external Action; authoritative durable subjective state; later reuse as canonical inner history |
| **Active** | Only the specifically accepted stage/capability/ingress may use its approved production path and authoritative sinks | Any ungated later-stage capability, implicit fallback authority, cross-capability writes |

Shadow output MUST be structurally distinguishable from canonical records. Promotion by copying, replay, import, recovery, or “successful shadow test” is forbidden; canonical admission requires a new legitimate production event and the normal owner/commit contract.

## 2. Flag ownership and snapshot

Initial flags belong to server-side, developer-only runtime configuration.

- The server takes an immutable startup snapshot and attaches a traceable configuration generation/version to Whole Mind work and acceptance evidence.
- Ordinary callers, providers, frontend code, and Mori-facing session settings MUST NOT determine authority or activate a capability.
- Early implementation MUST NOT use a live database toggle as the default unless a separate authenticated administrative command, audit, consistency, and recovery contract is approved.
- A flag enables eligibility only. It never bypasses SubjectId resolution, Scene ownership, Cause Admission, Budget, dependency, Subjective Commit, Action, or presentation gates.

Concrete configuration keys and deployment syntax are implementation decisions; F0 does not invent them.

## 3. Capability and stage granularity

A single universal `Whole Mind = on` switch is insufficient. The implementation MUST support independent gating at least by:

- stage/capability;
- production ingress kind;
- shadow versus authoritative write behavior;
- external side-effect permission;
- presentation projection surface where applicable.

The exact flag catalog is deferred. Granularity MUST be sufficient to disable a failing capability without enabling later stages or breaking ordinary chat. Parent-stage enablement does not automatically enable child capabilities.

## 4. Typed production ingress

### 4.1 Current and future entry distinction

The current Home chat production entry is:

`POST /api/sessions/{session_id}/turns`

It provides current message/turn authority and may be the first F1 integration path. It is not the permanent or exclusive Whole Mind ingress model.

Future typed Whole Mind ingress MUST support, without fabricating a chat turn:

- Chat;
- Background/Wake;
- Dream;
- Recovery/Resume;
- Action/Outcome reconciliation;
- future legitimate Life Interface events.

The legacy `POST /api/chat` fixed response endpoint never receives Whole Mind canonical authority.

### 4.2 Ingress envelope

Each production ingress MUST carry or securely resolve:

- ingress kind and stable ingress/event identity;
- `SubjectId` and caller capability;
- source/provenance and typed input references;
- requested stage/capability and immutable feature snapshot generation;
- Scene/Attempt association or a request to propose/claim a Scene;
- Cause Admission/source-root information where required;
- `BudgetChainId` or an authorized request for a runtime-issued chain;
- authorization scope, relevant versions/fences, and idempotency identity;
- expected authoritative sink and degradation policy.

Ingress capability is not Subjective Write Authority. Background/scheduler/wake may propose scheduling or input candidates but cannot commit subjective state. Every ingress ultimately obeys SubjectId, one-active-Scene ownership, dependencies/validity, Cause Admission, Budget, Subjective Commit, and applicable Action constraints.

Session is an optional interaction/provenance container. A non-chat ingress does not need a `session_id`, and a chat Session does not define the Subject.

## 5. Production-entry gate

Before a capability can enter Active mode, its gate record MUST identify:

| Field | Required contract |
|---|---|
| Capability | Narrow semantic operation; no universal manager |
| Production entry | Exact typed ingress and real application call path |
| Subject | How `SubjectId` is resolved and verified |
| Owner | Canonical owner(s), proposer, reader, writer, and resolver roles |
| Dependencies | Required stage, validity, causes, context minimum, authorization, and budget |
| Flag | Mode and immutable configuration generation |
| Degradation | Off/Shadow/failure behavior; authority-critical fail-closed boundary |
| Side-effect surface | Provider/tool boundary, idempotency, Outbox, and reconciliation if applicable |
| Authoritative sink | Exact production repository/store and accepted owner transaction |
| Acceptance evidence | Approved evidence packet from all applicable layers in the acceptance plan |
| 2D status | Whether formal durable subjective/private data is blocked pending backup/restore gate |

The existence of a route, class, schema, table, helper, or unit test is not enough. Active requires the production entry to reach the authoritative sink under the approved owner and transaction contract.

## 6. Failure isolation and degradation

### F1-3B startup revocation carve-out (authorized 2026-09-25)

Off is an engineering mode for development/testing, maintenance, fault isolation
or rollback, not a routine mechanism for periodically "turning Mind off" during
normal life together. After Move-in, accepted and enabled capabilities normally
continue under their normal configuration; a same-mode server restart uses
existing recovery and is not disablement. No everyday "turn Mind off" button for
Mori is added. Per-capability/per-ingress gates remain independent: this does not
require unimplemented, unaccepted or unneeded capabilities to be Active, and
does not introduce a global one-click switch.

Entering Off, Shadow, or blocked durable admission at the immutable startup
boundary may perform exactly one control-plane operation: append an immutable
disablement marker to already-existing admission epochs. The A2 admission owner
owns this marker. It records only epoch identity, contract version, time and
the effective disablement reason; it cannot create an epoch or an obligation.
This narrowly qualifies the Off no-read/write rule in sections 1 and 6.

The operation MUST NOT read or admit new Raw Evidence, run subjective processing,
or produce Memory, Appraisal, Emotion, Desire, Decision, Action or other Mind
content. It is not general Off-mode Mind access. Startup must commit revocation
before accepting requests under the disabled snapshot; a failed revocation does
not prove disablement and cannot permit such acceptance. Repeated disabled
startup is idempotent. No per-request disabled-mode Mind processing is added.

Returning to accepted Active creates a fresh, independent admission epoch;
deterministic configuration identity is not episode identity. A restart within
the same still-valid episode preserves its epoch and legitimate recovery.
Prepared continuations are fenced in the same local transaction as Home begin,
and again at Evidence settlement. Disabled/superseded prepared work cannot become
a new occurrence; already-settled historical results remain replayable without
new Evidence. Revocation and a concurrent acceptance are ordered by the SQLite
write transaction. An old process remains pinned to its original epoch and
cannot silently acquire its successor's authority.

Startup revocation alone does not prove which server instance received a Home
message. F1-3B must also record the obligation-to-Home-turn acceptance binding
inside the same transaction as the fenced new Home begin. This A2 operational
binding carries no subjective content or new Evidence identity. Recovery cannot
infer Active acceptance merely from matching request payload or timestamps; an
old Off/Shadow instance still serving requests cannot supply this binding. A
replay or reply retry cannot retroactively create it. Absence of this proof in
an unsettled legacy draft obligation remains unresolved, not permission to
backfill; already-settled historical replay is unchanged.

Production durable Active remains blocked pending its separately required
acceptance and Move-in Gate. Synthetic READY fixtures confer test authority only.

- In Off mode, existing ordinary server-authoritative chat behaves as if Whole Mind were absent.
- In Shadow mode, Mind failure may drop/mark diagnostics but cannot alter the ordinary chat reply, context, timeline, or Action surface.
- In Active mode, a non-authority-critical optional capability may fail closed locally or degrade to a contract-approved lower capability.
- Missing/stale Subject, Scene fence, dependency, cause receipt, budget, authorization, provisional constraint state, or owner sink MUST fail closed the related authority-critical commit or Action.
- Availability pressure MUST NOT turn a missing authority-critical check into permission.
- A Mind failure MUST NOT corrupt the current Home message/turn transaction. Partial Mind work must be independently recoverable or absent according to its acceptance boundary.
- A provider, scheduler, background worker, UI, or fallback model cannot acquire extra authority during degradation.

## 7. Presentation entry gate

A future Life View, Memory Explorer, or other UI entry MUST name a presentation projection contract and audience. Read access to a canonical owner does not automatically authorize raw presentation. Display summaries/explanations have their own type/provenance and cannot write back or reinforce canonical state.

F0 does not choose what is visible or how it is laid out. The identity/ownership rules are in [F0_IDENTITY_OWNERSHIP.md](F0_IDENTITY_OWNERSHIP.md).

## 8. Activation sequence

1. Start Off and prove no behavior change.
2. Enable one narrow Shadow capability and prove isolation plus non-promotion.
3. Pass all applicable acceptance layers against the real production entry and authoritative sink.
4. Enable only that capability/ingress in Active mode.
5. Preserve independent rollback-to-Off and evidence of the exact flag generation.

F1 shadow/prototype work may occur before Stage 2D. Active storage of formal non-discardable long-term durable subjective state or formal private data remains blocked until encrypted offsite backup and a real restore drill pass, as specified in [the acceptance plan](F0_ACCEPTANCE_PLAN.md).

## 9. Deferred implementation decisions

F1 must select concrete flag names, config parsing, startup snapshot representation, trace format, ingress transport/routes, administrative controls if ever needed, and capability grouping. These choices MUST preserve the mode, authority, and failure-isolation semantics above.

Transaction/recovery behavior is defined in [F0_TRANSACTIONS_RECOVERY.md](F0_TRANSACTIONS_RECOVERY.md).
