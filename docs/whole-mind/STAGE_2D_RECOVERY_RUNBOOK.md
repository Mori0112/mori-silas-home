# Stage 2D D-1A Local Recovery Runbook

Status: **LOCAL RECOVERY SUBSTRATE**. This runbook does not claim that Stage
2D is complete. Real Backblaze B2 upload/download and a clean-environment
offsite drill remain D-1B/D-1C acceptance work.

## Security and authority boundary

Home SQLite remains the only authoritative store. D-1A calls the existing
`backup_database()` SQLite Online Backup API, then verifies the resulting
snapshot before packaging it. It never copies a live database file directly,
never migrates or repairs a restore, and never creates Raw Evidence or admission
authority.

The checked-out repository revision defines the exact accepted migration list,
names, checksums, and canonical schema. Backup, audit, and restore bind the
requested revision to the actual Git `HEAD` of the same checkout containing the
executing recovery package and migration directory. They reject staged or
unstaged tracked changes and untracked loadable source below `backend/app`.
Ignored runtime/private data is not inspected. Evidence from another repository
or worktree cannot label an artifact. A future packaged deployment will need
separately reviewed signed or baked revision evidence; D-1A does not weaken the
source-checkout contract in anticipation of it.

Before publication, restore performs SQLite integrity/foreign-key checks,
migration validation, exact schema attestation against a temporary reference
database built by those migrations, datastore readiness checks, and
authoritative owner audit. Extra or missing tables, indexes, triggers, views,
constraints, or foreign-key structure fail closed without repair. This is not
FastAPI lifespan startup. Real lifespan startup is tested
separately after local restore; D-1C must repeat startup and authoritative
readback in the real clean environment. Startup cannot silently upgrade a stale
database.

The private recovery envelope contains exactly two uncompressed regular-file members:

- `manifest.json`
- `home.sqlite3`

D-1A freezes an 8 GiB maximum database, adds only bounded ZIP/ZIP64 framing
allowance for the decrypted envelope, and permits a separate conservative 32
MiB `age` framing allowance for the encrypted artifact. Receipt bytes,
receipt-declared encrypted size, actual encrypted size, streamed decrypted
output, envelope inventory, members, and total uncompressed size are all
bounded before the next expensive processing step. These limits protect local
I/O and staging even when a valid ciphertext was created by an untrusted party;
they do not imply producer authentication.

Before Python's ZIP parser is allowed to build its inventory, a format-specific
preflight validates the EOCD/ZIP64 records, rejects multi-disk or impossible
offsets, and bounds the entry count and encoded central directory. A physically
present ZIP64 locator is authoritative even when classic EOCD fields are not
sentinels; classic and ZIP64 descriptions must agree wherever both can
represent the value. The regular ZIP validation then enforces the exact
two-member contract.

The manifest and database are encrypted together before leaving local staging.
The only plaintext companion is a sanitized receipt containing an opaque backup
UUID, creation time, repository revision, encrypted artifact size/digest, and
sanitized evidence identifying the verified `age` release artifact and runtime
executable digest.
It contains no message text, Subject semantics, database plaintext digest,
credentials, recipient, or key material. Object names and future provider
metadata must use the opaque backup UUID and contract version only.

Backup accepts only native public post-quantum `age` recipients. It has no API
for an identity/private key. Restore accepts the independently recovered
identity. The uploader credential, future B2 restore credential, and age
identity are separate assets. Never place the private identity in this
repository, an environment example, the encrypted artifact directory, B2
metadata, or an uploader configuration.

Private staging receives restrictive owner-only permissions. Every stage gets
a strict ownership marker before private recovery payload is written. The
marker binds its contract version, operation, exact target fingerprint, and a
unique operation UUID. Caught failures perform strict stage removal and report
any cleanup failure rather than silently claiming success. Abrupt process
termination is not claimed to erase plaintext and can leave a marked,
target-bound stage. A normal retry refuses to run while that stage exists; it
never guesses that another invocation is stale and never deletes it. The
operator must inspect it and invoke the explicit cleanup command. Cleanup
removes only a nonsymlink directory whose strict marker matches the requested
operation and target. Missing, malformed, mismatched, or symlink markers are
preserved for inspection.

