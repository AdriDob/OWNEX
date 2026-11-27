# OWNEX V5.2 — Income Engine Vertical Slice (Flow A)

> **Slice elegido:** un único bounty técnico remunerado — "Fix off-by-one
> pagination bug in paginate-lib" — modelado como un issue-level bounty de
> Algora/GitHub (`platform="algora"`, `dedup_key="algora:fixture_issue_7"`).
>
> **Estado de honestidad:** la *oportunidad* y el *pago* son **FIXTURES
> claramente etiquetados** (no hay red en el test). Todo el resto del
> pipeline — elegibilidad, cola, evaluación de reward, workspace,
> evidencia de pago, PaymentTrail, RevenueLedger, eventos económicos,
> dedupe y persistencia — corre contra **código de producción real**.

## 1. La oportunidad (fixture, no real)

| Campo | Valor | Fuente |
|---|---|---|
| Tipo | Issue-level bounty (OSS fix), NO program listing | `task_classifier.classify` → `oss_issue_bounty`, `reward_basis="task_amount"` |
| Reward anunciado | **$250 USD** (bounty_hint del issue) | `LiveOpportunity.reward`, `estimate_task().bounty_hint` |
| Pago verificado en el slice | **$200 USD** (≠ anunciado, a propósito) | `record_payment(amount=200)` + `record_external_status(amount=200)` |
| Access requirements | Repo público clonable; sin credenciales para leer | `prepare_execution(clone=True)` |
| Competition estimate | 0 PRs abiertos/compitiendo → multiplicador 1.0 | `_fetch_competing_prs` stub → `estimate["competition"]` |
| Time estimate | difficulty=medium → ~4h heurístico | `estimate_task()` |
| Payment method | Transferencia bancaria (fixture `fixture_bank_transfer`) | `record_external_status(payout_method=...)` |
| Fuente real equivalente | Algora / GitHub issue bounty | `LIVE_FETCHERS["algora"]`, `github_bounties` |

**Por qué es elegible:** es una tarea única remunerada (no un programa),
con repo clonado y verificación local por tests — exactamente el perfil
`AUTONOMOUS_READY` del Income Engine. El registro es `LiveOpportunity`
con `raw["fixture"]=True` para que nadie lo confunda con un fetch real.

## 2. Reproducir

```bash
python -m pytest tests/test_e2e_income_slice.py -x -q   # 5 passed
ruff check tests/test_e2e_income_slice.py              # clean
```

Sin red, sin credenciales, sin estado real: `OWNEX_DATA_DIR` → `tmp_path`
(fixture `_isolated_state`, mismo contrato que `test_e2e_flows.py`).

## 3. Pipeline por etapas (evidencia: test / archivo:línea)

Todo en `tests/test_e2e_income_slice.py::TestIncomeSliceEndToEnd::test_flow_a_single_bounty_end_to_end`.

| # | Etapa FLOW A | Qué corre (real) | Evidencia |
|---|---|---|---|
| 1 | Oportunidad | `LiveStore.upsert` + persistencia JSON | L262–267; `live_opportunities.json` |
| 2 | Elegibilidad | `lp.evaluate_eligibility` → reporte por dimensiones (yes/no/unknown, nunca promueve UNKNOWN) | L269–280; `live_pipeline.py:1143` |
| 3 | Cola + ranking | `lp.autonomous_task_queue` → kind `oss_issue_bounty`, `AUTONOMOUS_READY`, gates INELIGIBLE/HUMAN_ONBOARDING excluidos | L282–306; `live_pipeline.py:701` |
| 4 | Evaluación de reward | `lp.score_opportunity` → score, `estimated_reward_usd=250`, `funding_state=FUNDING_BADGE_DETECTED`, `execution_authorized=False` | L303–307; `live_pipeline.py:2175,2265` |
| 5 | Acceso autorizado (simulado) | `lp.prepare_execution(clone=True)` con fetchers + clone stubbed → workspace aislado + evidence pack (`ISSUE.md`, `PLAN.md`, `opportunity.json`) | L308–328; `live_pipeline.py:1616` |
| 6 | Trabajo técnico | El test reproduce el bug (pytest **falla**), escribe `FIX.patch` (unified diff real vía `difflib`), aplica el fix | L330–347 |
| 7 | Validación local | pytest **real en subprocess** sobre el repo fixture: 3 fallan → fix → **3 passed**; `TEST_RESULTS.md` | L349–357 |
| 8 | Paquete de entrega | `DELIVERY_MANIFEST.json` con sha256 de cada artefacto; `submission: MANUAL_HUMAN_ONLY` | L359–396 |
| 9 | **HUMAN GATE** | `approval_required=True`, `approval.approved=False`; `record_external_status` rechaza submitted/paid sin evidencia y transiciones ilegales; `record_approval` registra decisión humana y **NO envía nada** (status sigue `in_progress`) | L398–422; `live_pipeline.py:1911,1921,2097` |
| 10 | Submission manual (simulada) | `record_external_status(submitted→accepted)` con evidencia externa; `paid` solo alcanzable desde `accepted` | L424–449; `EXTERNAL_TRANSITIONS` |
| 11 | Evidencia de pago | `PaymentTrail`: DISCOVERED→…→OWED por `pt.transition` (reglas reales, sin saltos) → `record_payment` (VERIFICATION) → `verify_payment_on_chain` (PAID). Capital sigue {} hasta verificación | L451–515; `payment_trail.py:269,329,165,190` |
| 12 | PaymentTrail → RevenueLedger | `record_external_status("paid")` → `RevenueLedger.record_amount(bucket="paid")` (exige evidencia verificable) → `PAYMENT_CONFIRMED` → `publish_capital_event` → `CAPITAL_AVAILABLE` | L517–534; `revenue_ledger.py:204`, `live_pipeline.py:1965–2031` |
| 13 | Capital + dedupe | `capital_available == {"USD": 200}` — ledger paid + trail PAID describen el MISMO payout (`live:` normalizado), dedupe impide 400; advertised 250 nunca entra | L517–534, L575–580; `orchestrator.py:97` |
| 14 | Persistencia | `live_opportunities.json`, `payment_trails.json`, `economic_events.json`, `execution_queue.json` todos bajo `OWNEX_DATA_DIR`; reload desde disco confirma status `paid` + 3 external_events | L536–580 |

