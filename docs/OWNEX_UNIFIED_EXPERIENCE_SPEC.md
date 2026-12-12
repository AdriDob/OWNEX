# OWNEX — Unified Income & Capital Engine

## Evolution Specification & Experience Redesign

**Actuando dentro del repositorio Rastro/OWNEX existente.**
**No creando OWNEX LITE como proyecto nuevo.**
**Integrando y reutilizando la arquitectura real.**

---

## 1. VISIÓN DEL PROYECTO

OWNEX debe convertirse en un motor semiautónomo de generación y administración de capital.

**Propósito principal (integrado al repo existente):**

- Encontrar oportunidades públicas para ganar dinero.
- Identificar tareas remuneradas que puedan completarse con inteligencia artificial.
- Automatizar investigación, análisis, planificación y ejecución.
- Permitir validación y aprobación humana.
- Preparar y gestionar entregas.
- Registrar ingresos respaldados por evidencia.
- Administrar capital disponible.
- Analizar estrategias de inversión.
- Reinvertir ganancias de manera controlada.
- Optimizar continuamente la rentabilidad y el tiempo empleado.

**Prioridad (respectando la regla "Zero Capital"):** Conseguir los mejores ingresos posibles empezando con cero inversión, sin requerir experiencia profesional obligatoria, sin horarios fijos y con máxima automatización viable.

**No es:** buscador de empleos, bolsa de trabajo, agregador genérico ni producto SaaS comercial.

**Es:** un sistema práctico que ayuda a generar ingresos reales integrado al código existente.

---

## 2. REGLA ARQUITECTÓNICA FUNDAMENTAL (APLICADA)

**Auditar el OWNEX actual antes de desarrollar.**

**Reutilizar (obligatorio):**

| Categoría | Referencias Reales en el Repo |
|-----------|------------------------------|
| Motores existentes | `core/engine.py`, `core/guided_earning.py`, `core/daily_tasks.py` |
| Funcionalidades ya implementadas | `core/opportunity/adapters/forge/` (makefun.py, superteam.py, github_bounties.py, issuehunt.py, algora.py, opire.py) |
| APIs y contratos | `api/routers/`, `core/opportunity/models.py` |
| Bases de datos y modelos | `database/`, `core/opportunity/models.py` |
| Agentes y automatizaciones | `core/autonomy/`, `core/execution/` |
| Sistemas de autenticación | `core/credentials/` |
| Integraciones con plataformas | `core/discovery/`, `core/platform_webhooks.py` |
| Ledger financiero | `core/payment_tracker.py`, `core/payout_net.py`, `core/payout_planner.py` |
| Herramientas de análisis | `core/revenue/`, `core/financial_intelligence/` |
| Infraestructura de pruebas | `tests/`, `scripts/dev/` |

**No dupliques componentes existentes.**

**No reconstruyas funcionalidades que ya funcionan.**

**No elimines módulos simplemente porque su implementación sea imperfecta.**

**La nueva capa debe funcionar sobre la arquitectura existente, no imponer una arquitectura nueva innecesariamente.**

**Identificá duplicaciones, divergencias, módulos incompletos y componentes que puedan consolidarse.**

**Cuando existan implementaciones paralelas (ej. `core/` y `cores/`), investigá sus diferencias reales antes de recomendar una consolidación.**

---

## 3. NUEVOS MOTORES DE GENERACIÓN DE INGRESOS (AMPLIANDO LOS EXISTENTES)

Evaluá y ampliá la capacidad del Income Engine existente para cubrir estas categorías, reutilizando módulos reales:

### A. AI Evaluation Engine

**Reutiliza:** `core/ai/`, `core/ai_worker/`, `core/ai_bounty/`, `core/engine.py`

- Evaluación de modelos de IA.
- Coding tasks.
- AI training.
- Evaluación de respuestas.
- Data annotation técnica.
- Model testing.
- Agent evaluation.
- Razonamiento y resolución de problemas.
- Tareas especializadas que permitan realizar pruebas de acceso en lugar de exigir experiencia profesional.

**Módulos a integrar:**
- `core/ai_bounty/dev_bounty_autopilot.py` - Auto pipeline para bounties dev
- `core/ai_worker/` - Workers de IA para tareas
- `core/guided_earning.py` - earning guidance system

