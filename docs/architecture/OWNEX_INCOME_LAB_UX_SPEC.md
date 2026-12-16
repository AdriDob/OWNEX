# OWNEX Income Lab — Especificación UX/UI

> **Estado:** PROPUESTA PARA IMPLEMENTACIÓN  
> **Versión:** 1.0 · **Fecha:** 2026-12-16  
> **Ruta objetivo:** `/investments/income-lab`  
> **Integración:** Investment Hub / OWNEX App Shell  
> **Referencia técnica:** `docs/architecture/OWNEX_INCOME_LAB_SPEC.md`

## 1. Objetivo de experiencia

El usuario debe poder encender, supervisar y detener el laboratorio sin tener que entender Freqtrade, FreqAI, VectorBT, Backtrader, Hummingbot, Polymarket CLOB, Sharpe o walk-forward.

La interfaz debe contestar siempre seis preguntas:

1. ¿Está encendido?
2. ¿Qué está haciendo ahora?
3. ¿Qué descubrió o está probando?
4. ¿Cuánto capital tiene autorizado y cuánto está comprometido?
5. ¿Qué resultados son simulados y cuáles son reales?
6. ¿Hay algo que requiera mi atención?

La pantalla principal prioriza acciones y estados; los detalles cuantitativos aparecen al abrir una estrategia, experimento o sesión.

## 2. Ubicación en OWNEX

- Entrada visible: Investment Hub → **Income Lab**.
- Ruta nueva propuesta: `/investments/income-lab`.
- Mantener `/investments` como resumen del Investment Hub y `/trading` como vista de trading existente.
- Reutilizar App Shell, sidebar, title bar, panel Copilot, notificaciones, autenticación y estilos del frontend actual.
- No crear un frontend paralelo ni reemplazar el diseño general de OWNEX.

### Reutilización comprobada

| Área actual | Reutilización |
|---|---|
| `frontend/src/components/layout/AppLayout.vue` | Shell, navegación y región central |
| `frontend/src/components/layout/AppSidebar.vue` | Agregar Income Lab debajo de Investment Hub |
| `frontend/src/pages/InvestmentHub.vue` | Enlace y resumen de inversión; evitar seguir aumentando su tamaño |
| `frontend/src/pages/Trading.vue` | Referencia de componentes de backtest/procedencia, no copiar flujos de ejecución inseguros |
| `frontend/src/lib/api.ts` | Cliente autenticado y manejo común de errores |
| `frontend/src/components/ui/*` | Card, Button, Badge, Input, Skeleton, EmptyState, provenance y controles existentes |
| `frontend/src/design/OWNEX_DesignSystem.md` | Tokens oficiales de colores, tipografía, spacing, estados y responsive |

No añadir un kit visual o template nuevo salvo que una necesidad concreta no esté cubierta por los componentes existentes.

## 3. Navegación de la página

Seis pestañas como máximo:

1. **Resumen** — pantalla por defecto.
2. **Estrategias** — descubrimientos, candidatas, aprobadas y rechazadas.
3. **Experimentos** — backtests, walk-forward y evaluaciones.
4. **Simulaciones** — sesiones paper activas y anteriores.
5. **Capital y riesgo** — presupuesto, asignaciones, exposición y límites.
6. **Actividad** — eventos, decisiones, historial y diagnósticos.

La configuración avanzada va dentro de Capital y riesgo o Ajustes; no crear una pestaña por cada métrica cuantitativa.

## 4. Dashboard principal: Resumen

### 4.1 Cabecera / estado global

Mostrar:

- Título `Income Lab` y una breve explicación de una línea.
- Badge de estado: `Detenido`, `Iniciando`, `Activo`, `Pausado`, `Atención requerida` o `Error`.
- Duración de la sesión actual.
- Último heartbeat y estado del worker.
- Botón principal contextual: Iniciar, Pausar o Reanudar.
- Botón Detener siempre accesible cuando hay sesión activa.
- Emergencia en control separado, con confirmación fuerte y texto que explique su alcance.

No mostrar “Activo” si solo el frontend está abierto o si falta heartbeat del backend.

### 4.2 Barra de progreso del ciclo

Mostrar el ciclo en lenguaje cotidiano:

`Descubriendo → Investigando → Probando → Verificando → Simulando → Esperando revisión`

La etapa actual se resalta. Las etapas futuras no se muestran como completadas. Un usuario puede abrir “Ver detalle” para ver nombre técnico del worker, job id y log.

### 4.3 Indicadores de máximo valor

