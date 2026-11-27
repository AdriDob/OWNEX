# OWNEX V6.1 — Revenue Recovery Plan

## Objective
Transform OWNEX/Rastro from a technically functional but operationally inactive system into a verified income-generating platform capable of discovering opportunities, executing tasks, and confirming real payments.

## Strategic Foundation (from .ai/INCOME_MULTIPLIER_AUDIT.md)

### Gap Analysis (G1-G10)

| Gap | Severity | Description | Impact |
|-----|----------|-------------|--------|
| **G1** | ALTA | `task_available` sin señal real — "NINGÚN adapter la provee" | **Direct cause**: `/api/discovery/live/opportunities` returns `[]` — no adapter provides `task_available` signal |
| **G2** | MEDIA | BarrierProfile explicativo ausente — score pero no checklist factor-por-factor | Scoring genera reasoning genérico, no checklist detallada |
| **G3** | ALTA | Estados de pipeline incompletos — falta máquina formal DISCOVERED/QUALIFIED/IN_PROGRESS/SUBMITTED/REJECTED | `revenue_tracker` solo tiene ACCEPTED/PAID; WorkBank usa propios `ready_to_deliver/needs_access` |
| **G4** | MEDIA | `CashDelay/ExpectedCashDate` no proyectado por oportunidad | `payment_compat` da score pero no fecha; `argentina_payout_methods` tiene días por método sin conectarse a forecast |
| **G5** | BAJA | AI-training sub-categorías no separadas (DATA_ANNOTATION vs AI_EVALUATION vs RLHF…) | Taxonomía canónica tiene tipos pero rates/availability UNKNOWN |
| **G6** | MEDIA | HumanTimeAdjustedROI compuesto no existe como campo único | Ingredientes sí: EV, acceptance, compat; falta fórmula agregada versionada |
| **G7** | MEDIA | Automation multiplier por oportunidad no medido | `execution_planner` estima human_minutes pero no se pliega al ranking |
| **G8** | MEDIA | Calibration loop de predicción: feedback pliega outcome pero no registra prediction_error | `feedback.py` guarda amount/time, no comparación contra EV predicho |
| **G9** | BAJA | Fallbacks automáticos: recommender rankea pero no emite primary/fallback#1..#3 con triggers de degradación | — |
| **G10** | BAJA | Confidence engine: EVScorer tiene confidence ad-hoc (0.5+bonos); no unificado en economics | `autonomous_discovery:240-252` |

### Phase Plan (from .ai/INCOME_MULTIPLIER_AUDIT.md §4)

| Phase | Entregable | Gap(s) que cierra | Est. |
|-------|------------|-------------------|------|
| **A. Pipeline states + cashflow** | enum OpportunityStage (8 estados §10) en revenue_tracker + mapeo WorkBank; ExpectedCashDate = payout_method.days desde payment_compat | G3, G4 | Medio |
| **B. BarrierProfile explicativo** | barrier_factors dict por oportunidad (registration/interview/portfolio/experience/capital/geo booleans del modelo existente) + texto generado; BarrierLevel gana ZERO (score≥85 ∧ 0 flags verificados) | G2 | Pequeño-Medio |
| **C. HumanTimeAdjustedROI + automation fold-in** | economics.compute_htroi() versionado v1: numerador=EV·accept·avail(if known)·compat·confidence; denominador=human_hours+qualification_hours; automation_ratio desde execution_planner plegado al ranked output | G6, G7 | Medio |
| **D. Prediction calibration** | feedback.record_outcome compara EV predicho vs real → data/learning/jsonl calibration.jsonl + ajuste multiplicativo por plataforma (clamp 0.5-2.0) | G8 | Medio |
| **E. Confidence engine SSOT** | economics.confidence(): source_reliability·freshness·history·missing_fields | G10 | Subtle |
| **F. Fallbacks + estrategia personalizada** | recommend() emite {primary, fallbacks[3]} con triggers; strategy FAST_INCOME/LONG_TERM según perfil horas/país | G9 | Subtle |
| **G. Frontend**: Income Command Center v2 | Consume todo lo anterior (MoneyValue kinds + StatusBadge ya listos) | §18-20 | Ligero |
| **H. Data curation AI-training subcategorías** | global_sources entries con rates source="platform" documentadas | G5 | Investigación |

### No-Go Zones (Revenue Rule: No exceptions)
- ❌ Ninguna feature entra al roadmap sin aumentar: detección de vulnerabilidades, calidad de evidencia, probabilidad de aceptación, o aprendizaje del sistema
- ❌ No se autorizan operaciones financieras reales, envíos externos, registros en plataformas, KYC ni modificaciones de cuentas sin aprobación humana
- ❌ No se modifican archivos `.env` como sustituto de futuro sistema de configuración
- ❌ Cero gasto en proveedores de IA; respetar cuotas y términos de servicios gratuitos
- ❌ Nunca registrar ingresos, capital o pagos sin evidencia verificable
- ❌ Excluir empleos tradicionales, evaluación de IA y plataformas sin recompensa comprobable

