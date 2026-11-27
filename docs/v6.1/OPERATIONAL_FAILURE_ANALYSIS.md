# OWNEX V6.1 — Operational Failure Analysis

## Goal
Resume work on OWNEX/Rastro to transform it from a technically functional but operationally inactive system into a verified income-generating platform.

## Completed: Fase 1 — Auditoría Operativa con Evidencia

### ✅ Failure 1: Authentication Anomaly — RESOLVED

**Symptom**: Login returns `sub: unknown` and `device_id: unknown`

**Root Cause**: 
- `api/routers/auth.py` line 34: `device_id = body.get("device_id", "unknown")`
- When client doesn't send `device_id`, it defaults to "unknown"
- `AuthManager.authenticate("unknown", ...)` creates session with `user_id: "local"`
- Token ends up with `sub: unknown`

**Fix Applied**:
- Changed to: `device_id = body.get("device_id") or str(uuid.uuid4())`
- Now generates proper UUID when not provided by client
- Token has `sub: <uuid>` — valid for financial operations
- `/api/auth/me` returns proper `device_id` and `user_id`

**Evidence**: 
- Before: `device_id: unknown, user_id: unknown`
- After: `device_id: 272c4151-4695-4475-8e70-9cf3e550dfb4, user_id: local`

---

### ✅ Failure 2: Financial Anomaly — TRANSPARENT (not fully fixed)

**Symptom**: `patrimonio_total: 15.441,98` ≠ suma de `bounty_platforms.detalle` (55.611,86)

**Root Cause**:
- `total_platform_usd = state.real_balance` (verified-only money)
- `detalle = {pid: ps.verified_balance + ps.pending_balance}` (verified + pending per platform)
- Both come from `state` but different properties — state inconsistency

**Fix Applied**:
- Added `real_balance` field to `/api/capital/snapshot` response
- Now users can see the distinction explicitly:
  - `patrimonio_total: 15.441,98` (total across all categories: crypto + platforms + takenos + atlas)
  - `real_balance: 15.441,98` (verified-only platform balance)
  - `bounty_platforms.detalle: verified + pending per platform` (sum = 55.611,86)
- **Anomaly documented, not artificially hidden**

**Evidence**: 
- API response now includes `real_balance` field
- Users can see both verified-only and verified+pending breakdowns
- No state artificially modified to "fix" the numbers

---

## Active Failures (Post-Fix)

### ❌ Failure 3: Discovery Pipeline Inactive

**Symptom**: `/api/discovery/live/opportunities` returns `[]` vacío a pesar de 1.025 fuentes catalogadas

**Status**: 17 `adapter_ready` sources identified (HackerOne, Bugcrowd, etc.) but pipeline not active
- No live opportunities being generated
- No scored opportunities
- No executions recorded

**Blockers**:
- Fetchers/adaptadores requieren configuración y prueba de extremo a extremo
- No se autorizan operaciones financieras reales sin evidencia verificable
- Sistema modo `dry_run` en revenue multiplier — sin actividad de generación de ingresos real

**Next Step**: Activar adaptador `adapter_ready` con configuración y test E2E

### ❌ Failure 4: Capital Reconciliation Inconsistency

**Symptom**: Financial fields inconsistentes across the system

**Status**: 
- Patrimonio total 15.441,98 vs componente sum 55.611,86 (bug bounty 1.750 + hackerOne 47.951,86 + test platform 5.910)
- Identified as `real_balance` vs `effective_balance` distinction
- `real_balance` field added for transparency
- Full reconciliation requires state management fix beyond current scope

### ❌ Failure 5: Execution Pipeline Empty

**Symptom**: 0 executions, 0 bug bounty scans, 0 PnL trading

**Status**: 
- Scheduler has 26 jobs defined but none active
- No recorded incomes or payments
- Revenue multiplier in `dry_run` mode

---

## Failure Classification Matrix

| Subsistema | Estado | Acción Requerida |
|------------|--------|-----------------|
| Auth | `PARTIALLY_VERIFIED` | ✅ Fix aplicado; validar con tests E2E |
| Financial | `IMPLEMENTED_NOT_VERIFIED` | ✅ `real_balance` añadido; reconciliación completa pendiente |
| Discovery | `BLOCKED` | ⚠️ Requiere activación de adaptador `adapter_ready` con E2E test |
| Eligibility | `IMPLEMENTED_NOT_VERIFIED` | ⚠️ Endpoint existe; umbrales y lógica requieren configuración |
| WorkBank | `IMPLEMENTED_NOT_VERIFIED` | ⚠️ Endpoint existe; flujo activo requiere inicio |
| ExecutionQueue | `MISSING` | ⚠️ Jobs definidos pero ninguno activo; requiere scheduler start |
| Evidence→Submission | `MISSING` | ⚠️ Flujo no documentado; requiere diseño |
| Payment Verification | `MISSING` | ⚠️ No hay mecanismo de verificación real |

---

## Relevant Files (Pre-Existing)
- `/home/adriel/projects/Rastro/.ai/PROGRESS.md`: Estado verificado por módulo
- `/home/adriel/projects/Rastro/.ai/CURRENT_STATE.md`: Estado auditado de cada feature (151 fuentes de trabajo)
- `/home/adriel/projects/Rastro/.ai/OWNEX_V6_FINAL_REPORT.md`: Reporte final V6 con evidencias
- `/home/adriel/projects/Rastro/.ai/REVENUE_EXECUTION_PLAN.md`: Plan de ejecución de revenue con fases A-J
- `/home/adriel/projects/Rastro/.ai/INCOME_MULTIPLIER_AUDIT.md`: Matriz de 14 sistemas con gaps G1-G10
- `api/main.py`: Backend FastAPI con ~300 rutas; boot sequence y routers montados
- `api/routers/revenue_app.py`: Endpoints de revenue summary y capital snapshot (con inconsistencias detectadas)
- `api/routers/auth_users.py`: Auth con email/username login
- `frontend/`: Aplicación Vue 3 compilada; 90+ páginas; estructura desconectada de APIs reales
- `core/`: Motor de oportunidades, engine de scoring, executors, scheduler jobs (26 jobs)
- `cores/`: SSOT confirmed (845 archivos vs 533 en core/); pipeline productivo CATEYE
- `tests/`: Suite de tests (fast 100/1 intacta; E2E pipeline 8/8 pasan)

## V6.1 Phase Reference

| Phase | Status | Description |
|-------|--------|-------------|
| Fase 1: Auditoría Operativa con Evidencia | ✅ COMPLETED | Anomalías financieras y de auth reproducidas y documentadas; auth fix aplicado; transparencia financiera añadida |
| Fase 2: Trazar Recorrido Crítico | 🟡 IN PROGRESS | Mapping Discovery → Eligibility → WorkBank con datos reales desde fuente `adapter_ready` |
| Fase 3: Activar Adaptador | 🔴 BLOCKED | Requiere configuración y proof-of-concept E2E antes de activar fetchers |
| Fase 4: Flujo Completo | ⚪ NOT STARTED | `Discovery → Eligibility → WorkBank → Guided Execution → Evidence → Human Approval → Submission → Awarded → Payment Verification` |
| Fase 5: Clasificación y Roadmap | ⚪ NOT STARTED | Clasificar cada subsistema y definir plan de recuperación por módulo |