Ordinary completion and caught failure use strict, observable cleanup. Backup
deletes and verifies removal of its plaintext SQLite snapshot and plaintext ZIP
before publishing the encrypted artifact/receipt pair. Restore deletes its
decrypted ZIP before publishing the database. A cleanup failure makes the
operation fail and leaves the marked stage for explicit reconciliation; it is
never reported as a successful cleanup. Abrupt process death remains a separate
case and can leave marked plaintext staging. If final publication already
succeeded before a later stage-directory cleanup failure, the validated target
or committed pair is not automatically deleted; the explicit cleanup error is
a reconciliation state, and the operator must inspect both final names and the
owned stage before retrying.

Restore establishes and verifies private permissions on the staged database
before publication. Its final state-changing boundary is a same-filesystem,
no-overwrite hard-link publication. It performs no expected fallible
permission-hardening step after the target becomes visible. Existing targets
are never replaced. The target namespace consists of the main database plus
the sibling `-wal`, `-shm`, and `-journal` names. All four must be absent before
staging and immediately before publication. A foreign sidecar detected across
publication makes the operation fail into explicit reconciliation: both the
published target and foreign sidecar are preserved, and the target is not
reported as a verified successful restore. Restore never attempts a
check-then-unlink rollback and never opens, checkpoints, repairs, or deletes
either path automatically.

Backup publishes two final names, which are not a filesystem transaction. The
encrypted artifact is published first and the receipt last. The receipt is the
operational commit marker for the pair: a backup is committed only when both
files exist and the receipt's identity, size, and SHA-256 bind to that artifact.
Artifact alone and receipt alone are incomplete, uncommitted backups. A crash
after artifact publication deliberately leaves an orphan artifact; normal
operation fails closed and does not delete it without separate ownership
reconciliation. D-1B discovery/upload must accept only committed, validated
pairs and must not interpret object existence as backup success.

## Pinned tool

Use `age` v1.3.2 from an official release artifact listed in
`backend/recovery-tools.lock.json`. Version output alone is not supply-chain
verification. Before backup or restore, the verification command checks the
exact official archive SHA-256, the exact accompanying `.proof` artifact
SHA-256, the runtime executable bytes against the archive member, and the
reported version. The backup/restore API accepts only the resulting opaque
verified-tool evidence and rechecks executable bytes and version at use time.
D-1A does not download, extract, or install tools automatically.

The pinned `.proof` digest makes the reviewed official proof artifact part of
the reproducible evidence set. D-1A verifies that exact artifact's bytes; it
does not itself perform an independent Sigstore identity/policy verification
and does not claim that a version string or decorative proof metadata pins an
arbitrary executable.

`age` provides confidentiality and ciphertext integrity for a holder of the
recovery identity. It does **not** authenticate the backup producer: the
recipient is public, so another party can create a valid ciphertext. The
plaintext receipt binds a discovered pair and detects transport substitution,
but it is not a signature and can also be regenerated by an attacker. D-1A
therefore makes no authenticated-origin or creator-provenance claim.

Generate the recovery identity on a controlled machine:

```text
age-keygen -pq -o recovery-identity.txt
age-keygen -y recovery-identity.txt > recovery-recipients.txt
```

Keep at least two independently controlled recovery copies of the private
identity. A recipient file is public and may be present on the backup machine;
the identity must not be. The repository ignores the documented
`recovery-identity*.txt`, recovery staging, and plaintext `recovery-envelope.zip`
names as defense in depth, but the real identity and ordinary recovery outputs
must still be created outside the checkout.

## Commands

Run from `backend` with the repository's pinned Python environment.

First bind the installed executable to reviewed release evidence:

```text
python -m app.recovery verify-tool \
  --age-platform windows-amd64 \
  --age-artifact PATH_TO_OFFICIAL_AGE_ARCHIVE \
  --age-proof PATH_TO_OFFICIAL_AGE_ARCHIVE.proof \
  --age-binary PATH_TO_EXTRACTED_AGE
```

Create a local encrypted artifact and sanitized receipt using the same four
tool arguments:

```text
python -m app.recovery backup \
  --database PATH_TO_HOME_SQLITE \
  --artifact PATH_TO_OPAQUE_BACKUP.age \
  --receipt PATH_TO_OPAQUE_BACKUP.receipt.json \
  --repository-revision FULL_40_CHARACTER_COMMIT_SHA \
  --age-platform windows-amd64 \
  --age-artifact PATH_TO_OFFICIAL_AGE_ARCHIVE \
  --age-proof PATH_TO_OFFICIAL_AGE_ARCHIVE.proof \
  --age-binary PATH_TO_PINNED_AGE \
  --recipient PUBLIC_AGE_PQ_RECIPIENT
```

Audit an existing authoritative database without writing it:

```text
python -m app.recovery verify \
  --database PATH_TO_HOME_SQLITE \
  --repository-revision FULL_40_CHARACTER_COMMIT_SHA
```

Restore into a path that does not exist:

```text
python -m app.recovery restore \
  --artifact DOWNLOADED_BACKUP.age \
  --receipt DOWNLOADED_BACKUP.receipt.json \
  --identity INDEPENDENTLY_RECOVERED_IDENTITY.txt \
  --target NEW_HOME_SQLITE_PATH \
  --repository-revision FULL_40_CHARACTER_COMMIT_SHA \
  --age-platform windows-amd64 \
  --age-artifact PATH_TO_OFFICIAL_AGE_ARCHIVE \
  --age-proof PATH_TO_OFFICIAL_AGE_ARCHIVE.proof \
  --age-binary PATH_TO_PINNED_AGE
```

If a marked stage remains after a process crash, normal retry will refuse it.
After inspection, clean only the exact target-bound owned stage:

```text
python -m app.recovery cleanup-staging \
  --operation restore \
  --target NEW_HOME_SQLITE_PATH
```

For an interrupted backup, use `--operation backup` and pass the encrypted
artifact path as `--target`. A false result means the candidate was absent or
could not be proven owned; inspect it manually rather than deleting it.

Successful restore proves ciphertext decryption and integrity verification,
receipt/artifact pair binding, exact envelope membership,
member size/digest, SQLite integrity and foreign keys, exact migration history
and schema inventory,
ordinary Home readiness, canonical default Session, canonical Silas Subject,
Home Session/Message/Setting/Turn authority, A1 Evidence/validity history, and
A2 epoch/obligation/fence/settlement history. The receipt and command outcome
are evidence; do not record secrets, message content, local identity paths, or
unencrypted database material in a report.

A canonical PREPARED A2 obligation may remain unresolved after a crash or may
reconcile to a request conflict or other legal historical classification. The
recovery audit preserves that history without treating it as settlement
authority. SETTLED obligations remain strict and must still prove their exact
Home batch, Evidence correspondence, and canonical settlement manifest.

## Clean-environment drill still required

D-1C must use a clean checkout at the recorded revision, a fresh runtime data
directory, a real B2 retrieval, and independently recovered age identity and
runtime secrets. It must exclude the original database, WAL/SHM, local backup,
cached identity, and original data directory. A controlled authoritative test
dataset is sufficient; real private Mori conversation data is not required.

The drill must exercise backup, age encryption, real B2 upload, B2 retrieval,
clean environment, independent key recovery, decryption, restore, application
startup, and authoritative readback. Later durable authority classes must join
the recovery-set contract before their Active use.

## Donor decision record

No donor-owned state or schema is present. All direct code is Home-native and
was rewritten for Home contracts.