Cuatro a seis tarjetas:

- Estrategias investigadas.
- Estrategias en evaluación.
- Estrategias aprobadas para paper.
- Simulaciones activas.
- Capital autorizado / comprometido.
- PnL paper neto, con etiqueta visible `SIMULADO`.

No mostrar ROI esperado agregado ni proyecciones de ganancias como si fueran resultados obtenidos.

### 4.4 Centro de actividad

Una lista temporal con los últimos eventos:

- “Encontramos una estrategia candidata”.
- “Backtest terminado; pasa a evaluación fuera de muestra”.
- “Evaluación rechazada: costos eliminan la ventaja”.
- “Simulación iniciada”.
- “Límite de riesgo alcanzado; se bloquearon nuevas entradas”.
- “Fuente de datos sin actualizar; ciclo pausado”.

Cada evento tiene fecha/hora, estrategia/run, nivel de evidencia, severidad y enlace a detalle.

### 4.5 Atención requerida

Panel destacado solo cuando existe una acción humana real: conexión vencida, datos incompletos, riesgo bloqueado, presupuesto insuficiente, worker caído, revisión de estrategia o reset manual requerido.

Cada alerta explica: qué ocurrió, impacto, qué hizo OWNEX, qué necesita del usuario y acción permitida.

## 5. Setup Wizard: activar el laboratorio

El wizard debe completarse en pocos pasos, guardar borradores y permitir volver atrás.

### Paso 1 — Capital

- Monto editable libremente, nunca limitado a 25 USDT.
- Selector de moneda base y moneda de simulación.
- Origen opcional: capital virtual, cuenta/exchange conectado o wallet.
- Mostrar saldo leído por API como dato informativo, separado de capital autorizado.
- Campo “Presupuesto máximo del laboratorio”.
- Campo de reserva no asignable.
- Vista previa de mínimos de cada venue/mercado y costes estimados.
- Si el monto no permite una orden válida, explicar “podrás investigar y hacer backtests, pero este mercado no permite ejecutar el tamaño mínimo con ese presupuesto”.

El usuario debe introducir el monto que autoriza. No preseleccionar todo el saldo de cuenta.

### Paso 2 — Protección

Preset simple:

- **Conservador**
- **Equilibrado**
- **Personalizado**

Cada preset muestra límites concretos en moneda y porcentaje antes de confirmar: riesgo por operación, pérdida diaria/semanal, drawdown máximo, exposición por estrategia y exposición total.

Los presets solo son sugerencias configurables. Los límites efectivos se calculan en backend y usan la política más estricta entre el laboratorio, el adaptador y el usuario. Nunca se relajan solos.

### Paso 3 — Qué investigar

Selección simple por grupos:

- Cripto Spot / estrategias direccionales.
- Arbitraje estadístico.
- Grid / market-making.
- Mercados binarios / Polymarket.
- Otras familias disponibles.

Cada grupo muestra el estado del adaptador y datos necesarios. “No disponible” explica el bloqueo; no ofrece un botón de activación que pueda saltarse permisos.

### Paso 4 — Autonomía

Opción por defecto:

**Modo semiautomático continuo**
- Investigar y crear candidatas: automático.
- Backtest y pruebas de robustez: automático.
- Aprobar estrategias para paper: según Evaluation Gate.
- Iniciar y monitorear paper: automático si el adaptador es paper-verificado.
- Cambiar capital, riesgo o permisos LIVE: requiere aprobación humana.
- Trading real: deshabilitado por defecto y fuera del scope del laboratorio.

Otras opciones simples:

- Solo investigar y evaluar.
- Investigar + paper trading (recomendado cuando el paper adapter esté verificado).
- Configuración avanzada.

### Paso 5 — Recursos y confirmación

Mostrar y permitir límites de workers, experimentos por día, horas CPU, memoria, almacenamiento y consumo API/modelo. Defaults finitos y editables.

Resumen final en lenguaje claro:

- Capital que autorizaste.
- Qué mercados se investigarán.
- Qué actividades hará OWNEX automáticamente.
- Qué acciones siguen requiriendo tu aprobación.
- Cuáles son los límites de pérdida y recursos.
- Estado actual de conexiones.
- El botón final: **Iniciar laboratorio supervisado**.

La confirmación inicia una sesión backend persistente. No se activa con abrir la página ni con marcar una preferencia sin confirmar.

## 6. Controles de operación continua

Cuando el laboratorio está activo, los controles permanecen visibles desde Resumen y en la barra compacta de Investment Hub.

