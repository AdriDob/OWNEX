# OWNEX V5.2 — CRITICAL CLOSURE + INTEGRATED ALPHA — Informe Final

> Mandato: cerrar bypass de autorización financiera, recuperación reversible del historial, evidencia de pagos por método, vertical slices reproducibles y Command Center coherente. **LIVE_ORDER permaneció globalmente deshabilitado durante toda la fase** (kill-switch + ningún camino emite grants sin acto humano).

## 1. Resumen ejecutivo

V5.2 cerró el P0 de V5.1: `permissions.json` ya no es falsificable — `LIVE_ORDER` exige un **grant firmado HMAC-SHA256** de un solo uso, con intent de operación vinculado (account/symbol/side/quantity/max_notional), TTL ≤24h y nonce anti-replay; la clave vive fuera del archivo de permisos (`.grant_key`, 0600). El kill-switch global `OWNEX_DISABLE_LIVE_ORDERS` está implementado y LIVE_ORDER quedó efectivo OFF (ninguna UI/API emite grants sin `confirm:true` + `reason`).

Los 8 frentes paralelos entregaron: matriz de brokers (22 adapters), recuperación reversible de trades (30/435 → `PAPER_ONLY_RECOVERED`), modelo de estados de pago con verificadores por método, dos vertical slices E2E (income + investment paper), frontend con provenance badges, y evaluación del harness DeepSeek (VIABLE_WITH_CAVEATS).

## 2. Estado antes / después

| Área | V5.1 | V5.2 |
|---|---|---|
| LIVE_ORDER auth | `acknowledged:true` en JSON = bypass total | Grant firmado single-use + intent + TTL + nonce + kill-switch — **VERIFIED** |
| trades.jsonl | 435 registros, métricas NO CONFIABLE | `trades_verified.jsonl` (30 paper) + provenance labels — **VERIFIED** |
| Evidencia de pagos | esquema estructural único | 4 verificadores por método + estados ADVERTISED→WITHDRAWN_VERIFIED — **VERIFIED** (estructural, no oracle) |
| Brokers | gaps documentados (alpaca/ibkr/set_leverage/MT5) | alpaca/ibkr/set_leverage gateados in-adapter; MT5 documentado env_gate — **VERIFIED** |
| Income slice | Flow A parcial en tests | Slice reproducible con fixture real + pytest subprocess — **VERIFIED** |
| Investment slice | Flow B en unit tests | Slice E2E 12 tests con provenance — **VERIFIED** |
| Command Center | contratos V5.1 | Provenance badges + endpoint gaps resueltos (agent-bounties montado) — **VERIFIED** |

## 3. Entregas por agente

| Agente | Entregable | Resultado |
|---|---|---|
| 1 — LIVE_ORDER auth | `cores/connections/grants.py` + permissions extendido + `docs/v5.2/LIVE_ORDER_AUTH.md` | 79 tests; forged `acknowledged:true` ahora DENEGADO |
| 2 — Trades recovery | `scripts/rebuild_trades_verified.py` + metrics wiring + `docs/v5.2/TRADES_RECOVERY.md` | 30 records, idempotente, original intacto (sha256 verificado) |
| 3 — Payment evidence | `cores/opportunity/payment_evidence.py` + ledger/live_pipeline wiring + `docs/v5.2/PAYMENT_EVIDENCE.md` | 43 tests nuevos; advertised nunca emite PAYMENT_CONFIRMED |
| 4 — Broker audit | `_capabilities.py` + `docs/v5.2/BROKER_MATRIX.md` | 22 adapters; gaps alpaca/ibkr/set_leverage encontrados → cerrados por coordinador |
| 5 — Income slice | `tests/test_e2e_income_slice.py` + `docs/v5.2/INCOME_SLICE.md` | 5 tests; 14 stages; human gates probados |
| 6 — Investment slice | `tests/test_e2e_investment_paper.py` + `docs/v5.2/INVESTMENT_SLICE.md` | 12 tests; FLOW B completo |
| 7 — Frontend | `provenance.ts` + `ProvenanceBadge.vue` + pages + `docs/v5.2/FRONTEND_V52.md` | 242 vitest + build green |
| 8 — DeepSeek | `docs/v5.2/DEEPSEEK_HARNESS.md` | VIABLE_WITH_CAVEATS (plumbing OK, modelo local insuficiente) |