| Source | Pinned commit / license | Primitive reviewed | Decision and Home target | Authority difference and tests |
| --- | --- | --- | --- | --- |
| Mori0112/mori-silas-home | `07c5e5979fee636d14c1e049135b467e08415484`; project license | `backend/app/db/connection.py::backup_database` | **Adopt** unchanged as snapshot boundary | Home remains authoritative; existing and D-1A online-write tests verify consistent SQLite backup. |
| P0luz/Ombre-Brain | `115d831d979bf67efc7150f976e2cb34c333c935`; MIT | `src/ombrebrain/storage/backup_archive.py`; archive member normalization, allowlist, bounds, duplicate/symlink rejection, digest verification, cleanup | **Adapt** in `app/recovery/archive.py` | Ombre Markdown/Sources/embedding ownership rejected. Tests were rewritten for exact Home manifest/database members plus Windows paths, traversal, compression, duplicates, links, tamper, and cleanup. |
| P0luz/Ombre-Brain | same | `tests/test_backup_archive.py` hostile fixtures | **Adapt tests**, not code | Home tests enforce its smaller exact envelope and owner audit. |
| death34018-hue/AionsHome | `7e32cb8d0c329a5807e7a08d2434a74f5f7c2ccc`; MIT | `aion-chat/scripts/recover_recycle_theater.py`; freeze, evidence hash, pre-mutation snapshot, conflict refusal | **Adapt discipline** in recovery service/runbook | Incident-specific tables, paths, and merge behavior rejected. Home never mutates the source or merges partial data. |
| death34018-hue/AionsHome | same | `aion-chat/scripts/restore_required_data_from_backup.py`; allowlist, no overwrite, temporary verification, atomic publish, counts/FK/readback | **Adapt discipline** in archive/audit/service | Home restores one complete authoritative database and validates every current owner. Tests cover no-overwrite, owner corruption, FK, counts, and publication boundary. |
| death34018-hue/AionsHome | same | `aion-chat/monthly_chat_archive.py`; sanitized evidence and hash verification | **Adapt concept** in private manifest/plain receipt split | No chat archive or domain-specific export was copied. |
| WrenWen | reviewed contract donor; no code transplant | snapshot, dry-run/apply, readback | **Adapt contract only** | D-1A separates backup, verify, and restore commands and requires readback. |
| LMC-5 | reviewed contract donor; no AGPL transplant | active/warm/cold recovery and pre-mutation snapshot | **Adapt vocabulary/discipline only** | No source transplant; D-1A is local substrate, B2 is later offsite tier. |
| Folio | reviewed contract donor | preview, snapshot, scheduling/verification mindset | **Adapt contract only** | Git-repository backup design rejected; scheduling remains separate. |
| Connie | reviewed product/acceptance donor | backup, restore, observability, acceptance | **Adapt requirements only** | No source transplant or donor authority. |
| Haven Ombre, Nocturne, AstrBot Desire System 2.0, Non/Nest, Tidal Memory, Memory Recall Rerank, Dayflow, WakeTrace, Xinchao·Nian | reviewed negative set | unrelated state snapshots or inherited lineage | **Reject** | No disaster-recovery primitive with independent authority evidence. Dayflow snapshot is Current Context; Xinchao is lineage evidence, not an independent donor. |

The code and tests preserve provenance through this runbook. They do not create
a donor registry or a second recovery truth center.

## D-1B and D-1C remaining acceptance

D-1B must establish a dedicated private Backblaze B2 bucket, minimally scoped
uploader credentials without delete or account administration, separate restore
credentials, unique opaque object names, and reviewed retention/Object Lock
policy. Its security review must also define the offsite provenance trust
boundary against forged replacement objects, compromised uploader credentials,
object/version substitution, and receipt replacement. B2 versions, Object Lock,
and credential separation can constrain deletion or replacement history; they
do not cryptographically prove who created ciphertext. If independent producer
authentication is required, D-1B must design it separately with a standard
mechanism and an independently recoverable signing-key contract rather than add
custom cryptography or casually reuse the age identity. D-1C must perform and
record the real clean-environment drill. Until
both pass, Stage 2D remains incomplete and production Active private Raw
Evidence admission remains blocked.
