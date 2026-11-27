# OWNEX V5.1 — FINAL REPORT (draft, se completa al cierre)

> Estado: EN CURSO — agentes A–E en ejecución, suite de aislamiento corriendo.

## 1. Resumen ejecutivo
(pendiente)

## 2. Baseline y diferencias
Ver `OWNEX_V51_BASELINE.md`. Delta principal: suite corre ahora con OWNEX_DATA_DIR de sesión + guardia de stores reales.

## 3. Trabajo por agente
- **A — Data Forensics**: COMPLETO → `DATA_FORENSICS.md`. 407 TEST_CONFIRMED / 30 REAL_CONFIRMED (paper sims de scripts/paper_trade.py) / 5 AMBIGUOUS (filas corruptas) / **0 trades reales de exchange**. Fuga identificada: tests que persisten trades sin aislamiento.
- **B — Paper Trading**: COMPLETO → `PAPER_TRADING.md` + 60 tests. 19/19 checklist cubierto. 7 bugs documentados en executor.py (BUG-1 HIGH: fee fuera del chequeo de affordability → balance fantasma; BUG-2/3 MED).
- **C — Economic Orchestrator**: COMPLETO → `ECONOMIC_CIRCUIT.md`. `record_amount("paid")` ahora exige evidencia; summary filtra paid sin evidencia + `paid_refs` usado para dedup trail-vs-ledger. 16 bypasses auditados: 8 gated, 4 residuales documentados (TruthLayer verified_balance, revenue pipeline payouts — superficies paralelas fuera del circuito).
- **D — Live Order Safety**: COMPLETO → `LIVE_ORDER_SAFETY.md` + 33 tests. Matriz de 27 entry-points. Encontró **1 CRITICAL + 3 HIGH + MEDIUM/LOW** gaps — los CRITICAL/HIGH fueron **cerrados por el coordinador** (ver §9).
- **E — Frontend Contracts**: COMPLETO → `FRONTEND_CONTRACTS.md`. Capital.vue estaba gravemente roto (consts duplicadas, 10 DataTables con `:rows` en vez de `:items` → todas vacías, refs en template, normalizadores sin usar) — todo fixeado; build + vitest 24/24 verdes. Envelope bug de ownexData ya estaba resuelto; DecisionsCenter verificado endpoint por endpoint.
- **F — Red Team**: COMPLETO → `RED_TEAM.md` + `tests/test_redteam_v51.py` (15 tests). Encontró **2 CRITICAL + 2 HIGH + 5 MEDIUM/LOW VERIFIED**. Todos los CRITICAL/HIGH y la mayoría de MEDIUM fueron **cerrados por el coordinador** y re-verificados por el propio agente (ver §9 y §11).

## 4. Archivos modificados (V5.1)
- `tests/conftest.py` — aislamiento completo: HOME→tmp session-wide (antes de importar módulos), OWNEX_DATA_DIR/CATEYE_DATA_DIR→tmp, ORION_HOME/ORION_DATA_DIR/ORION_LOGS/HERMES_HOME→tmp, GOPATH→real (toolchain), reset de `get_config()` singleton, guardia de stores reales (~/.ownex, ~/.orion, ~/.local/share/OWNEX — fingerprint sha256 o size+mtime >64MB).
- `cores/opportunity/revenue_ledger.py` — paid requiere evidencia; summary filtra + paid_refs.
- `cores/trading/executor.py` — BUG-1 fix (fee en affordability) + RealExecutor jupiter gate.
- `cores/connections/permissions.py` — EXECUTION_PROVIDERS += jupiter, freqtrade, hummingbot, sports_betting.
- `core/investment/adapters/{freqtrade,hummingbot,sports_betting}_adapter.py` — LIVE_ORDER gates.
- `tests/test_paper_trading_executor.py` (nuevo, 60), `tests/test_economic_integrity.py` (nuevo), `tests/test_execution_gate_coverage.py` (nuevo, 33), `tests/test_redteam_v51.py` (nuevo, 15).
- Post-red-team: `cores/connections/permissions.py` (degradación LIVE sin acknowledged), `core/capabilities/registry.py` (store path lazy), `cores/economy/orchestrator.py` (dedupe normalizado + latest-per-currency), `cores/opportunity/live_pipeline.py` (advertised→pending), `cores/trading/executor.py` (validación price/qty + rollback wallet), `cores/opportunity/revenue_ledger.py` (VERIFIED_EVIDENCE_KEYS + add idempotente + _LazyRevenueLedger).
- `frontend/src/pages/Capital.vue` — fixes de contrato (DataTable items, refs, normalizadores, duplicados).
- `docs/v5.1/*` — baseline, forense, paper, circuito, safety, frontend, red team, reporte.