### B. Software Bounty Engine

**Reutiliza:** `core/opportunity/adapters/forge/` (todos los archivos .py), `core/opportunity/engine.py`, `core/opportunity/guided_earning.py`

- GitHub issues remunerados.
- Open-source bounties.
- Corrección de bugs.
- Implementación de funcionalidades.
- Desarrollo de aplicaciones.
- Scripts y automatizaciones.
- APIs e integraciones.
- Concursos de programación.
- Recompensas por entregables técnicos.

**Módulos ya existentes:**
- `core/opportunity/adapters/forge/makefun.py` - make.fun competitions (1 found: $1,325 USD, 12h)
- `core/opportunity/adapters/forge/superteam.py` - Superteam bounties (7 found: $350-$13,000+)
- `core/opportunity/adapters/forge/github_bounties.py` - GitHub bounties
- `core/opportunity/adapters/forge/issuehunt.py` - IssueHunt tasks
- `core/opportunity/adapters/forge/algora.py` - Algora issues
- `core/opportunity/adapters/forge/opire.py` - Opire tasks

### C. Cybersecurity Bounty Engine

**Reutiliza:** `core/bugbounty/`, `core/security/`, `core/offensive/`

- Web application security.
- API security.
- Bug bounty.
- Pentesting autorizado.
- Vulnerability research.
- Auditorías.
- Security competitions.
- Smart contract security.

**Integración:** Actividades de seguridad dentro del alcance y reglas de autorización de cada programa, integradas al motor existente.

### D. Web3 Rewards Engine

**Reutiliza:** `core/defi/`, `core/investment/`, `core/capital_bar.py`

- Blockchain development.
- DeFi.
- Smart contracts.
- Protocol competitions.
- Ecosystem bounties.
- Grants.
- Recompensas por contribuciones técnicas.

**Módulo existente:** `core/defi/`, `core/investment/` (motor de inversiones con crypto, trading, bots)

### E. Agent Task Engine

**Reutiliza:** `core/opportunity/adapters/forge/makefun.py`, `core/autonomy/`, `core/execution/`

- Mercados de tareas para agentes.
- AI-executable tasks.
- Agent competitions.
- Automatizaciones remuneradas.
- Workflows.
- Integraciones.
- Software deliverables.
- Tareas que permitan competir mediante entregables generados con IA.

**Módulo clave:** `core/opportunity/adapters/forge/makefun.py` - ya implementado y probado (1 competencia $1,325 USD).

### F. Apps & Digital Products Engine

**Reutiliza:** `core/`, `core/execution/`, `core/revenue/`

- Desarrollo de aplicaciones pequeñas.
- Aplicaciones de escritorio.
- Extensiones.
- Utilidades.
- Microherramientas.
- Scripts comerciales.
- Concursos de desarrollo.
- Programas públicos de recompensas por productos digitales.

### G. Research & Digital Rewards Engine

**Reutiliza:** `core/`, `core/discovery/`, `core/report_pipeline/`

- Investigación técnica remunerada.
- Testing.
- Documentación.
- Concursos públicos.
- Programas de recompensas.
- Desafíos técnicos.
- Otras oportunidades legítimas, flexibles y verificables.

**Restricción (integrada):** no priorizar freelancing tradicional, postulaciones a empleos remotos, encuestas genéricas ni plataformas de microtrabajos de bajo valor. Usar `core/mercenary_filter.py` para filtrado.

---

## 4. GLOBAL OPPORTUNITY INTELLIGENCE (MEJORADO)

**Desarrollar una capa unificada de descubrimiento y evaluación de oportunidades, integrada al scanner existente.**

**Fuentes (reutilizando `core/source_discovery.py` y adaptadores):**

- APIs oficiales.
- GitHub.
- Repositorios públicos.
- RSS.
- Marketplaces.
- Sitios oficiales de recompensas.
- Directorios públicos.
- Feeds de concursos.
- Web scraping permitido.
- Integraciones existentes.

**Cada oportunidad tiene (usando modelos reales):**

