# OWNEX V6.1 — Architecture

## Principles (from .ai/AGENT_CHARTER.md)

1. **Single Source of Truth**: `.ai/` is the only authority for strategic decisions
2. **Minimum Intervention**: 30 lines > 500 — extend before rewriting
3. **80% Rule**: Reuse existing components before creating new ones
4. **Simplicity → Stability → Speed → Elegance**: Never the reverse
5. **No Regressions**: Ruff + pytest + typecheck + imports + compatibility always
6. **Roadmap Discipline**: Never start a phase while the previous one is unaccepted
7. **Auto-Integration**: New components must appear in: Documentation, Capability Registry, Health, Metrics, Event Bus, Knowledge Graph
8. **Consistency**: One name per concept — no User/Usuario/Client/Customer/Primary variations
9. **Naming Convention**: APIs, events, contracts, models, DTOs: same style throughout
10. **Delete Before Create**: Before creating a module: can existing evolve, split, or absorb it?

## System Overview

### Stack
- **Backend**: Python 3.11+, FastAPI, SQLAlchemy
- **Database**: SQLite (dev) / PostgreSQL (prod)
- **Build**: PyInstaller (desktop), Vite (frontend)
- **Tests**: pytest (backend), Vitest (frontend)
- **Linting**: Ruff (Python), Biome (frontend)
- **Type checking**: mypy (backend) strict mode

### Core Directories (SSOT Confirmed)
- `cores/` — Single Source of Truth (845 archivos confirmados)
- `core/` — Motor que se migrará gradualmente desde `cores/`
- `src-tauri/`: Bundle Tauri desktop (state: no compile actual sin fixes previos)
- `desktop/`: Aplicación desktop PySide6 nativa; Mission Control y vistas con datos

### Routers Mounted (API Main)
- `api/main.py`: FastAPI con ~300 rutas; boot sequence y routers montados
- Prefijos: `/api/<nombre>` — verificar rutas reales via `app.openapi()['paths']`

### Auth Architecture
- **Endpoint**: `/api/auth/login` — POST con `identifier`/`password`
- **Flow**: `device_id = body.get("device_id") or str(uuid.uuid4())` — generate UUID when not provided
- **Session**: Token with `sub: <uuid>` — valid for financial operations
- **Validation**: `/api/auth/me` — returns `device_id`, `user_id: local`, `authenticated: True`
- **Middleware**: `api/middleware/auth_middleware.py` — SESSION_COOKIE flow, Bearer token header wins

### Financial Architecture
- **Endpoint**: `/api/capital/snapshot` — patrimonio total + breakdown por sección
- **Anomaly Documented**: `patrimonio_total` ≠ suma `bounty_platforms.detalle`
- **Transparency Fix**: `real_balance` field añadido a response API
- **Revenue Endpoints**: `/api/revenue/summary`, `/api/revenue/summary`, `/api/revenue/payouts`
- **dry_run mode**: Sistema operando en modo simulación sin generación de ingresos real

### Discovery Architecture
- **Sources**: 1025 catalogadas; 975 `catalog_only`, 33 `discoverable`, 17 `adapter_ready`
- **Adapter Ready Sources**: Algora, Bugcrowd, Data Annotation Tech, Freelancer (coding), HackerOne, Immunefi, Intigriti, IssueHunt, LinkedIn (Easy Apply), Mindrift, Open Collective, Opire, Opyre, Outlier, Remotasks, Superteam Earn, YesWeHack
- **Pipeline**: `/api/discovery/live/opportunities` — actualmente retorna `[]` vacío
- **Blocker**: Fetchers/adaptadores requieren configuración y prueba E2E antes de activar

### State Verification Framework
```
CATALOG_ONLY → ADAPTER_IMPLEMENTED → DISCOVERY_TESTED → INTEGRATION_VERIFIED → ARGENTINA_VERIFIED → PRODUCTION_ACTIVE
```

### Current Component States
| Componente | Estado | Score |
|------------|--------|-------|
| Auth | PARTIALLY_VERIFIED | ✅ Fix aplicado (device_id UUID) |
| Financial | IMPLEMENTED_NOT_VERIFIED | ✅ `real_balance` añadido; brecha por cerrar |
| Discovery | BLOCKED | ⚠️ Adaptadores sin activar sin E2E test |
| Eligibility | IMPLEMENTED_NOT_VERIFIED | ⚠️ Lógica requiere umbrales |
| WorkBank | IMPLEMENTED_NOT_VERIFIED | ⚠️ Flujo no activado |
| ExecutionQueue | MISSING | ⚠️ Jobs definidos, ninguno activo |
| Evidence→Submission | MISSING | ⚠️ Flujo por diseñar |
| Payment Verification | MISSING | ⚠️ Sin mecanismo real |

## Technical Debt (Active)
- Financial inconsistency: patrimonio_total vs suma detalle (15.441,98 vs 55.611,86)
- Discovery pipeline inactive: 1025 sources, 0 live opportunities
- Authentication: fix applied but requires E2E validation
- Revenue: all metrics 0 in dry_run mode
- Frontend: compiled but disconnected from real APIs

## Roadmap Compliance
- ✅ Phase 1 (Auditoría) completado con evidencia documentada
- ⏳ Phase 2 (Recorrido Crítico) en progreso — requiere adaptador activo
- ⏳ Phase 3 (Activar Adaptador) bloqueado — sin E2E test configurado
- ⏳ Phase 4 (Flujo Completo) no iniciado — depende de Phase 2 y 3
- ⏳ Phase 5 (Clasificación y Roadmap) no iniciado

## Delete Before Create Check
Before creating new modules:
- Can existing `core/` evolve to absorb new functionality?
- Can `cores/` SSOT be leveraged instead of creating parallel structures?
- Can existing adapters be extended instead of building new ones?
- Does this feature increase vulnerability detection or revenue generation? (Revenue Rule)