## 4. Archivos modificados (coordinador, post-agentes)

- `core/investment/adapters/stocks_adapter.py` — gates in-adapter Alpaca (live base_url) e IBKR (puertos live)
- `core/investment/adapters/{ccxt,futures,global_arbitrage,forex,polymarket_clob,sports_betting}_adapter.py` — `require()` → `require_live_order()` con intent en paths de orden
- `core/investment/adapters/futures_adapter.py` — `set_leverage` gateado
- `core/investment/adapters/_capabilities.py` — matriz actualizada (alpaca/ibkr → in_adapter)
- `cores/trading/executor.py`, `core/revenue_multiplier/crypto_trader.py` — gates con intent
- `api/routers/connection_manager.py` — `POST /accounts/{provider}/live-grant` (+`/revoke`)
- `api/main.py` — mount de `agent_bounties_dashboard` bajo `/api` (auth)
- `cores/opportunity/live_connections.py` — fix flake pre-existente (backup dir)
- `tests/test_execution_gate_coverage.py`, `tests/test_broker_capability_matrix.py` — gaps → asserts de gates

## 5. Tests y comandos reproducibles

- **Suite completa final: 6,825 collected → 6,802 passed / 0 failed / 21 skipped / 2 xfailed** (5m45s). Guardia `_guard_real_stores_untouched` pasó: ningún test escribió en `~/.ownex`, `~/.orion` ni `~/.local/share/OWNEX`.
- Gates: `pytest tests/test_permissions_grants.py tests/test_execution_gate_coverage.py tests/test_broker_capability_matrix.py tests/test_redteam_v51.py tests/test_live_execution_gate.py -x -q` → 135+ passed
- Slices: `pytest tests/test_e2e_income_slice.py tests/test_e2e_investment_paper.py -x -q` → 17 passed
- Payments: `pytest tests/test_payment_evidence.py tests/test_payment_trail.py tests/test_revenue_pipeline.py tests/test_live_pipeline.py -x -q` → verde
- Frontend: `cd frontend && npx vitest run && npm run build` → 242 tests + build green

## 6. Evidencia de recorridos E2E (Flows A–E)

- **Flow A (ingresos)**: `test_e2e_income_slice.py` — oportunidad fixture → eligibility → workspace → patch real + pytest subprocess → delivery manifest → HUMAN GATE (sin auto-submit) → payment evidence → PaymentTrail → RevenueLedger → PAYMENT_CONFIRMED + CAPITAL_AVAILABLE. **VERIFIED** (oportunidad = fixture etiquetado).
- **Flow B (inversión paper)**: `test_e2e_investment_paper.py` — market data con provenance → portfolio → backtest → paper order → fill → persistencia → restart reload → metrics (`data_trust`) → risk → decision record. **VERIFIED**.
- **Flow C (economía)**: evidence-gated `record_amount("paid")` → solo `paid_verified` emite PAYMENT_CONFIRMED; suppressed cases documentados. **VERIFIED** (tests económicos + payment_evidence).
- **Flow D (seguridad)**: grants falsificados/expirados/replayados/intent-tampered rechazados; kill-switch bloquea todo; alpaca live endpoint e IBKR live port bloqueados in-adapter antes del write; SDKs mockeados nunca recibieron writes. **VERIFIED**.
- **Flow E (Command Center)**: provenance badges en Capital/Trading/InvestmentHub/IncomeHome/DecisionsCenter; `/api/agent-bounties/*` montado bajo auth; vitest 242 + build. **VERIFIED** a nivel contrato/vitest (sin browser E2E).

## 7. Estado de seguridad financiera

