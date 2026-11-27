# V5.3 — LIVE_ORDER Grant Hardening

Hardening pass over the V5.2 signed-grant system (`cores/connections/grants.py`).
Two residual risks from `docs/v5.2/LIVE_ORDER_AUTH.md` are addressed:

1. **Anti-rollback for consumed nonces** — restoring an old `grants.json`
   snapshot must not resurrect single-use grants.
2. **Key storage beyond file-0600** — evaluated honestly; OS keychain used
   as best-effort second copy where a backend exists.

## 1. Anti-rollback design (option a + c)

Three cooperating pieces, all inside `<data_dir>/connections/`:

### `nonces.log` — append-only, hash-chained nonce registry

- One line per blocked nonce: `<nonce> <chain_digest>` where
  `chain_digest = sha256(prev_digest | "|" | nonce)`, chained from
  `_NONCE_GENESIS`. Any mid-file edit or truncation-that-breaks-the-chain
  is detected on load → status `corrupt`.
- Appends use `O_APPEND` + `fsync` **before** `grants.json` is marked
  consumed — the durable record lands first; a crash between the two leaves
  the system fail-closed (registry mismatch), never fail-open.
- Rebuilds (missing file only) are atomic: write `nonces.log.tmp` +
  `os.replace`.
- No rotation: nonces are ~100 bytes/line; even 100k consumptions ≈ 10 MB.

### `nonce_registry` inside `grants.json` — signed head binding

```json
"nonce_registry": {"head": "<sha256 of log tip>", "count": <int>, "sig": "<HMAC>"}
```

`sig = HMAC-SHA256(grant_key, canonical({"head","count","v":1}))`. It binds
the store to the *exact* log tip, so:

- `grants.json` rolled back → stale `head`/`count` ≠ log tip →
  `nonce_registry_mismatch` → **deny**.
- `nonces.log` truncated/rewound → recomputed head ≠ signed head → deny.
- `nonce_registry` edited → HMAC fails → `nonce_registry_tampered` → deny.
- Legacy stores (no `nonce_registry`, pre-V5.3) → every nonce claimed by
  `used_nonces`/`retired_nonces` must be covered by the log, else
  `nonce_registry_inconsistent` → deny; otherwise the registry is adopted
  (signed) on next save.

### Audit trail as third source

`_rebuild_nonce_log` seeds the log from `used_nonces` + `retired_nonces` +
`grant_consumed`/`grant_revoked` events in `permissions_log.jsonl`
(append-only). Deleting `grants.json` **and** `nonces.log` still leaves the
consumed nonces blocked after rebuild.

### Enforcement points

| Path | Behavior on bad/missing log |
|---|---|
| `check_grant` / `grant_active` / `capabilities` (reads) | Lenient: store-side nonce lists still apply; log consulted only when `ok`. Reads never break. |
| `authorize_operation` (consumption — the real gate) | Strict: missing→rebuild, corrupt/error→`nonce_log_unavailable`, replay→`grant_nonce_replayed`, registry mismatch→deny. |
| `retire_grant` | Best-effort durable append; never blocks a downgrade. Heals/maintains registry consistency only when it can sign. |

## 2. Rollback-resistance proof (tests)

`tests/test_permissions_grants.py` (28 tests, all green):

- `test_rolled_back_consumed_grant_nonce_still_rejected` — consume grant →
  restore pre-consumption `grants.json` → `check_grant` =
  `grant_nonce_replayed`, `require_live_order` raises. **The V5.2 residual
  is closed.**
- `test_rolled_back_registry_head_detected_fail_closed` — forge a
  *validly-signed* stale `nonce_registry` (test holds the tmp key) →
  `authorize_operation` = `nonce_registry_mismatch`.
- `test_tampered_nonce_log_fails_closed_for_consumption` — break the hash
  chain → reads still report the grant active, consumption returns
  `nonce_log_unavailable` / raises.
- `test_missing_nonce_log_rebuilds_and_preserves_blocks` — delete the log →
  next consumption rebuilds it from store+audit; old nonces stay blocked.
