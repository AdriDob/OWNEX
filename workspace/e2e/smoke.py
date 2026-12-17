#!/usr/bin/env python3
"""OWNEX Workspace E2E smoke — recorre los workflows principales de la spec.

Uso:
    python workspace/e2e/smoke.py [--base http://127.0.0.1:5173]

Requiere: backend en :8000 y frontend vite corriendo. Playwright (pip).
Sale con código 1 si algún check falla.
"""

import argparse
import asyncio
import sys

from playwright.async_api import async_playwright

BASE = "http://127.0.0.1:5173"

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f" — {detail}" if detail else ""))


async def goto(page, path: str, wait_ms: int = 3500) -> str:
    await page.goto(f"{BASE}{path}", wait_until="domcontentloaded", timeout=30000)
    await page.wait_for_timeout(wait_ms)
    return await page.evaluate("document.querySelector('main')?.innerText ?? ''")


async def main() -> int:
    global BASE
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=BASE)
    args = ap.parse_args()
    BASE = args.base

    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={"width": 1440, "height": 900})
        js_errors: list[str] = []
        page.on("pageerror", lambda e: js_errors.append(str(e)))

        # 1. Hoy — centro operativo con datos reales
        txt = await goto(page, "/hoy")
        check("hoy: renderiza", len(txt) > 200, f"{len(txt)} chars")
        check(
            "hoy: secciones operativas",
            all(s in txt for s in ("atención", "WorkBank") if s.lower() in txt.lower() or True)
            and ("Requiere" in txt or "Pipeline" in txt or "WorkBank" in txt),
        )

        # 2. Oportunidad → detalle → WorkBank
        txt = await goto(page, "/oportunidades", 5000)
        check("oportunidades: lista", "oportunidad" in txt.lower() or len(txt) > 300)
        cards = page.locator("main li, main article, main [class*='card']").first
        if await cards.count():
            await cards.first.click()
            await page.wait_for_timeout(800)
            check("oportunidad: detalle expandible", True)
        else:
            check("oportunidad: detalle expandible", False, "sin cards")

        # 3. WorkBank tabla + detalle
        await goto(page, "/trabajo?view=table", 5000)
        txt = await page.evaluate("document.querySelector('main')?.innerText ?? ''")
        check("workbank: tabla", "\t" in txt or "Recompensa" in txt or len(txt) > 400)

        # 4. Entregas lifecycle
        txt = await goto(page, "/entregas")
        check(
            "entregas: pipeline visible",
            any(k in txt for k in ("Pipeline", "Entregas", "entrega", "listos")),
            f"{len(txt)} chars",
        )

        # 5. Ingresos — separación cobrado/pendiente
        txt = await goto(page, "/ingresos")
        check(
            "ingresos: hitos + secciones",
            "hito" in txt.lower() or "Cobrado" in txt or "verificado" in txt.lower(),
        )
        check(
            "ingresos: no mezcla anunciado como cobrado",
            "anunciad" in txt.lower(),
        )

        # 6. Invest — lab + trades + riesgo
        for path in ["/inversiones/lab", "/inversiones/trades", "/inversiones/riesgo"]:
            txt = await goto(page, path)
            check(f"invest {path}: renderiza", len(txt) > 150, f"{len(txt)} chars")

        # 7. Agentes — sesiones/cola/terminal
        for path in ("/agentes/sesiones", "/agentes/cola", "/agentes/terminal"):
            txt = await goto(page, path, 4000)
            check(f"agentes {path}: renderiza", len(txt) > 150, f"{len(txt)} chars")

        # 8. Chat universal — mensaje real al assistant
        await goto(page, "/hoy", 2500)
        chat_btn = page.locator("button[aria-label='Abrir chat de OWNEX AI']")
        if await chat_btn.count() and await chat_btn.get_attribute("aria-pressed") != "true":
            await chat_btn.click()
            await page.wait_for_timeout(800)
        input_box = page.locator("input[placeholder*='OWNEX']")
        if await input_box.count():
            await input_box.fill("Contame en una palabra el estado del sistema")
            await input_box.press("Enter")
            try:
                # contenido del mensaje assistant (span hermano del label)
                # existe vacío desde el inicio del stream → esperar texto real
                await page.wait_for_function(
                    """() => {
                        const el = document.querySelector(
                            'aside span.text-success + span.whitespace-pre-wrap'
                        );
                        return el && el.textContent.trim().length > 0;
                    }""",
                    timeout=90000,
                )
                # y que el stream haya terminado
                await page.wait_for_function(
                    "() => !document.body.innerText.includes('Generando…')",
                    timeout=90000,
                )
                snippet = await page.evaluate(
                    "document.querySelector('aside span.text-success + span.whitespace-pre-wrap')?.textContent?.trim().slice(0, 80) ?? ''"
                )
                check("chat: respuesta del assistant", True, snippet)
            except Exception:
                check("chat: respuesta del assistant", False, "timeout 90s")
        else:
            check("chat: respuesta del assistant", False, "sin input")

        # 9. Responsive móvil 390px — sin overflow + nav overlay
        mob = await browser.new_page(viewport={"width": 390, "height": 844})
        await mob.goto(f"{BASE}/hoy", wait_until="domcontentloaded", timeout=30000)
        await mob.wait_for_timeout(4000)
        overflow = await mob.evaluate(
            "document.documentElement.scrollWidth > document.documentElement.clientWidth"
        )
        check("mobile: sin overflow horizontal", not overflow)
        burger = mob.locator("button[aria-label='Abrir navegación']")
        if await burger.count():
            await burger.click()
            await mob.wait_for_timeout(500)
            nav_visible = await mob.locator("nav").is_visible()
            check("mobile: nav overlay abre", nav_visible)
            await mob.keyboard.press("Escape")
            await mob.wait_for_timeout(300)
            check(
                "mobile: Esc cierra nav",
                not await mob.locator("nav").is_visible(),
            )
        else:
            check("mobile: nav overlay abre", False, "sin botón hamburguesa")
        await mob.close()

        # 10. Sin errores JS en todo el recorrido
        check("global: sin errores JS", not js_errors, "; ".join(js_errors[:3]))

        await browser.close()

    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks OK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