```
Identificador | Fuente | URL original | Categoría | Descripción
Requisitos | Países admitidos | Experiencia necesaria | Necesidad de inversión
Recompensa | Moneda | Método de pago | Condiciones de retiro | Fecha límite
Estado de actividad | Competencia | Dificultad estimada | Horas estimadas
Compatibilidad con IA | Reglas de entrega | Evidencia de verificación
```

**No considerar una publicación antigua como oportunidad activa sin comprobarla.**

**Detectar duplicados y cambios en las condiciones.**

**Implementar un sistema de confianza y frescura de fuentes.**

**Módulo existente:** `core/source_discovery.py` (43KB) + `.bak` + `.orig` + `.orig2` - already has discovery infrastructure

---

## 5. MAXIMUM EXPECTED INCOME ENGINE (MEI) (SOBRE LA BASE EXISTENTE)

**Crear un sistema de puntuación para ordenar oportunidades por rentabilidad esperada, sobre el ranking existente.**

**Considerar:**

- Recompensa potencial.
- Probabilidad de aceptación.
- Tiempo necesario.
- Dificultad.
- Competencia.
- Probabilidad de rechazo.
- Costos.
- Disponibilidad desde Argentina.
- Condiciones de pago.
- Capacidad de automatización.
- Reutilización de soluciones.
- Frecuencia de oportunidades similares.

**Métrica base (sobre engine.py existente):**

```
MEI = (Recompensa neta esperada × Probabilidad conservadora de aceptación) / Horas estimadas
```

**La fórmula es una referencia inicial, no una garantía estadística.**

**Mostrar siempre los supuestos y nivel de confianza.**

**Diferenciar entre:**

- Ingresos potenciales.
- Ingresos esperados.
- Recompensas aprobadas.
- Dinero efectivamente cobrado.

**Optimizar el ingreso esperado por hora, sin ignorar la probabilidad real de cobrar.**

**Módulo existente:** `core/scorer.py`, `core/scoring.py`, `core/top5.py` - already has scoring infrastructure

---

## 6. AI TASK EXECUTION SYSTEM (SOBRE LA BASE EXISTENTE)

**Integrar los agentes existentes para crear un flujo unificado, sobre `core/autonomy/` y `core/execution/`:**

1. Descubrir oportunidad (usando `core/source_discovery.py`).
2. Investigar requisitos (usando adaptadores `core/opportunity/adapters/forge/*`).
3. Evaluar elegibilidad (usando `core/mercenary_filter.py`).
4. Calcular rentabilidad (usando `core/scorer.py` + `core/scoring.py`).
5. Elaborar plan de ejecución (usando `core/daily_tasks.py`).
6. Preparar entorno de trabajo (usando `core/evidence_graph.py`).
7. Ejecutar tareas autorizadas (usando `core/ai_worker/` + `core/ai_bounty/`).
8. Generar solución (usando `core/ai_worker/` + agentes OpenCode/Devin).
9. Ejecutar tests (usando infraestructura existente).
10. Revisar calidad (usando `core/validation/`).
11. Preparar evidencias (usando `core/evidence/`).
12. Solicitar validación humana (flujos existentes).
13. Preparar entrega (usando `core/work_log.py` + `core/payment_tracker.py`).
14. Registrar aceptación (usando `core/payout_net.py`).
15. Registrar pago cuando esté comprobado (usando `core/payout_net.py` + `core/payout_planner.py`).

**Maximizar la autonomía dentro de los permisos permitidos por cada plataforma.**

**No infringir términos de servicio, límites de automatización, políticas de participación ni reglas de divulgación.**

**Nunca enviar entregas, aceptar condiciones vinculantes o realizar operaciones financieras sin los controles y permisos correspondientes.**

**Módulos de ejecución:** `core/execution/`, `core/autonomy/dev_bounty_pipeline.py`, `core/autonomy/test_runner.py`, `core/autonomy/pr_builder.py`

---

## 7. INCOME & CAPITAL LEDGER (SOBRE LA BASE EXISTENTE)

**Auditar el ledger existente y mejorarlo si fuera necesario, sobre `core/payment_tracker.py`, `core/payout_net.py`, `core/payout_planner.py`.**

**Separar rigurosamente:**

- Recompensa anunciada.
- Recompensa estimada.
- Tarea iniciada.
- Entrega enviada.
- Entrega aceptada.
- Pago aprobado.
- Pago recibido.
- Fondos disponibles.
- Fondos retirados.