## 4. Human gates confirmados (los tests lo prueban, no lo asumen)

| Gate | Prueba |
|---|---|
| Submission es manual | `record_approval` devuelve `"no submission performed"` y el status NO cambia (`in_progress`); `submit`/`human_validation` son `owner=human` en `build_plan` (L638–665) |
| No existe auto-submit | `test_no_auto_submission_path_exists`: ningún callable público `*submit*`/`*autosubmit*` en `live_pipeline`; `in_progress→paid` y `submitted→paid` son transiciones ilegales; `paid` solo desde `accepted` con evidencia |
| Evidencia obligatoria | `record_external_status` con `evidence={}` → error; `paid` sin monto explícito cae a bucket `pending`, nunca `paid` (`live_pipeline.py:1973–1982`) |
| PaymentTrail | `PAID` exige hash + `payment_verified` + timestamp (`_check_paid_withdrawn_requirements`); `record_payment` solo desde `OWED`; transiciones ilegales → `AssertionError` |
| RevenueLedger | `record_amount("paid")` sin `receipt_url`/`tx`/`payout_id`… → `{"error": ...}`; el bucket `paid` es el único que cuenta como `verified_income` |
| Capital | `CAPITAL_AVAILABLE` solo tras reconciliación; `VERIFICATION` (hash sin verificar) emite 0 eventos de capital; `propose_allocation` → `proposal_only_requires_human_approval` |
| Aprobación financiera | `economic_snapshot().allocation_proposal` nunca despliega capital — propuesta para humano |

## 5 | Verificado vs simulado

**VERIFIED (código real, aserciones reales):** elegibilidad por dimensiones,
gate de cola, scoring, plan con human touchpoints, workspace + evidence
pack, máquina de estados de PaymentTrail completa, gating de evidencia del
ledger, emisión/dedupe/persistencia de eventos económicos, dedupe
ledger↔trail de payouts, aislamiento `OWNEX_DATA_DIR`.

**PARTIALLY_VERIFIED:** el pytest del "repo objetivo" es real pero el
código es fixture (3 tests propios); el clone es simulado
(`_fake_clone` materializa archivos, no ejecuta `git clone`).

**SIMULATED (etiquetado en cada paso):** la oportunidad (no vino de un
fetcher real), los fetchers de GitHub/Algora, la apertura del PR, la
aceptación del maintainer, el hash de pago `0xFIXTURE…` y su "verificación
on-chain" (la función real no distingue fixture de real — por eso el paso
está gateado por humano en producción).

**IMPLEMENTED_NOT_VERIFIED:** nada en este slice — todo lo afirmado tiene
assert o archivo persistido.

## 6 | Blockers para una corrida REAL

1. **Oportunidad real:** correr `lp.run_live_scan(["algora","github_bounties"])`
   con red (o `GITHUB_TOKEN` para rate limits) y elegir un issue con
   `bounty_hint` verificable en la página del bounty.
2. **Funding verification:** `assess_funding_state` solo llega a
   `FUNDING_BADGE_DETECTED`; `FUNDING_ACTIVE_VERIFIED` requiere check
   contra la API de la plataforma de bounty (no implementado).
3. **Acceso:** `git clone` real del repo objetivo; credenciales de la
   plataforma solo si el issue lo exige.
4. **Trabajo:** el "fix" lo produce el agente/humano — en el slice lo
   generó el propio test.
5. **Submission:** cuenta de GitHub/Algora del usuario + `record_approval`
   + apertura manual del PR (no existe auto-submit, por diseño).
6. **Pago:** payout real → `payment_hash`/`receipt_url`/`payout_id`
   verificables → recién ahí `record_payment`/`verify_payment_on_chain` y
   `record_external_status("paid")`.

## 7 | Limitaciones conocidas (honestas)

- `revenue_ledger` singleton + `ExecutionQueueStore` cargan `_items` una
  sola vez al construirse: instancias distintas sobre el mismo archivo no
  se ven entre sí hasta recargar (el test lo esquiva leyendo con un
  `RevenueLedger` fresco — ver comentario en L556–561). Candidato a deuda
  técnica si el orchestrator debe reflejar escrituras multi-instancia.
- `_fetch_competing_prs`/`_fetch_github_issue` son HTTP; en el slice están
  stubbed. Un run real necesita red y tolera rate limits.
- Dos `PAYMENT_CONFIRMED` pueden emitirse para el mismo payout (entidades
  `algora:…` trail vs `live:algora:…` ledger) — dedupe de capital sí es
  correcto; la duplicación de eventos es comportamiento existente, no
  introducido por este slice.