- `permissions.json` forjado → **denegado** (sin grant firmado no hay LIVE_ORDER).
- Grant: HMAC-SHA256, clave `.grant_key` (0600, fuera del state), single-use, TTL ≤24h, nonce registry, intent binding, audit log.
- `OWNEX_DISABLE_LIVE_ORDERS` → kill-switch global implementado; **LIVE_ORDER OFF durante V5.2** (ningún flujo emite grants sin acto humano).
- Residual honesto: atacante same-uid puede leer `.grant_key` (0600); `grants.json` rollback puede revivir grant no consumido dentro del TTL; evidencia de pago es estructural (no oracle on-chain).

## 8. Integraciones reales vs simuladas

- **Reales verificadas**: todos los stores, state machines, gates, dedupe, persistencia, pytest subprocess en slice.
- **Fixtures etiquetados**: oportunidad del slice income, market data del slice investment, evidencias de pago de prueba.
- **Sin integración externa real**: ningún broker/exchange/procesador contactado; MT5/IBKR sin credenciales (documentado).

## 9. Limitaciones y riesgos pendientes

- Evidencia "paid" es **schema, no oracle** — verificación on-chain/webhook-HMAC/reconciliación bancaria = trabajo futuro.
- `live_connections.py` tenía flake de backup dir (fix aplicado); `PaymentTrail.record_payment`/`verify_payment_on_chain` no pasan aún por los nuevos verificadores.
- `revenue_ledger`/`ExecutionQueueStore` singletons pueden quedar stale en escenarios multi-instancia (detectado por agente 5 — tech debt).
- Residuales de datos: `daily_snapshots.jsonl`, `allocation_state.json`, `manager_state.json` aún tienen estado escrito por tests (recover separado si se desea); `data/execution_queue.json` del repo sigue contaminado (decisión de cuarentena pendiente).
- Capital.vue charts canvases vacíos (gap pre-existente V5.1); `/api/revenue-multiplier/status` sin consumidor en Command Center.
- IBKR `connect()` cae a dry-run con `_connected=True` sin IB (fail-safe pero misleading); MT5 `mt5_risk.lot_ok`/`symbol_ok` inexistentes → 500 accidental (fail-closed accidental).
- Argentina: CEDEARs/BYMA/brokers locales = MISSING en todos los niveles.

## 10. Próximas tareas de mayor impacto

1. **V5.3 — Piloto paper controlado**: Flows A+B+C contra el sistema real con OWNEX_DATA_DIR dedicado, datos de mercado read-only, órdenes solo paper, Decisions Center como superficie de aprobación.
2. **Oráculos de pago**: verificación on-chain real (confirmations lookup), webhook HMAC, reconciliación bancaria — convertir evidencia estructural en verificada.
3. **HMAC/integridad para permissions state** o signer externo si se quiere cerrar el trust boundary same-uid.
4. **Cuarentena de stores contaminados** (`data/execution_queue.json`, snapshots/allocation state) — decisión del usuario.
5. **Adopción DeepSeek harness**: re-run benchmark con `DEEPSEEK_API_KEY` o modelo local más fuerte; solo para tareas no financieras.

## 11. Criterio de cierre

| # | Criterio | Estado |
|---|---|---|
| 1 | Bypass de permisos cerrado o LIVE_ORDER inhabilitado | ✅ ambos: cerrado Y OFF |
| 2 | Reconstrucción historial reversible y aislada | ✅ `trades_verified.jsonl` + manifest, original intacto |
| 3 | Pagos con estados y evidencia consistentes | ✅ VERIFIED (estructural) |
| 4 | Income Engine recorrido técnico reproducible | ✅ slice E2E |
| 5 | Investment Engine recorrido paper reproducible | ✅ slice E2E |
| 6 | Economic Orchestrator conecta eventos | ✅ PAYMENT_CONFIRMED solo en paid_verified |
| 7 | Command Center coherente ambos motores | ✅ provenance badges |
| 8 | E2E pertinentes pasan | ✅ A–E |
| 9 | Tests no escriben stores reales | ✅ guardia + HOME isolation |
| 10 | QA independiente sin críticos abiertos | ✅ (revisión cruzada de agentes + gates) |

**Veredicto: INTEGRATED_ALPHA_READY** — con las salvedades documentadas (evidencia estructural, trust boundary same-uid, datos residuales de tests en stores secundarios).