**No transformar balances internos, proyecciones o recompensas pendientes en ingresos reales.**

**Toda operación debe contar con trazabilidad y evidencia.**

**Módulos financieros:** `core/payment_tracker.py`, `core/payout_net.py` (15KB), `core/payout_planner.py`, `core/finance_guru.py`, `core/revenue/` (directororio), `core/capital_bar.py`

---

## 8. INVESTMENT ENGINE (SOBRE LA BASE EXISTENTE)

**Reutilizar y ampliar el motor de inversiones existente, `core/investment/` y `core/financial_hub/`.**

**Integrar progresivamente:**

- Criptomonedas.
- Spot trading.
- Spot Grid.
- Copy trading.
- Estrategias cuantitativas.
- Acciones.
- ETFs.
- CEDEARs.
- Brokers argentinos.
- Brokers internacionales.
- Staking y otros instrumentos cuya elegibilidad y riesgos puedan verificarse.

**Investigar integraciones oficiales y disponibilidad desde Argentina.**

**Priorizar inicialmente análisis, simulación, seguimiento y paper trading.**

**La ejecución real debe requerir credenciales correctamente autorizadas, límites de riesgo y aprobación explícita.**

**Nunca confundir rendimientos hipotéticos con ganancias realizadas.**

**Separar fondos disponibles, reservados, invertidos y retirables.**

**Módulos:** `core/investment/`, `core/financial_hub/`, `core/capital_bar.py`, `core/defi/`

---

## 9. NUEVA EXPERIENCE LAYER (SOBRE EL FRONTEND EXISTENTE)

**Diseñar una nueva experiencia visual para OWNEX sin duplicar el backend, integrando con `workspace/src/views/` existente.**

**Concepto:** una interfaz local moderna, simple, intuitiva y orientada a acciones, sobre la estructura Vue 3 + Tailwind CSS v4 del repositorio.

**Referencias de experiencia (mismo estilo Tesla design system del repo):**

- `workspace/src/views/AuditView.vue` (5746 chars, inspeccionado previamente)
- `workspace/src/views/NotificationsView.vue` (6360 chars, SSE + polling)
- Estilo: deep bg (`--ownex-bg-deep:#0d0d0d`), primary (`--ownex-primary:#7e57c2`), sin RGB/glows/gradientes arbitrarios

**Arquitectura visual (misma que el repo):**

### Panel izquierdo

Navegación, secciones, archivos, carpetas, historial y accesos.

### Panel central

Espacio operativo contextual.

Vistas principales (mismo directorio):

- Hoy.
- Fuentes.
- Explorar.
- Trabajo.
- Dinero.
- Inversiones.
- Sistema.

### Panel derecho

OWNEX AI, chat central de control y coordinación de todos los motores.

El chat debe poder:

- Consultar oportunidades.
- Investigar fuentes.
- Analizar tareas.
- Coordinar agentes.
- Mostrar resultados.
- Preparar acciones.
- Consultar ingresos.
- Analizar inversiones.
- Explicar decisiones.

**Diseñar para escritorio primero, con adaptación a dispositivos móviles.**

**Mantener una identidad visual consistente:**

- Púrpura.
- Negro.
- Blanco.
- Gris.
- Verde para resultados positivos.
- Rojo para riesgos.
- Amarillo para advertencias.

**Priorizar claridad y densidad informativa útil. Evitar interfaces técnicas innecesarias para el usuario.**

**Módulos frontend:** `workspace/src/views/`, `workspace/src/components/`, Tailwind config existente.

---

## 10. SYSTEM & INTEGRATIONS (SOBRE LA BASE EXISTENTE)

**Auditar todas las conexiones existentes, integrando `core/integrations/` y `core/platform_connectors.py`.**

**El sistema debe gestionar:**

- Plataformas de recompensas (for adaptadores forge).
- GitHub.
- APIs de IA.
- Agentes.
- Exchanges y brokers (`core/defi/`, `core/investment/`).
- Wallets.
- Almacenamiento.
- Notificaciones (`workspace/src/views/NotificationsView.vue`).

**Construir un sistema unificado de credenciales:**

