# CAPITAL ANOMALY — forensic diagnosis (for opencode-ingresos / worktree-economy lanes)

**Status:** root cause identified at aggregation level; ledger-entry-level
provenance audit running (agent 5b41fc4c → `AUDIT_FINANCE_PROVENANCE.md`).

## The arithmetic

`GET /api/financial/capital/snapshot` → `financial_truth.capital_snapshot()`
→ `cores/financial/dashboard.py::get_dashboard()`:

```python
"plataformas_bounty": {
    "total":  round(total_platform_usd, 2),   # = state.real_balance
    "detalle": {pid: verified + pending}      # per platform
}
```

- `state.real_balance` = **`verified_balance` only**
  (`cores/financial/truth_layer.py:240-242` — property returns verified).
- `detalle[pid]` = `verified_balance + pending_balance`
  (`dashboard.py:186`).

Observed: `total=15,441.98` vs `Σdetalle=55,611.86`. **The endpoint compares
verified-only against verified+pending — they can never reconcile.** Not
proof of fake money; proof of mislabeled aggregation.

## Where the pending ~46k on "hackerone" comes from

`TruthLayer.get_state()` (`truth_layer.py:329-401`) replays
`_all_ledger_entries()` and classifies each entry via
`classify_value(source, event)` into VERIFIED_REAL / PENDING / ESTIMATED /
MANUAL_INPUT / disputed. Entries classified PENDING accumulate into
`pending_balance` per platform — including, per `dashboard.py:204`,
`liquidez.pendiente = wallet.pending_balance + state.pending_balance`
(≈80,339.77 observed).

**Open question for the provenance audit:** which ledger entries produce
hackerone pending ≈46k — real platform syncs, manual inputs, estimated
values, or test/fixture contamination. `test_platform: 5,910` in detalle is
a strong contamination signal by name alone.

## Recommended fix shape (reversible, no data deletion)

1. `detalle[pid]` must expose the full breakdown, not a merged sum:
   `{verified, pending, estimated, manual, disputed}` per platform —
   `PlatformFinancialState` already carries these fields
   (`truth_layer.py:197-216`); dashboard just isn't emitting them.
2. `plataformas_bounty.total` should be labeled `verified_total` (or the
   endpoint should return `totals: {verified, pending, estimated, manual}`)
   so UI never mixes scopes.
3. `patrimonio_total` must state its composition: currently
   `crypto + verified_platform + takenos + atlas` — pending/estimated/
   manual are correctly EXCLUDED from patrimonio but INCLUDED in detalle.
   Keep that exclusion; make it visible.
4. After the fix, every displayed figure needs a provenance badge
   (VERIFIED / PENDING / ESTIMATED / MANUAL / NO_VERIFICADO) per V6.1 §4.

## Guardrails

- Financial metrics stay **NO CONFIABLES** until the provenance audit
  classifies every bucket (see mandate §2 anomaly A).
- Do NOT delete or rewrite ledger entries — classification/labels only.
- Withdrawal entries without `tx_hash`/`has_proof` already downgrade to
  PENDING (`truth_layer.py:306-312`) — keep that fail-closed behavior.