- `test_rebuild_uses_audit_when_store_rolled_back` — roll back
  `grants.json` **and** delete `nonces.log` → audit events re-block the
  consumed nonce on rebuild.
- Kill-switch (`OWNEX_DISABLE_LIVE_ORDERS`), TTL, signature, intent-binding
  and single-use tests unchanged and green.

**Honest limit:** an attacker who snapshots and restores *all three* files
(`grants.json` + `nonces.log` + `permissions_log.jsonl`) to a consistent
pre-consumption state still wins — no purely-local scheme survives a
full-state rollback. Mitigations: OS-level immutable/snapshotted backups of
`connections/`, shipping `nonces.log` to append-only/WORM storage, or an
external signer (below).

## 3. Key storage decision

Options evaluated:

- **(a) `.grant_key` file, mode 0600** — kept as the *canonical* store.
  `O_EXCL` creation, never overwritten, never logged, never in API
  snapshots. Test `test_key_file_is_0600_and_never_leaks` still enforces this.
- **(b) OS keychain via `keyring`** — `keyring 25.7.0` + `SecretStorage
  3.5.0` ARE installed, so implemented **defensively**:
  - `_keyring_backend()` returns the module only when
    `keyring.get_keyring()` yields a real backend (the `fail` backend —
    e.g. headless Linux without Secret Service — is treated as "no
    keychain").
  - On key creation the key is mirrored to the keychain
    (`ownex.grant_signing_key` / per-data-dir account name derived from a
    SHA-256 of the base dir, so multiple OWNEX installs don't collide).
  - If `.grant_key` is lost, `_load_key` recovers it from the keychain and
    rewrites the file 0600 (self-heal). If the filesystem is unwritable the
    keychain alone can still serve the key.
  - Every keyring call is wrapped; any failure degrades silently to
    file-only. No new dependency was added (keyring was already installed).
- **(c) External signer / HSM** — documented as the real boundary; not
  implemented (no infra in repo).

**Why file stays canonical:** tests, ops runbooks and the V5.2 contract
all assume `<data_dir>/connections/.grant_key`; making the keychain
primary would break headless deployments where no backend exists. The
keychain adds a *second protected copy + recovery*, which is the honest
increment available without new infrastructure.

### Residual same-uid risk (honest)

A same-UID attacker can still: read `.grant_key` (0600 only stops other
UIDs), call `keyring.get_password` where a backend exists, and rewrite all
state files consistently. The crypto boundary protects against *state-file
forgery* (the P0) and now *partial* rollback (the P1); it does not protect
against a fully-compromised same-UID process. Full protection requires an
external/HSM-backed signer, WORM/audit shipping, or OS-level file
immutability — tracked as future work.

## 4. Backwards compatibility / migration

- `grants.json` gains an optional `nonce_registry` field; `_load_store`
  ignores unknown keys and round-trips it. Old files load unchanged
  (`nonce_registry=None` → legacy path in `_nonce_append_gate`).
- Missing `nonces.log` → rebuilt lazily on first consumption or retire
  from `used_nonces` + `retired_nonces` + audit `grant_consumed`/
  `grant_revoked` events. Pre-V5.3 consumed nonces therefore remain blocked
  after upgrade.
- Corrupt `nonces.log` → consumption denies (`nonce_log_unavailable`)
  until an operator restores/rebuilds it; reads keep working. There is no
  automatic "trust me" rebuild of a *corrupt* log — only of a *missing* one.
- `STORE_VERSION` unchanged (1): no grant-claim format change, so existing
  unexpired grants remain valid.

## 5. Commands

```bash
python -m pytest tests/test_permissions_grants.py tests/test_permissions*.py \
  tests/test_redteam_v51.py tests/test_execution_gate_coverage.py \
  tests/test_broker_capability_matrix.py -x -q   # 112 passed
ruff check cores/connections/grants.py cores/connections/permissions.py \
  tests/test_permissions_grants.py              # clean
```