### Iniciar

Crea una sesión persistente. Si ya hay una sesión activa, no crea otra. Antes de iniciar, backend valida capital policy, recursos, conectividad, permisos, locks y paper capabilities.

### Pausar

Bloquea el inicio de nuevas investigaciones y entradas paper. Los trabajos cancelables terminan o guardan checkpoint. Conserva resultados y no borra el estado.

### Reanudar

Valida de nuevo heartbeat, política de capital, permisos, locks, conectividad y estado de workers. Continúa desde el último checkpoint sin duplicar tareas.

### Detener

Detiene la generación de trabajos, cancela jobs cancelables, ordena finalizar las sesiones paper según su política, conserva resultados y marca `STOPPED`. No debe reiniciarse automáticamente.

### Emergencia

Acción claramente separada. Bloquea escrituras LIVE mediante el kill switch global, impide nuevas entradas y muestra diagnóstico de procesos/posiciones. Requiere revisión humana para recuperar el servicio. No puede borrar archivos de lock o logs silenciosamente.

### Persistencia

Cerrar el browser/app o salir de la vista no detiene el laboratorio. El worker vive en backend y se recupera por estado persistido. La UI debe distinguir:
- worker activo y heartbeat reciente;
- worker atrasado;
- backend no disponible;
- sesión pausada/detenida;
- recuperación pendiente.

Nunca inferir que sigue funcionando a partir del último estado guardado si el heartbeat venció.

## 7. Estrategias: vista simple y ficha detallada

Lista de estrategias como cards/tabla compacta:

- Nombre comprensible y familia.
- Estado con etiqueta legible.
- Mercado y timeframe.
- Nivel de evidencia: research, backtest, OOS, paper.
- Última ejecución.
- Sharpe OOS y drawdown si existen.
- Costos netos y tamaño de muestra.
- Motivo principal de aprobación/rechazo.
- Acción disponible según estado.

La ficha de estrategia agrupa:

1. Resumen y tesis.
2. Evidencia/datos de origen.
3. Resultados IS/OOS y walk-forward.
4. Cost model / fill model.
5. Drawdown y exposición.
6. Crítica adversarial y pruebas fallidas.
7. Historial de versiones y experimentos.
8. Estado y aprobaciones.

Evitar mostrar un “win rate” sin sample size y fees. Nunca destacar solo el mejor período.

## 8. Experimentos y simulaciones

Experimentos:
- filtros por estrategia, familia, estado y fecha;
- comparación de versiones y datasets;
- salida de cada gate con aprobado/reprobado y razón;
- descarga/exportación de informe;
- logs técnicos plegados por defecto.

Simulaciones:
- estado del engine y paper session;
- capital simulado inicial, asignado y restante;
- órdenes y fills simulados;
- PnL bruto y neto (fees/slippage estimados);
- exposición abierta, drawdown y límites;
- último heartbeat y uptime;
- acción Pausar/Detener.

Una sesión paper no se mezcla en el ledger de ingresos cobrados.

## 9. Capital y riesgo

Mostrar un resumen de cuatro valores:

- Presupuesto autorizado.
- Reservado.
- Asignado.
- Disponible para nuevas estrategias.

Debajo, tabla por estrategia: presupuesto, exposición, pérdida diaria/semanal, drawdown, mínimo del mercado y estado.

Cambios en presupuesto o límites son versionados. La UI muestra el valor previo y el nuevo antes de confirmar; los workers existentes deben seguir con la política explícita de su sesión o pausarse, nunca actualizarse silenciosamente.

## 10. Estados y lenguaje de la UI

| Estado backend | Etiqueta UI | Mensaje |
|---|---|---|
| `IDLE` | Detenido | El laboratorio no está ejecutándose |
| `STARTING` | Iniciando | Preparando servicios y comprobaciones |
| `ACTIVE` | Activo | Laboratorio trabajando |
| `PAUSED` | Pausado | No se inician nuevas tareas ni entradas |
| `STOPPING` | Deteniendo | Cerrando tareas de forma ordenada |
| `STOPPED` | Detenido | Sesión terminada |
| `DEGRADED` | Funcionamiento limitado | Una fuente o worker necesita atención |
| `NEEDS_ATTENTION` | Requiere atención | Se necesita una decisión humana |
| `FAILED` | Error | El laboratorio se detuvo por un fallo |

No usar “ganando”, “rentable”, “seguro” o “aprobado” como estado global. Cada estrategia tiene evidencia separada.

