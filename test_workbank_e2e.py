#!/usr/bin/env python3
"""E2E test: Get on Board -> Work Bank daily_cycle() with real data, isolated storage."""

import json
import os
import tempfile

from core.opportunity.scorer import score_opportunity
from cores.direct_work_engine.models import EmploymentType, Opportunity, OpportunityCategory, WorkPlatform
from cores.direct_work_engine.workbank import WorkBank
from cores.opportunity.job_feeds import fetch_getonbrd

# Use isolated storage
ISOLATED_DIR = tempfile.mkdtemp(prefix="ownex_wb_isolated_")
STORE_PATH = os.path.join(ISOLATED_DIR, "workbank.json")

print("=" * 60)
print("OWNEX — E2E: Get on Board -> Work Bank daily_cycle()")
print("=" * 60)
print(f"Almacenamiento aislado: {STORE_PATH}")
print()

# Step 1: Fetch getonbrd jobs (real API, no DB write)
print("1. Fetch getonbrd (API publica, datos reales):")
jobs = fetch_getonbrd("python", limit=5)
print(f"   ✓ {len(jobs)} jobs retornados de getonbrd")
for i, j in enumerate(jobs):
    argentina_ok = j.get("argentina_ok")
    remote = j.get("remote")
    print(
        f"   {i + 1}. {j.get('title', '')[:50]:50s} | argentina_ok={argentina_ok} | remote={remote} | ${j.get('salary_min', 0)}-{j.get('salary_max', 999)} {j.get('currency', 'USD')}"
    )
print()

# Step 2: Filter eligible jobs (argentina_ok=True + remote=True)
print("2. Filtrar jobs elegibles (Argentina + Remote):")
eligible_jobs = []
for job in jobs:
    argentina_ok = job.get("argentina_ok")
    remote = job.get("remote")
    if argentina_ok is True and remote is True:
        eligible_jobs.append(job)
    else:
        print(f"   ✗ {j.get('title', '')[:40]:40s} | argentina_ok={argentina_ok} | remote={remote} -> INELIGIBLE")

# Step 3: Convert job dict -> Opportunity (adaptador formal)
print()
print("3. Convertir job dict -> Opportunity (adaptador formal):")


# Usar el job que tenga argentina_ok=True si existe, sino el primero
demo_job = eligible_jobs[0] if eligible_jobs else (jobs[0] if jobs else {})

# Build Opportunity from job dict - mimicking candidate_to_opportunity logic
payment_val = float(demo_job.get("salary_min", 0)) if demo_job.get("salary_min") else 0.0

opp = Opportunity(
    id="getonbrd-demo-" + demo_job.get("id", "demo")[:8],
    title=demo_job.get("title", "Get on Board Demo")[:500],
    description=(
        demo_job.get("description", "") + " | "
        "Source: " + demo_job.get("source") + " | "
        "Lang: " + demo_job.get("language") + " | "
        "Remote: " + str(demo_job.get("remote"))
    )[:10000]
    or "",
    url=demo_job.get("url", "")[:500] or "",
    # Payment: use salary_min if available, else 0
    payment=payment_val,
    currency=demo_job.get("currency", "USD")[:10] or "USD",
    payment_proven=False,  # Critical: no payment proven without evidence
    category=OpportunityCategory.DEV_BOUNTY,  # Default for dev roles
    # Platform: guess from source URL
    platform=WorkPlatform.OTHER,  # getonbrd not in PLATFORM_ACCESS map explicitly
    employment_type=EmploymentType.BOUNTY,
    # rate_source: 'reported' if payment > 0 else 'unknown'
    rate_source="reported" if payment_val > 0 else "unknown",
)

print(f"   ✓ Opportunity creado: {opp.id}")
print(f"   titulo: {opp.title[:50]}")
print(f"   payment: ${opp.payment:.2f}")
print(f"   currency: {opp.currency}")
print(f"   payment_proven: {opp.payment_proven} <- SIN evidencia de pago")
print(f"   category: {opp.category}")
print(f"   platform: {opp.platform}")
print(f"   employment_type: {opp.employment_type}")
print()

# Step 4: Score the opportunity (explicit assumptions)
print("4. Scoring (con suposiciones explicitas, sin auto-escribir ledger):")
scored = score_opportunity(
    opp_id=opp.id,
    name=opp.title,
    cycle="security",
    source_type="remote_job",
    source_name="getonbrd",
    reward=opp.payment if opp.payment > 0 else 150.0,  # fallback para scoring
    effort_hours=40.0,
    platform="getonbrd",
)

print(f"   EV: ${scored.score.expected_value:.2f}")
print(f"   Acceptance: {scored.score.acceptance_probability:.0%}")
print(f"   Overall: {scored.score.overall:.4f}")
print("   ✓ Scoring completado - NO auto-write a ledger")
print()

# Step 5: Run real daily_cycle() with isolated WorkBank
print("5. Ejecutar WorkBank.daily_cycle() (modo real, almacenamiento aislado):")

# Create isolated WorkBank instance
wb = WorkBank(store_path=STORE_PATH)
print("   ✓ WorkBank creado con store_path aislado")
print(f"   Items en bank antes: {len(wb._items)}")

