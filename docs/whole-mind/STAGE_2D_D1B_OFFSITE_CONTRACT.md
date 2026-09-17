# Stage 2D D-1B Offsite Recovery Contract

Status: **DESIGN FOR REVIEW / NOT IMPLEMENTED**

Repository baseline: `6445f1ea7b7965e983cf345a67b1a1b7ce115333` (PR #24 merged)

Provider and dependency sources retrieved: **2026-09-17**

D-1A remains **LOCAL RECOVERY SUBSTRATE**. D-1B does not complete Stage 2D.

## 1. Scope, normative basis, and authority

D-1B adds a narrow Backblaze B2 transport, signed offsite commit, independent
version discovery, and download protocol around an unchanged D-1A recovery
pair. It does not alter Home SQLite, migrations, domain owners, D-1A encryption,
archive parsing, revision attestation, or restore publication semantics.

Normative local sources, read in full at the baseline:

- [D-1A recovery runbook](STAGE_2D_RECOVERY_RUNBOOK.md).
- [F0 transactions and recovery](F0_TRANSACTIONS_RECOVERY.md), especially
  sections 1, 10, and 13: short local transactions, stable operation identity,
  honest unknown results, and reconciliation before unsafe replay.
- [F0 acceptance](F0_ACCEPTANCE_PLAN.md), especially layers 4–6 and section 8:
  real recovery evidence and the cumulative Stage 2D activation gate.
- [F0 identity and ownership](F0_IDENTITY_OWNERSHIP.md): recovery is a
  coordinator/consumer, not a new Home or Mind fact owner.

The merged implementation establishes these reusable boundaries:

| Existing boundary | D-1B use |
| --- | --- |
| `connection.py::backup_database()` | Remains the sole consistent SQLite snapshot primitive. |
| `service.py::create_encrypted_backup()` | Produces the unchanged encrypted artifact and sanitized receipt. |
| `RecoveryReceipt.parse()`, bounded file/hash helpers | Validate the local pair and downloaded pair without needing a decryption identity. |
| `restore_encrypted_backup()` | Performs later decryption, archive/schema/authority checks and no-overwrite restore. |
| `verify_runtime_repository_checkout()` | Binds execution to a clean, actual source checkout. |
| `audit_database()` and canonical owner audit methods | Preserve the nine current recovery classes and legal unresolved A2 history. |

The recovery classes are Home sessions, messages, settings, turns, Subject,
Raw Evidence, validity events, admission epochs, and admission obligations.
Their content stays inside the D-1A encrypted envelope. Provider file IDs and
offsite manifests never become Subject/Scene/Action identity or admission
authority.

Non-scope: B2 implementation in this pass; real resources or credentials;
D-1C disaster drill; automatic scheduling or deletion; cloud synchronization;
incremental/deduplicated snapshots; public sharing URLs; historical import;
F1-3B/Active admission; new database tables; general Action/Outbox machinery.
The offsite protocol is operational recovery infrastructure, not a second
canonical Home store. Network and signature operations run outside Home
SQLite transactions.

## 2. Provider and integration decision

**Choose Backblaze B2 Native API through `b2sdk==2.12.0`, public `b2sdk.v3`
interfaces.** PyPI identifies 2.12.0 as the latest stable release retrieved,
released 2026-05-05, MIT licensed, Python >=3.10, with classifiers through
Python 3.14. Exact wheel and transitive dependency hashes must be locked during
implementation; nothing is installed by this contract. [S1]

Source review of the pinned SDK confirms:

- `Bucket.upload_local_file(..., upload_mode=UploadMode.FULL)` reaches the
  transfer planner, which selects small or multipart upload.
- Large-file execution skips unfinished-file discovery when the key lacks
  `listFiles`; a fresh multipart upload can therefore use only `writeFiles`.
  It does not provide cross-process resume discovery to that key. [S2][S3]
- `authorize_account()` populates a supplied memory cache from restricted-key
  bucket information. `get_bucket_by_id()` uses that cache first, but falls
  back to listing on a miss. Home must prevent that fallback. [S4]
- Version iteration and exact download are available through
  `Bucket.ls(..., latest_only=False, recursive=True)`,
  `B2Api.get_file_info(file_id)`, and
  `B2Api.download_file_by_id(file_id)`. [S2][S4]

Use separate `InMemoryAccountInfo` and `InMemoryCache` objects per role.
Do not use SDK SQLite credential caching or a CLI-wide authorization cache.
Validate authorization response account, exact one-bucket restriction, prefix,
and capabilities against pinned deployment configuration. Require the cache
mapping to agree before obtaining the Bucket object. A missing/mismatched
mapping is an error, not permission to call `list_buckets`.
An instrumented acceptance test must prove neither role calls it. [S4][S5]

| Candidate | Decision for Home |
| --- | --- |
| b2sdk Native API | Selected: existing multipart planner, typed version results, exact Native IDs, direct capability model. |
| Handwritten Native HTTP client | Rejected as primary: would duplicate multipart, authorization renewal, transport error and checksum handling. A narrow SDK transport guard for bounds is allowed; a second B2 client is not. |
| B2 CLI | Rejected as runtime integration: adds process/output parsing and credential-cache coupling without improving owner boundaries. It is not a prerequisite for restore. |
| S3/boto3 | Rejected for v1: requires an additional mapping of B2 capabilities/version/retention semantics. No portability requirement justifies it here. |

Normal B2 upload has a 5 GB limit; multipart supports up to 10 TB, with
5 MB–5 GB parts except the final part. [S6] D-1B must accept the full D-1A
maximum encrypted artifact, **8,624,603,136 bytes**, rather than impose a
single-request limit. Use bounded multipart concurrency and full upload;
no incremental remote copy, sync, custom upload timestamp, or unbounded stream.
Large-file SHA-1 is not a substitute for the signed SHA-256 of complete bytes.
No extra read/list permission may be added just to enable automatic resume.

## 3. Credentials, configuration, and capability matrix

Three separately provisioned control surfaces:

1. **Uploader:** exactly `writeFiles`.
2. **Restore/verifier:** exactly `listFiles, readFiles, readFileRetentions`.
3. **Setup/admin:** human-controlled provisioning and security review outside
   Home runtime. It sets private bucket, Object Lock/default retention, empty
   lifecycle rules, and scoped keys. It is not an application dependency.

Both operational keys are restricted to one dedicated bucket and the exact
`home-recovery-b2-v1/` prefix. No master key, unrestricted/multi-bucket key,
or silently broader key is accepted. The Native authorization response supplies
the bucket mapping; no `listBuckets` or `listAllBucketNames` is granted.
The official API permits this separation. [S5][S7]

| Operation/capability | Uploader | Restore/verifier | Setup/admin |
| --- | --- | --- | --- |
| Upload objects/parts and finish multipart / `writeFiles` | Yes | No | Only if deliberately provisioned for setup tests |
| Hide names / `b2_hide_file` | **Technically yes**, bundled in writeFiles; Home does not expose it | No | Separate controlled action |
| Cancel unfinished large upload / `writeFiles` | Technically yes; no automatic orphan cancellation | No | Explicit reviewed reconciliation |
| Enumerate versions / `listFiles` | No | Yes | As required for administration |
| Download / `readFiles` | No | Yes | As required for administration |
| Read per-file retention / `readFileRetentions` | No | Yes | Yes for setup audit |
| Delete completed versions / `deleteFiles` | No | No | Not part of routine runtime |
| Set/extend/shorten file retention / `writeFileRetentions` | No | No | Explicit controlled operation |
| Bypass governance / `bypassGovernance` | No | No | Powerful account-control capability; never runtime |
| List/admin buckets, keys; sharing; legal-hold writes | No | No | Minimum needed for the individual setup action |

`writeFiles` includes hide, cancel-large-file, list-parts and upload APIs;
therefore the uploader is **not append-only**. Its lack of completed-version
deletion permission does not prevent name hiding or new forged uploads. [S7]
Restore's `readFileRetentions` is necessary because retention fields in
version/info responses are otherwise filtered. No separate
`b2_get_file_retention` endpoint is assumed. [S8][S9]

Pin non-secret deployment configuration: provider `backblaze-b2-native`,
production realm, account ID, bucket ID/name, prefix, required governance
policy, trust-anchor fingerprint and accepted contract versions. Copy this
configuration into the independent recovery kit. Never recover it solely from
an untrusted object. A bucket name is opaque and has no person/domain semantics.

## 4. Object naming and metadata

Exactly three structural names per D-1A-issued lowercase UUID:

```text
home-recovery-b2-v1/<backup_uuid>/artifact
home-recovery-b2-v1/<backup_uuid>/receipt
home-recovery-b2-v1/<backup_uuid>/commit
```

The UUID is the existing receipt's `backup_id`; D-1B never reissues it on retry.
Each name can have multiple B2 versions. Names alone never select bytes.
No mutable latest pointer or separate unsigned discovery catalog exists.

Uploaded content:

- `artifact`: exact age ciphertext bytes from the committed D-1A pair.
- `receipt`: exact original D-1A receipt bytes, without reserialization.
- `commit`: bounded canonical signed record described below, uploaded last.

No database, plaintext ZIP/manifest, identity, signer secret, local checkpoint,
or runtime secret is uploaded. Object names contain no timestamp, Subject,
session/message reference, recipient or local path. All content types are
`application/octet-stream`. Home supplies empty user file metadata and no
content disposition, source mtime, tags, or semantic labels. Audit the SDK wire
path: only required B2 headers and bounded SDK transfer bookkeeping
(`large_file_sha1`, `plan_id` when emitted) are permitted; these refer only
to ciphertext transfer. Do not label those values as provenance.

B2 inherently sees size, upload timing, traffic, account/bucket identity and
relationships among these three names. The plaintext receipt/commit additionally
expose the sanitized revision, backup time and tool evidence already permitted
by D-1A. This contract provides content confidentiality, not traffic anonymity.

## 5. Signature decision and exact signed record

### 5.1 Standard mechanism

Select **RFC 8032 Ed25519 using the maintained Python `cryptography` library**.
The reviewed stable candidate is `cryptography==50.0.1` [S20]; pin platform wheels,
dependencies and hashes at implementation. Use its generate/sign/verify and
standard key serialization APIs, never a Home implementation of elliptic-curve
arithmetic or a signature derived from hashes alone. [S10][S11][S12]

Minisign is a reasonable standard external signing tool, but adds another
cross-platform executable/install-evidence and detached-signature format.
It is not selected for this small Python-owned record. [S13]
No X.509/OpenPGP trust hierarchy or remote signing service is required.

The signer secret is independent of age identity and B2 credentials.
Ed25519 is a conventional signature, **not a post-quantum signature**.
D-1A age PQ encryption is unchanged; its PQ confidentiality must not be
misrepresented as PQ producer authentication.

### 5.2 Canonical wire representation

`commit` is one UTF-8 canonical JSON object with exactly:

- `envelope_contract_version`: `home-offsite-signed-commit-v1`
- `record`: the exact mapping below
- `signature_b64`: canonical RFC 4648 padded standard base64 of 64 signature bytes

The record contains exactly these fields:

| Field | Binding/type |
| --- | --- |
| `contract_version` | `home-offsite-commit-record-v1` |
| `backup_id` | D-1A canonical UUID, identical to receipt and object path |
| `backup_created_at_ms` | Original receipt timestamp, integer in 0..2^53-1, not provider upload time |
| `repository_revision` | Original D-1A receipt's lowercase 40-hex revision |
| `publisher_repository_revision` | Lowercase 40-hex HEAD of the verified clean checkout actually running D-1B |
| `receipt_contract_version` | `mori-silas-home-recovery-receipt-v1` |
| `provider` | `backblaze-b2-native` |
| `realm` | `production` |
| `account_id`, `bucket_id`, `bucket_name` | Exact configured non-secret deployment binding |
| `prefix` | `home-recovery-b2-v1/` |
| `commit_object_name` | Exact derived commit name |
| `artifact` | Exact mapping: `object_name, file_id, size_bytes, sha256` |
| `receipt` | Exact mapping: `object_name, file_id, size_bytes, sha256` |
| `retention_policy` | `home-b2-governance-30d-v1`; desired policy, not a claim of measured retention |
| `signature_scheme` | `ed25519-rfc8032-v1` |
| `signer_key_fingerprint` | `sha256:` + lowercase SHA-256 of the trusted 32-byte raw Ed25519 public key |

Artifact size/hash must equal D-1A receipt fields; receipt size/hash cover its
exact original bytes. Object names must be derived independently and compared,
not used as arbitrary download URLs. File IDs are opaque exact values, not
parsed identities or authority. No normalization of provider identifiers.

Canonical serialization follows D-1A's explicit JSON convention:
`ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True`,
UTF-8, no BOM/newline. D-1B v1 restricts field strings to bounded printable ASCII,
uses integers only (no floats/bools in integer positions), rejects duplicate
keys/unknown keys/noncanonical base64 and JSON, and checks canonical byte
equality. No Unicode normalization or implementation-dependent numeric format.

Sign exactly:

```text
ASCII("home-offsite-signed-commit-v1\n") || canonical_json_bytes(record)
```

The literal LF is part of a fixed domain-separation prefix. The full record,
including scheme, signer fingerprint, deployment and every version/digest, is
signed. Verify with the independently trusted key; an embedded fingerprint
selects nothing outside the configured trust set. The object supplies no
replacement public key. A SHA-256 `record_digest` over canonical record bytes
is used for selection/audit, not as a signature.

The commit object's own provider file ID is unavailable before uploading it.
It is therefore recorded in discovery/acceptance evidence, outside the signed
record. This is deliberate: byte-identical commit replicas authenticate the
same record; the record already binds both data-version IDs and its own name.

### 5.3 Bounds before allocation or provider work

| Input | Frozen bound |
| --- | --- |
| Signed commit object | 16,384 encoded bytes; enforce remote size and streamed maximum+1 |
| Canonical record | 8,192 bytes; depth <=4 |
| Provider account/bucket/file IDs | Nonempty printable ASCII <=256 bytes; no controls |
| Derived object name | Exact namespace/UUID/suffix grammar; <=128 bytes |
| D-1A receipt | Existing 16,384-byte maximum |
| Artifact | Existing 8,624,603,136-byte maximum, declared and actual |
| D-1A decrypted envelope | Existing 8,591,048,704-byte maximum; unchanged D-1A enforcement |
| List response | 100 entries/page and 4 MiB encoded response maximum before JSON parsing |
| One discovery pass | <=100,000 versions, <=128 MiB accumulated commit downloads, bounded working memory; stop with INCOMPLETE at limits |

Hashes use streaming; do not read whole artifacts into memory. Enforce ceilings
against actual bytes even if Content-Length is missing or false. Abort excess
streams and surface cleanup failure. Resource limits may terminate discovery;
they must never become “no backups” or proof of newest backup. HTTP response
and SDK buffering limits require executable tests, not only helper validation.

## 6. Local-to-offsite commit protocol

### 6.1 States and observable facts

These states belong to a narrow operational transfer attempt, outside Home DB:

| State | Evidence and permitted next step |
| --- | --- |
| LOCAL_PAIR_VALIDATED | Both bounded local files exist and D-1A receipt/hash binding passes. |
| NOT_DISPATCHED | No upload handoff occurred. Local failure permits same-byte retry. |
| RESULT_UNKNOWN | Request could have reached B2; timeout/cancellation is not absence. |
| VERSION_ACKNOWLEDGED | Successful provider response supplied exact ID/name/length and supported transport checks. Not independent readback. |
| COMMIT_PUBLICATION_ACKNOWLEDGED | Signed commit upload returned an exact ID. A receipt for publication, not a restore proof. |
| OFFSITE_COMMITTED_VERIFIED | Independent verifier validated signature, exact three versions, data hashes/pair and reported retention observations. |
| RECONCILIATION_REQUIRED / CONFLICT | Missing, contradictory or ambiguous evidence; no implicit success, deletion, or new backup UUID. |

An offsite backup is logically committed only when a valid signed commit version
and the exact artifact/receipt versions it binds exist with matching bytes.
Artifact+receipt alone, or a commit pointing at absent/wrong bytes, is incomplete.
The durable provider boundary is publication of the valid final commit.
The uploader may lack knowledge of that boundary after timeout.
Only independent readback may issue OFFSITE_COMMITTED_VERIFIED.
Signature verification alone establishes a signed candidate, not availability.

### 6.2 Ordered upload

1. Validate the committed D-1A pair using its current parser/bounds/hash helpers.
   Uploading never requires the age secret or decrypts the database.
2. Bind actual publisher clean HEAD and pinned deployment/key configuration.
   Preserve the receipt's original revision; it need not equal publisher HEAD.
   Do not relabel an old backup with a newer publisher revision.
3. Exclusively claim this backup UUID in a local, marked, private operational
   workspace outside the checkout. Freeze private staged copies of ciphertext
   and receipt, verify them, and prevent simultaneous writers/source changes.
4. Record upload intent durably before each handoff. Upload artifact and obtain
   its exact provider file ID; record the response with exact expected bytes.
5. Upload receipt and record its exact file ID. A pending/failed multipart start
   is not a complete artifact version.
6. Build the exact record from validated local evidence and observed IDs.
   The signing command accepts this narrow locally validated operation; it is
   not a generic API that signs caller-selected JSON, arbitrary provider IDs,
   or remote discovery input. Hash staged inputs again if their immutability
   cannot be proven. IDs recovered after RESULT_UNKNOWN must pass the typed
   verifier-to-signer handoff in section 6.3 before this step may continue.
7. Sign once, verify locally with the configured public key, and durably freeze
   the record and signed bytes before any commit upload.
8. Upload commit LAST. Persist observed commit ID or RESULT_UNKNOWN.
9. A separate restore/verifier process using independent credentials lists and
   downloads those exact versions. It checks signature, pair binding and
   retention and emits the verification evidence. It does not need a local
   source receipt, signing key or age identity for this step.

Upload acknowledgements do not claim remote SHA-256 readback or governance
inspection. The uploader cannot observe retention with its chosen capabilities.
Do not quietly borrow restore credentials into the uploader process.

The local operation journal contains only fixed contract fields: backup/deployment
binding, expected sizes/digests, acknowledged IDs, phase/attempt observations and
frozen signed commit bytes. Atomic private-file replacement and exclusive
operation ownership protect it. It contains no database content or secrets.
It is resumable operational evidence, never the sole discovery authority.
Its loss makes uncommitted uploads unresolved; committed backups remain
discoverable entirely from B2. No canonical journal table, service, or global
Home startup work is introduced.

### 6.3 Typed reconciliation evidence and signing authority

`ReconciliationEvidence` is a strict local operational-evidence contract,
`home-offsite-reconciliation-evidence-v1`. It is not Home/Mind authority,
a producer authorization, a signature, or a replacement for the original
local operation. Ed25519 authenticates a backup producer's offsite record only;
neither that signature nor this evidence grants subjective write authority.

Before the first upload, the legitimate producer freezes an immutable
`home-offsite-local-operation-v1` descriptor in its existing private journal:
a D-1B coordinator-generated operational UUID, D-1B record contract version,
backup UUID,
original/publisher revisions, signer fingerprint, retention policy,
provider/realm/account/bucket ID/name/prefix, and the exact expected
artifact/receipt names, sizes and SHA-256 values. Its operation digest is
SHA-256 of `ASCII("home-offsite-local-operation-v1\n")` followed by the
section 5.2 canonical JSON descriptor. Upload responses, phase changes and
observed remote IDs are excluded so retries cannot change this identity.
The descriptor is created from the validated local D-1A pair and trusted
deployment configuration, never reconstructed from verifier input.
The operational UUID exists only to freeze and correlate this local/offsite
recovery operation across retry and reconciliation. It creates no canonical
owner, grants no Home/Mind write authority, and requires no new schema or
permission.

The evidence file has exactly these fields:

| Field | Contract |
| --- | --- |
| `contract_version` | `home-offsite-reconciliation-evidence-v1` |
| `offsite_contract_version` | `home-offsite-commit-record-v1` |
| `backup_id` | Original D-1A backup UUID |
| `local_operation_id`, `local_operation_digest` | Frozen operation UUID and lowercase 64-hex descriptor digest |
| `provider`, `realm`, `account_id`, `bucket_id`, `bucket_name`, `prefix` | Exact original deployment binding |
| `artifact`, `receipt` | Each contains exactly `expected_object_name`, `expected_size_bytes`, `expected_sha256`, and `selected_version` |
| `selected_version` within each member | NULL if not verified; otherwise exactly `file_id`, `bucket_id`, `object_name`, `action`, `actual_size_bytes`, `actual_sha256`, obtained from exact-ID metadata and a complete independent download; action must be `upload` |
| `completion_status` | `complete` or `incomplete`, relative to the two exact names in this operation, never the entire bucket |
| `result` | `verified_selected_pair`, `no_match`, `conflict`, or `incomplete`; only complete + verified_selected_pair is eligible for signer consideration |

The verifier must independently download both selected versions, count/hash
actual bytes, parse the original receipt, and verify the D-1A pair binding.
Expected values alone are not observations. A verified_selected_pair result
requires complete bounded exact-name reconciliation and both selected downloads; resource
exhaustion, network errors or interrupted pagination produce incomplete status.
Section 7's deterministic selection and frozen-ID rules still apply.

Cross-process handoff uses a canonical UTF-8 local file, maximum 16,384 bytes,
depth <=4, with duplicate/unknown keys rejected, section 5.2 serialization,
section 5.3 identifier/size bounds, canonical UUIDs and lowercase SHA-256.
Check encoded size before reading/parsing. The explicit operator workflow
passes the file from the independently run verifier into the original
producer's private reconciliation workspace; publish the complete file
atomically without overwriting foreign files. No endpoint, watched directory,
remote object or credential holder can trigger automatic signing. The file
needs no additional signature or long-lived secret: possession is insufficient
authority, and the operator controls the local handoff. Its digest is an
integrity binding, not authentication of its author.

The narrow signer entry accepts an existing locally owned operation handle
plus the bounded evidence file for explicit reconciliation. It must:

1. Require the original legitimately created frozen descriptor/journal AND
   the original validated local D-1A pair to remain available. Resolve the
   operation locally, never create it from the supplied operation ID/digest.
2. Revalidate executing revision, deployment, signer binding and the local
   pair; independently recompute the descriptor digest. Compare every expected
   evidence field to that descriptor and require complete/verified_selected_pair.
3. Require each observed bucket/name/action and actual size/hash to match
   the frozen local expectations and receipt. Provider IDs are admitted only
   as members of these fully checked verifier results, never as naked IDs
   or a caller-selected commit record. The independent verifier's exact-ID
   reads establish their remote correspondence; an unsigned file does not
   itself cryptographically prove that observation. The trusted local verifier
   execution/operator handoff is the evidence channel. Compromise of that local
   channel is distinct from theft of the restore credential alone.
4. Preserve any already frozen provider IDs/signed record. Build the commit
   internally from the local operation plus validated observations, then
   sign/freeze through section 6.2. If a signed record exists, reconcile/replay
   those existing bytes instead of creating a different signed record.

Ordinary orchestration has no `sign(record)`, `sign(provider_ids)`, generic
sign-bytes endpoint, or equivalent authorization shortcut. The low-level
Ed25519 primitive remains private to this checked producer operation.
Evidence-file validation does not substitute for its producer preconditions.

If the original operation/journal is lost before a signed commit exists,
matching remote ciphertext/receipt plus perfect verifier evidence MUST NOT
be promoted into a newly signed backup. Preserve unresolved fragments.
An already signed backup can still be discovered without that journal.
Restore credentials grant only observation/retrieval; they cannot create the
local producer operation, invoke signing, or supply a signing key. The explicit
operator workflow does not waive any producer check.

## 7. Retry, unknown, and conflict closure

B2 versions are not a compare-and-swap or a provider idempotency key. SDK retries
can create duplicate versions. Contract idempotency is **one logical backup
and one frozen signed record**, not “exactly one HTTP upload” or “one version.”

- Definite local pre-dispatch failure may retry the same UUID/name/bytes.
- SDK bounded same-byte retries may create physically duplicate data versions;
  no second Home occurrence is implied. On returned response, bind only the
  exact selected ID. No automatic new logical backup is generated.
- Once a call ends unknown, Home orchestration stops that phase. The write-only
  uploader cannot list/read its way out. An operator invokes the separate
  restore/verifier to enumerate all exact-name versions and download candidates
  under bounds. It returns section 6.3 ReconciliationEvidence through the
  explicit local handoff; ordinary orchestration cannot feed raw IDs to the
  signer. Never choose latest by name.
- A candidate's actual size and SHA-256 must match the frozen local operation.
  Equal content is sufficient for transport recovery only; it cannot authorize
  signing absent legitimate local producer evidence. Conflicting bytes are
  ignored as untrusted candidates and reported.
- If several byte-identical data versions match before signing, deterministic
  lexical file-ID ordering chooses one; all chosen IDs are then frozen.
  If a signed record already exists, its IDs are immutable.
- Commit upload unknown is reconciled by finding a version with the exact
  frozen record/signature bytes. Byte-identical retransmission of that frozen
  commit is safe if explicitly needed; its original data IDs cannot change.
- Multiple identical commit versions collapse into one record-digest result.
  Two valid different signed records for the same backup UUID in one trust
  domain are a CONFLICT, never an automatic newest-wins decision.
- A newer unsigned/bad-signature commit cannot supersede an older valid one.
- A lost journal without an already discoverable valid commit must not cause
  automatic publication of a replacement signed record. Preserve orphans and
  require explicit reconciliation. Original machine loss does not justify
  promoting unsigned artifact/receipt pairs.
- A listing that currently finds no version is not proof a timed-out/in-flight
  upload can never finish. Quiesce the old process and reconcile; do not assert
  definite remote absence from one empty query.
- Unfinished multipart files remain incomplete and may incur storage charges.
  Known-ID part retry and finish semantics belong to the SDK; this v1 Home
  contract does not enable cross-process multipart resume or automatic cancel.
  No `listFiles` expansion is allowed for convenience.

All retries, transfers, key use and provider queries occur outside SQLite
transactions. Unknown operational uploads do not acquire Mind write authority.

## 8. Independent discovery, selection, and download

### 8.1 Discovery

Inputs: independent restore key, trusted public-key/trust-policy copy, pinned
provider/account/bucket/prefix configuration, clean recovery tooling.
No original machine, SQLite/WAL, local artifact/receipt, cached IDs, uploader
credentials, local journal or signing private key is required.

1. Authorize the restore role and validate its exact scope.
2. Enumerate all versions under the contract prefix with
   `latest_only=False, recursive=True`; consume name AND file-ID pagination
   cursors. Do not use `b2_list_file_names`, latest-only listing or folder markers.
3. Consider only completed upload versions with the exact derived commit name.
   Hide/start/folder/unknown action values are never commits; continue past them.
4. Before download, check metadata bounds. Stream each commit by its file ID,
   enforce limits again, parse strictly and verify its trusted signature.
5. Verify provider/account/bucket/prefix, derived path, signer and all contracts.
   Signature-valid but unsupported records are reported separately, not executed.
6. Group valid records by backup UUID and record digest. Preserve conflicts;
   continue examining older versions despite invalid newer versions.
7. Output bounded discovery results with completion status, rejected-candidate
   counts/reasons, exact commit IDs and signed record digests. Network error,
   repeated pagination cursor, limit exhaustion or interrupted scan is INCOMPLETE.

B2 retains versions and the Native version list includes hide markers with
distinct file IDs; exact download is by ID. [S8][S14][S15] An older valid commit
can be recovered after hiding or a newer upload when the provider still stores
and returns it AND bounded discovery reaches it. This is not a guarantee under
arbitrary version flooding.

A compromised writeFiles credential can upload/hide many versions, including
invalid commit-name versions, and exhaust the version-count ceiling,
accumulated commit-download ceiling, or configured pagination/time budget
before an older valid commit is reached. This is an **availability / discovery
starvation incident**, not an authenticity bypass. Signatures still reject
forged commits; Object Lock/version history may preserve the valid version
while discovery returns INCOMPLETE. INCOMPLETE must never mean “no valid backup
exists.” All configured budgets remain finite; automatic unbounded scanning
or automatic budget escalation is forbidden.

Operator/admin reconciliation may need to isolate/revoke the offending
uploader, inspect provider history, or narrow a new bounded discovery run to
known opaque backup UUIDs or independently retained checkpoints. Narrowed
results disclose their scope and do not claim bucket-wide completeness.
These optional hints improve recovery availability but are not a prerequisite
for ordinary independent discovery and never waive signature/exact-ID checks.
Home runtime does not automatically delete attacker-created versions.

### 8.2 Selection

Default is **explicit selection**, not automatic restore of a provider newest
object. Present verified candidates ordered by signed
`backup_created_at_ms` descending, then backup UUID and record digest lexical
ascending. This is deterministic presentation of a signer's timestamp claim,
not a trusted clock or proof of latest reality.

The operator selects backup UUID + record digest; exact commit file ID is
recorded (lexical ID tie-break for byte-identical copies). No silent fallback
to another backup on error. An incomplete scan may be used to explicitly select
a known valid candidate but must remain labelled incomplete; it cannot claim
“most recent available backup.” Conflicting signed records require explicit
security reconciliation.

A signature proves integrity and possession of a trusted signer key. It cannot
prove provider enumeration completeness, absence of a newer backup, or an
uncompromised signer's clock. A compromised control plane can suppress/replay
old valid records. D-1B does not claim cryptographic freshness/anti-rollback
against that adversary; an independently retained checkpoint can improve
detection later but is not required for v1 discovery.

### 8.3 Exact-version download and local publication

For the selected record, obtain metadata by each signed artifact/receipt file ID,
check exact bucket/name/action/size, then download by ID with bounded streaming.
Verify actual IDs/metadata returned by the SDK and complete SHA-256 values.
Never substitute another ID with the same name, a latest pointer, a redirect
from the record, or merely an equal provider SHA-1.

Parse the downloaded original receipt using D-1A. Require backup UUID, original
revision, created time, ciphertext size/hash and receipt digest to agree with
the signed record. A wrong or replaced receipt cannot be “fixed” by regenerating
it. Independently inspect retention on artifact, receipt and selected commit.

Use marked private staging and no-overwrite outputs outside the checkout.
Publish artifact first and receipt last only after all pair checks; only BOTH
matching final files constitute the D-1A local committed pair. Failed or crashed
publication preserves honest incomplete/reconciliation status, never guessed
cleanup of foreign paths. Do not expose an orphan as a completed download.

This stage proves signed transport and pair integrity without the age identity.
D-1A restore subsequently verifies decryption, envelope and canonical DB owners.
For that step use the clean checkout at the **original receipt revision**;
a newer D-1B downloader does not override D-1A's exact revision requirement.
Repository/tool acquisition uses trusted release/repository sources, not code
embedded in B2. A signed revision string alone is not permission to execute
unreviewed code.

## 9. Object Lock, retention, and lifecycle

Provision a dedicated private bucket with Object Lock enabled at creation,
default **GOVERNANCE, 30 days**, and **no automatic lifecycle rules**, including
unfinished-large-file cancellation rules. Do not choose compliance or legal
holds for v1.

Official semantics: Object Lock enablement cannot subsequently be disabled.
Governance can be overridden by appropriately privileged administrators;
compliance cannot be shortened by them. Defaults protect subsequent uploads,
not existing versions retroactively. Upload-time explicit retention needs
additional capability; operational clients omit overrides and inherit the
bucket default. [S16][S17]

**30 days is the proposed initial Home policy**, not a provider limit or an
already-enabled setting. It gives several weekly inspection opportunities and
a month to respond to source loss/ransomware without compliance's irreversible
retention. Seven days is too little for an unattended personal deployment;
longer lock periods increase the cost of mistakes/forged upload volume.
The tradeoff is explicit: faults discovered after the lock expires lose this
particular deletion defense, although no lifecycle rule deletes the versions.

Verify each exact version's governance mode and retain-until timestamp with the
restore role. For fresh acceptance require retention at least 30 days from the
version's provider upload timestamp and at least 29 days remaining at verifier
observation. If a long interrupted upload cannot meet that common window, record
POLICY_NOT_MET and require explicit administration/reconciliation; do not
silently change the signing record or grant retention-write permission.
The group's protected horizon is the earliest retain-until of the three files.
Ongoing verification records observed policy separately from signed content.
An older backup whose lock expired can still be valid and recoverable; report
EXPIRED rather than falsely rejecting its content or calling it protected.

The uploader cannot prove current bucket policy. Setup evidence plus independent
per-version verification is required; if defaults drift, uploaded bytes can be
authentic while the protection acceptance fails. Governance evidence is a
provider observation, not a signed assertion that an administrator can never
change it.

B2 retains versions by default; lifecycle can hide/delete them and cancel
unfinished uploads. Empty lifecycle rules avoid automatic deletion of hidden
history. [S18] Object Lock does not stop hiding, uploading new versions, reading
with an authorized key, account access loss, or signature forgery by a stolen
signer. Operational credentials cannot delete completed objects even after
expiry; administrator/control-plane compromise remains a separate threat.

Cost grows with every retained full snapshot and any orphan/retry versions;
30-day lock is NOT a 30-day deletion policy. At the currently advertised
starting rate of $6.95/TB/month, 30 retained 1-GB snapshots are about $0.21/month
before allowances/traffic/taxes; 30 maximum-size artifacts are roughly
259 GB, about $1.80/month at that rate. After 90 copies the corresponding storage
is approximately triple. These are size-based illustrations, not a quota or
price guarantee. [S19] Review actual size/cadence monthly; no cost-triggered
automatic deletion. Account alerts and credential revocation contain an
uploader-volume attack; lock may prevent removing its data until expiry.

## 10. Trust and secret placement

| Compromise/loss | What remains protected | What is not promised; response |
| --- | --- | --- |
| Uploader key alone stolen | Cannot generate a trusted signature; cannot decrypt age; cannot delete completed versions with that key. | Can hide names, forge unsigned versions, abuse multipart and consume storage. Version flooding can starve bounded discovery before an older valid backup is reached, even if Object Lock preserves it. Report INCOMPLETE / availability incident, never “no backups”; operator/admin may revoke/isolate the uploader and perform scoped bounded reconciliation. No automatic unbounded scan or attacker-version deletion. |
| Restore key alone stolen | Cannot sign, upload, delete or decrypt without age identity. | Can read ciphertext and sanitized metadata. Revoke separately; confidentiality rests on age identity. |
| B2 account/control plane compromised | Trusted signature detects byte/version substitution; age still protects plaintext if identity is separate. | Governance can be bypassed by suitable admin; objects can be suppressed/deleted, accounts disabled and history withheld. No availability/completeness guarantee. Recover only authentic available versions; external replica is a later separately reviewed option. |
| Backup host plus signing key compromised | Previously signed bytes and separate age decryption identity retain their distinct meanings. | Attacker can sign forged/new or backdated records and access live Home plaintext. Signature cannot distinguish the attacker. Stop backups, revoke uploader, replace trust policy out of band; do not trust claimed timestamps to delimit compromise. |
| Age private identity compromised | Commit signatures still distinguish trusted signer records. | Any accessible historical ciphertext addressed to that identity may be decrypted. Rotate recipients/identity for future backups; rotation does not revoke past ciphertext. |
| Signing key lost | Old backups remain verifiable with trusted public key and decryptable with age identity. | No new signatures. Recover independent signer backup or explicitly establish a new trusted signer; never derive it from age/B2 secrets. |
| Trusted verification key/policy substituted | Nothing can repair a false trust anchor using the same untrusted bucket. | Recover a separately authenticated anchor; no trust-on-first-use from B2. |
| Source host lost | Independent restore path needs no uploader/local state. | Uncommitted remote fragments do not become backups. Actual clean restore remains D-1C evidence. |
| Artifact corrupted or exact version absent | Signature/digest and D-1A detect mismatch. | Detection is not reconstruction. Fail selected backup explicitly; operator may select another verified backup. |

Secret locations and recovery:

- Age PQ private identity: controlled offline/independent copies, absent from
  uploader, Git and B2. Existing D-1A key contract remains unchanged.
- Ed25519 signing private key: separate protected OS/service-secret location
  accessible only to the backup signing process; never Home frontend/API,
  environment examples, command-line values, artifacts, receipts or B2.
  Use standard encrypted PKCS#8 PEM for recovery copies; passphrase has an
  independent recovery path. Runtime unlocking may use an OS secret facility;
  co-resident host compromise is explicitly in the threat table. [S12]
- Trusted Ed25519 public key: standard SubjectPublicKeyInfo PEM with independently
  recorded raw-key fingerprint; read-only recovery kit copies held separately
  from B2/backup host. Public, but authenticity is critical.
- B2 uploader secret: backup runtime only, no signer derivation or age access.
- B2 restore secret: recovery/verifier environment only, no uploader credential.
- Admin and environment/runtime secrets: separately controlled recovery paths,
  never bundled with the protected database or its decryption root.

D-1B acceptance must prove recovery of the verification anchor and an independent
signer-recovery copy using throwaway keys. Recovering an old backup does not
require the signer secret. Real signing-key rotation/revocation changes the
out-of-band trust policy; no remote object self-authorizes a new key. Keep old
public anchors for explicitly permitted historical verification. After signer
compromise, v1 cannot distinguish legitimate and attacker signatures by claimed
time; restrict to independently confirmed record digests or mark history
unresolved. This is not solved by creating a replacement key.

## 11. D-1B acceptance matrix

No mocked-provider result establishes D-1B completion. Later implementation
requires a real private B2 bucket with controlled NON-PRIVATE data and disposable
test credentials/keys, provisioned by the operator. Negative operations must
target owned test objects; do not test destructive rights against real backups.

| ID / layer | Required executable evidence |
| --- | --- |
| B01 / 1,6 | Fixed canonical signed-record vectors; standard Ed25519 interoperability; all signed fields covered; wrong key, unsigned record, bad signature, duplicate JSON keys, scheme downgrade, altered bucket/ID/size/hash rejected. |
| B02 / 1,6 | Receipt/artifact/commit/list I/O bounded before parse/hash/decrypt; oversized declared and actual bodies; SDK streaming/cancellation cleanup; incomplete discovery never reports no backups/newest. |
| B03 / 2,5 | Real canonical Home owner-controlled non-private fixture -> existing D-1A backup -> exact committed local pair; nine recovery classes preserved. No new recovery database owner. |
| B04 / 3,4 | Process death around each upload intent, response, journal write, signing, commit publication and local pair publication; same UUID; no unsigned-fragment promotion; no two different auto-signed records. |
| B05 / 5 | Real upload of artifact and receipt, exact file IDs captured, signed commit LAST, independent exact-version readback passes. Sanitize provider request evidence. |
| B06 / 5,6 | Uploader performs small AND multipart upload with only writeFiles. Denied read/list/delete and retention/bypass/bucket/key administration. Demonstrate hide is technically allowed and document it honestly. No listBuckets call. |
| B07 / 5,6 | Separate restore key enumerates versions/downloads and reads retention; upload/delete/retention-change/bypass fail. No uploader secret supplied to verifier and no listBuckets call. |
| B08 / 5 | Exercise automatic multipart with a valid controlled D-1A artifact >5 GB; boundary/transport tests also cover maximum permitted length. Do not infer 8-GiB support solely from a tiny mocked upload. Record duration/bytes/cost evidence. |
| B09 / 4,5 | Timeout after remote acceptance for each object: observe RESULT_UNKNOWN; reconcile exact versions; duplicate identical versions converge logically; never mint new backup UUID or change a frozen signed record. |
| B10 / 5,6 | Upload unsigned forged pair, invalid signature, a newer substituted artifact/receipt/commit and hide markers; within configured discovery budgets, reach the older valid signed commit and download its original IDs. Test pagination across hide/newer versions; no unconditional discoverability claim under flooding. |
| B11 / 5,6 | Same-name data with changed bytes or signed-ID mismatch is rejected. D-1A rejects receipt/ciphertext corruption. A valid foreign-deployment signature still fails configuration binding. |
| B12 / 5 | Private bucket, default governance 30d, empty lifecycle rules; exact three versions' retention read by restore role; operational keys cannot bypass. Record minimum common protected horizon and setup evidence. |
| B13 / 5 | Remove access to original artifact, receipt, DB/WAL, uploader cache/journal and runtime directory from discovery process. Given independent credentials/anchor/config only, discover, select and produce validated local pair. |
| B14 / 6 | Reuploaded byte-identical signed commit collapses; conflicting valid records fail closed; provider omission/limit/incomplete listing does not claim cryptographic newest/freshness. |
| B15 / 1,5 | Verified actual clean publisher HEAD; original backup revision preserved; D-1A restore run from matching original revision. No startup auto-migration or repair. |
| B16 / 4,5 | Independent public-anchor and signer-recovery procedure exercised with controlled keys; no key or passphrase in logs/Git/B2. Wrong/untrusted anchor fails closed. |
| B17 / 7 | Home startup/chat and Off/Shadow behavior unchanged; offsite failures do not affect ordinary Home transactions; no runtime Active wiring or background reconciliation added. |
| B18 / regression | D-1A real age PQ/wrong-identity/tamper, schema/ZIP64/WAL, marked staging/cleanup, process-exit and lifespan tests remain passing; required backend regressions and diff checks. |
| B19 / 3,4,6 | Unknown-upload verifier-to-signer handoff: bounded canonical evidence plus the original legitimate operation/local pair can resume; naked/arbitrary IDs cannot authorize signing. Reject another backup UUID, correct IDs with wrong operation digest, wrong expected/observed binding, malformed or incomplete evidence, and missing original journal/pair. Remote matching bytes cannot recreate lost producer authority. With only compromised restore credentials, no signing entry or new trusted signed commit is reachable. An existing signed record is replayed unchanged. |
| B20 / 5,6 | Place enough forged/newer versions ahead of an older valid signed commit to exhaust a configured version-count, accumulated-download, or pagination/time ceiling. Exercise each ceiling. Expected: INCOMPLETE / availability incident; never forged acceptance, “no backups,” or an unbounded automatic retry. Demonstrate bounded operator-scoped discovery where available, retaining signature and exact-ID validation; do not delete attacker versions automatically. |

Layer 5 for D-1B means the actual recovery command, selected SDK/API, real B2
versions and independent verifier, not a new chat route. Scene/Attempt/domain
authorship are not applicable because no subjective operation is accepted.
The packet must state this rationale. Cross-platform evidence must name actual
platforms; the existing Windows-only D-1A cycle does not prove Linux execution.

D-1B may report **OFFSITE CONTRACT IMPLEMENTED / REAL B2 ACCEPTANCE PASSED**
only after these applicable tests and review. It must still state
**STAGE 2D INCOMPLETE — D-1C REQUIRED**, with private Raw Evidence Active blocked.

## 12. Exact D-1B to D-1C handoff

A sanitized, versioned evidence packet `home-d1b-acceptance-evidence-v1`
contains:

- reviewed D-1B commit/dependency/tool hashes and actual platform;
- original backup revision, opaque backup UUID, signed record bytes/digest,
  chosen commit ID and exact artifact/receipt IDs, sizes and SHA-256;
- trusted signer fingerprint and separately authenticated public-key/config
  recovery procedure; no secret or secret path;
- role capability/scope observations and negative-test results;
- exact-version retention mode/until, observed time and protected group horizon;
- real upload order, independent discovery/readback results, unknown/crash
  cases, rejection cases and complete/incomplete scan status;
- local D-1A pair validation result and absence of original local inputs;
- explicit known limits: no signer-compromise immunity, no cryptographic
  completeness/newest proof, governance admin override, and tested platforms.

The packet is operational evidence; secret provisioning remains separate.
Public reports should redact account-specific identifiers when not needed;
the private recovery kit retains exact non-secret provider IDs. A D-1C rerun
must be able to discover without relying on IDs in this packet.

D-1C must then use a truly clean environment and independently recovered
credentials/verification anchor/config/age identity, obtain the signed commit
and exact objects through real B2, obtain a trusted checkout at the original
revision, decrypt and restore through unchanged D-1A, run real FastAPI lifespan
startup, and prove authoritative owner readback/identity continuity. Include
representative prepared and settled A2 state and current A1 validity history.
No cached original DB/WAL/local receipt/identity/runtime directory or fixture-only
provider is allowed. A controlled dataset is sufficient; real private Mori
conversations are not required.

Only D-1B plus D-1C accepted evidence can close Stage 2D. Every subsequently
enabled durable authority class must join the consistent recovery set before
its Active use. Neither a developer flag, a signed commit nor B2 upload alone
opens that gate.

## 13. Consistency review and implementation prerequisites

No deviation from frozen D-1A or F0 is required. The D-1B signature is a new,
separate offsite producer-authentication layer expressly anticipated by D-1A;
the D-1A receipt/encryption format and trust claims do not change.

Explicit reconciliations:

- write-only uploader vs unknown queries: independent verifier; no hidden
  credential expansion;
- local pair commit vs offsite commit: distinct boundaries and distinct evidence;
- SDK retries vs idempotency: duplicate versions allowed, logical record frozen;
- current downloader revision vs old backup: preserve both; restore from the
  original clean revision;
- retention vs authenticity: independently observed protection, separately
  authenticated bytes;
- recovery-set verification vs admission authority: no new Home/Mind writes.

No architectural blocker remains undecidable in this contract pass. Real
capability tests, dependency/wheel pinning, bounded SDK transport proof,
operator-approved resource provisioning and independent key setup are required
implementation/acceptance work, not claims already proven here. If the selected
SDK wire path cannot satisfy these constraints, stop and report the concrete
deviation instead of adding privileges or editing D-1A.

## 14. Official source record

All links below were retrieved on **2026-09-17**. Provider statements above
come primarily from Backblaze; Home protocol choices are design decisions.
The pinned source links avoid treating an older stable-documentation banner
as the current SDK version.

| ID | Title / URL | Evidence used |
| --- | --- | --- |
| S1 | [b2sdk 2.12.0 — PyPI](https://pypi.org/project/b2sdk/2.12.0/) | Stable release, license, supported Python and distribution hashes. |
| S2 | [Backblaze b2sdk v2.12.0 bucket.py](https://github.com/Backblaze/b2-sdk-python/blob/v2.12.0/b2sdk/_internal/bucket.py) | upload_local_file, full upload, version iteration. |
| S3 | [Backblaze b2sdk v2.12.0 emerge executor](https://github.com/Backblaze/b2-sdk-python/blob/v2.12.0/b2sdk/_internal/transfer/emerge/executor.py) | Multipart dispatch; skip unfinished-file search without listFiles. |
| S4 | [Backblaze b2sdk v2.12.0 api.py](https://github.com/Backblaze/b2-sdk-python/blob/v2.12.0/b2sdk/_internal/api.py) | Authorization/cache mapping; list fallback; exact-ID download/info. |
| S5 | [b2_authorize_account](https://www.backblaze.com/apidocs/b2-authorize-account) | Current Native authorization restriction fields and bucket mapping. |
| S6 | [Cloud Storage Large Files](https://www.backblaze.com/docs/cloud-storage-large-files) | Normal/multipart limits and multipart checksum semantics. |
| S7 | [Application Key Capabilities](https://www.backblaze.com/docs/cloud-storage-application-key-capabilities) | Capabilities, including hide under writeFiles and role restrictions. |
| S8 | [b2_list_file_versions](https://www.backblaze.com/apidocs/b2-list-file-versions) | Version actions, IDs and retention visibility. |
| S9 | [b2_get_file_info](https://www.backblaze.com/apidocs/b2-get-file-info) | Exact-version metadata/readback. |
| S10 | [RFC 8032 — Edwards-Curve Digital Signature Algorithm](https://www.rfc-editor.org/rfc/rfc8032) | Standard Ed25519 signature scheme. |
| S11 | [Ed25519 signing — cryptography 50.0.1](https://cryptography.io/en/50.0.1/hazmat/primitives/asymmetric/ed25519/) | Maintained sign/verify interface. |
| S12 | [Key Serialization — cryptography](https://cryptography.io/en/stable/hazmat/primitives/asymmetric/serialization/) | Standard private/public key serialization. |
| S13 | [Minisign](https://jedisct1.github.io/minisign/) | Narrow external-tool alternative, not selected. |
| S14 | [b2_download_file_by_id](https://www.backblaze.com/apidocs/b2-download-file-by-id) | Exact version retrieval. |
| S15 | [b2_hide_file](https://www.backblaze.com/apidocs/b2-hide-file) | Hide marker semantics. |
| S16 | [Cloud Storage Object Lock](https://www.backblaze.com/docs/cloud-storage-object-lock) | Enablement, defaults, governance/compliance distinction. |
| S17 | [b2_start_large_file](https://www.backblaze.com/apidocs/b2-start-large-file), [b2_upload_file](https://www.backblaze.com/apidocs/b2-upload-file) | Explicit-retention permissions and upload response boundaries. |
| S18 | [Lifecycle Rules](https://www.backblaze.com/docs/cloud-storage-lifecycle-rules) | Version preservation, hide/delete and unfinished-upload rules. |
| S19 | [B2 Cloud Storage Pricing](https://www.backblaze.com/cloud-storage/pricing) | Current illustrative storage rate; revisit before resource setup. |
| S20 | [cryptography — PyPI](https://pypi.org/project/cryptography/) | Current stable signing-library candidate. |
| S21 | [b2sdk v2.12.0 public v3 surface](https://github.com/Backblaze/b2-sdk-python/blob/v2.12.0/b2sdk/v3/__init__.py) | Selected public SDK namespace. |

**READY FOR D-1B CONTRACT REVIEW — NOT IMPLEMENTED.**
