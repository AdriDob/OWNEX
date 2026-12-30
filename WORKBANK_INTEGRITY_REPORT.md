# WORKBANK INTEGRITY GATE REPORT

**Fecha:** 2026-12-30T18:48:57 (UTC)
**Validado:** 2026-12-30T18:48:57.192938
**Items auditados:** 13

## 1. Estados Finales de WorkBank

### GO (6 candidatos)

- **immunefi_0**: $75000 (UNKNOWN)
- **immunefi_1**: $25000 (UNKNOWN)
- **sherlock_0**: $25000 (UNKNOWN)
- **sherlock_1**: $20000 (UNKNOWN)
- **immunefi_2**: $3000 (UNKNOWN)
- **gitcoin_1**: $1500 (UNKNOWN)

- **Suma recompensas GO:** $149500
- **Promedio por GO:** $24916.67

### CONDITIONAL_GO (4 candidatos pending verification completa)

- **microsoft_ai_0**: $30000 (UNKNOWN)
- **openai_0**: $10000 (UNKNOWN)
- **microsoft_ai_1**: $8000 (UNKNOWN)
- **openai_1**: $1500 (UNKNOWN)

- **Suma recompensas CONDITIONAL_GO:** $49500
- **Promedio por CONDITIONAL_GO:** $12375.00

### NO-GO (3 candidatos archivados)

- **algora_rudderstack_go**: $2000 — 404 / no verifiable publication
- **algora_appflowy_flutter**: $500 — 404 / no verifiable publication
- **algora_trigger_dev**: $200 — 404 / no verifiable publication

- **Total NO-GO:** 3

## 2. Resumen Consolidado por Categoría

| Categoría | Cand | Porcentaje | Suma Recompensas | Promedio | Currency | Reward Basis |
|-----------|------|------------|------------------|----------|----------|--------------|
| GO | 6 | 46.2% | $149500.00 | $24916.67 | UNKNOWN | UNKNOWN |
| CONDITIONAL_GO | 4 | 30.8% | $49500.00 | $12375.00 | UNKNOWN | UNKNOWN |
| NO-GO | 3 | 23.1% | $2700.00 | $900.00 | UNKNOWN | UNKNOWN |
| **TOTAL** | **13** | **100%** | **$201700.00** | — | — | — |

## 3. Datos Fuente (tal como persisten en workbank.json)

| ID | currency | reward_basis | verification_status | source_url | evidence_url | argentina_eligible | reason |
|----|----------|--------------|---------------------|------------|--------------|---------------------|--------|
| algora_rudderstack_go | UNKNOWN | UNKNOWN | — | — | — | Sí | 404 / no verifiable publication |
| algora_appflowy_flutter | UNKNOWN | UNKNOWN | — | — | — | Sí | 404 / no verifiable publication |
| algora_trigger_dev | UNKNOWN | UNKNOWN | — | — | — | Sí | 404 / no verifiable publication |
| immunefi_0 | UNKNOWN | UNKNOWN | — | — | — | Sí | Verified platform, active scope, Argentina eligible, payment methods confirmed |
| microsoft_ai_0 | UNKNOWN | UNKNOWN | — | — | — | Sí | Microsoft Copilot page reconciliation pending; payment methods need account verification. Program standard USD 250-20,000 (not USD 30,000 which is expired Zero Day Quest event) |
| immunefi_1 | UNKNOWN | UNKNOWN | — | — | — | Sí | Verified platform, active scope, Argentina eligible, payment methods confirmed |
| sherlock_0 | UNKNOWN | UNKNOWN | — | — | — | Sí | Verified platform, active scope, Argentina eligible, payment methods confirmed |
| sherlock_1 | UNKNOWN | UNKNOWN | — | — | — | Sí | Verified platform, active scope, Argentina eligible, payment methods confirmed |
| openai_0 | UNKNOWN | UNKNOWN | — | — | — | Sí | OpenAI Security vs Safety split pending verification |
| microsoft_ai_1 | UNKNOWN | UNKNOWN | — | — | — | Sí | Microsoft Azure AI service+category verification pending. Foundry Tools renamed from Azure AI Services. Payment methods depend on exact service configuration. |
| immunefi_2 | UNKNOWN | UNKNOWN | — | — | — | Sí | Verified platform, active scope, Argentina eligible, payment methods confirmed |
| openai_1 | UNKNOWN | UNKNOWN | — | — | — | Sí | OpenAI Security vs Safety split pending verification |
| gitcoin_1 | UNKNOWN | UNKNOWN | — | — | — | Sí | Verified platform, active scope, Argentina eligible, payment methods confirmed |

## 4. Ingresos Externos Verificados

**USD 0** — Sin pago confirmado de ningún programa bounty.
- Todos los estados (GO/CONDITIONAL_GO/NO-GO) reflejan elegibilidad y condiciones del programa,
- no ingresos cobrados efectivamente.
- Para ingresos verificados, consultar documentación externa individual.

## 5. Restricciones

- No asumir USD ni fixed-per-vulnerability sin evidencia explícita en los datos
- Clasificar como UNKNOWN cuando no existan valores en el registro
- No inventar URLs, moneda, recompensa ni evidencia
- Differenciar program_max_payout, shared_prize_pool, task_amount y unknown
- Mantener 13 registros originales, sin perder campos ni información