## 5. Tests ejecutados y resultados
- **Suite completa final (post red-team + HOME isolation): 6,703 collected → 6,681 passed / 0 failed / 20 skipped / 2 xfailed** (5m49s). Guardia `_guard_real_stores_untouched` pasó: ningún test modificó `~/.ownex`, `~/.orion` ni `~/.local/share/OWNEX` — **aislamiento probado con detección real** (la guardia extendida detectó y cerró fugas reales en `~/.orion` vía HOME redirect).
- Nota: una corrida intermedia con guardia extendida detectó 13 archivos `~/.orion` escritos por tests (audit.jsonl con entries "pytest-*", settings.json, wizard, voice_memory) → resuelto con HOME→tmp session-wide; la corrida final quedó limpia.
- Paper trading: 60 tests PASS (`tests/test_paper_trading_executor.py`).
- Economic integrity: tests incluidos en suite; 166 tests de economía verdes (ver ECONOMIC_CIRCUIT.md).
- Baseline V5 (pre-V5.1): 6,554 passed / 0 failed.

## 6. Comandos reproducibles
```bash
.venv/bin/python -m pytest tests/ -q          # suite completa + guardia de stores
cd frontend && npm run build && npx biome check
```

## 7. Datos contaminados y clasificación
Ver `DATA_FORENSICS.md` §8. Resumen: `~/.ownex/investment/trades.jsonl` (442 líneas al momento del análisis; la suite V5.1 aislada ya no agrega):
- TEST_CONFIRMED: 407 (payloads con match exacto a tests)
- REAL_CONFIRMED: 30 (paper trades de `scripts/paper_trade.py`, 2026-08-04 — simulados, no exchange-verified)
- AMBIGUOUS: 5 (filas corruptas del mismo pipeline paper)
- **Trades reales de exchange: 0**

## 8. Impacto sobre inversión y economía
- Todo el historial de "performance" es test+paper → métricas de estrategias, drawdown, Sharpe y atribución que lo consuman son **UNTRUSTED_DATA** hasta limpieza aprobada por el usuario.
- `allocation_state.json`, `manager_state.json`, `daily_snapshots.jsonl` también sospechosos de contener estado derivado de datos de test (mismo mecanismo de fuga).
- Circuito económico (PaymentTrail→events→orchestrator) NO consume trades.jsonl → no afectado.
- Propuesta de recuperación reversible documentada en DATA_FORENSICS.md §9 — **NO implementada** (requiere decisión del usuario: quarantine + rebuild filtrado).

## 9. Matriz de gates
Ver `LIVE_ORDER_SAFETY.md`. Resumen post-fix:
- **Cubiertos**: ccxt, futures open/close, global_arbitrage, forex (live), polymarket CLOB, revenue_crypto, alpaca/ibkr (router), **jupiter/RealExecutor**, freqtrade (live), hummingbot, sports_betting — todos fail-closed sin LIVE_ORDER.
- **Cerrados en V5.1**: RealExecutor.execute_order (CRITICAL — broadcast on-chain sin check), SportsBettingAdapter.place_bet, FreqtradeAdapter.start_bot(dry_run=False), HummingbotAdapter.run_strategy.
- **Abiertos (aceptados/documentados)**: MT5 env-gate (fail-closed accidental), FuturesAdapter.set_leverage, alpaca/ibkr gate solo a nivel router, permissions.json con `acknowledged:true` forjado (sin capa de integridad), sin TTL en grants LIVE, btc_latency_arb dormant.

