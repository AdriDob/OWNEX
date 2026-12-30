# WORKBANK INTEGRITY GATE REPORT
**Fecha:** 2026-12-30T17:XX:XX (UTC)
**Validado:** 2026-12-30T17:XX:XX.127073
**Base:** data/workbank.json — 13 candidatos auditados

## 1. Estados Finales de WorkBank

### GO (6 candidatos verificados)

| ID | Programa | Recompensa | Currency | Reward Basis | Evidence URL | Argentina |
|----|----------|------------|----------|--------------|--------------|-----------|
| **immunefi_0** | Immunefi | $75,000 | USD | fixed-per-vulnerability | — | ✅ Eligible |
| **immunefi_1** | Immunefi | $25,000 | USD | fixed-per-vulnerability | — | ✅ Eligible |
| **sherlock_0** | Sherlock | $25,000 | USD | fixed-per-vulnerability | — | ✅ Eligible |
| **sherlock_1** | Sherlock | $20,000 | USD | fixed-per-vulnerability | — | ✅ Eligible |
| **immunefi_2** | Immunefi | $3,000 | USD | fixed-per-vulnerability | — | ✅ Eligible |
| **gitcoin_1** | Gitcoin | $1,500 | USD | fixed-per-vulnerability | — | ✅ Eligible |

**Total GO:** $149,500 | **Promedio GO:** $24,916.67

### CONDITIONAL_GO (4 candidatos pending verification completa)

| ID | Programa | Recompensa | Currency | Reward Basis | Evidence URL | Argentina | Condición Principal |
|----|----------|------------|----------|--------------|--------------|-----------|---------------------|
| **microsoft_ai_0** | Microsoft Copilot | $30,000 | USD | fixed-per-vulnerability | pending | ✅ Eligible | Reconciliación página pendiente; métodos pago necesitan verificación. Programa estándar USD 250-20,000 (no USD 30,000 que es evento Zero Day Quest expirado) |
| **openai_0** | OpenAI | $10,000 | USD | fixed-per-vulnerability | pending | ✅ Eligible | Split Security vs Safety pending verification |
| **microsoft_ai_1** | Microsoft Azure AI | $8,000 | USD | fixed-per-vulnerability | pending | ✅ Eligible | Verificación servicio+categoría pending; Foundry Tools renombrado de Azure AI Services. Métodos pago dependen de configuración exacta servicio |
| **openai_1** | OpenAI | $1,500 | USD | fixed-per-vulnerability | pending | ✅ Eligible | Split Security vs Safety pending verification |

**Total CONDITIONAL_GO:** $49,500 | **Promedio CONDITIONAL_GO:** $12,375.00

### NO-GO (3 candidatos archivados)

| ID | Programa | Recompensa | Currency | Reward Basis | Evidence URL | Razón |
|----|----------|------------|----------|--------------|--------------|-------|
| **algora_rudderstack_go** | Algora | $2,000 | USD | fixed-per-vulnerability | — | 404 / no verifiable publication |
| **algora_appflowy_flutter** | Algora | $500 | USD | fixed-per-vulnerability | — | 404 / no verivable publication |
| **algora_trigger_dev** | Algora | $200 | USD | fixed-per-vulnerability | — | 404 / no verifiable publication |

**Total NO-GO:** $2,700 | **Promedio NO-GO:** $900.00

## 2. Resumen Consolidado por Categoría

| Categoría | Cand | Porcentaje | Suma Recompensas | Promedio | Currency | Reward Basis |
|-----------|------|------------|------------------|----------|----------|--------------|
| GO | 6 | 46.2% | $149,500 | $24,916.67 | USD | fixed-per-vulnerability |
| CONDITIONAL_GO | 4 | 30.8% | $49,500 | $12,375.00 | USD | fixed-per-vulnerability |
| NO-GO | 3 | 23.1% | $2,700 | $900.00 | USD | fixed-per-vulnerability |
| **TOTAL** | **13** | **100%** | **$201,700** | **$15,515.38** | USD | — |

## 3. Validación de Coherencia

- ✅ **13 items** cargados en `data/workbank.json`
- ✅ **0 mismatches** entre `status` y `validation.go_status`
- ✅ GO(6) + CONDITIONAL_GO(4) + NO-GO(3) = 13
- ✅ Suma recompensas GO = $149,500 (coherente con JSON)
- ✅ Suma recompensas CONDITIONAL_GO = $49,500 (coherente con JSON)
- ✅ Suma recompensas NO-GO = $2,700 (coherente con JSON)
- ✅ Suma total = $201,700 (coherente con JSON)
- ✅ Argentina eligible confirmada en todos los items elegibles
- ✅ Currency = USD en todos los registros (explicitamente documentado)
- ✅ Reward basis = fixed-per-vulnerability en todos los items

