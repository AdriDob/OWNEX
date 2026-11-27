# V6.1 BASELINE — estado verificado al inicio de la fase

**Date:** 2026-11-26 · **Base:** V5.3 `DAILY-USE ALPHA` (6,837 tests verdes)
**Disparador:** auditoría operativa del usuario (2026-11-26) — el sistema
responde pero **no hay evidencia de que genere ingresos reales**.

## Veredicto del usuario (aceptado como criterio)

Tres niveles de éxito, ninguno demostrado aún:

1. **Aplicación utilizable** — pendiente (frontend nuevo requerido)
2. **Sistema que consigue trabajo remunerado** — NO demostrado
3. **Sistema que genera ingresos** — NO demostrado

## Estado medido (probe del usuario + verificación propia)

| Señal | Valor | Lectura |
|---|---|---|
| `/api/health` | 200 ok | backend vivo |
| Rutas OpenAPI | ~300+ | superficie grande ≠ funcionalidad |
| Frontend build | compila | ≠ usable |
| Oportunidades live / scored / ejecuciones / targets / PnL / ingresos / pagos | **0 / 0 / 0 / 0 / 0 / 0 / 0** | pipeline sin flujo real |
| revenue_multiplier | `dry_run`, sin actividad | correcto pero improductivo |
| Sources catalog | ~1,025 fuentes, solo ~17 `adapter_ready`, 925 sin clasificar | inventario, no infraestructura |

## Anomalías prioritarias (mandato §2)

### A. Capital contradictorio — DIAGNÓSTICO INICIAL (coordinador)

`cores/financial/dashboard.py:get_dashboard()`:

- `plataformas_bounty.total` = `state.real_balance` = **solo `verified_balance`** (`truth_layer.py:240-242`)
- `plataformas_bounty.detalle[pid]` = `verified_balance + pending_balance` por plataforma (`dashboard.py:186`)

→ `total` (15,441.98 verified-only) nunca puede igualar `Σdetalle` (55,611.86 verified+pending). **No es necesariamente dinero falso: es un bug de etiquetado/agregación** — el detalle mezcla verified+pending sin distinguirlos, y `hackerone ≈ 46k` es casi todo PENDING sin verificar. `liquidez.pendiente` (80,339.77) = `wallet.pending + state.pending_balance`.

Pendiente (agente FINANCE_PROVENANCE): qué entries del ledger producen ese pending — ¿syncs reales, fixtures, manual inputs, estimated?

### B. Auth `sub=unknown`/`device_id=unknown`

`api/routers/auth.py` login emitía tokens device-scoped con campos "unknown"; opencode session ya aplicó fallback `uuid4` para `device_id`. Auditoría profunda en curso (agente AUTH) — READ-ONLY para no colisionar.

### C. Frontend↔backend

`/api/capital/*` y `/api/voice/*` ya fueron reparados en V5.3. Auditoría de contratos completa en curso (agente CONTRACTS) — incluirá las rutas reales de Income Home/Payouts.

## Carriles activos (registrados en .agents/AGENT_REGISTRY.md)

| Lane | Owner | Scope |
|---|---|---|
| Coordinador V6.1 | Devin (esta sesión) | `docs/v6.1/**`, `.agents/*`, integración, fixes coordinador |
| opencode-ingresos | OpenCode session `ses_de75459c` | `api/routers/auth.py`, `core/opportunity/{engine,discovery_to_workbank}.py`, `cores/opportunity/executors/*`, `scripts/*dashboard*`, capital debug |
| opencode-worktree-economy | worktree `work/ownex-economy-active-earn` | `cores/financial/dashboard.py` (worktree) |

**Regla de no-colisión:** agentes auditores = READ-ONLY; fixes de capital/auth/opportunity-engine quedan en el lane opencode; yo integro y documento.

## Auditorías V6.1 Fase 1 (en curso)

| Agente | Frente | Deliverable |
|---|---|---|
| 0ba7e273 | scheduler/fetchers/jobs — qué corre realmente | `AUDIT_SCHEDULER.md` |
| 90e20700 | contratos frontend↔backend | `AUDIT_CONTRACTS.md` |
| 108a34d4 | catálogo de fuentes por prioridad de ingreso | `SOURCE_VERIFICATION.md` + `source_candidates.json` |
| e4c0adff | auth/sesiones/credenciales (read-only) | `AUDIT_AUTH.md` |
| 4ac9defb | recorrido Discovery→Capital E2E | `AUDIT_JOURNEY.md` |
| 5b41fc4c | provenance del ledger financiero | `AUDIT_FINANCE_PROVENANCE.md` |

## Lo que V6.1 NO va a hacer (reglas del mandato)

- NoCommits/pushes/deploys · no ops financieras reales · no KYC/regs externos
- No gasto en IA (presupuesto inferencia USD 0) · no `.env` edits · no borrar datos
- No refactors masivos · frontend viejo congelado como rollback
- Ningún agente aprueba sus propias operaciones reales
- Anuncios de recompensa ≠ ingresos; entrega ≠ adjudicación; adjudicación ≠ cobro
