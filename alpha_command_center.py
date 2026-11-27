"""OWNEX Alpha — Command Center mínima.

Propósito: demostrar que el sistema es usable.
- Ver estado del motor IA
- Ejecutar una task por el router
- Ver resultados con costo $0.0 verificado

No es un "dashboard". Es un script de verificación operativa.
"""

import asyncio
import json
from datetime import datetime

from cores.ai.runtime import initialize_oar, ai_code
from cores.ai.runtime.interfaces import RoutingContext, TaskType


async def main():
    print("=== OWNEX Alpha — Command Center ===\n")

    # 1. Inicializar motor
    print("[1/4] Inicializando OAR...")
    oar = await initialize_oar()
    print(f"   ✓ OAR initialized: {oar._initialized}")

    # 2. Estado del motor
    print("\n[2/4] Estado del motor...")
    from cores.ai.runtime import get_registry

    registry = get_registry()
    providers = registry.list_providers()
    print(f"   ✓ Provedores registrados: {len(providers)}")
    healthy = sum(1 for p in providers if p.get("health") == "healthy")
    print(f"   ✓ Health: {healthy}/{len(providers)} healthy")

    # 3. Ejecutar task por el router
    print("\n[3/4] Ejecutando task por router...")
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
    print(f"   ✓ Router seleccionó: {decision.provider_id} / {decision.model_id}")
    print(f"   ✓ Confidence: {decision.confidence:.2f}")
    print(f"   ✓ Fallbacks disponibles: {len(decision.fallback_chain)}")

    # Ejecutar la task
    resp = await ai_code(ctx.messages[0]["content"])
    print(f"   ✓ Task ejecutada exitosamente: {bool(resp.content)}")
    print(f"   ✓ Costo: ${resp.cost_usd}")
    print(f"   ✡ Latencia: {resp.latency_ms:.0f}ms")

    # 4. Resumen verificado
    print("\n[4/4] Resumen verificado...")
    print(f"   • Motor IA: operativo ({len(providers)} providers)")
    print(f"   • Modo zero-cost: {'✓ VERIFICADO' if resp.cost_usd == 0.0 else '✗ VIOLACIÓN'}")
    print(f"   • Task success: {'✓' if resp.content else '✗'}")
    print(f"   • Provider: {resp.provider_id}")
    print(f"   • Modelo: {resp.model_id}")

    print("\n=== Command Center completado ===")


if __name__ == "__main__":
    asyncio.run(main())