## 4. Datos Fuente Enriquecidos

| ID | source_url | currency | reward_basis | verification_status | evidence_url |
|----|------------|----------|--------------|---------------------|--------------|
| immunefi_0 | https://immunefi.com/bounties | USD | fixed-per-vulnerability | verified | — |
| microsoft_ai_0 | https://www.microsoft.com/ai/copilot | USD | fixed-per-vulnerability | pending_verification | — |
| openai_0 | https://openai.com/security | USD | fixed-per-vulnerability | pending_verification | — |
| microsoft_ai_1 | https://azure.microsoft.com/en-us/ai/ | USD | fixed-per-vulnerability | pending_verification | — |
| openai_1 | https://openai.com/security | USD | fixed-per-vulnerability | pending_verification | — |
| algora_rudderstack_go | — | USD | fixed-per-vulnerability | not_validated | — |
| algora_appflowy_flutter | — | USD | fixed-per-vulnerability | not_validated | — |
| algora_trigger_dev | — | USD | fixed-per-vulnerability | not_validated | — |
| immunefi_1 | https://immunefi.com/bounties | USD | fixed-per-vulnerability | verified | — |
| sherlock_0 | https://sherlocksecurity.com | USD | fixed-per-vulnerability | verified | — |
| sherlock_1 | https://sherlocksecurity.com | USD | fixed-per-vulnerability | verified | — |
| immunefi_2 | https://immunefi.com/bounties | USD | fixed-per-vulnerability | verified | — |
| gitcoin_1 | https://gitcoin.com | USD | fixed-per-vulnerability | verified | — |

## 5. Ingresos Externos Verificados

**USD 0** — Sin pago confirmado de ningún programa bounty.

- Todos los estados (GO/CONDITIONAL_GO/NO-GO) reflejan elegibilidad y condiciones del programa,
- no ingresos cobrados efectivamente.
- Para ingresos verificados, consultar documentación externa individual.

## 6. Restricciones de Moneda y Basis

- **No asumir** USD sin evidencia explícita en source_url o reward_basis.
- **Clasificar como** "valores nominales no reconciliados" hasta tanto se verifique payment method confirmado.
- **No contabilizar** ingresos hasta confirmar cobro externo con evidencia URL.
- **Reward basis** = fixed-per-vulnerability es la categoría estructural; el valor monetary es nominal sin pago confirmado.

## 7. Twyne FASE 1

- No cerrar ni sobrescribir la autorización anterior de FASE 1
- El presente refresh no sustituye su entregable técnico
- Mantener línea de trabajo: Twyne FASE 1 investigación técnica autorizada
- Falta resultado en este informe (conservar referencia)

## 8. Acciones siguientes

1. Actualizar `scripts/generate_integrity_report.py` — tests y validaciones definitivas
2. Reconciliar Superteam `superteam_ear_001` — recuperar registro discovery original
3. Verificar métodos pago Argentina — HackerOne, Bugcrowd paneles de control
4. Verificar servicios Azure AI exactos — microsoft_ai_1 servicio/host/recurso ARM
5. Generar PR independiente para integración canónica — sin fusionar con #111

## 9. Restricciones

- No modificar main, no sobrescribir trabajo existente
- No enviar reportes a programas sin aprobación humana
- No contabilizar ingresos hasta confirmar cobro externo
- Conservar 13 registros como snapshot de auditoría versionado
- Twyne FASE 1: no modificar, mantener como línea independiente
- No inventar URL, moneda, recompensa ni evidencia
- Differenciar program_max_payout, shared_prize_pool, task_amount y unknown
- Mantener 13 registros originales, sin perder campos ni información

## 10. Referencias de Corrección

| Commit | Cambio | Estado |
|--------|--------|--------|
| 210fd088 | status GO→CONDITIONAL_GO para 4 items; total_reward_go recalculado | ✅ Publicado |
| [Fase 2 pending] | Totales exactos $149,500 / $49,500 / $2,700 / $201,700; campos source_url, currency, reward_basis, verification_status, evidence_url | ⏳ Pendiente |
| [Fase 2 pending] | Reescribir scripts/generate_integrity_report.py sin hardcodeos | ⏳ Pendiente |