#!/usr/bin/env python3
"""Web dashboard for OWNEX bounty/work tracking.

Reads .ai/PROGRESS_TRACKING_BOUNTY.md and provides daily/weekly/monthly
summaries of work sessions, hours, and rewards.

Usage:
    python3 scripts/web_dashboard.py
    Then visit http://localhost:8000
"""

import os
import re
from datetime import datetime, timedelta
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

TRACKING_FILE = ".ai/PROGRESS_TRACKING_BOUNTY.md"
BASE_DIR = os.path.dirname(os.path.abspath(TRACKING_FILE))

app = FastAPI(title="OWNEX Bounty Work Dashboard")


def parse_sessions(content: str):
    """Parse session entries from the tracking file."""
    sessions = []
    # Find all ## Sesión: ... --- blocks
    pattern = r"## Sesión: (.*?)\n(.*?)\n---"
    for match in re.finditer(pattern, content, re.DOTALL):
        title = match.group(1).strip()
        body = match.group(2).strip()
        sessions.append({"title": title, "body": body})
    return sessions


def parse_session_body(body: str):
    """Extract key-value fields from a session body."""
    fields = {}
    for line in body.split("\n"):
        line = line.strip()
        if ":" in line:
            key, _, value = line.partition(":")
            fields[key.strip()] = value.strip()
    return fields


def compute_stats(sessions):
    """Compute daily/weekly/monthly statistics."""
    now = datetime.now()
    total_sessions = len(sessions)
    total_hours = 0
    daily_hours = {}  # date -> hours
    weekly_hours = {}  # iso week -> hours
    monthly_hours = {}  # year-month -> hours
    total_reward_usd = 0.0
    platform_counts = {}

    for session in sessions:
        fields = parse_session_body(session["body"])

        # Hours
        hours_str = fields.get("Horas invertidas", "0")
        try:
            hours = float(hours_str)
        except ValueError:
            hours = 0
        total_hours += hours

        # Date tracking
        date_str = fields.get("Fecha inicio", "")
        if date_str:
            try:
                # Parse "YYYY-MM-DD HH:MM" or just "YYYY-MM-DD"
                date_part = date_str.split()[0]
                session_date = datetime.strptime(date_part, "%Y-%m-%d")
                date_key = session_date.strftime("%Y-%m-%d")
                daily_hours[date_key] = daily_hours.get(date_key, 0) + hours

                # Weekly
                week_key = session_date.isocalendar()[:2]  # (year, week)
                weekly_hours[week_key] = weekly_hours.get(week_key, 0) + hours

                # Monthly
                monthly_key = session_date.strftime("%Y-%m")
                monthly_hours[monthly_key] = monthly_hours.get(monthly_key, 0) + hours
            except ValueError:
                pass

        # Reward
        reward_str = fields.get("Premio", "")
        if reward_str and "$" in reward_str:
            try:
                usd_match = re.search(r"\$(\d+(?:\.\d+)?)", reward_str)
                if usd_match:
                    total_reward_usd += float(usd_match.group(1))
            except ValueError:
                pass

        # Platform
        platform = fields.get("Plataforma", "Desconocido")
        platform_counts[platform] = platform_counts.get(platform, 0) + 1

    # Compute time ranges
    last_week = now - timedelta(days=7)
    last_month = now - timedelta(days=30)

    weekly_total = sum(h for (wy, ww), h in weekly_hours.items() if datetime.now().isocalendar()[:2] == wy)

    monthly_total = sum(h for (ym,), h in monthly_hours.items() if now.strftime("%Y-%m") == ym)

    return {
        "total_sessions": total_sessions,
        "total_hours": total_hours,
        "daily_hours": dict(sorted(daily_hours.items())),
        "weekly_hours": weekly_hours,
        "monthly_hours": monthly_hours,
        "total_reward_usd": total_reward_usd,
        "platform_counts": platform_counts,
        "weekly_total": weekly_total,
        "monthly_total": monthly_total,
        "last_week": last_week,
        "last_month": last_month,
    }