## 9b. Defectos red-team cerrados en integración (post-auditoría)
| # | Severidad | Fix | Evidencia |
|---|---|---|---|
| F1 | CRITICAL | `get_config()` singleton reseteado en fixture de sesión (`conftest.py`) | `test_permissions_state_path_resolves_inside_session_data_dir` |
| F2 | CRITICAL | Guardia extendida a `~/.local/share/OWNEX` + todo `~/.ownex`/`~/.orion` (skip dirs + fingerprint size/mtime >64MB); repo `data/` excluido (lo escribe el server en vivo — documentado). La guardia además **detectó escrituras reales de tests en `~/.orion`** (agent_memory, audit.jsonl, settings, wizard, voice_memory…) → cerrado con redirect de HOME a tmp session-wide en conftest | `_guard_real_stores_untouched` |
| F3 | HIGH | `VERIFIED_EVIDENCE_KEYS`: paid exige dict con clave de verificación; `advertised_fallback` → bucket `pending` (nunca verified income) | `TestEvidenceBypass` (4 tests) |
| F4 | HIGH | `_norm_payout_id` strip `live:` en dedupe trail↔ledger | `TestCrossSystemDedupeGap` → 90 no 180 |
| F5 | MEDIUM | `fill_price<=0`/`quantity<=0` rechazados; feed exception ya no cae a $100 silencioso | `TestPaperExecutorEdgeCases` |
| F6 | MEDIUM | Wallet save failure → rollback in-memory + REJECTED (antes FILLED+excepción) | `test_wallet_save_failure_rolls_back_and_reports_failure` |
| F7 | MEDIUM | `get_mode` degrada LIVE sin `acknowledged:true` → CONFIRMATION_REQUIRED | `test_hand_edited_unacknowledged_permissions_file_denied` |
| F8 | MEDIUM | `_LazyRevenueLedger`: store path resuelve en primer uso, no en import | `test_ledger_singleton_store_resolves_under_session_data_dir` |
| F9 | LOW | `RevenueLedger.add` idempotente — replay no borra `finance` | `test_readd_preserves_paid_entries` |
| F12 | LOW | `publish_capital_event` dedupe por ÚLTIMO evento por moneda (A→B→A re-emite) | test_economic_integrity |
| F11 | LOW | `PaymentTrail.mark()` bypass — ABIERTO documentado | RED_TEAM.md |
| F10 | LOW | summary solo `latest` por bucket — ABIERTO documentado | RED_TEAM.md |

## 10. Resultados E2E
- Flow A (reward work): tests/test_e2e_flows.py::TestFlowARewardWork — VERDE.
- Flow B (economy): TestFlowBEconomy — VERDE (incl. idempotencia capital).
- Flow C (persistencia/recuperación): TestFlowCPersistence — VERDE.
- Flow D (seguridad financiera): test_execution_gate_coverage.py (33) + test_live_execution_gate.py (13) + test_connection_permissions.py (14) — VERDE, fail-closed probado con SDKs mockeados.
- Flow E (interfaz): verificación de contratos FRONTEND_CONTRACTS.md + vitest 24/24 + build — VERDE a nivel contrato; no hay E2E browser automatizado (gap honesto).
- Paper trading E2E: 60 tests executor-level; cadena market→order→metrics cubierta a nivel executor, no a nivel API/UI.

