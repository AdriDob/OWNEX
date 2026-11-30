#!/usr/bin/env python3
import asyncio

from cores.ai.runtime import ai_code, initialize_oar
from cores.ai.runtime.interfaces import RoutingContext, TaskType


async def test_harness():
    # 1. Inicializar OAR (includes DeepSeek Harness adapter)
    print("[1/4] Inicializando OAR con DeepSeek Harness adapter...")
    oar = await initialize_oar()
    print("   OAR initialized:", oar._initialized)

    # 2. List providers
    from cores.ai.runtime import get_registry

    registry = get_registry()
    providers = registry.list_providers()
    print("   Proveedores registrados:", len(providers))

    # Check if deepseek_harness is in the list
    harness_found = False
    for p in providers:
        pid = p.get("provider_id", "") if isinstance(p, dict) else str(p)
        if "harness" in pid.lower() or "deepseek" in pid.lower():
            harness_found = True
            print("   Provider harness encontrado:", pid)

    if not harness_found:
        print('   No se encontro provider "deepseek_harness" en la lista')

    # 2. Ejecutar task por router
    print("[2/4] Ejecutando task por router...")
    ctx = RoutingContext(
        task_type=TaskType.CODE,
        messages=[{"role": "user", "content": "Write a Python function to check if a number is even."}],
        preferred_providers=[],
        excluded_providers=[],
        privacy_required=False,
        speed_critical=False,
        max_cost_usd=0.0,
        max_latency_ms=None,
        context_size_estimate=10,
    )

    decision = await oar._router.route(ctx)
    print("   Router selecciono:", decision.provider_id, "/", decision.model_id)
    print("   Confidence:", decision.confidence)
    print("   Fallbacks disponibles:", len(decision.fallback_chain))

    # Ejecutar la task
    resp = await ai_code(ctx.messages[0]["content"])
    print("   Task ejecutada:", bool(resp.content))
    print("   Costo: $", resp.cost_usd)
    print("   Latencia:", resp.latency_ms, "ms")
    print("   Zero-cost verified:", resp.cost_usd == 0.0)

    # 3. Health check
    print("[3/4] Verificando health...")
    try:
        health = oar._health.get_health("deepseek_harness")
        if health:
            print("   Health deepseek_harness:", health.status, "- latency:", health.latency_ms, "ms")
        else:
            print("   Health no disponible para deepseek_harness")
    except Exception as e:
        print("   Error getting harness health:", e)

    # 4. Resumen
    print("[4/4] Resumen test DeepSeek Harness:")
    print("   - Provider seleccionado por router:", decision.provider_id)
    print("   - Costo: $", resp.cost_usd, "(zero-cost:", resp.cost_usd == 0.0, ")")
    print("   - Task success:", bool(resp.content))
    print("   - Harness adapter integrado:", "OK" if harness_found else "NO VISIBLE")

    print("\n=== DeepSeek Harness Test COMPLETADO ===")


asyncio.run(test_harness())
