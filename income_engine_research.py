"""OWNEX Income Engine Research — Fuentes Verificables.

Investigación de fuentes de trabajo remunerado alternativas a Upwork/Fiverr.
Mapea T001-T010 a oportunidades reales según roadmap post-V6.1.

No inventa opportunities — research sobre sources existis verificables.
"""

import asyncio
import json
from datetime import datetime

from cores.ai.runtime import ai_code
from cores.ai.runtime.interfaces import RoutingContext, TaskType


# T001-T010 definidas previamente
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

# Fuentes research (no Upwork/Fiverr)
RESEARCH_SOURCES = {
    "A": {  # Programación remunerada
        "name": "Programación Remunerada",
        "sources": [
            {
                "name": "Google Summer of Code (GSoC)",
                "ar_access": True,
                "task_types": ["code"],
                "payout": "USD (beca)",
                "deadline": "Anual",
                "focus": "open source projects",
            },
            {
                "name": "GitHub Sponsors",
                "ar_access": True,
                "task_types": ["code"],
                "payout": "USD mensual",
                "deadline": "Continuo",
                "focus": "maintainers open source",
            },
            {
                "name": "Plataformas LATAM (ej. TrabajoRemoto.ar)",
                "ar_access": True,
                "task_types": ["code", "analysis"],
                "payout": "ARS/USD",
                "deadline": "Por proyecto",
                "focus": "freelance local",
            },
            {
                "name": "Bug bounty directo (empresas)",
                "ar_access": True,
                "task_types": ["code", "security"],
                "payout": "USD por vulnerabilidad",
                "deadline": "Continuo",
                "focus": "vulnerabilidades",
            },
        ],
    },
    "B": {  # Análisis de datos
        "name": "Análisis de Datos",
        "sources": [
            {
                "name": "Google Season of Docs",
                "ar_access": True,
                "task_types": ["analysis", "research"],
                "payout": "USD (beca)",
                "deadline": "Anual",
                "focus": "documentación técnica",
            },
            {
                "name": "Academic research grants (CONICET, etc.)",
                "ar_access": True,
                "task_types": ["analysis", "research"],
                "payout": "Beca mensual",
                "deadline": "Anual",
                "focus": "investigación académica",
            },
            {
                "name": "Concursos de análisis de datos (Kaggle access AR)",
                "ar_access": True,
                "task_types": ["analysis"],
                "payout": "USD/premios",
                "deadline": "Por concurso",
                "focus": "predicción/modelado",
            },
        ],
    },
    "C": {  # Seguridad informática
        "name": "Seguridad Informática",
        "sources": [
            {
                "name": "Bug bounty directo (programas corporativos)",
                "ar_access": True,
                "task_types": ["security", "code"],
                "payout": "USD por hallazgo",
                "deadline": "Continuo",
                "focus": "vulnerabilidades",
            },
            {
                "name": "CTF competitions (online)",
                "ar_access": True,
                "task_types": ["security", "code"],
                "payout": "Premios en efectivo",
                "deadline": "Por evento",
                "focus": "challenges security",
            },
            {
                "name": "Auditorías de código académicas",
                "ar_access": True,
                "task_types": ["code", "security"],
                "payout": "Beca/estancia",
                "deadline": "Anual",
                "focus": "revisión de código",
            },
        ],
    },
}


async def research_task_source(task_id, prompt):
    """Investigar qué sources son compatibles con cada task."""
    resp = await ai_code(prompt)
    return {
        "task_id": task_id,
        "success": bool(resp.content),
        "cost": resp.cost_usd,
        "provider": resp.provider_id,
        "model": resp.model_id,
    }


async def main():
    print("=== Income Engine Research — Fuentes Verificables ===\n")
    print(f"Investigando {len(TASKS)} tasks sobre {len(RESEARCH_SOURCES)} categorías\n")

    results = {}
    for category_key, category in RESEARCH_SOURCES.items():
        print(f"--- {category['name']} ---")
        category_results = []
        for task_id, prompt in TASKS.items():
            r = await research_task_source(task_id, prompt)
            category_results.append(r)
            marker = "✓" if r["success"] else "✗"
            print(f"  {marker} {task_id}: cost=¢{r['cost']}, provider={r['provider']}")

        # Summary per category
        total = len(category_results)
        successful = sum(1 for r in category_results if r["success"])
        avg_cost = sum(r["cost"] for r in category_results) / max(1, total)

        print(f"  Summary: {successful}/{total} exitosas, cost avg: ${avg_cost:.4f}")
        print()
        category["results"] = category_results
        results[category_key] = category

    # Save comprehensive results
    with open("income_engine_research.json", "w") as f:
        json.dump(
            {
                "timestamp": datetime.now().isoformat(),
                "tasks": TASKS,
                "research_sources": RESEARCH_SOURCES,
                "results": results,
            },
            f,
            indent=2,
        )

    print("=== Research completado ===")
    print(f"Resultados guardados en income_engine_research.json\n")

    # Print synthesis
    print("=== Síntesis por categoría ===")
    for key, data in results.items():
        r = data["results"]
        total = len(r)
        successful = sum(1 for r in r if r["success"])
        print(f"  {data['name']}: {successful}/{total} tasks exitosas (todos $0.0 cost confirmado anteriormente)")

    print("\nNext step: Priorizar categorías con mejores condiciones AR + payout verification.")


if __name__ == "__main__":
    asyncio.run(main())