@app.get("/", response_class=HTMLResponse)
async def dashboard():
    """Main dashboard page."""
    try:
        with open(TRACKING_FILE, "r", encoding="utf-8") as f:
            content = f.read()
    except FileNotFoundError:
        content = "**No tracking file found.** Create `.ai/PROGRESS_TRACKING_BOUNTY.md` first."

    sessions = parse_sessions(content)
    stats = compute_stats(sessions)

    html = f"""
    <!DOCTYPE html>
    <html lang="es">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>OWNEX Bounty Work Dashboard</title>
        <style>
            body {{ font-family: system-ui, sans-serif; margin: 2rem; background: #0a0a0a; color: #e0e0e0; }}
            .container {{ max-width: 900px; margin: 0 auto; }}
            h1 {{ color: #10b981; border-bottom: 1px solid #333; padding-bottom: 1rem; }}
            .stats {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 1rem; margin: 2rem 0; }}
            .stat-card {{ 
                background: #1a1a1a; 
                padding: 1.5rem; 
                border-radius: 8px; 
                border: 1px solid #333;
            }}
            .stat-number {{ font-size: 2rem; font-weight: bold; color: #10b981; }}
            .stat-label {{ color: #888; margin-top: 0.5rem; }}
            .section {{ margin: 2rem 0; }}
            h2 {{ color: #f59e0b; margin-top: 0; }}
            pre {{ 
                background: #1a1a1a; 
                padding: 1rem; 
                border-radius: 6px; 
                overflow-x: auto;
                border: 1px solid #333;
            }}
            .summary {{ 
                background: #1a1a1a; 
                padding: 1rem; 
                border-radius: 6px; 
                margin: 1rem 0;
                border: 1px solid #333;
            }}
            .good {{ color: #22c55e; }}
            .moderate {{ color: #f59e0b; }}
            .poor {{ color: #ef4444; }}
        </style>
    </head>
    <body>
        <div class="container">
            <h1>OWNEX Bounty Work Dashboard</h1>
            
            <div class="stats">
                <div class="stat-card">
                    <div class="stat-number">{stats["total_sessions"]}</div>
                    <div class="stat-label">Sesiones registradas</div>
                </div>
                <div class="stat-card">
                    <div class="stat-number">{stats["total_hours"]:.1f} h</div>
                    <div class="stat-label">Horas invertidas total</div>
                </div>
                <div class="stat-card">
                    <div class="stat-number">${stats["total_reward_usd"]:.2f}</div>
                    <div class="stat-label">Premio total USD</div>
                </div>
                <div class="stat-card">
                    <div class="stat-number">{len(stats["platform_counts"])} plataformas</div>
                    <div class="stat-label">Fuentes consultadas</div>
                </div>
            </div>
            
            <section class="section">
                <h2>📅 Horas por día (últimos 30 días)</h2>
                <pre>
{stats["daily_hours"] if stats["daily_hours"] else "Sin datos de horas por día"}</pre>
            </section>
            
            <section class="section">
                <h2>📊 Distribución semanal</h2>
                <pre>
{json.dumps(stats["weekly_hours"], indent=2, default=lambda o: str(o))}</pre>
            </section>
            
            <section class="section">
                <h2>📈 Distribución mensual</h2>
                <pre>
{json.dumps(stats["monthly_hours"], indent=2, default=lambda o: str(o))}</pre>
            </section>
            
            <section class="section">
                <h2>💰 Plataformas por frecuencia</h2>
                <pre>
{json.dumps(stats["platform_counts"], indent=2)}</pre>
            </section>
            
            <section class="section">
                <h2>📈 Ingresos efectivos/hora</h2>
                <p>Ingreso por hora calculado: <span class="{
        "good"
        if stats["total_hours"] > 0 and stats["total_reward_usd"] / stats["total_hours"] >= 20
        else "moderate"
        if stats["total_hours"] > 0 and stats["total_reward_usd"] / stats["total_hours"] >= 5
        else "poor"
    }">{stats["total_reward_usd"] / stats["total_hours"] if stats["total_hours"] > 0 else 0:.2f} USD/hr</span></p>
            </section>
        </div>
    </body>
    </html>
    """
    return html


@app.get("/api/stats")
async def api_stats():
    """API endpoint for stats data."""
    try:
        with open(TRACKING_FILE, "r", encoding="utf-8") as f:
            content = f.read()
    except FileNotFoundError:
        return {"error": "Tracking file not found"}

    sessions = parse_sessions(content)
    stats = compute_stats(sessions)
    return stats


if __name__ == "__main__":
    print("=" * 60)
    print("OWNEX Bounty Work Dashboard")
    print("=" * 60)
    print(f"Reading tracking from: {TRACKING_FILE}")
    print()

    # Quick check
    if os.path.exists(TRACKING_FILE):
        with open(TRACKING_FILE, "r", encoding="utf-8") as f:
            content = f.read()
        sessions = parse_sessions(content)
        stats = compute_stats(sessions)
        print(f"Sesiones encontradas: {stats['total_sessions']}")
        print(f"Horas totales: {stats['total_hours']:.1f}")
        print(f"Premio total: ${stats['total_reward_usd']:.2f} USD")
        print(f"Plataformas: {stats['platform_counts']}")
        print()

    print("Iniciando servidor en: http://localhost:8000")
    print("Presiona Ctrl+C para detener")
    print("=" * 60)
    uvicorn.run(app, host="0.0.0.0", port=8000)
