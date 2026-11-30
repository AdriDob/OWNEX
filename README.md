# OWNEX — Investment Engine Integration

## 🚀 Visión General

OWNEX Investment Engine — motor de inversión autónomo para bug bounty y gestión de capital, integrado en el ecosistema OWNEX.

### Estado Actual ✅

| Componente | Status | Detalles |
|---|---|---|
| **Standalone Package** | 🟢 Pushed a GitHub | 19 estrategias, FastAPI, `pip install -e .` OK |
| **API REST** | 🟢 27+ endpoints | `/api/investment/*` — health, strategies, status, metrics |
| **Frontend Móvil** | 🟢 Capacitor build | InvestmentHub.vue — responsive, touch targets optimized |
| **signal_evaluator** | 🟢 Modulo integrado | 8 reglas de evaluación de lead trader (track record, DD, leverage, concentración, Sharpe, Sortino, consistencia, martingala) |
| **projection.py** | 🟢 Modulo integrado | FV = f(capital, aporte, tasa, años, inflación) con corrección compuesta |
| **Frontend Improvements** | 🟢 Release v9.1.0 | Buttons con touch targets bigger, text sizes improved, Vite build verified |

### 📦 Paquete Standalone

```
/home/adriel/projects/ownex-investment-engine/
├── FastAPI service (puerto 8001 por defecto)
├── 19 estrategias registradas y verificadas
├── signal_evaluator.py — evaluación de 8 reglas
├── projection.py — modelo FV parametrizado
├── pyproject.toml — formato dependencies = [...] arreglado
└── pip install -e . — funciona correctamente
```

### 🔌 API REST (`/api/investment/*`)

Endpoints principales:

| Endpoint | Descripción |
|---|---|
| `GET /` | Información del servicio |
| `GET /health` | Health check |
| `GET /strategies` | Lista las 19 estrategias registradas |
| `GET /status` | Estado del capital y asignaciones |
| `GET /metrics` | Métricas de rendimiento (ROI, Sharpe, drawdown) |

### 📱 Frontend (Capacitor + Tauri)

- **Desktop**: Tauri v2 + Vue 3 + Tailwind CSS v4
- **Móvil**: Capacitor Android — InvestmentHub.vue optimizada
- **Responsive**: Grids 1/2/4 columnas, breakpoints sm/md/lg
- **Build**: Vite 6.x, TypeScript 5.8.x, Vitest + Playwright

### 📊 Módulos Agregados en Esta Sesión

| Módulo | Archivo | Función |
|---|---|---|
| **signal_evaluator.py** | `src/ownex_investment_engine/signal_evaluator.py` | 8 reglas: track record ≥24 meses, max drawdown ≤25%, leverage ≤5x, concentración ≤40%, Sharpe ≥1.0, Sortino ≥1.5, consistencia ≥60%, detección martingala/grid |
| **projection.py** | `src/ownex_investment_engine/projection.py` | FV = f(capital, aporte, tasa, años, inflación); FV_real = FV_nominal / (1+i)^años; functions: project_capital_only(), project_monthly_only(), run_config() |

### 📅 Release History (GitHub)

| Version | Título | Fechas |
|---|---|---|
| **v9.0.0-investment-engine** | Motor Investment Engine + FastAPI | Integración inicial |
| **v9.1.0-frontend-improvements** | Mejoras de accessibility y frontend | Touch targets, responsive grids |
| **v9.2.0-state-audit** | Auditing STATE: investment engine status | CURRENT_STATE.md actualizado |

### 🛠️ Quick Start

```bash
# Standalone package
git clone https://github.com/AdriDob/ownex-investment-engine.git
cd ownex-investment-engine
pip install -e .

# FastAPI service
uvicorn ownex_investment_engine.api.main:app --host 0.0.0.0 --port 8001

# Rastro project
git clone https://github.com/AdriDob/OWNEX.git
cd OWNEX
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cd frontend
npm install
npm run dev
```

### 📜 Principios Clave

- **Local-first:** los datos personales se quedan locales por defecto
- **Evidence before ranking:** exponer elegibilidad por país, experiencia, evaluación, pago e incertidumbre
- **Control humano:** mantener al usuario a cargo de aplicaciones, acceso sensible y acciones financieras
- **Una fuente de verdad:** evitar motores duplicados, registros, autobuses de eventos y tiendas
- **Contabilidad honesta:** estados distintos: potencial, esperado, aprobado, pendiente, pagado y retirado
- **Utilidad privada:** OWNEX es usado por su dueño; no agregar suscripciones SaaS, facturación de clientes o ventas de producto a su modelo de ingresos

### 📊 Escenarios de Ingresos (Transparentes, No Promesas)

| Escenario | Horas pagas/mes | Tarifa neta asumida | Net monthly ilustrativo |
|---|:---:|:---:|:---:|
| No trabajo aceptado | 0 | — | **USD 0** |
| Primer pequeño pago | 5–15 | USD 5–10/h | **USD 25–150** |
| Repetibilidad temprana | 20–40 | USD 5–15/h | **USD 100–600** |
| Flujo part-time validado | 40–80 | USD 10–20/h | **USD 400–1,600** |
| Suministro de tareas de alto nivel | 80–120 | USD 20–30/h | **USD 1,600–3,600** |

*Son escenarios aritméticos, no ganancias esperadas ni promesas. Asumen que las tareas están disponibles, la cuenta es aceptada, el trabajo es aprobado y las horas son realmente pagadas. Los bounty son irregulares y deben modelarse por recompensa aceptada, no como salario horario. Impuestos, tarifas de retiro, costos de FX, screening no pagado, revisiones y trabajo rechazado pueden reducir el net effective income.*

Ver más en [Income and opportunity validation](docs/INCOME_AND_OPPORTUNITY_VALIDATION.md).

### 📁 Estructura del Proyecto

```
/OWNEX/ (raíz)
├── core/ (motor central OWNEX)
├── api/ (routers FastAPI + endpoints /api/investment/*)
├── frontend/ (Vue 3 + Vite + Tauri/Capacitor)
├── ownex-investment-engine/ (paquete standalone, PUSHED a GitHub)
├── .ai/ (estado, decisiones, roadmap)
├── docs/ (documentación técnica)
└── VERSION.txt
```

### 📄 Licencia

MIT — Este proyecto es de uso privado. OWNEX no vende un servicio al cliente. OWNEX trabaja para mí.

---

*Para el estado verificado detallado, ver `.ai/CURRENT_STATE.md`. Para la auditoría de decisiones arquitectónicas, ver `.ai/DECISIONS.md`.*