#!/usr/bin/env python3
"""OWNEX Rastro health snapshot — real measurements only.

Covers the two things the system is judged on:
  1. AI runtime (OAR): registered providers, health, latency, budget spent.
  2. Income Engine: active source catalog size and banned-platform enforcement
     (owner rule: no Upwork, no Fiverr).

Every value written to ``health_monitor_report.json`` is read from the live
system; nothing is hardcoded to ``True``.
"""

import asyncio
import json
from datetime import datetime

from cores.ai.runtime import get_registry, initialize_oar
from cores.opportunity.sources_expansion import (
    EXCLUDED_SOURCE_PREFIXES,
    count_sources,
    get_all_sources,
)

REPORT_PATH = "health_monitor_report.json"


def _income_engine_snapshot() -> dict:
    """Catalog size plus a real check that banned platforms are absent."""
    sources = get_all_sources()
    banned = [s.name for s in sources if s.name.strip().lower().startswith(EXCLUDED_SOURCE_PREFIXES)]
    counts = count_sources()
    return {
        "sources_active": len(sources),
        "sources_capped": counts["capped"],
        "sources_cap": counts["cap"],
        "banned_prefixes": list(EXCLUDED_SOURCE_PREFIXES),
        "banned_found": banned,
        "banned_rule_ok": not banned,
    }


async def health_monitor() -> dict:
    print(f"=== Health Check OWNEX Rastro - {datetime.now().isoformat()} ===\n")

    oar = await initialize_oar()
    doctor = oar.doctor()
    print(f"[OAR] initialized: {oar._initialized}")

    providers = get_registry().list_providers()
    print(f"[OAR] proveedores registrados: {len(providers)}\n")

    results = []
    healthy_count = 0
    for p in providers:
        status = str(p.get("health", "unknown"))
        if status == "healthy":
            healthy_count += 1
        results.append({"provider": p.get("provider_id", "?"), "status": status, "latency_ms": p.get("latency_ms", 0)})
        marker = "OK " if status == "healthy" else "!! "
        print(f"  {marker}{p.get('provider_id', '?'):<14} {status:<10} {p.get('latency_ms', 0):.1f} ms")

    budget = doctor.get("cost_budget", {}) or {}
    total_cost = float(budget.get("total_cost_usd") or 0.0)
    budget_exceeded = bool(budget.get("budget_exceeded"))
    zero_cost_ok = total_cost == 0.0 and not budget_exceeded

    print(f"\n[OAR] healthy: {healthy_count}/{len(providers)}")
    print(f"[OAR] daily budget: ${budget.get('daily_budget_usd')} | spent today: ${budget.get('daily_spent_usd', 0.0)}")
    print(f"[OAR] total cost acumulado: ${total_cost} | budget_exceeded: {budget_exceeded}")

    income = _income_engine_snapshot()
    print(f"\n[Income] fuentes activas: {income['sources_active']} (cap {income['sources_cap']})")
    print(f"[Income] plataformas prohibidas {income['banned_prefixes']}: {'AUSENTES OK' if income['banned_rule_ok'] else income['banned_found']}")

    system_status = "OPERATIVO" if healthy_count == len(providers) and income["banned_rule_ok"] else "ATENCION"
    print(f"\n[Sistema] {system_status} | zero-cost: {zero_cost_ok}")

    report = {
        "timestamp": datetime.now().isoformat(),
        "providers_total": len(providers),
        "providers_healthy": healthy_count,
        "health_percentage": (healthy_count / len(providers) * 100) if providers else 0.0,
        "daily_budget_usd": budget.get("daily_budget_usd"),
        "daily_spent_usd": budget.get("daily_spent_usd", 0.0),
        "total_cost_usd": total_cost,
        "budget_exceeded": budget_exceeded,
        "zero_cost_ok": zero_cost_ok,
        "income_engine": income,
        "system_status": system_status,
        "results": results,
    }

    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    print(f"\n[Reporte] {REPORT_PATH}\n=== Health Check COMPLETADO ===\n")
    return report


if __name__ == "__main__":
    asyncio.run(health_monitor())