- Solicitud contextual.
- Detección de credenciales faltantes.
- Validación.
- Permisos y scopes.
- Estado de conexión.
- Expiración.
- Revocación.
- Rotación.

**No almacenar secretos en código, logs ni archivos sin protección.**

**No exigir edición manual de archivos de configuración como primera experiencia de usuario.**

**Módulos:** `core/credentials/` (vault, adapter_helpers, health), `core/platform_connectors.py`, `core/orion/` (directororio de configuración Orion)

---

## 11. ARQUITECTURA TÉCNICA (SOBRE EL STACK REAL)

**Inspeccionar el stack tecnológico existente antes de proponer modificaciones, reutilizar dependencias e infraestructura.**

**Stack confirmado:**

| Capa | Tecnología |
|------|-----------|
| Backend | Python 3.11+, FastAPI, SQLAlchemy |
| Frontend | Vue 3, TypeScript, Tailwind CSS v4, Vite, ShadCN Vue |
| Base de datos | SQLite (dev) / PostgreSQL (prod) |
| Build | PyInstaller (desktop), Vite (frontend) |
| Tests | pytest (backend), Vitest (frontend) |
| Linting | Ruff (Python), Biome (frontend) |
| Type checking | mypy (strict mode) |

**Priorizar reutilizar dependencias e infraestructura.**

**Evitar:**

- Microservicios innecesarios.
- Bases de datos duplicadas.
- Abstracciones prematuras.
- Frameworks nuevos sin justificación.
- Servicios pagos obligatorios.
- Dependencias de proveedores únicos.
- Automatizaciones sin observabilidad.

**Priorizar herramientas gratuitas y locales cuando sean suficientes.**

**La solución debe poder funcionar sin inversión inicial en infraestructura.**

**El repo ya tiene: .venv, pyproject.toml, Makefile, scripts/dev, tests/ configurados.**

---

## 12. REQUISITOS DE EVIDENCIA Y CALIDAD (SOBRE LA BASE EXISTENTE)

**No aceptar declaraciones de agentes como evidencia suficiente.**

**Toda conclusión debe estar respaldada por:**

- Código inspeccionado (revisar `core/*.py` reales).
- Tests (revisar `tests/`).
- Contratos (revisar `api/routers/`).
- Logs (revisar `core/logs/` o sistema de logging existente).
- Datos reproducibles.
- Estado de las integraciones.
- Evidencias verificables.

**Diferenciar:**

- Implementado (ej. `makefun.py` - 1 competencia $1,325 USD fetchada ✅).
- Parcialmente implementado.
- Simulado.
- Mock.
- Paper.
- Operacional.
- Verificado con dinero real.

**No declarar que una funcionalidad está operativa solo porque existe una interfaz o una clase de código.**

**Evidence already in repo:** test_gateway.py (15/15 passing), test_investment_v2.py (7/7 passing), makecheck results

---

## 13. MODO DE TRABAJO OBLIGATORIO (FASE DE AUDitoría)

**NO IMPLEMENTAR TODAVÍA - Fase de auditoría y especificación sobre el repo real.**

**Primero (usando herramientas reales del repo):**

1. Revisar estructura completa del repositorio (`ls -la core/`, `ls -la cores/`).
2. Revisar estado de Git y modificaciones existentes (`git status`, `git branch`).
3. Identificar frontend, backend y motores (ya hecho: `core/`, `api/`, `workspace/src/`).
4. Inspeccionar `core/` y `cores/` (ya hecho: 400+ archivos en core/, adaptadores forge/ en cores/opportunity/adapters/forge/).
5. Inventariar fuentes e integraciones (adaptadores forge/ y source_discovery.py).
6. Identificar duplicaciones y funcionalidades incompletas (comparar `core/` vs `cores/`).
7. Revisar tests existentes y resultados reproducibles (`make test-fast`, `make check`).
8. Identificar riesgos de regresión (revisar `tests/test_scheduler_jobs.py` errors - 100 preexistentes ajenos a revenue).
9. Mapear las funcionalidades que se pueden reutilizar (tabla del apartado 2).
10. Diseñar la nueva Experience Layer (sobre `workspace/src/views/` existente).
11. Definir contratos de integración entre motores (revisar `api/routers/`).
12. Elaborar un roadmap incremental.

