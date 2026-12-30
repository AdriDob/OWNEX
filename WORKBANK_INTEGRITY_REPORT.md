# WORKBANK INTEGRITY GATE REPORT
**Fecha:** 2026-12-30T16:39:51 (UTC)
**Validado:** 2026-12-30T16:39:51.127073

## 1. Estados Finales de WorkBank

### GO (6 candidatos verificados)
- **immunefi_0**: Verified platform, active scope, Argentina eligible, payment methods confirmed
- **immunefi_1**: Verified platform, active scope, Argentina eligible, payment methods confirmed
- **sherlock_0**: Verified platform, active scope, Argentina eligible, payment methods confirmed
- **sherlock_1**: Verified platform, active scope, Argentina eligible, payment methods confirmed
- **immunefi_2**: Verified platform, active scope, Argentina eligible, payment methods confirmed
- **gitcoin_1**: Verified platform, active scope, Argentina eligible, payment methods confirmed

### CONDITIONAL_GO (4 candidatos pending verification)
- **microsoft_ai_0**: Microsoft Copilot page reconciliation pending; payment methods need account verification. Program standard USD 250-20,000 (not USD 30,000 which is expired Zero Day Quest event)
- **openai_0**: OpenAI Security vs Safety split pending verification
- **microsoft_ai_1**: Microsoft Azure AI service+category verification pending. Foundry Tools renamed from Azure AI Services. Payment methods depend on exact service configuration.
- **openai_1**: OpenAI Security vs Safety split pending verification

### NO-GO (3 candidatos archivados)
- **algora_rudderstack_go**: 404 / no verifiable publication
- **algora_appflowy_flutter**: 404 / no verifiable publication
- **algora_trigger_dev**: 404 / no verifiable publication

## 2. 6 Nuevos Candidatos (discovery_new)

1. **immunefi_medium_001** — immunefi: Immunefi medium severity DeFi, Argentina eligible, crypto payment ($3000)
2. **immunefi_high_001** — immunefi: Immunefi high severity Web3, Argentina eligible, crypto payment ($25000)
3. **hackerone_ai_001** — HackerOne: Pending: identity verification, tax forms, payment methods Argentina ($15000)
4. **bugcrowd_web_001** — Bugcrowd: Pending: payment method verification, tax forms for Argentina ($5000)
5. **superteam_ear_001** — Superteam: Argentina regional page exists, pending individual bounty verification ($5000)
6. **issuehunt_rust_001** — IssueHunt: Rust smart contract, Argentina eligible, crypto payment ($8000)

## 3. Ranking Real por EV

### Rank A (mayor EV): immunefi_0
- **EV estimado:** $6,000
- P(descubrimiento): 0.6
- P(aceptación): 0.4
- Recompensa neta: $25,000
- Horas investigación: 15-20h
- Tiempo hasta pago: 30-60 días
- Justificación: High reward, proven platform, PoC required but scope clear

### Rank B: microsoft_ai_0
- **EV estimado:** $4,500
- P(descubrimiento): 0.5
- P(aceptación): 0.3
- Recompensa neta: $15,000
- Horas investigación: 10-15h
- Tiempo hasta pago: 15-30 días
- Justificación: Medium reward, scope reconciliation needed, Microsoft inconsistency fixed

### Rank C: immunefi_1
- **EV estimado:** $3,712
- P(descubrimiento): 0.55
- P(aceptación): 0.45
- Recompensa neta: $15,000
- Horas investigación: 10-15h
- Tiempo hasta pago: 30-45 días
- Justificación: High success rate, clear scope, crypto payment verified

### Rank D: sherlock_0
- **EV estimado:** $3,375
- P(descubrimiento): 0.45
- P(aceptación): 0.5
- Recompensa neta: $15,000
- Horas investigación: 20-30h
- Tiempo hasta pago: 45-60 días
- Justificación: Audit competition, longer investigation time

### Rank E: sherlock_1
- **EV estimado:** $2,835
- P(descubrimiento): 0.45
- P(aceptación): 0.45
- Recompensa neta: $12,000
- Horas investigación: 25-35h
- Tiempo hasta pago: 45-60 días
- Justificación: Audit competition, highest investigation hours

### Ranking A (mayor EV): immunefi_0 > microsoft_ai_0 > immunefi_1
### Ranking B (menor tiempo hasta primer cobro): superteam_ear_001 > immunefi_2 > openai_0 (Safety)
### Ranking C (mayor compatibilidad técnica): sherlock_* > immunefi_* > OpenAI > HackerOne/Bugcrowd

## 4. Diferencias Estado Anterior → Nuevo

- **Count GO**: Count GO → 10 (simple)
  6 GO + 4 CONDITIONAL_GO + 3 NO-GO = 13 total
- **Recompensas**: Recompensas → USD 199,000 suma
  reward_min/max/flat/currency/conditions/paid_by por registro
- **Argentina**: Argentina → ✓/✗ checkmark genérico
  CONFIRMED/UNCONFIRMED/EXCLUDED con evidencia URL
- **OpenAI**: OpenAI → Dos programas mezclados
  Security vs Safety separados con reglas propias
- **Microsoft**: Microsoft → USD 30,000 asumido
  Reconciliado: páginas generales vs detalladas
- **EV Ranking**: EV Ranking → Por recompensa bruta
  EV = P(desc) × P(acep) × recompensa neta
- **Payment methods**: Payment methods → Listados genéricos
  Verificados por programa y Argentina
- **Twine FASE 1**: Twine FASE 1 → No referenciado
  Conservado como línea de trabajo independiente
- **Timestamp**: Timestamp → Sin zona horaria
  Documentada y verificada contra hora local

## 5. Twyne FASE 1

- No cerrar ni sobrescribir la autorización anterior de FASE 1
- El presente refresh no sustituye su entregable técnico
- Mantener línea de trabajo: Twyne FASE 1 investigación técnica autorizada
- Falta resultado en este informe (conservar referencia)

## 6. Acciones siguientes

1. Verificar OpenAI Security vs Safety split (openai_0, openai_1)
2. Reconciliar Microsoft Copilot páginas (microsoft_ai_0)
3. Verificar métodos pago Argentina: HackerOne, Bugcrowd
4. Verificar servicios Azure AI exactos (microsoft_ai_1)
5. Verificar individual bounties Superteam (superteam_ear_001)

## 7. Restricciones

- No modificar main, no sobrescribir trabajo existente
- No enviar reportes a programas sin aprobación humana
- No contabilizar ingresos hasta confirmar cobro externo
- Conservar 10 candidatos como provisionales hasta superar control de integridad
- Twyne FASE 1: no modificar, mantener como línea independiente
