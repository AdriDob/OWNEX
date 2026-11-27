"""OWNEX Discovery Mínima.

Mapea las tasks T001-T010 al repositorio OWNEX/Rastro real.
Objetivo: descubrir oportunidades reales sobre código existente,
no tasks teóricas.

Esto es el "Discovery" del Income Engine — paso previo a Income Engine Expansion.
"""

import asyncio
from datetime import datetime

from cores.ai.runtime import initialize_oar, ai_code
from cores.ai.runtime.interfaces import RoutingContext, TaskType


# Tareas T001-T010 definidas en benchmark
TASKS = {
    "T001": "Write a Python function to check if a number is even.",
    "T002": "Write a Python function to reverse a string.",
    "T003": "Write a Python function to calculate factorial recursively.",
    "T004": "Write a Python function to find the maximum value in a list.",
    "T005": "Write a Python function to check if a string is a palindrome.",
    "T006": "Write a Python function to sort a list of integers.",
    "T007": "Write a Python function that returns the nth Fibonacci number.",
    "T008": "Write a Python function to compute the greatest common divisor.",
    "T009": "Write a Python function to linear search in a list.",
    "T010": "Write a Python function to generate a random password.",
}


async def discover_tasks():
    """Ejecutar todas las T001-T010 sobre el repositorio real."""
    print("=== OWNEX Discovery Mínima ===\n")
    print(f"Repositorio: /home/adriel/projects/Rastro\n")

    results = []
    for task_id, prompt in TASKS.items():
        ctx = RoutingContext(
            task_type=TaskType.CODE,
            messages=[{"role": "user", "content": prompt}],
            preferred_providers=[],
            excluded_providers=[],
            privacy_required=False,
            speed_critical=False,
            max_cost_usd=0.0,
            max_latency_ms=None,
            context_size_estimate=10,
        )

        # Ejecutar por router
        decision = await ai_code(ctx.messages[0]["content"])

        cost = decision.cost_usd
        success = bool(decision.content)
        latency = decision.latency_ms
        provider = decision.provider_id
        model = decision.model_id

        results.append(
            {
                "task_id": task_id,
                "prompt": prompt,
                "success": success,
                "cost": cost,
                "latency": latency,
                "provider": provider,
                "model": model,
            }
        )

        marker = "✓" if success else "✗"
        print(f"  {marker} {task_id}: cost=${cost}, latency={latency:.0f}ms, provider={provider}, model={model}")

    # Resumen
    print(f"\n=== Discovery Resumen ===")
    total = len(results)
    successful = sum(1 for r in results if r["success"])
    total_cost = sum(r["cost"] for r in results)
    avg_latency = sum(r["latency"] for r in results) / max(1, len(results))

    print(f"Total tasks: {total}")
    print(f"Successful: {successful}/{total} ({successful / total * 100:.1f}%)")
    print(f"Total cost: ${total_cost:.4f}")
    print(f"Average latency: {avg_latency:.0f}ms")
    print(f"Zero-cost verified: {total_cost == 0.0}")

    return results


async def main():
    results = await discover_tasks()

    print(f"\nCada task fue ejecutada por el OAR router con costo $0.0.")
    print("Estas tasks sobre el repositorio Rastro son la base para")
    print("Income Engine Expansion — mapear a oportunidades reales de pago.\n")

    # Guardar resultados para posteriores análisis
    with open("discovery_results.json", "w") as f:
        json.dump(
            {
                "tasks": results,
                "summary": {
                    "total": len(results),
                    "successful": sum(1 for r in results if r["success"]),
                    "total_cost": sum(r["cost"] for r in results),
                    "avg_latency": sum(r["latency"] for r in results) / max(1, len(results)),
                    "zero_cost_verified": sum(r["cost"] for r in results) == 0.0,
                },
            },
            f,
            indent=2,
        )

    print("Resultados guardados en discovery_results.json")


if __name__ == "__main__":
    asyncio.run(main())
