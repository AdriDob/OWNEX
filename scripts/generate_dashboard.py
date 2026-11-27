#!/usr/bin/env python3
"""Generate dashboard HTML report from bounty tracking data."""

import os
import re
import json
from datetime import datetime


TRACKING_FILE = ".ai/PROGRESS_TRACKING_BOUNTY.md"
HTML_OUTPUT = ".ai/dashboard_report.html"


def parse_sessions(content):
    """Parse session entries from the tracking file."""
    sessions = []
    # Format 1: ## Desarrollo: Title - YYYY-MM-DD HH:MM
    format1 = r"## Desarrollo: (.*?)\n(.*?)\n---"
    for match in re.finditer(format1, content, re.DOTALL):
        title = match.group(1).strip()
        body = match.group(2).strip()
        sessions.append({"title": title, "body": body})

    # Format 2: ## Sesion: Title - {YYYY-MM-DD}
    format2 = r"## Sesion: (.*?)\n(.*?)\n---"
    for match in re.finditer(format2, content, re.DOTALL):
        title = match.group(1).strip()
        body = match.group(2).strip()
        # Avoid duplicating if already added
        if not any(s["title"] == title for s in sessions):
            sessions.append({"title": title, "body": body})

    return sessions


def parse_session_body(body):
    """Extract key-value fields from a session body.

    Supports formats:
    1. key: value
    2. **campo:** valor (markdown bold) - converted to format 1 internally
    """
    # Convert **campo:** valor to key: value format
    converted = re.sub(r"\*\*(.*?):\*\*", r"\1:", body)

    fields = {}
    for line in converted.split("\n"):
        line = line.strip()
        if not line:
            continue
        if ":" in line:
            key, _, value = line.partition(":")
            fields[key.strip()] = value.strip()
    return fields


def compute_stats(sessions):
    """Compute statistics from sessions."""
    now = datetime.now()
    total_sessions = len(sessions)
    total_hours = 0
    daily_hours = {}
    weekly_hours = {}
    monthly_hours = {}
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
                date_part = date_str.split()[0]
                session_date = datetime.strptime(date_part, "%Y-%m-%d")
                date_key = session_date.strftime("%Y-%m-%d")
                daily_hours[date_key] = daily_hours.get(date_key, 0) + hours

                week_key = session_date.isocalendar()[:2]
                weekly_hours[week_key] = weekly_hours.get(week_key, 0) + hours

                monthly_key = session_date.strftime("%Y-%m")
                monthly_hours[monthly_key] = monthly_hours.get(monthly_key, 0) + hours
            except ValueError:
                pass

        # Reward
        reward_str = fields.get("Premio", "")
        if reward_str and "$" in reward_str:
            try:
                # Extract dollar amount from strings like "$100 USDC" or "$50"
                m = re.search(r"^\$\d+", reward_str)
                if m:
                    num_str = m.group(0)[1:]  # Strip the "$"
                    total_reward_usd += float(num_str)
            except (ValueError, IndexError):
                pass

        # Platform
        platform = fields.get("Plataforma", "Desconocido")
        platform_counts[platform] = platform_counts.get(platform, 0) + 1

    return {
        "total_sessions": total_sessions,
        "total_hours": total_hours,
        "daily_hours": dict(sorted(daily_hours.items())),
        "weekly_hours": weekly_hours,
        "monthly_hours": monthly_hours,
        "total_reward_usd": total_reward_usd,
        "platform_counts": platform_counts,
    }


