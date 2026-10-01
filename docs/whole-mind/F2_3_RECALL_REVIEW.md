# F2-3 Recall / Active Search — implementation evidence

Status: B1/B2 implemented, targeted verification and full-scope prereview in progress / NOT APPROVED.
Production durable Active BLOCKED.
Stage 2D INCOMPLETE; D-1C deferred to Move-in Gate. F2-4/F3 not started.

## Approved inputs and baseline

- Base: `b9ffff6e6c89876972a83496ad53586b8168f788` (PR #41 merged).
- Tree: `d4db79f49a406fb7646cf5273b9a4d4095efc6e0`.
- Branch: `agent/whole-mind-f2-3-active-search-20261001`.
- Managed isolated worktree: `C:/Users/颂燃/.codex/worktrees/f2-3-active-search/mori-silas-home-memory`.
- Approval: 9855 bytes, SHA-256 `b12308e1c35a64155d1c0678eacb10fed7b76e50847380fb3acb9b54899422ad`.
- Supplied implementation ZIP SHA-256: `b63f14bf6aed8fb314ba5ca3c37de789b857ed50d0d9ac614bff77957ae0bafd`.
- Approved plan: 39946 bytes, SHA-256 `3dee1aa99b58bd28d67112befde036638757c928b16b4ec30c3a8a4a9ef20a80`.
- Original Stage A task: 14197 bytes, SHA-256 `5d68bd8a9771dd3162be23d7a5360ea7c631c6c2bcb538e1722de5e458a87225`.

Existing worktrees and untracked materials are preserved. The existing `github`
remote was used only to read main and fetch the missing merged object; no remote
or authentication configuration changed. The managed worktree replaces only the
suggested directory name, not the approved baseline or isolation boundary.

## Execution order and gates

One package, B1 then B2. First measure literal retrieval over synthetic records
created by real owners and the existing Budget policy; do not imply that the
example 32-page engineering bound grants 32 paid dispatches. If supported exact
queries fail at representative shape, stop with measurements and a narrow remedy
before adding FTS, embeddings, dependencies, or completing the recovery surface.

Reuse the supported Python 3.12.14 / SQLite 3.53.1 environment and fixed
dependencies (FastAPI 0.139.2, Pydantic 2.13.4, Uvicorn 0.51.0,
cryptography 50.0.1, b2sdk 2.12.0). No dependencies installed or changed.
All test Homes are disposable synthetic file databases, never private stores.

## B1 early measurements (2026-10-01)

This section is the preserved historical `95cb9e` checkpoint. The continuation
section below supersedes its then-current implementation/stop status, not its
red tests, findings, measurements or version attribution.

**B1/B2 are not complete. This is an early quality/budget checkpoint, not the
final implementation review or an authorization to merge.** No 0018 migration,
v11 recovery format, Recall Scene/issuer, request/page authority, public endpoint,
Evidence/accepted-reply search, or consumer handoff has been installed.

Implemented so far: closed literal query/signals/ranking values; a Memory-only
owner read view and shared structural header readback; real-owner feasibility
fixtures. The old Memory writer still passes its explicit pending acceptance
pair. The new read view has no pending-write bypass and is not installed in
application composition. Its injected exact scope in tests is not proof of the
future issuer or final Scene gate.

|Evidence|Frozen implementation|Result and limits|
|---|---|---|
|`b1-literal-first.log`|No reliable SHA in first runner output|4 passed but Git sandbox ownership prevented provenance capture; **not accepted as version-bound evidence**. Original retained.|
|`b1-literal-verified.log`|`9f649741ce733173b6aef6093f932f51337e5d9f`|4/4. Strict runner verifies clean HEAD before and after.|
|`b1-feasibility-first.log`|`2a8e4b9a91b4cae58a58130679d3fd79c980be0f`|11/11: 4 literal, 4 existing Memory Core, 2 existing Memory revision, 1 combined early measurement. Not 11 independent search-quality scenarios.|
|`b1-budget-boundary-first.log`|`91b3716ec8a1e549a1700aaf5c693682d9154f1e`|**1 test FAIL**, containing both supported-query usability checks. 193 real Home/Memory acceptances; old exact phrase and exact occurrence-time target remain unvisited after the original chain refuses the fourth search page.|

The first combined measurement uses 65 synthetic Memory records accepted by real
Home/Commit/Dependency/Cause owners in a disposable fully migrated file database.
Short Chinese, verbatim phrase, two-term AND, two ambiguous same-name records,
literal `%_\\`, and explicit occurrence time work over two pages. `降水` does not
match `雨`: a disclosed synonym limitation, not a claim of semantic recall.
Measured query processing was about 20–35 ms in this small fixture; this excludes
real Recall entry/issuer and is not a production latency claim. Unknown event
time stays unknown. The oldest target was on page two.

One actual Memory candidate was 776 bytes; a **partial proposed** one-candidate
result was 908 UTF-8 bytes. It did not yet include every required request-level
trace, grant, lifecycle, and continuation field. Therefore it does **not** prove
the eventual complete handoff fits the existing 1000-byte output bound.

### Paid-page boundary result

The unchanged existing controlled policy is `controlled-byte-config-v1`:
chain `[4,100000,10000]`, Home pool `[8,1000000,100000]`, background pool
`[2,10000,1000]`, request ceiling 10000 bytes, output ceiling 1000 bytes,
window 1000 ms. These are existing controlled-fixture limits, not a new product
price/token/normal-use policy.

The later witness creates **193** actual accepted Memory records, puts the known
target at position 193 in the explicit newest-first catalogue, then executes one
proposal plus search pages through the real MeteredDispatcher/Budget owner.
Each search page examines 64 real source records. Both exact phrase
`门口的小雨` and occurrence-time `[1234,1234]` produce:

- 4 actual dispatches: one proposal and three pages; all four settle once.
- 192 checked, zero matches, target not checked; next page reservation refused
  with `Budget exhausted`, no fifth dispatch/reservation.
- Target remains present; `partial` is mandatory, not “no such memory”.
- No quota increase, new retry root, refund, or source removal. No records in
  the first 192 matched, so the post-match current-use gates were not exercised
  by this boundary case; it does not prove their negative paths.
  The two different diagnostic queries have different work identities; neither
  renews a failed query. Real waiting permits the existing shared window to turn.

This is a **design-feasibility diagnostic**, not a failure of Budget's correct
hard ceiling and not an installed F2-3 end-to-end result. It uses a trusted test
binding and the existing controlled-provider fixture capability; it must never
be described as issuing a production Recall scope. Its response is a bounded
match/scan report, not the full candidate handoff. The assertion deliberately
tests whether the naive paid-page design reaches the known supported-query
target; the red test remains unchanged as evidence of that rejected design.

### Consequence and narrow remedy to review before completing the surface

Following approval §4.1, pause expansion of migration/recovery/Scene wiring and
report this concrete early result. **Do not infer that any implementation needs
more money, FTS, or a new product decision.** The 64/16/32 values were engineering
starting points, not frozen product requirements.

Recommended engineering adjustment within the original scope:

1. Exact identity/version lookup must go directly to the owner key; explicit
   Subject/time/range predicates should narrow enumeration **inside an already
   authorized, reserved and handed-off local dispatch**, before grouping output
   pages. There is no free preliminary content search; SQL work remains bounded.
   Measure the minimum ordinary indexes in candidate 0018, without changing old
   migrations or promising that a leading-wildcard LIKE uses such an index.
2. Separate bounded internal scan batches from a paid output page. A local
   dispatch may process multiple finite batches under an explicit row/byte/SQL
   work ceiling, retaining all source checks, and stop with truthful partial
   progress. Do not merely raise 64 indefinitely or silently run uncharged pages.
3. Measure a complete compact handoff, using explicit request references for
   common context and bounded source slices—not removing provenance or required
   checks. Preserve ambiguity and unscanned/unsupplied omissions separately.
4. Re-run the same 193-record supported cases and maximum-shape/concurrency
   negatives through the eventual actual Recall entry. The current probe alone
   cannot certify that adjustment; a fixed probe is not a substitute for B2.

No FTS, embedding, tokenizer, new dependency, production setting, budget cap, F0,
or old migration was changed. Full backend regression is **not run**, because
B1's early design check has not converged and B2 is not implemented. There is no
claim of a final all-green suite or completed real encrypted v11 recovery.

## One limited read-only prereview and narrow remediation

The approved read-only agent reviewed the cumulative partial implementation,
the Memory header extraction, and diagnostic evidence. It found no P1 or header
extraction regression, and two P2 issues in the new partial surface:

1. Candidate construction could combine a first record with mutable `view.saved`
   provenance from a later read. Fixed with an immutable record/Commit/purpose
   read value, exact same-read binding, and a fresh final owner gate before
   supplying the candidate. It is not a reusable permission or issuer token.
2. Diagnostic consumers raised/asserted inside the accepting transaction on
   ordinary source denial, rolling back newly synchronized owner restrictions.
   Fixed by recording normal refusal without supplying a candidate and leaving
   the transaction to commit; assertions now occur outside that transaction.

Historical logs remain intact:

- `b1-prereview-red.log` @ `ec4fdce38e7313585da6d4543d567d94b1b4b9d8`:
  2 tests failed. The stale candidate failure is a valid witness. The other test
  incorrectly asserted the explicit lineage version for a Home withdrawal, so
  that assertion alone is **not** reliable proof of rollback.
- Runtime/diagnostic fixes @ `a6643ce97cb45a091203d1f2dda78b6a9fdd2d88`;
  `b1-prereview-remediation.log`: 25 run / 23 pass / 2 fixture-oracle failures.
  This includes 65-record feasibility, old Memory Core/revision/boundaries, and
  the three narrow read-binding cases. Candidate binding passes; the two
  remaining assertions used the wrong validity axis. Do not relabel it green.
- Fixture-only correction @ `3b72bcea8e3f578261fd4fea1b3b2a0272235ba5`;
  `b1-prereview-oracle-corrected.log`: **3/3**. The fixture checks A1
  `current_head_version`/ineligible plus durable dependent restrictions. A real
  negative control first demonstrates the old exception pattern rolls them back;
  the corrected normal-denial consumer then preserves them and supplies nothing.
  A third case checks withdrawal after initial read but before candidate supply.

These results are not combined into a fictitious final 25/25, much less a full
backend result. The 193-record fixed-page diagnostic remains an unresolved design
failure; its original result belongs to `91b3716e`, not the later remediation
commits. The fixes touch candidate binding and denial handling, not the paid-page
size, original quota, or search method. No further full-suite run is appropriate
at this incomplete B1 checkpoint.

The same agent's limited follow-up at `3b72bcea` closes both local P2 findings;
its text is included in the external evidence package. It does not approve the
unfinished retrieval design/B1/B2 or replace external final review.

## Authorized continuation after the early checkpoint

Mori's subsequent pasted **B1 早期检查结论与继续施工指令** approves narrow
R1/R2/R3 engineering remediation followed by the remaining original B1/B2. It
does not approve the implementation or production. Its reviewed input is the
107778-byte early ZIP, SHA-256
`b4ce98e00e7e337b551f113e64e1ef91a6f22a9b47e62141b42d00fae6c2b2ee`.
There is no separate uploaded byte-exact continuation file to claim a hash for.
The base/branch/worktree remain unchanged. Remote main was re-read unchanged
before continuation and again during targeted verification. No replacement
worktree, quota increase, F0 change, donor code, dependency or service was added.

### Implemented path and authority boundaries

`Home create/retry -> existing A2/Scene/read-boundary -> paid controlled query
proposal -> RecallComposition issuer -> RecallRepository acceptance -> paid
RecallDispatcher -> existing Memory or Home source owner -> final same-transaction
gate + page evidence + Budget settlement -> compact typed handoff`.

The second real entry is app-owned `RecallIngress.run(RecallInvocation)`: an
installed authority must approve the exact stable work/Subject and admitted
trigger pins before claim or writes. It uses a real nonchat Scene and the same
root on restart, not a fake Home turn or HTTP `reason` permission. No scheduler
or Wake is installed. The existing provider-only nonchat protocol is unchanged.

- `controlled-recall-v1` is a closed new capability. The responder supplies a
  query or no proposal plus an independent ordinary reply (Home only), not a
  Decision/Memory/Attention effect. The supplied responder is a protocol fixture,
  not evidence of real model query generation or semantic understanding.
- The default source is Memory. Explicit deep reasons are still proposals;
  the installed app authorizer and source allowlist decide exact scope. Mori
  Evidence is already A2-admitted; Silas text/link must have genuine completed
  Home acceptance and an installed producer reader. No admission/backfill,
  body mirror, new independent root or reinforcement is created by search.
- Recall source predicates live in existing owner repositories. Exact Memory
  versions use primary keys; Subject/time predicates have ordinary indexes.
  Literal phrase and keyword matching still use bounded scanning, not a false
  claim that these indexes solve arbitrary substring/semantic search. Event
  time is never synthesized from acceptance time. Chinese synonyms remain a
  disclosed limitation (`降水` does not imply `雨`).
- Current Memory use follows the actual full F2-2 formation input manifest,
  recursive Dependency gate and Cause rules, not only the matching excerpt.
  Existing five dependency roles and local F1 GateLimits remain intact.
  History can describe a superseded/restricted interpretation without endorsing
  it now; user withdrawal/deletion is not bypassed for new historical disclosure.
  Regenerated accepted replies retain exact historical occurrence identity;
  current-expression use is refused. Silas results say expression-occurrence-only.
- A candidate has canonical identity/version, owner/provenance/dependency/Cause
  references, raw literal signals, exact UTF-8 range and digests, use, omission,
  ambiguity and request/page references. It is not a mixed importance score,
  truth certificate, second source store, or current-adoption event.
- Common grant/query/config/chain/lifetime and exact read/denial traces resolve
  only under a fresh current same-scope grant and actual same-chain paid call.
  Candidate expansion rechecks the original exact owner/version; failed current
  use commits normal owner restrictions and supplies no content. Context,
  candidate and individually indexed trace expansion are finite typed sections.
  Large metadata chunks have exact UTF-8 offsets, digest, total and next offset.
  The original budget does not promise unlimited expansion of every trace item.
- The typed consumer can request `search_next` while the Scene remains live.
  It cannot change query/source/chain. It is another actual dispatch, not a
  free helper. No implicit continuation, autonomous loop or results-to-model
  generation is installed. The callback does not survive Scene completion.

### Transaction, identity and finite-support table

|Boundary|Accepted fact / limit|What it does not mean|
|---|---|---|
|Query acceptance|One immutable request per Scene, exact paid generation/snapshot/scope; 16 KiB request record|Not canonical Subjective Commit, Memory, or adoption|
|R1 local handoff|Short transaction: current Scene/ingress/scope, event CAS, Budget reserve+one-use handoff, `started` event|No external model call or long SQLite write lock|
|Local search|One read snapshot per call; up to 512 rows, 8 MiB record bytes, 4,000,000 VM steps (100-step callback granularity), 8 recursive owner checks; internal batches <=64|Not 512 paid dispatches; not unbounded database traversal|
|R2 supply|Short transaction: final current owner/read binding + page event + exact output-byte settlement|Earlier matching/allowed results are not a reusable permit|
|Request total|At most 4 started search/resolve attempts, including interrupted ones; at most 2048 rows / 32 MiB / 16M VM / 32 checks reserved across attempts; existing chain/pools may stop sooner|No per-batch reset, free retry, quota refill or new-root continuation|
|Wire|Original output ceiling 1000 bytes; useful <=72-byte UTF-8 excerpt at match; explicit ambiguity/omission/partial|No guarantee all candidates or all metadata fit one reply|
|Continuation|Keyset progress within issued source/range; later pages always `live-range-continuation` + partial|Not one immutable global snapshot across separate calls|
|Interruption|R1 already accepted => conservative handed_off/unknown hold; new permitted local attempt charged; R2 accepted => no automatic replay|No automatic refund, no Action retry authority|
|Recovery|Strict v11, installed request/page reader and original owner readback; old v10 restored by pinned v10 runtime then forward upgraded|No restored spend authority; quarantine remains|

Normal no-hit, omitted matches, denied source, unfinished range and operational
failure are not collapsed into a claim that no Memory exists. SQL interruption
does not advance a successful cursor; an interrupted call may retain unknown
and require current authorized retry. Sources beyond the final-check allowance
are counted unchecked. Candidates that do not fit are explicitly omitted; this
does not promise every omitted match can be expanded under the remaining budget.
Historical audit can read the finite full accepted evidence independently of
live spend, but is not a public content resolver or free search path.

Normal Scene expiry/loss prevents new supply while a still-authorized accounting
path may settle known local work. Off/Shadow/durable-blocked old instances cannot
accept new budget facts: existing hold is retained, not refunded or described as
actual final usage. New Active recovery reissues only the exact prior read scope;
it does not revive the old execution permit or Budget chain allowance.

**Measured nonchat limitation:** under the unchanged original background pool
`[2,10000,1000]`, query output plus reserving a full 1000-byte search output does
not fit the same window. The real entry returns `budget_exhausted`, preserves the
accepted request and suspends the Scene. A separately authorized later invocation
after normal trusted window rotation resumes the same request/Scene/root, with
zero new query generations. This is not a new policy or automatic retry daemon,
and the same-window failure is retained in the first-run log.

### Migration and recovery

Only new LF-fixed `0018_recall.sql` is added: two immutable request/event tables
and three ordinary Memory narrowing indexes. Old 0001–0017 Git blobs and actual
checkout-filter bytes are verified unchanged. `WITHOUT ROWID`, every unique
INSERT/REPLACE collision, UPDATE/DELETE and contiguous-event guards are tested.
Header rows never replace canonical Memory or Home message text.

Nonempty old-0017 fixtures are created through real Formation/Memory/Commit/Home
owners. Actual migrator forward success, repeat upgrade, deliberate late failure
and full schema/history/registration rollback are proved. Current-format fixture
counts advance to18/v11; historical protocol tests retain their old meaning.

Strict v11 inventory adds `whole_mind_recall_requests` and
`whole_mind_recall_events`. Independent audit reconstructs source slices,
candidate provenance, exact wire and resolver chunks, checks source/Scene/Budget
associations, and distinguishes accepted no-proposal, no supplied page, accepted
page and Home completion. Missing/corrupt page, pin, range, protocol or mandatory
class fails, not absence. The v10 real encrypted restore fixture explicitly uses
clean pinned old runtime `ebca514149a7b65691b1c597d5bfa5b9155b4d31`, then upgrades
to0018; old history and restore boundary survive. No old parser defaults to v11.

### Targeted evidence after continuation (not a combined full-suite result)

|Log / clean tested commit|Actual result|
|---|---|
|`b1-multibatch-first.log` / `32d4bb7ecfc9c08f755e2d0716cc36089831f99c`|9 run / 8 pass / 1 fixture FAIL. 193 phrase/time/exact and position controls passed; 2-row SQL interrupt fixture did not cross SQLite's 100-step callback granularity.|
|`b1-multibatch-shape-first.log` / `b16ab6c25fdec4e6ed65d3cb3064faaa91a32428`|19/19; 8-row interruption, legal 64KiB source, UTF-8 escaped hit, ambiguity plus existing Memory regressions. Max-source construction uses existing Memory engineering fixture only; Recall retains original policy.|
|`b1-real-handoff-first.log` / `e0c8fe426ae8dafe99a52c328c22d4132480851f`|7/7; 2 new tests + 5 accidentally imported existing tests, not 7 independent Recall witnesses. Import corrected later.|
|`b1-three-sources-first.log` / `91a99466fa4213c21a131834a88a0e0f4748c665`|6/6; three sources and same-read binding.|
|`b2-recall-readback-first.log` / `a7fbc9ce0e65851383f909ca375ec4ed2b3de3c0`|5 run / 4 pass / 1 old max-migration fixture FAIL; actual new Recall cases and Scene encrypted restore passed.|
|`b2-entry-recovery-first.log` / `92fd92d7c8bc37095c87d1386ad4c8bed3403f12`|8 run / 6 pass / 2 ERROR: actual nonchat same-window Budget exhausted and a test using nonexistent restrictions table name. Not both fixture-only failures.|
|`b2-entry-recovery-remediation.log` / `6c6369c55d9755f955d1b3a6d201b07b82385b66`|6/6; conservative budget refusal plus same-request later-window resume, correct obligation oracle.|
|`b2-migration-recall-restore-first.log` / `656c3b141f5c84234d1c531d2355faf7980356f5`|28 run / 19 pass / 6 FAIL / 3 ERROR. Recall real encrypted v11 restore passed. Failures: old version/count/temporary migration names, old checkout CRLF vs Git LF oracle, SQL rejecting corrupted contract before the intended owner readback assertion.|
|`b2-migration-fixture-corrected.log` / `422dfdf0d5419fa80fb625a78fa7c2076c3b7d1d`|21/21; fixture-only correction, not old SQL rewrite.|
|`b2-real-quality-modes-process-first.log` / `13b6ff4f7af91cbf286d314ea1b3b556fd090ae7`|3/3 grouped witnesses: actual Home193 corpus / six supported queries, three mode barriers, three real process exit points. No fixture catalogue supplied to real search.|
|`b2-resolver-lifecycle-v10-first.log` / `8c6896dc750c67ff52b6ecc33f709d23a2d148f5`|12/12; paid trace, revoked source resolver, finished Scene, historical/current reply lifecycle, current v11 and pinned v10 actual encrypted restore.|
|`b2-competition-history-first.log` / `ce96821db6d69bfbcc5e91207118e89eb58253b4`|3/3; two SQLite connections one page acceptance, lost author settles consumption without supply, old historical Memory/current refusal/legal new version.|
|`b2-max-shape-cross-page-first.log` / `8b7ccf3989802b58e146a7cab04e1239d75a0376`|2/2, 259.445s; 64KiB source actual Home handoff and 513 real records / 512+1 paid scans / final indexed trace / six events actual encrypted recovery.|
|`b2-adjacent-regression-first.log` / same `8b7ccf3`|66/66; Memory, F2-2-R1 full input, reply source, F1-9 scope/modes/bytes, SCN-R1 and BUD-R1.|

193-record actual Home measurements: phrase examines193, explicit occurrence-time
and exact ID/version each examine1; each request uses two real calls including
query generation. Complete wires 867–889 UTF-8 bytes, original 1000-byte bound.
The full common context is1189 bytes in two paid resolver chunks, not the obsolete
908-byte partial prototype. Largest Memory hit is past byte60000 and remains in
the supplied exact UTF-8 slice. No synonym/real-model accuracy claim is made.

The old 193 fixed64-per-call diagnostic is now an explicit negative control. Its
original red code/commit/log is preserved; separate real improved-path tests,
not a changed `[0,0]` expectation, establish usability.

### W1–W10 coverage and remaining validation

|Group|Concrete witnesses / boundary|
|---|---|
|W1/W2|`test_recall_runtime`, `test_recall_literal`: actual Home/nonchat, zero proposal, denied issuer, default Memory and exact granted chat sources. HTTP protocol/search unchanged.|
|W3|`test_recall_feasibility`, `test_recall_multibatch`, `test_recall_boundaries`, `test_recall_maximum`: literal quality/unknown time/position, actual193 and512+1, limits and paid progress.|
|W4|`test_recall_read_binding`, `test_recall_competition`, source-change runtime case plus F2-2 actual-input regressions: full ancestor use, stale read denial persisted, legal revision not poisoned.|
|W5|Three-source runtime/lifecycle tests plus `test_reply_source`: accepted completion only, no new roots/Memory/Commit, regenerate/history/privacy; raw output never admitted.|
|W6|Real wire, context/trace/candidate resolver, expiry renewal vs finished Scene refusal, useful UTF-8 range, explicit ambiguity/omission. Consumer is a protocol sink, not F2-4.|
|W7/W8|Two-connection competition, final fence loss, real os._exit R0/R1/R2, current-accounting vs mode-disable barriers, original BudgetChain and held consumption retained.|
|W9|`test_recall_migration/recovery/maximum`: old nonempty history, rollback/checksum/LF, immutable conflict, independent corrupted-history readback, v10/v11 real age, maximum/cross-page.|
|W10|66/66 affected narrow regressions above; complete frozen backend still pending at this entry.|

The complete-scope independent prereview is in progress on `8b7ccf3`; the earlier
two-P2 partial review is not substituted for it. Findings/remediation and the
one required frozen full-backend result will be appended separately. No frontend
or public Home response/error schema was changed; no unrelated frontend run is
planned. All runtime capabilities remain controlled-only and NOT APPROVED.
