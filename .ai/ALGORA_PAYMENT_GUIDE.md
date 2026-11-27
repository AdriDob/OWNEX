# Algora Payment Guide for Argentina Developers

**Last updated:** 2026-11-23
**Purpose:** Documentation for receiving Algora bounties from Argentina without unnecessary complexity.

## 📌 Core Fact: Stripe Connect is Required (but Argentina is supported)

| Fact | Status |
|------|--------|
| Argentina included in Algora payout countries | ✅ Yes |
| Official payment method | Stripe Connect |
| Payout timeline | 1-3 hábiles días después de pago completado |
| Total fees | 23% (20% Algora + 3% Stripe) |
| KYC required | Yes, at payout |

**Source:** Algora GitHub issue #196 + documentación oficial

---

## 💳 Payment Method Options (Priority Order)

### 1. Stripe Connect (Algora Official) 🥇
- **Viability:** First option to try
- **Process:** Complete onboarding selecting Argentina as country
- **Requirements:** Identity verification, banking info for Stripe
- **Payout:** Direct to Argentine bank account or Stripe balance
- **Fees:** 23% total (included in Algora's system)
- **Action:** Register in Algora → Connect GitHub → Try Argentina onboarding → See what docs Stripe requests

### 2. Pago Directo en USDC (Negociado con Creador) 🥈
- **Viability:** Conditional, requires creator approval
- **When to use:** If Stripe onboarding fails
- **How:** Agree with bounty creator before starting work
- **Message template:** (See below)
- **Risk:** Losas protección del sistema de recompensas de Algora
- **Best for:** Bounties concretos donde el responsable acepte

### 3. PayPal / Intermediarios 🥉
- **Viability:** Only if accepted
- **Comisión:** 5-10% (alta)
- **Recomendación:** No recomiendo, te come 5-10%

### 4. LLC en EE.UU. + Stripe USA 📝
- **Viability:** Alta complejidad, no para bounties iniciales
- **Cuándo:** Si bounties > $2,000 USD/mes consistentes
- **Esfuerzo:** Setup legal/impositivo alto

### 5. Crypto/USDC (Integración no verificada) 📝
- **Viability:** No verificado en documentación oficial
- **Riesgo:** Volatilidad, incertidumbre regulatoria
- **Workaround:** Si el pago es en crypto, recibís directo a wallet

---

## 📝 Negotiation Message (Copy-Past)

```
Hi! I'm a software developer based in Argentina and I'm interested in contributing to this bounty.

I'm currently unable to use Stripe for receiving international payouts. Would you be willing to arrange an alternative payment method, such as USDC or an international bank transfer, if my pull request is accepted?

I'd like to confirm the payment method and terms before starting the work.

Thanks!
```

**Use when:** Before starting work on a specific bounty, if Stripe onboarding fails.

---

## ⚠️ Precautions

1. **Never agree to payment outside Algora without confirmation** - Could lose rewards system protection
2. **Always verify bounty rules allow alternative payment** - Some creators restrict payment methods
3. **Get written confirmation** of: importe, condiciones, momento del pago
4. **Don't assume Stripe is impossible** - First try the real onboarding
5. **Don't build LLC/Wise automatically** - Test Stripe Connect first (como dijiste: "un aeropuerto para mandar una encomienda")

---

## 🔍 How to Verify Real vs Fake Algora Bounties

**Rule:** Buscar el comentario del bot oficial.

| Check | What to look for |
|-------|------------------|
| 1. Comentario bot oficial | `algora-pbc`, `bountyhub-bot`, etc. Debe estar presente |
| 2. Issue abierto y sin asignar | Sin dueño, disponible |
| 3. Sin PR ya fusionado | Que nadie lo haya resuelto todavía |
| 4. Repo activo, no creado la semana pasada | Historial de commits serio |
| 5. Probá comentando "Quiero tomarlo" | Que te asignen por escrito |

**Flag rojo:** Issue con "$500" en texto pero sin comentario del bot oficial → Probablemente falso. (83 de 97 issues "bounties" de Algora eran falsos según auditoría nov 2026).

---

## 🎯 Tu Plan para Empezar Esta Semana

### Paso 1: Regístrate en Algora
- Creá tu cuenta
- Conectá GitHub

### Paso 2: Intentá onboarding de pagos
- Seleccioná Argentina
- Completa la verificación de Stripe
- Vé qué datos bancarios solicita

### Paso 3: Si Stripe te aprueba
- Empezá a buscar bounties
- Usá método oficial

### Paso 4: Si Stripe te rechaza
- Usá el mensaje de negociación con cada creador
- O buscá bounties en Opire/BountyHub

### Paso 5: Tu primer bounty
- Elegí 3 issues de docs/tests (más fáciles)
- Comentá "I'd like to take this, can you assign me?"
- Hacé PR chico, bien hecho, con tests
- Con 2-3 PR aceptados, tenés reputación para los de $150-$300

---

## 💡 Recommendation for OWNEX

**No descartaría Algora por Stripe.** Clasificación:

| Factor | Estado |
|--------|--------|
| Argentina: país incluido en documentación de payouts | ✅ |
| Método oficial documentado: Stripe Connect | ✅ |
| Cripto directo integrado: no verificado | ❌ |
| Pago alternativo negociado: posible, sujeto a autorización | ⚠️ |
| Cobro efectivo desde una cuenta argentina: pendiente de prueba | ⏳ |

**Acción:** Probar onboarding real primero. Si funciona, usa método oficial. Si no, negociá por USDC/transferencia con cada creador individualmente.

---