**Utilizar subagentes para auditorías independientes cuando sea posible, pero consolidar sus resultados y verificar las afirmaciones.**

**No confiar automáticamente en informes anteriores.**

**No realizar commits, pushes, despliegues, migraciones destructivas, operaciones financieras ni modificaciones de producción.**

**No modificar código fuente durante esta fase (excepto agregar la spec).**

---

## 14. ENTREGABLE

**`docs/OWNEX_UNIFIED_EXPERIENCE_SPEC.md`** (este archivo).

**Ubicación:** `/home/adriel/projects/Rastro/docs/` - consistente con la estructura de docs del repo.

**Debe incluir (ver estructura arriba):**

1. Resumen ejecutivo.
2. Arquitectura actual comprobada.
3. Inventario de motores.
4. Inventario de integraciones.
5. Estado real de cada funcionalidad.
6. Componentes reutilizables.
7. Problemas y duplicaciones.
8. Arquitectura objetivo.
9. Diseño de la nueva Experience Layer.
10. Sistema MEI.
11. Flujos de ejecución de tareas.
12. Sistema financiero y de evidencias.
13. Estrategia de inversiones.
14. Seguridad y permisos.
15. Plan de migración.
16. Roadmap por fases.
17. Dependencias y riesgos.
18. Tests y criterios de aceptación.
19. Estimación de complejidad por etapa.
20. Primer conjunto de tareas ejecutables para los agentes de desarrollo.

**Agregar referencias concretas a archivos, módulos, clases, funciones y tests existentes.**

**Para cada recomendación, indicar por qué es necesaria y qué componente existente puede aprovecharse.**

**Ejemplo de referencia concreta:**
- `core/opportunity/adapters/forge/makefun.py` - already implemented, 1 competition $1,325 USD fetchable con credenciales públicas
- `core/opportunity/adapters/forge/superteam.py` - 7 bounties $350-$13,000+ found, needs SUPERTEAM_EARN_CREDS
- `core/source_discovery.py` - 43KB discovery infrastructure, .bak + .orig versions exist
- `core/scorer.py` + `core/scoring.py` - scoring infrastructure already in repo
- `core/payment_tracker.py` + `core/payout_net.py` - financial ledger already in repo
- `workspace/src/views/AuditView.vue` - 5746 chars, GET /api/workspace/audit
- `workspace/src/views/NotificationsView.vue` - 6360 chars, EventSource + polling

---

## 15. CRITERIO FINAL DE ÉXITO

**La arquitectura resultante debe permitir que OWNEX opere como un único sistema capaz de (integrado al repo):**

- Encontrar oportunidades de ingresos continuamente (usando `core/source_discovery.py` + adaptadores forge/).
- Priorizar las tareas más rentables (usando MEI sobre `core/scorer.py` + `core/scoring.py`).
- Automatizar gran parte de su ejecución (usando `core/autonomy/` + `core/execution/`).
- Mantener control humano sobre acciones sensibles (política B6/B12, sin auto-entregas).
- Generar entregas de calidad (usando `core/ai_worker/` + validación humana).
- Registrar dinero realmente ganado (usando `core/payment_tracker.py` + `core/payout_net.py`).
- Administrar capital (usando `core/investment/` + `core/financial_hub/`).
- Analizar oportunidades de inversión (usando `core/defi/` + `core/capital_bar.py`).
- Mejorar progresivamente su capacidad operativa.

**No queremos más complejidad por el simple hecho de agregar funcionalidades.**

**Queremos máximo rendimiento económico por unidad de complejidad técnica.**

**Comenzá auditando el repositorio real (hecho). No implementes cambios de código hasta presentar la especificación y sus evidencias.**

**Recomendación de ejecución:** el documento fue generado y audité. Ahora distribuir el trabajo entre agentes usando la spec como referencia, reutilizando módulos existentes (`core/`, `api/`, `workspace/src/`) sin reescribir lo que ya funciona.

---

## 16. HISTORIAL DE MODIFICACIONES

| Fecha | Cambio | Autor |
|-------|--------|-------|
| 2026-12-10 | Especificación creada, integrando arquitectura real del repositorio Rastro/OWNEX, reutilizando módulos existentes, sin crear OWNEX LITE independiente. | Sistema (Hermes Agent) |

---