# OWNEX V5 — RISK REGISTER

| # | Riesgo | Severidad | Estado | Mitigación / Acción |
|---|---|---|---|---|
| R1 | Real on-chain orders via revenue_multiplier live mode (single POST + env key) | CRÍTICO | **MITIGADO** | `_live_mode_gate` + `permissions.require("revenue_crypto", LIVE_ORDER)` + tests. Pendiente: verificar `SOLANA_PRIVATE_KEY` no está en env de prod (irrelevante ahora: sin permiso LIVE_ORDER no ejecuta) |
| R2 | Ungated latent order methods (futures/forex/arb/memecoin adapters) | ALTO | ABIERTO | Sin callers hoy; agregar `permissions.require` por método — siguiente batch |
| R3 | Memecoin adapter reportaba swaps sin firmar como "executed" | ALTO (honestidad) | **MITIGADO** | `swap_built_unsigned` status |
| R4 | `TRADING_MODE` env ignorado por API trading router | MEDIO | **MITIGADO** | `from_env()` |
| R5 | Paper wallet persiste en `~/.orion/` ignorando OWNEX_DATA_DIR | MEDIO | ABIERTO | Unificar a `_paths.data_dir()` pattern |
| R6 | Risk guardian scheduled job es no-op (getter, no check) | MEDIO | ABIERTO | Conectar a `run_risk_guardian_check` o implementar en main tree |
| R7 | EconomicEvent PAYMENT_CONFIRMED no emitido desde flujo real | MEDIO | EN CURSO | Agent 7e531ad5 |
| R8 | Prize pool confundido con reward individual | MEDIO | **MITIGADO** | `economics` block + `ev_status=EV_UNKNOWN` en queue/prepare |
| R9 | Dual `core/`+`cores/` trees — canonical ambiguity | MEDIO | ABIERTO | CANONICAL_COMPONENTS.md existe; falta enforcement |
| R10 | Decisions Center / reconciliation views inexistentes en frontend | MEDIO | ABIERTO | Backend listo; frontend gap documentado |
| R11 | Contest entry fees/onboarding requieren humano | INFORMATIVO | CONTROLADO | `HUMAN_ONBOARDING_REQUIRED` + EV_UNKNOWN; nunca auto-pagar |
| R12 | 6,516 tests — baseline pass rate desconocida al inicio | BAJO | EN CURSO | Suite corriendo; registrar resultado |
| R13 | `freqtrade`/`hummingbot` adapters: deps externas no instaladas, dirs CWD-relative | BAJO | ABIERTO | Documentar como IMPLEMENTED_NOT_VERIFIED |
| R14 | Submodules del repo auditado clonados por forge (restauración, no modificación) | INFORMATIVO | CERRADO | Commits pineados verificados; fuentes intactas |
