# OWNEX V5.1 — FASE 0 BASELINE (verified 2026-11-24)

## Estado confirmado (verificado esta sesión)

- Git: branch `main`, 84 archivos modificados/untracked sin commit (trabajo V5 + previo). Nada commiteado/pusheado.
- Suite pytest: **6,577 collected → 6,554 passed / 0 failed / 21 skipped / 2 xfailed** (run completo, 5m24s).
- `forge test` Morpho workspace: 314/314 MidnightAdapterTest pass.
- Frontend: `npm run build` OK, biome clean en archivos tocados.
- Fail-closed gates LIVE_ORDER: implementados en 9 providers + 13 tests (`tests/test_live_execution_gate.py`).
- Economy wiring: PAYMENT_CONFIRMED en payment_trail/live_pipeline/API; CAPITAL_AVAILABLE idempotente.
- E2E: tests/test_e2e_flows.py 10 tests verdes (Flows A/B/C).

## P0 confirmado — trades.jsonl sigue contaminándose

- `~/.ownex/investment/trades.jsonl`: **442 líneas** (era 435 al cierre de V5 → **+7 durante la suite completa**).
- Causa raíz doble: (a) `api/main.py:224` pinea `OWNEX_DATA_DIR=~/.ownex` al importar → inmune al HOME patching;
  (b) tests que no fijan OWNEX_DATA_DIR escriben ahí (test_investment.py ya aislado; otros archivos NO).
- `~/.orion/investment/trades.jsonl`: 226 líneas (pre-migración, también contiene datos de test).
- Migración one-shot ya copió ~/.orion → ~/.ownex (no hay que repetirla).
- **Regla V5.1**: ningún test puede escribir en ~/.ownex ni ~/.orion. Estado de métricas de inversión marcado UNTRUSTED_DATA hasta FASE 1/A.

## Archivos de ownership por agente (disjuntos)

| Agente | Puede escribir | Solo lectura |
|---|---|---|
| A — Data Forensics | `docs/v5.1/DATA_FORENSICS.md`, `/tmp/forensics_*` | `~/.ownex/**`, `~/.orion/**`, `core/investment/**`, consumers |
| B — Paper Trading | `tests/test_paper_trading*.py` (nuevos), `docs/v5.1/PAPER_TRADING.md` | `cores/trading/**` (fix solo si test lo exige → reportar primero) |
| C — Economic Orchestrator | `cores/opportunity/revenue_ledger.py`, `core/opportunity/payment_trail.py`, `cores/economy/**`, `tests/test_economic*.py`, `tests/test_revenue*.py`, `tests/test_payment_trail.py`, `docs/v5.1/ECONOMIC_CIRCUIT.md` | — |
| D — Live Order Safety | `tests/test_execution_gate_coverage.py` (nuevo), `docs/v5.1/LIVE_ORDER_SAFETY.md` | todo el código productivo |
| E — Frontend Contracts | `frontend/src/**`, `docs/v5.1/FRONTEND_CONTRACTS.md` | backend api/ |
| F — Red Team (posterior) | `docs/v5.1/RED_TEAM.md` + tests nuevos `tests/test_redteam_*.py` | todo |

Coordinador (yo): `docs/v5.1/**` resto, `tests/test_e2e_flows.py`, `tests/conftest.py` si FASE 4 lo requiere, integración.

## Riesgos nuevos detectados en baseline

- R-V51-1: tests no aislados siguen escribiendo en `~/.ownex` (probado: +7 trades durante suite).
- R-V51-2: `RevenueLedger.record_amount("paid")` bypasea evidencia (call sites wired, método directo abierto).
- R-V51-3: gates LIVE_ORDER auditados solo por tests propios — falta auditoría de rutas alternativas (endpoints, jobs, SDK directo).
- R-V51-4: frontend contracts sin verificar (ownexData typing, DataTable rows/items, /decision mount).
- R-V51-5: trades.jsonl clasificaciones UNKNOWN hasta forense A.

## Dependencias

A (forense) es prerrequisito de cualquier decisión sobre métricas de inversión.
C y D pueden modificar tests productivos → F revisa después.
B y E son independientes entre sí y del resto.
F arranca cuando A–E entreguen.