def generate_html(stats):
    """Generate the HTML report string."""
    now = datetime.now()

    # Daily hours list
    daily_items = []
    for date, hours in sorted(stats["daily_hours"].items()):
        daily_items.append(f"  <li>{date}: {hours:.1f} h</li>")
    daily_html = "<ul>" + "\n".join(daily_items) + "</ul>" if daily_items else "  <li>Sin datos</li>"

    # Weekly summary
    weekly_items = []
    for (wy, ww), h in stats["weekly_hours"].items():
        weekly_items.append(f"  <li>Week {wy}: {h:.1f} h</li>")
    weekly_html = "<ul>" + "\n".join(weekly_items) + "</ul>" if weekly_items else "  <li>Sin datos</li>"

    # Monthly summary
    monthly_items = []
    for ym, h in stats["monthly_hours"].items():
        monthly_items.append(f"  <li>{ym}: {h:.1f} h</li>")
    monthly_html = "<ul>" + "\n".join(monthly_items) + "</ul>" if monthly_items else "  <li>Sin datos</li>"

    # Platform list
    platform_items = []
    for platform, count in sorted(stats["platform_counts"].items(), key=lambda x: -x[1]):
        platform_items.append(f"  <li>{platform}: {count} sesiones</li>")
    platform_html = "<ul>" + "\n".join(platform_items) + "</ul>" if platform_items else "  <li>N/A</li>"

    html = f"""<!DOCTYPE html>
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
        ul {{ margin: 0; padding-left: 1.5rem; }}
        li {{ margin: 0.25rem 0; }}
        .total {{ color: #22c55e; }}
        .subtitle {{ color: #666; font-size: 0.9rem; }}
    </style>
</head>
<body>
    <div class="container">
        <h1>OWNEX Bounty Work Dashboard</h1>
        <p class="subtitle">Reporte generado: {now.strftime("%Y-%m-%d %H:%M")}</p>

        <div class="stats">
            <div class="stat-card">
                <div class="stat-number">{stats["total_sessions"]}</div>
                <div class="stat-label">Sesiones registradas</div>
            </div>
            <div class="stat-card">
                <div class="stat-number">{stats["total_hours"]:.1f} h</div>
                <div class="stat-label">Horas invertidas</div>
            </div>
            <div class="stat-card">
                <div class="stat-number">${stats["total_reward_usd"]:.2f}</div>
                <div class="stat-label">Premio total USD</div>
            </div>
            <div class="stat-card">
                <div class="stat-number">{len(stats["platform_counts"])}</div>
                <div class="stat-label">Plataformas</div>
            </div>
        </div>

        <section class="section">
            <h2>Horas por día</h2>
            {daily_html}
        </section>

        <section class="section">
            <h2>Distribución semanal</h2>
            {weekly_html}
        </section>

        <section class="section">
            <h2>Distribución mensual</h2>
            {monthly_html}
        </section>

        <section class="section">
            <h2>Plataformas consultadas</h2>
            {platform_html}
        </section>

        <footer class="section" style="margin-top: 3rem; padding-top: 2rem; border-top: 1px solid #333;">
            <p>OWNEX Bounty Tracking Dashboard • Datos de .ai/PROGRESS_TRACKING_BOUNTY.md</p>
        </footer>
    </div>
</body>
</html>"""
    return html


def main():
    """Main entry point."""
    # Read tracking file
    if not os.path.exists(TRACKING_FILE):
        print(f"❌ Error: {TRACKING_FILE} no encontrado")
        print(f"   Ubicación esperada: {os.path.abspath(TRACKING_FILE)}")
        print("   Creá el archivo con sesiones de trabajo antes de generar el reporte.")
        return

    with open(TRACKING_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    if not content.strip():
        print("❌ Error: El archivo de seguimiento está vacío")
        return

    # Parse and compute
    sessions = parse_sessions(content)
    stats = compute_stats(sessions)

    # Generate HTML
    html = generate_html(stats)

    # Write output
    with open(HTML_OUTPUT, "w", encoding="utf-8") as f:
        f.write(html)

    print("✅ Reporte generado: .ai/dashboard_report.html")
    print()
    print("=" * 50)
    print("RESUMEN EJECUTIVO")
    print("=" * 50)
    print(f"Sesiones registradas: {stats['total_sessions']}")
    print(f"Horas invertidas: {stats['total_hours']:.1f} h")
    print(f"Premio total: ${stats['total_reward_usd']:.2f} USD")
    print(f"Plataformas consultadas: {len(stats['platform_counts'])}")
    print()
    print("Detalle de plataformas:")
    for platform, count in sorted(stats["platform_counts"].items(), key=lambda x: -x[1]):
        print(f"  - {platform}: {count} sesiones")
    print()
    print("Horas por día (últimos registros):")
    for date, hours in sorted(stats["daily_hours"].items()):
        print(f"  - {date}: {hours:.1f} h")
    print()
    print("=" * 50)


if __name__ == "__main__":
    main()