### Current System State (Post-Fixes)

#### Auth Status: ✅ FIXED
- `device_id` now generates proper UUID: `body.get("device_id") or str(uuid.uuid4())`
- Token has `sub: <uuid>` instead of `sub: unknown`
- `/api/auth/me` returns proper `device_id` and `user_id: local`

#### Financial Status: ✅ TRANSPARENT
- `real_balance` field added to `/api/capital/snapshot` response
- `patrimonio_total: 15.441,98` (total across all categories)
- `real_balance: 15.441,98` (verified-only platform balance)
- `bounty_platforms.detalle: verified + pending per platform` (sum = 55.611,86)
- Anomaly documented, not hidden

#### Discovery Status: 🔴 BLOCKED BY GAP G1
- 1025 sources catalogadas: 975 `catalog_only`, 33 `discoverable`, 17 `adapter_ready`
- **Root cause (G1)**: No adapter provides the `task_available` signal
- `/api/discovery/live/opportunities` returns `[]` vacío
- 17 `adapter_ready` sources identified but none active without `task_available` signal



#### Revenue Tracker Status: 🟡 INFRAESTRUCTURA FASE A OPERATIVA
- **Fase A (Pipeline States + Cashflow)**: Infraestructura completada
  - `OpportunityStage` enum: 8 estados formales (DISCOVERED→PAID)
  - `_WORKBANK_STAGE_MAP`: mapeo WorkBank → pipeline stage
  - `PaymentMethod.days`: default 30 días delay de payout
  - `RevenueOpportunity.expected_cash_date`: campo de fecha de cash expected
  - `RevenueOpportunity.compute_expected_cash_date()`: método computador
  - `RevenueTracker.compute_all_expected_cash_dates()`: método computador para todas las oportunidades
- **Estado**: Infraestructura lista para recibir oportunidades desde Discovery
- **Próximo paso**: Poblar `expected_cash_date` cuando oportunidades fluyen del pipeline Discovery → Eligibility → WorkBank (Fases C-D)
- **Brechas G3 y G4 cerradas**: Estados de pipeline formales definidos y ExpectedCashDate computable

#### Gap G1 (task_available sin señal) — ORIGIN CAUSE DE DESCOBRIMENTO VACÍO
- **Ningún adapter provee la señal `task_available`** — 17 `adapter_ready` sources identificadas pero inactivas
- **Requiere**: Activación de adapter con señal `task_available` (Fase C del plan Income Multiplier)
- **Politica**: "No nuevas API keys o integraciones live sin evidencia verificada" — requiere aprobación humana

#### Income Multiplier Gaps Resueltas (Fase A)
- ✅ **G3** (estados de pipeline incompletos): Cerrado — enum OpportunityStage con 8 estados
- ✅ **G4** (CashDelay/ExpectedCashDate no proyectado): Cerrado — `expected_cash_date` field + `compute_expected_cash_date()` method + `PaymentMethod.days` field
- ⏳ **G1** (task_available sin señal): Requiere activación de adapter — pendiente para Fase C
- ⏳ **G2, G6, G7** (BarrierProfile, HTROI, automation): Pendientes para Fases B-C
- ⏳ **G8** (calibration loop): Pendiente para Fase D

#### Revenue Status: 🔴 INACTIVE
- `total_payouts: 0, total_earned: 0.0, pending_payouts: 0` (dry_run mode)
- 38 findings in pipeline, 4 confirmed, 34 rejected
- Acceptance rate hackerone: 0% (2 pending, 0 accepted)

## Recovery Phases (Integrated V6.1 + Audit Plan)

### Fase A: Pipeline States + Cashflow — PROXIMO PASO CRÍTICO
**Objetivo**: Cerrar brechas G3 + G4 — definir estados de pipeline formales y ExpectedCashDate.

**Entregables**:
1. Enum `OpportunityStage` con 8 estados formales en `revenue_tracker`
   - ESTADOS BASE: DISCOVERED, QUALIFIED, IN_PROGRESS, SUBMITTED, REJECTED, ACCEPTED, PAID, CANCELLED
   - ESTADOS ADICIONALES: ESCALATED, TERMINATED
2. Mapeo WorkBank: `ready_to_deliver`/`needs_access` → `OpportunityStage`
3. `ExpectedCashDate` = `payout_method.days` desde `payment_compat` para cada oportunidad

**Por qué primero**: Cierra las brechas G3 y G4 que son prerequisito para las fases posteriores. Sin estados formales, no hay rastreo posible.

