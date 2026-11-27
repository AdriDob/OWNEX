# LIVE_ORDER Cryptographic Authorization — OWNEX V5.2

**Status:** implemented (Agent 1) · **Closes:** V5.1 P0 — `permissions.json` forgeable
**Modules:** `cores/connections/grants.py` (new), `cores/connections/permissions.py` (extended)

---

## 1. The defect being closed

In V5.1, `LIVE_ORDER` was granted purely by the contents of
`<data_dir>/connections/permissions.json`. A hand-edited file containing

```json
{"jupiter": {"mode": "LIVE_TRADING_AUTHORIZED", "acknowledged": true}}
```

granted `LIVE_ORDER` to every caller of `allows()`/`require()`. The file had
no integrity protection — it *was* the trust boundary.

## 2. Design

`permissions.json` remains the **autonomy ladder SSOT** (mode per provider),
but `LIVE_ORDER` is now a two-key capability:

```
LIVE_ORDER  =  mode == LIVE_TRADING_AUTHORIZED
            AND  valid signed grant exists (unexpired, unconsumed)
            AND  OWNEX_DISABLE_LIVE_ORDERS is not set
```

The mode file can still be forged — forging it now buys the attacker
*nothing*: without the grant-signing key they cannot produce a grant, and
`capabilities()`/`allows()` strip `LIVE_ORDER` whenever no valid grant
exists. `get_record()` reports `live_order_enabled: false` and a secret-free
`grant` summary for forged entries.

### 2.1 Signing key

- Path: `<data_dir>/connections/.grant_key`
- Generated lazily on first grant issuance via `secrets.token_hex(32)`
- Permissions: `0600`, created with `O_CREAT|O_EXCL` (never overwritten)
- **Never logged, never returned by any API, snapshot, record or audit entry.**
- Lives *next to* — not inside — `permissions.json`/`grants.json`, so editing
  the state files cannot leak or forge signatures.

### 2.2 Grant store

`<data_dir>/connections/grants.json`:

```json
{
  "version": 1,
  "grants": {
    "<provider_key>": {
      "claims": { "...signed fields..." },
      "signature": "<hmac-sha256 hex>",
      "consumed_at": null
    }
  },
  "used_nonces": ["..."],
  "retired_nonces": ["..."]
}
```

One active grant per provider; issuing a new grant replaces the old one.

### 2.3 Grant schema (signed claims)

| Field | Meaning |
|---|---|
| `provider` | Provider key (must match the record key) |
| `scope` | `"operator"` (wildcard intent) or `"operation"` (bound intent) |
| `account` | Broker/account id — `null` = wildcard |
| `symbol` | Instrument/pair — `null` = wildcard |
| `side` | `buy`/`sell`/… — `null` = wildcard |
| `quantity` | Max quantity — **upper bound**, `null` = wildcard |
| `max_notional` | Max notional — **upper bound**, `null` = wildcard |
| `reason` | Human-supplied justification (≤200 chars, signed) |
| `nonce` | `secrets.token_hex(16)`, unique per grant |
| `issued_at` / `expires_at` | ISO-8601 UTC; TTL enforced |

Signature = `HMAC-SHA256(key, canonical_json(claims))`, compared with
`hmac.compare_digest`. Stdlib only — no new dependencies.

### 2.4 TTL & single-use policy (decision)

- **TTL-bound:** default `3600s` (1h); `issue_grant` accepts up to
  `MAX_GRANT_TTL_SECONDS = 86400` (24h). Short TTL bounds the replay window.
- **Single-use:** `require_live_order()` consumes the nonce on success
  (`consumed_at` set + nonce moved to `used_nonces`). `allows()` /
  `live_orders_allowed()` / `verify_grant()` are **non-consuming** — they
  only report that a valid grant exists (they cannot bind an intent).
- Retired grants (downgrade/revoke) move their nonce to `retired_nonces`.

### 2.5 Intent matching (`require_live_order` / `verify_grant`)

Adapters SHOULD call `permissions.require_live_order(provider, intent)`
immediately before broadcasting a real order. `intent` is a dict with
canonical keys `account`, `symbol`, `side`, `quantity`, `max_notional`
(aliases accepted: `pair`/`instrument`/`market`, `qty`/`amount`,
`account_id`/`broker_id`, `notional`).

Rules: every non-`null` claim field must be satisfied — strings compare
case-insensitively; `quantity`/`max_notional` are **upper bounds**
(request ≤ grant). Missing request fields for bound claims → deny.
Operator-scope grants (all intent fields `null`) match any single operation
once.

### 2.6 Kill-switch

`OWNEX_DISABLE_LIVE_ORDERS=1|true|yes|on` → `live_orders_disabled()` →
`live_orders_allowed()` returns `False` for **all** providers regardless of
mode or grants; `capabilities()` strips `LIVE_ORDER`; `require_live_order`
raises `PermissionDeniedError` with a `kill_switch` audit event.

**During V5.2 the flag stays unset** — live orders are *effectively* off in
production because no UI/API path issues grants yet (see §5). The mechanism
is armed; the human action is not wired.

## 3. Backward compatibility decision

`set_mode(provider, LIVE_TRADING_AUTHORIZED, acknowledge_risk=True)` is
**kept and now produces a grant**: it mints an *operator-scope* grant
(wildcard intent, 1h TTL, single-use) **before** persisting the mode. If key
or grant issuance fails, the escalation is rejected — the ladder never
records an ungrantable LIVE mode.