## 11. Diseño visual

Seguir `frontend/src/design/OWNEX_DesignSystem.md`:

- Base oscura por defecto y modo claro compatible.
- Fondo principal cercano a `#0d0d0d`, paneles elevados y superficies diferenciadas.
- Púrpura OWNEX `#7e57c2` para identidad y acciones principales.
- Verde para éxito confirmado, ámbar para advertencia, rojo para riesgo/error.
- Tipografía display Space Grotesk, body Inter y monospace JetBrains Mono para datos técnicos.
- Jerarquía simple, tipografía legible, tarjetas compactas, espacio suficiente y contraste AA.
- Gráficos con ejes, moneda, rango temporal y procedencia.
- Animación discreta para heartbeat/ciclo; respeta `prefers-reduced-motion`.
- No usar glassmorphism, neones o partículas como sustituto de jerarquía y claridad.

## 12. Responsive y accesibilidad

Desktop:
- sidebar existente;
- main dashboard con resumen, actividad y panel de alertas;
- gráficos con detalle y tablas completas.

Mobile:
- resumen apilado;
- acciones Start/Pause/Resume/Stop accesibles sin scroll horizontal;
- tarjetas compactas;
- tablas convertidas a cards;
- alertas prioritarias arriba;
- no esconder controles críticos en menús hover;
- conservar lectura y acciones desde móvil cuando la app desktop está cerrada.

Accesibilidad:
- contraste AA;
- navegación completa por teclado;
- estados anunciados por lectores de pantalla;
- no usar color como único indicador;
- focus visible y confirmación explícita de acciones peligrosas.

## 13. API/Frontend contract mínimo

El frontend no debe inventar estado local. Los endpoints propuestos en la especificación técnica deben exponer al menos:

- `GET /api/income-lab/status`: run_id, state, stage, heartbeat, uptime, worker health, last event, next cycle.
- `POST /api/income-lab/start`: CapitalPolicy version, market scope, autonomy profile y resource limits.
- `POST /api/income-lab/pause`, `/resume`, `/stop`: operación idempotente con operation_id y estado confirmado.
- `POST /api/income-lab/emergency-stop`: requiere permisos y confirmación extra.
- `GET /api/income-lab/overview`: KPI agregadas con `evidence_level`.
- `GET /api/income-lab/strategies`, `/experiments`, `/sessions`, `/events`.
- `GET/PUT /api/income-lab/capital-policy`: leer/actualizar versión con validación backend.

Todas las mutaciones devuelven el estado backend confirmado y un `operation_id`; la UI puede hacer polling con backoff o usar WebSocket/SSE si el backend lo soporta. No se guarda un “lab running” únicamente en localStorage/Pinia.

## 14. Estados UI obligatorios

Cada pantalla debe contemplar loading, empty, error, offline, stale-data, permission-denied y partial-data. No sustituir una API caída por números cero ni por datos mock.

Los datos stale muestran su última actualización. El usuario puede refrescar y ver detalle del fallo. Las notificaciones no repiten indefinidamente el mismo incidente.

## 15. Criterios de aceptación UI

- [ ] Nuevo usuario puede completar Setup Wizard sin abrir terminal ni editar JSON.
- [ ] Presupuesto libre y moneda se pueden configurar; 25 USDT no es límite.
- [ ] Mínimos por venue se muestran antes de crear sesiones.
- [ ] Iniciar crea una sesión backend persistente.
- [ ] Cerrar frontend no detiene la sesión.
- [ ] Pausar, reanudar, detener y emergencia se reflejan con confirmación del backend.
- [ ] Se observa heartbeat, estado worker, fase, duración, próximo ciclo y alertas.
- [ ] Cada cifra monetaria declara moneda y nivel de evidencia.
- [ ] PnL de backtest/paper no se presenta como ingreso real.
- [ ] No existen ROI de muestra hardcodeados, cantidades de despliegue preconfiguradas ni falsos badges de rentabilidad.
- [ ] El diseño funciona en desktop/móvil y respeta componentes/tokens OWNEX.
- [ ] Playwright cubre setup, start, navegación fuera de la página con run activo, pause, resume, stop, emergencia, reconnect, stale heartbeat y permisos denegados.
- [ ] El estado persiste tras reinicio backend y no se duplican workers ni sesiones.

---

**Estado:** esta especificación define UX/UI y contratos esperados. No afirma que la pantalla, API o workers estén implementados. La implementación debe ser incremental y mostrar datos reales del backend.