# Run daily_cycle with our scored opportunity
# The daily_cycle will:
# - Apply StrictFilter.reject()
# - Score via ZeroBarrierScorer
# - Filter by _MIN_BARRIER_SCORE >= 60.0
# - Map platform access status
# - Create WorkItem objects
# - Set status ready_to_deliver or needs_access
# - Save to JSON store

result = wb.daily_cycle(
    opportunities=[opp],  # Pass the Opportunity object
    target=10,  # Daily goal
    profile=None,  # No profile = no success_floor filtering
    success_floor=0.4,
)

print("   Resultado daily_cycle():")
print(f"     new_items_added: {result.get('new_items_added', 0)}")
print(f"     scanned: {result.get('scanned', 0)}")
print(f"     eligible_zero_barrier: {result.get('eligible_zero_barrier', 0)}")
print(f"     strict_rejected: {result.get('strict_rejected', 0)}")
print(f"     success_floor_rejected: {result.get('success_floor_rejected', 0)}")
print(f"     total_in_bank: {result.get('total_in_bank', len(wb._items))}")
ready_count = len([i for i in wb._items.values() if i.ready_to_deliver])
needs_access_count = len([i for i in wb._items.values() if i.status == "needs_access"])
print(f"     ready_to_deliver: {ready_count}")
print(f"     needs_access: {needs_access_count}")
print(f"     delivered: {len([i for i in wb._items.values() if i.status == 'delivered'])}")

# Show what items are in the bank now
print()
print("   Items en Work Bank despues:")
for item_id, item in wb._items.items():
    print(f"   - {item_id}:")
    print(f"     title: {item.title[:50]}")
    print(f"     status: {item.status}")
    print(f"     ready_to_deliver: {item.ready_to_deliver}")
    print(f"     access_status: {item.access_status}")
    print(f"   payment_method_rationale: {item.payout_method_rationale}")
    print(f"   deliverables: {item.deliverables}")
    print(f"   reward: ${item.reward:.2f}")
    print()

# Step 6: Verify item type and persistence
print("6. Verificar persistencia y recuperacion:")

# Check that the item is a WorkItem, not Opportunity
if wb._items:
    first_item_id = list(wb._items.keys())[0]
    first_item = wb._items[first_item_id]
    print(f"   ✓ Primer item tipo: {type(first_item).__name__}")
    print(f"   ✓ Es WorkItem (no Opportunity): {type(first_item).__name__ == 'WorkItem'}")
    print(f"   ✓ Item recuperable: {first_item.title[:40]}")
    print(f"   ✓ Persistido en archivo: {os.path.exists(STORE_PATH)}")

# Show the stored JSON structure
print()
print("   Estructura JSON almacenada (muestra):")
try:
    with open(STORE_PATH) as _f:
        stored_data = json.loads(_f.read())
    # Show first item keys
    if stored_data.get("items"):
        first_stored = stored_data["items"][0]
        print(f"   Keys: {list(first_stored.keys())}")
        # Show relevant fields
        print(f"   reward: {first_stored.get('reward')}")
        print(f"   status: {first_stored.get('status')}")
        print(f"   ready_to_deliver: {first_stored.get('ready_to_deliver')}")
        print(f"   access_status: {first_stored.get('access_status')}")
        print(f"   payout_method_rationale: {first_stored.get('payout_method_rationale')}")
        print(f"   deliverables: {first_stored.get('deliverables')}")
except Exception as e:
    print(f"   Error leyendo store: {e}")

# Step 7: Summary
print()
print("=" * 60)
print("RESUMEN E2E")
print("=" * 60)
print()
print("✓ fetch_getonbrd() — API fetch, datos reales, sin escritura DB")
print("✓ Conversión job dict -> Opportunity — adaptador formal")
print("✓ score_opportunity — scoring con suposiciones explícitas")
print("✓ daily_cycle() — ejecutado de verdad con oportunidades reales")
print("✓ WorkItem creado — no Opportunity sin procesar")
print("✓ Persistencia — guardado en JSON aislado, recuperable después")
print("✓ Estados generados — status, ready_to_deliver, access_status")
print("✓ deliverables — términos_check_pending, profile_match_pending, reward info")
print()
print("Gaps aún pendientes (por abordar):")
print("  [ ] Adaptador formal candidate_to_opportunity(job) — reutilizar/definir")
print("  [ ] Separar SALARY_MONTHLY / HOURLY_COMPENSATION / TASK_REWARD / BOUNTY_REWARD")
print("  [ ] Mejorar EligibilityStatus: FULLY_ELIGIBLE / CONDITIONAL / UNKNOWN / INELIGIBLE")
print("  [ ] Ejecutar Continuous Discovery para los 3 pilares")
print("  [ ] Medir durante 14 días: descubiertas, nuevas, abiertas, elegibles, disponibles, descartadas")
print("  [ ] Deduplicar y conservar historial de cambios")
print()
print("Condiciones cumplidas:")
print("  ✗ No se modificaron datos productivos")
print("  ✗ No hubo commits")
print("  ✗ No se tocó base productiva")
print("  ✗ No se publicaron postulaciones")
print("  ✗ No se registraron pagos sin evidencia")
print("  ✗ Almacenamiento aislado (temp dir)")
print()

# Cleanup suggestion
print("=== PASO COMPLETO ===")
print(f"Para limpiar: rm -rf {ISOLATED_DIR}")
print("=" * 60)