- Lower modes: unchanged.
- Same-mode `set_mode(LIVE, …)` is a no-op **unless** `acknowledge_risk=True`
  and no active grant exists — then it renews the grant. A forged LIVE entry
  cannot mint a grant through the no-op path (ack required again).
- `revoke()` and any downgrade call `grants.retire_grant()` — grant dies with
  the mode.
- `get_record()` gains `live_order_enabled` (bool) and `grant`
  ({scope, expires_at, consumed, active}) — no key, no signature, no nonce.

## 4. Fail-closed matrix

| Condition | Result |
|---|---|
| Forged `permissions.json` (any `acknowledged`) | mode parses; `LIVE_ORDER` denied (no grant) |
| Corrupt `permissions.json` | deny-by-default (V5.1 behavior kept) |
| Corrupt `grants.json` | all grants denied (`grants_store_corrupt`) |
| Missing `.grant_key` | all grants denied (`grant_key_missing`) |
| Bad signature / tampered claims | denied (`grant_bad_signature`) |
| Expired grant | denied (`grant_expired`) |
| Consumed / replayed nonce | denied (`grant_consumed`/`grant_nonce_replayed`) |
| Intent mismatch / missing bound field / over-limit qty | denied (`intent_*`) |
| Kill-switch env set | everything denied (`kill_switch`) |
| Any unexpected exception in grant checks | caught → deny + `logger.warning` — `allows()` never raises |

Denials write `live_order_denied` / `grant_denied` / `escalation_denied`
events to `permissions_log.jsonl` (append-only, audited).

## 5. What the coordinator / adapters must wire

1. **API endpoint for `issue_grant`** — e.g.
   `POST /api/connection-manager/accounts/{provider}/live-grant` calling
   `grants.issue_grant(provider, confirm=True, reason=…, account/symbol/side/
   quantity/max_notional/ttl_seconds)`. Must require the same human-auth
   strength as `acknowledge_risk` today. **Do not** expose `.grant_key`,
   signatures or nonces beyond the public record fields.
2. **Adapter adoption of `require_live_order(provider, intent)`** — replace
   or augment the current `permissions.require(provider, LIVE_ORDER)` calls
   in `core/investment/adapters/*`, `cores/trading/executor.py`,
   `core/revenue_multiplier/crypto_trader.py`, and `api/routers/*` so the
   operation intent is bound and the grant consumed. Until adopted, grants
   behave as TTL-bound capability tokens (still crypto-gated, not
   intent-bound, not consumed).
3. **Optional:** surface `record["grant"]` / `live_order_enabled` in the
   permissions UI; add a "revoke grant" affordance (already covered by
   `revoke()`/downgrade).
4. `OWNEX_DISABLE_LIVE_ORDERS=1` can be set in deployment envs that must
   hard-disable live orders even if a grant exists.

## 6. Residual risks (honest)

- **Same-uid filesystem attacker:** `.grant_key` is only `0600`-protected.
  An attacker running as the same user can read the key and mint grants.
  Mitigation would need an external signer/HSM or OS keychain — out of scope.
- **Rollback replay:** `grants.json` is a single file; rolling it back to a
  pre-consumption snapshot resurrects an unconsumed grant *within its TTL*
  (≤24h, default 1h). `used_nonces`/`retired_nonces` live in the same file,
  so they roll back too. Detected only via audit-log forensics. Short TTLs
  bound the window; consider moving nonce state to the DB or an append-only
  log in a future hardening pass.
- **`allows()`/`require()` granularity:** the legacy path verifies grant
  validity but cannot bind intent or consume — it stays a capability check.
  `require_live_order` is the strong path; adoption is required for full
  binding (see §5.2).
- **permissions.json still forgeable for lower modes** (READ_ONLY…
  CONFIRMATION_REQUIRED): accepted — those modes cannot move money; only
  `LIVE_ORDER` got the crypto boundary. `FUNDS_TRANSFER`/`WITHDRAW` remain
  ungrantable by any mode.
- **Mode file + privileged `set_mode` call:** an attacker who can already
  invoke `set_mode(LIVE, acknowledge_risk=True)` through an authenticated
  channel can mint an operator grant — same trust level as V5.1's ack flag,
  now additionally signed and TTL-bound.

## 7. Test commands

```bash
# Focused V5.2 grant suite
python -m pytest tests/test_permissions_grants.py -x -q

# Required gate set
python -m pytest tests/test_permissions*.py tests/test_execution_gate_coverage.py tests/test_redteam_v51.py -x -q

# Regression surface that exercises set_mode(LIVE)/live_orders_allowed
python -m pytest tests/test_connection_permissions.py tests/test_live_execution_gate.py \
    tests/test_investment_wiring.py tests/test_broker_capability_matrix.py -x -q

# Lint / types
ruff check cores/connections/grants.py cores/connections/permissions.py \
    tests/test_permissions_grants.py tests/test_redteam_v51.py tests/test_execution_gate_coverage.py
mypy cores/connections/grants.py cores/connections/permissions.py
```

Latest run: **79 passed** (grants 24 + redteam + gate coverage) and
**104 passed** on the wider permission surface; ruff + mypy clean.