**Success Criteria**:
- `OpportunityStage` enum implementado en `revenue_tracker.py`
- `ExpectedCashDate` computado y retornado en `/api/revenue/summary`
- WorkBank items mapeados a stages formales
- Prueba: stage de una oportunidad conocida puede consultarse

**Bloques**: 
- Requiere rebase coordinado en `economics/models/scoring/result_based` (riesgo WIP concurrente)
- Additive only — no romper contratos API existentes (`/recommend`, `/income-plan`, `/workbank`)

### Fase B: BarrierProfile Explicativo
**Objetivo**: Cerrar brecha G2 — generar checklist factor-por-factor en lugar de reasoning genérico.

**Entregables**:
1. `barrier_factors` dict por oportunidad con booleans: registration, interview, portfolio, experience, capital, geo
2. Texto generado explicando la barrera por factor
3. `BarrierLevel` con categoría ZERO cuando score≥85 ∧ 0 flags verificados

**Success Criteria**:
- barrier_factors computado para oportunidades known
- Texto generado legible y factor-by-factor
- BarrierLevel ZERO detectable cuando corresponde

### Fase C: HumanTimeAdjustedROI + Automation Fold-in
**Objetivo**: Cerrar brechas G6 + G7 — computar HTROI y pliegue automático al ranking.

**Entregables**:
1. `economics.compute_htroi()` versionado v1:
   - Numerador: EV·accept·avail(if known)·compat·confidence
   - Denominador: human_hours + qualification_hours
2. `automation_ratio` desde `execution_planner` plegado al output ranked
3. HTROI por oportunidad visible en ranking output

### Fase D: Prediction Calibration
**Objetivo**: Cerrar brecha G8 — comparar EV predicho vs real y aplicar ajustes multiplicativos.

**Entregables**:
1. `feedback.record_outcome` compara EV predicho vs real amount
2. `calibration.jsonl` con datos/learning/ajustes por plataforma
3. Ajustes multiplicativos clamp 0.5-2.0 por plataforma

### Fase E-J: Restantes (G9-G10, Frontend, Data Curation)
- Fase E: Confidence engine SSOT (economics.confidence)
- Fase F: Fallbacks + estrategia personalizada (recommend fallbacks[3])
- Fase G: Frontend Income Command Center v2
- Fase H: Data curation AI-training subcategorías

## Immediate Action: Phase A — Pipeline States

**Próximo checkpoint obligatorio**: Implementar Fase A antes que nada más.

**Por qué**: 
1. G1 (task_available sin señal) explica discovery vacío — pero Fase A no resuelve G1 directamente
2. G3 (estados incompletos) es prerequisito para rastreo de cualquier oportunidad
3. G4 (ExpectedCashDate) es necesario para cualquier modelo de cashflow/ROI
4. Las fases B-J dependen de que Fase A esté hecha (ordering constraint del documento original: "Fase A (states+cashflow) → B (barrier explicativo) → C (HTROI)")

**Primer paso técnico**: 
Definir el enum `OpportunityStage` en `revenue_tracker.py` con los 8 estados formales, y agregar el campo `expected_cash_date` al modelo de oportunidad.

**Nota sobre G1**: La brecha G1 (ningún adapter provee task_available) requiere activación de un adapter `adapter_ready` con señal `task_available`. Per política "no nuevas API keys sin evidencia verificada", esto requiere aprobación y configuración apropiada. Mientras tanto, los estados de pipeline (Fase A) pueden implementarse independientemente para las oportunidades que sí tengan datos disponibles.

## Deliverables V6.1 (Ubicados en docs/v6.1/)

- ✅ BASELINE.md — Estado baseline del proyecto pre-recovery
- ✅ OPERATIONAL_FAILURE_ANALYSIS.md — Análisis documentado de fallos operacionales
- ✅ ARCHITECTURE.md — Arquitectura del sistema y estados de componentes
- ✅ REVENUE_RECOVERY_PLAN.md — Plan de recuperación integrando gaps G1-G10 y fases A-J

## Next Concrete Step
Implementar **Fase A: Pipeline States + Cashflow** — definir enum `OpportunityStage` (8 estados) en `revenue_tracker` y agregar `ExpectedCashDate`. Esto cierra G3 y G4 y es prerequisito para todas las fases subsiguientes.

**Bloques a considerar**:
- Coordinación con WIP concurrente en `economics/models/scoring/result_based`
- Garantizar additive-only changes en API contracts existentes
- Testing con oportunidades conocidas antes de aplicar al sistema completo

---

*Plan integrado: V6.1 Operational Recovery + .ai/INCOME_MULTIPLIER_AUDIT.md Gap Analysis and Phase Plan*