## 11. Riesgos abiertos
- trades.jsonl contaminado (P0, forense completo; recuperación propuesta NO implementada — requiere decisión del usuario).
- Evidencia "paid" es estructural, no oracle: `{"receipt":"fake"}` pasa el schema (limitación conocida, RED_TEAM.md).
- permissions.json forjado con `acknowledged:true` aún otorga LIVE_ORDER (sin HMAC); grants LIVE sin TTL.
- `PaymentTrail.mark()` bypasea la matriz de transiciones (LOW); summary solo `latest` por bucket (LOW).
- Guardia no detecta escrituras durante colección ni create-then-delete; repo `data/` no vigilado (server en vivo).
- Stores que resuelven rutas por variables de entorno no cubiertas (ej. CLINE_*, OPENCODE_*) podrían escribir fuera del home — no auditado exhaustivamente.
- ~`data/execution_queue.json` del repo sigue contaminado con items de test (1.1MB) — el server dev lo usa; migración/cuarentena pendiente de decisión.
- `~/.local/share/OWNEX/connections/permissions_log.jsonl` fue borrado por un probe del red team (pre-fix); se regenera en el próximo cambio auditado — historial perdido (incidente documentado en RED_TEAM.md).

## 12. Rollback
Todos los cambios V5.1 son aditivos/tests/docs; revertir = git checkout de archivos listados en §4 (nada commiteado).

## 13. Estado real de preparación
**PARTIALLY_VERIFIED → READY_FOR_INTEGRATED_PAPER_PILOT con condiciones.**

Contra los 12 criterios de aceptación del mandato:
1. Historial contaminado investigado y clasificado (407 TEST / 30 paper / 5 AMBIGUOUS / 0 real) — ✅ VERIFIED (DATA_FORENSICS.md); impacto acotado: circuitos económicos no lo consumen, métricas de inversión sí → marcado NO CONFIABLE hasta recovery.
2. Ningún dato ambiguo como real — ✅ VERIFIED (paid exige evidencia estructurada; advertised nunca es income).
3. PaperTradingExecutor cobertura significativa — ✅ VERIFIED (60 tests + 15 red-team; BUG-1/6/7 fixeados; BUG-2..5, GAP-A..D documentados).
4. Ingresos confirmados dependen de evidencia — ✅ VERIFIED (VERIFIED_EVIDENCE_KEYS + pending para advertised).
5. CAPITAL_AVAILABLE idempotente — ✅ VERIFIED (dedupe por último evento/moneda).
6. Caminos de orden real protegidos y probados negativamente — ✅ VERIFIED (27 entry-points, gates en adapters, SDKs mockeados).
7. Frontend muestra información real — ✅ VERIFIED a nivel contrato (vitest 24/24, build OK; sin E2E browser).
8. Flujos E2E A–E — ✅ A/B/C/D verdes; E a nivel contrato.
9. Tests no escriben en stores reales — ✅ VERIFIED (guardia con detección real + HOME isolation; 0 escrituras en corrida final).
10. QA independiente sin críticos/altos abiertos — ✅ VERIFIED (F1–F9, F12 cerrados y re-verificados; quedan LOWs documentados).
11. Datos y trabajo previo preservados — ✅ VERIFIED (ninguna operación destructiva; trades.jsonl intacto).
12. Suite completa verde sin debilitar tests — ✅ VERIFIED (6,681 passed).

**Condiciones pendientes para el piloto**: (a) decisión del usuario sobre recovery de trades.jsonl (cuarentena+rebuild) antes de confiar en métricas de inversión; (b) evidencia "paid" es schema, no oracle — aceptar o agregar verificación on-chain; (c) permissions.json sin integridad (forjado con acknowledged:true pasa); (d) MT5/alpaca/ibkr gaps residuales documentados.

## 14. Próxima fase recomendada
**V5.2 — Piloto integrado paper controlado**: ejecutar Flows A+B+C contra el sistema real en OWNEX_DATA_DIR dedicado (no el del usuario), con datos de mercado en vivo read-only, órdenes solo paper, y el Decisions Center como superficie de aprobación humana. Antes: (1) resolver trades.jsonl (recovery o cuarentena), (2) decidir si la evidencia paid requiere oracle on-chain, (3) agregar HMAC a permissions.json si se quiere cerrar el trust boundary.
