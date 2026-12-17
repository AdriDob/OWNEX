# OWNEX Income Lab — Especificación técnica

> **Estado:** PROPUESTA TÉCNICA — F0 (spec) y F1 (contratos + Evaluation Gate) implementadas; F4 núcleo persistente implementado parcialmente (`capital.py` + `runtime.py`); F2.1 Data Lab implementado y F2.2 validado con datos públicos reales de Binance (BTC/USDT y ETH/USDT, 1.500 velas diarias cada uno, manifiestos verificados; publicación atómica, reintentos acotados y log de solicitudes; Parquet/DuckDB diferidos); F3, F5, F6, F7 pendientes  
> **Versión:** 1.0  
> **Fecha:** 2026-12-16  
> **Rama de trabajo:** `feat/ownex-income-lab-spec`  
> **Alcance:** laboratorio cuantitativo integrado a OWNEX; no autoriza operaciones reales ni cambios de permisos.

## 1. Propósito

OWNEX Income Lab será la capa de investigación, reproducción, evaluación y promoción controlada de estrategias cuantitativas. Su función no es prometer rentabilidad ni operar cada idea generada por IA: debe descubrir estrategias candidatas, intentar refutarlas, conservar evidencia reproducible y permitir que solo las que superen criterios definidos avancen a simulación.

El laboratorio reutiliza los adaptadores y controles ya presentes en OWNEX. No construye un segundo motor de trading ni sustituye Freqtrade, Hummingbot, los conectores de exchanges o Atlas.

**Principio financiero:** PnL de backtest, PnL de paper trading, PnL abierto, PnL realizado y dinero retirado son magnitudes diferentes. Ningún resultado simulado se registra como ingreso cobrado.

## 2. Objetivos y no objetivos

### Objetivos

1. Mantener un catálogo versionado de estrategias, datasets, experimentos y resultados.
2. Reproducir cada experimento con el mismo código, datos, costes, parámetros y semilla.
3. Evaluar estrategias con separación temporal estricta, costes realistas y pruebas de robustez.
4. Intentar falsar las estrategias antes de aprobarlas para paper trading.
5. Comparar estrategias por mercado y familia sin confundir métricas incompatibles.
6. Ejecutar simulaciones mediante adaptadores existentes cuando tengan un modo seguro demostrado.
7. Exponer evidencia, estado, riesgo y resultados en Atlas/OWNEX.
8. Mantener una vía de autorización humana independiente para cualquier futura operación real.

### Fuera de alcance de esta primera especificación

- Prometer multiplicación de capital, rentabilidad diaria o ingresos garantizados.
- Habilitar trading real, cambiar el modo de permisos o depositar/retirar fondos.
- Reemplazar Freqtrade/FreqAI por otro framework.
- Instalar todas las dependencias cuantitativas en el entorno principal de OWNEX.
- Tratar una estrategia que gana en un backtest como aprobada.
- Convertir resultados de mercado sintético o mocks en evidencia de mercado real.
- Permitir a agentes IA leer claves, firmar órdenes, cambiar límites de riesgo, fusionar ramas o desplegar.

## 3. Estado actual verificado y decisiones de arquitectura

La siguiente clasificación se basa en los archivos del repositorio consultados para esta especificación. **Código presente no equivale a funcionalidad validada end-to-end.**

| Área | Implementación actual | Estado honesto | Papel en Income Lab |
|---|---|---|---|
| Adaptadores cuantitativos | `core/investment/adapters/quant_research_adapter.py` | Implementado; VectorBT/Backtrader son imports opcionales | Reutilizar como motor de backtest, ampliando validación y datos |
| Freqtrade/FreqAI | `core/investment/adapters/freqtrade_adapter.py`, `core/investment/freqai/` | Piloto Spot + dry-run documentado; no es estrategia rentable demostrada | Primer entorno de paper trading |
| Hummingbot | `core/investment/adapters/hummingbot_adapter.py` | Adaptador presente; `run_strategy` exige `LIVE_ORDER` y no declara paper trading | No habilitar hasta construir/probar un modo paper seguro |
| Polymarket CLOB | `core/investment/adapters/polymarket_clob_adapter.py` | Lectura de libro/mercados presente; `place_order` exige autorización `LIVE_ORDER` | Crear primero simulador de fills; no invocar escritura desde el laboratorio |
| Capacidades de adaptadores | `core/investment/adapters/_capabilities.py` | Matriz existente y consumida por tests | Fuente de verdad para declarar lectura, paper y escritura |
| Permisos y grants | `cores/connections/permissions.py` | Escalera de permisos y autorización humana/signed grant | Único camino de autorización de órdenes reales; nunca duplicarlo |
| Riesgo de capital | `cores/capital/risk.py`, `cores/capital/allocation.py` | Evaluación general y recomendaciones de asignación | Reutilizar para contexto global; no asumir que son un risk engine de órdenes |
| Riesgo FreqAI | `core/investment/freqai/risk.py` | Controles específicos del piloto | Mantener como política local de ese adaptador |
| Ledger | `cores/ledger/__init__.py` | Registro financiero append-only con eventos de exchange, fees y payouts | Registrar hechos financieros reconciliados; no resultados de backtest como ingresos |
| Scheduler | `core/scheduler/jobs.py` | Definiciones de jobs existentes | Registrar evaluación periódica solo cuando existan handlers idempotentes |
| Espacio cuantitativo | `core/quant/{strategies,research,performance}` | Directorios declarados vacíos/no implementados en el mapa canónico | Namespace preferido para el nuevo laboratorio |

### Decisiones de arquitectura

1. **Namespace canónico:** ampliar `core/quant/`, ya reservado en el mapa de componentes, en lugar de crear otro paquete paralelo `core/lab/`.
2. **Motores:** Freqtrade, VectorBT, Backtrader, Hummingbot y Polymarket siguen siendo adaptadores bajo `core/investment/adapters/`. Income Lab los orquesta; no los copia.
3. **Dependencias:** DuckDB, librerías de replay y frameworks adicionales se instalan en un entorno cuantitativo aislado o extras opcionales. No se agregan a `requirements.txt` principal hasta justificarlo y medir compatibilidad.
4. **Persistencia:** metadata de estrategias/experimentos se integra con la persistencia canónica de OWNEX; datos de mercado grandes se guardan como Parquet y se consultan con DuckDB. MLflow queda opcional para una fase posterior, no como requisito inicial.
5. **Frontend/API:** primero se valida el servicio y sus contratos; luego se expone por FastAPI y Atlas. No crear UI que muestre datos simulados como reales.

## 4. Arquitectura lógica

```text
OWNEX / Atlas
    |
    v
Income Lab Service + experiment catalog
    |
    +--> AI Research Team (propone hipótesis; no ejecuta órdenes)
    |
    +--> Market Data Lab (datasets inmutables + calidad + replay)
    |
    +--> Strategy Factory (estrategias versionadas)
    |
    +--> Evaluation Gate (7 pruebas + crítico adversarial)
    |
    +--> Paper Orchestrator (solo adaptadores con paper verificado)
    |
    +--> Strategy Portfolio Evaluator (correlación, exposición y límites)
    |
    v
Atlas read model / audit events / OWNEX Ledger (solo hechos financieros reales)
```

### 4.1 AI Research Team

Roles lógicos; no implican siete procesos o modelos separados obligatorios:

- **Scout:** busca papers, estrategias públicas, cambios de microestructura y código reutilizable.
- **Researcher:** convierte una hipótesis en reglas explícitas, universo, timeframe y supuestos.
- **Data Analyst:** comprueba calidad, cobertura, sesgos y procedencia de los datos.
- **Strategy Developer:** crea una implementación versionada en sandbox.
- **Bull Reviewer:** expone condiciones bajo las cuales la estrategia podría funcionar.
- **Bear/Critic:** busca leakage, overfitting, costos ignorados, ejecución imposible y escenarios adversos.
- **Risk Reviewer:** verifica compatibilidad con límites y riesgo de cartera.

Los agentes generan propuestas y artefactos revisables. No pueden modificar permisos, grants, kill switches, límites de riesgo, secretos, ramas protegidas ni configuración de ejecución real. Un agente no puede aprobar su propia estrategia.

### 4.2 Market Data Lab

Responsabilidades:

- Ingesta desde adaptadores autorizados de OWNEX y proveedores compatibles.
- Normalización de timestamps en UTC, símbolos, unidades, precisión y secuencia.
- Manifest inmutable por dataset: proveedor, consulta, rango temporal, frecuencia, timezone, columnas, huecos, duplicados, transformaciones, licencia y hash.
- Conservación del tiempo del evento y del tiempo de recepción cuando la fuente los ofrece.
- Detección de datos faltantes, duplicados, outliers, velas incompletas y cambios de esquema.
- Separación de datasets OHLCV, trades, L2/order book y eventos de settlement.

**Regla de fidelidad:** OHLCV no basta para validar market-making o arbitraje que dependa de profundidad, cola, fills parciales o latencia. Esas familias necesitan replay de order book/trades y un modelo de ejecución explícito. Si no existe esa evidencia, el resultado se etiqueta como aproximación, no como simulación fiel.

### 4.3 Strategy Factory

Cada estrategia declara una familia y un contrato de datos/ejecución:

- Tendencia y momentum.
- Mean reversion.
- Estadística/pares y arbitraje.
- Grid y market-making.
- Arbitraje de mercados binarios.
- Modelos predictivos/ML y aprendizaje por refuerzo.

La familia determina qué datos, métricas y modelo de fills son válidos. No se comparan directamente los Sharpe de una estrategia direccional de velas y de un market-maker que opera con colas y fills parciales.

Cada versión debe tener código, parámetros, dependencia/entorno, commit de origen, conjunto de datos, modelo de costos y hash reproducible.

### 4.4 Evaluation Gate

Toda candidata pasa por las siete pruebas del apartado 7 y una revisión adversarial. Un fallo bloqueante produce `REJECTED` o `QUARANTINED`; no se puede compensar un fallo de integridad de datos con un Sharpe alto.

### 4.5 Paper Orchestrator

Envía solo estrategias aprobadas a un adaptador que declare explícitamente `paper_trading=true` en la matriz de capacidades y cuyo modo paper haya sido probado.

- Freqtrade: primer candidato del piloto documentado, Spot + dry-run.
- Hummingbot: bloqueado para esta fase; su adaptador actual exige `LIVE_ORDER` y la matriz declara `paper_trading=false`.
- Polymarket CLOB: usar un simulador local de órdenes/fills; el método real `place_order` no forma parte del flujo paper.
- VectorBT/Backtrader: motores de simulación/backtest, no ejecución en venue.

No inferir paper trading por el nombre de una estrategia, por la existencia de un flag ni por el hecho de que un adaptador tenga tests.

## 5. Contratos de datos

Los contratos siguientes son conceptuales; la implementación decidirá Pydantic/dataclasses según las convenciones existentes y evitará duplicar modelos ya disponibles.

### StrategySpec

| Campo | Tipo / significado |
|---|---|
| `strategy_id` | Identificador estable |
| `version` | Versión semántica o hash del código |
| `family` | Familia cuantitativa |
| `market_scope` | Venue, instrumentos, tipo de mercado y timeframe |
| `hypothesis` | Tesis comprobable y condiciones de invalidez |
| `data_requirements` | Columnas/frecuencia/profundidad necesarias |
| `entry_exit_rules` | Reglas o referencia a modelo versionado |
| `cost_model_id` | Fees, spread, slippage, funding, gas y market impact aplicables |
| `risk_profile_id` | Política de riesgo asignada por configuración, no por el agente |
| `execution_adapter` | Adaptador y modo solicitado |
| `source_provenance` | Autor, URL, licencia, dataset y commit |
| `created_by` | Usuario/agente y revisión humana |

### ExperimentRun

Debe persistir: `run_id`, `strategy_id/version`, `dataset_id/hash`, `code_commit`, parámetros, semilla, motor/versión, entorno/dependencias, rango y particiones temporales, costos, modelo de fills, inicio/fin, estado, logs y artefactos.

Un experimento es inmutable. Cambiar datos, código, parámetros, costos o motor crea otro `run_id`; no se edita el resultado previo.

### EvaluationReport

Debe incluir:

- métricas IS/OOS y por ventana walk-forward;
- trades/observaciones válidas y tamaño de muestra;
- fees, spread, slippage, funding/gas y supuestos de latencia;
- drawdown, exposición, concentración y riesgo de cola;
- resultados de cada gate y fallos;
- análisis adversarial y perturbación de parámetros;
- limitaciones de datos y nivel de evidencia;
- decisión, versión de reglas y persona/agente revisor.

### GateDecision

`APPROVE_PAPER | REJECT | QUARANTINE | NEEDS_MORE_DATA`, con razones estructuradas, gates fallidos, fecha, versión del gate y firma del evaluador. Solo el servicio de evaluación emite la decisión técnica; una aprobación técnica no concede permisos LIVE.

### PaperSession

Registra `session_id`, estrategia/version, adapter, modo paper, capital virtual, límites, estado de proceso, órdenes simuladas, fills, fees estimadas, equity curve, eventos y resultado. Siempre lleva `evidence_level=PAPER` y no crea payouts ni ingresos cobrados.

## 6. Máquina de estados de una estrategia

```text
DRAFT
  -> RESEARCH
  -> CANDIDATE
  -> BACKTESTING
  -> EVALUATING
      -> REJECTED
      -> QUARANTINED
      -> NEEDS_MORE_DATA
      -> APPROVED_FOR_PAPER
          -> PAPER_RUNNING
          -> PAPER_PAUSED
          -> PAPER_FAILED
          -> RETIRED

LIVE_REVIEW_REQUIRED (proceso separado, fuera del piloto)
  -> LIVE_AUTHORIZED solo con decisión humana + permisos/grant válidos
```

Reglas:

- Los agentes pueden avanzar `DRAFT` a `RESEARCH` y presentar candidatas.
- El pipeline automático puede ejecutar backtests y evaluación en sandbox.
- Solo Evaluation Gate puede emitir `APPROVED_FOR_PAPER`.
- Solo Paper Orchestrator puede iniciar `PAPER_RUNNING`, si el adaptador tiene paper verificado y no hay lock de riesgo.
- Un fallo de datos, proceso, API, límites o reconciliación mueve la sesión a `PAPER_PAUSED` o `QUARANTINED`.
- Ninguna transición automática llega a `LIVE_AUTHORIZED`.
- `LIVE_REVIEW_REQUIRED` no es un permiso: cualquier futura activación necesita revisión humana y la escalera/grant de `cores/connections/permissions.py`, con gate dentro del adaptador y kill switch vigente.
- Este piloto FreqAI sigue sin ruta de ejecución LIVE; la especificación no la habilita.

## 7. Siete pruebas obligatorias del Evaluation Gate

Todos los umbrales son parámetros versionados por familia de estrategia. Los valores iniciales sugeridos son criterios de screening, no garantías ni límites universales.

| Gate | Prueba | Condición de aprobación |
|---|---|---|
| G1 | Suficiencia de muestra | Mínimo de trades/eventos y cobertura temporal configurados para la familia; intervalo de confianza y tamaño de muestra informados |
| G2 | Sharpe IS | Métrica calculada sobre train; se usa para detectar si existe una señal inicial, nunca como aprobación por sí sola |
| G3 | Sharpe OOS | Resultado neto positivo y umbral OOS configurado sobre datos no usados para ajustar parámetros |
| G4 | Max Drawdown | Drawdown absoluto y duración bajo el límite asignado a la familia y al piloto |
| G5 | Walk-forward | Ventanas temporales consecutivas; tasa de ventanas aceptables y estabilidad configuradas, con resultados completos visibles |
| G6 | Costos estresados | Recalcular con al menos 2x de costos modelados y fills adversos razonables; el edge neto no debe desaparecer |
| G7 | Deflated Sharpe / selección múltiple | Ajustar por número de variantes ensayadas y riesgo de selección afortunada; reportar DSR y cantidad total de trials |

### Bloqueos transversales (no negociables)

Aunque no suman gates adicionales, bloquean cualquier aprobación:

- Lookahead/leakage detectado.
- Datos corruptos o sin procedencia reproducible.
- Universo con survivorship bias no corregido cuando aplique.
- Cost model o fill model ausente para una estrategia que dependa de ejecución.
- Código o parámetros distintos a los registrados en el run.
- Métricas NaN/Inf, muestra insuficiente o errores de evaluación.
- Uso de datos futuros, labels contaminados o tuning sobre el holdout final.

### Revisión adversarial

Después de G1–G7, un proceso separado intenta invalidar el resultado:

- duplicar comisiones y slippage;
- aumentar latencia y simular fills parciales;
- desplazar parámetros dentro de rangos razonables;
- cambiar ventanas/regímenes;
- eliminar los mejores trades para medir concentración del rendimiento;
- aumentar spread y reducir profundidad;
- comprobar dependencia de un único activo, venue o evento;
- comparar contra buy-and-hold, cash y benchmark apropiado.

El crítico no puede cambiar la estrategia ni borrar resultados. Solo adjunta hallazgos y propone nuevos experimentos.

### Umbrales iniciales orientativos

Para estrategias direccionales líquidas, se puede evaluar inicialmente `min_trades=100`, `min_oos_sharpe=0.8`, `max_drawdown_pct=8`, `min_positive_walk_forward_ratio=0.60`, `cost_stress_multiplier=2.0` y `min_dsr=0.95`. Estos valores deben vivir en configuración versionada y revisarse por familia. No deben aplicarse automáticamente a arbitraje binario, market-making o estrategias de baja frecuencia. Un número de operaciones no reemplaza la calidad estadística ni la diversidad de condiciones de mercado. En F1 los umbrales viven en `config/income_lab_gates.json` (campos `gate_version` y `config_version`); la familia sin perfil aprobado devuelve `NEEDS_MORE_DATA` en lugar de reutilizar umbrales direccionales.

## 8. Modelo de ejecución y costes

Detalle operativo de fee, spread, slippage, impacto, reglas de fill, escenarios de estrés y bloqueos: `docs/architecture/OWNEX_INCOME_LAB_COST_FILL_MODEL.md` (propuesta pendiente de aprobación humana).

El resultado neto debe descontar, cuando corresponda:

- comisión maker/taker por venue;
- spread y slippage;
- impacto de mercado según tamaño vs profundidad;
- funding/borrow y costos de financiación;
- gas, bridge y costos de settlement;
- latencia, cancelaciones, rechazo y fills parciales;
- costo de conversión y retiro si se evalúa el rendimiento realizable en una moneda destino.

Para market-making y arbitraje de dos patas se reportan por separado: probabilidad de fill de cada pata, fills no pareados, exposición residual, tiempo hasta completar la pareja, cancel rate, adverse selection y costo de deshacer inventario. La condición `YES_ask + NO_ask < 1` solo identifica un margen teórico; no demuestra que ambas patas se ejecuten ni que el payout neto sea positivo.

## 9. Métricas

### Métricas comunes

- retorno neto y bruto;
- Sharpe, Sortino y Deflated Sharpe;
- profit factor, win rate y expectancy;
- máximo drawdown, duración de drawdown y tiempo bajo agua;
- volatilidad, VaR/CVaR y colas;
- cantidad de trades, turnover y exposición;
- fees, spread, slippage, funding/gas e impacto;
- OOS, walk-forward, estabilidad por régimen y por activo.

### Métricas específicas de ejecución

- fill ratio, partial-fill ratio, reject/cancel rate;
- latencia señal→orden, orden→ack y ack→fill;
- market impact y adverse selection;
- para estrategias binarias: paired-fill ratio, residual exposure, settlement PnL y capital bloqueado.

### Métricas operativas

- disponibilidad de datos y adaptadores;
- fallos de API y reinicios;
- estado del watchdog/risk lock;
- retraso entre snapshot y decisión;
- reproducibilidad del experimento;
- antigüedad del último resultado OOS.

No se selecciona la estrategia solo por mayor Sharpe. La política debe considerar rendimiento neto, drawdown, robustez, capacidad, correlación, liquidez y diversidad.

## 10. Riesgo, asignación y seguridad

1. Evaluation Gate decide aptitud estadística; no decide cuánto capital arriesgar.
2. Un asignador de estrategias posterior debe considerar correlación entre estrategias, exposición común, liquidez, capacidad, concentración por venue y pérdida agregada.
3. `cores/capital/risk.py` y `cores/capital/allocation.py` se reutilizan solo en el ámbito que ya implementan; no se presume que proporcionen sizing intratrade.
4. Los límites de FreqAI continúan en su configuración/política dedicada. El laboratorio no puede modificarlos.
5. Cada adaptador mantiene su propio gate de órdenes y debe reflejar sus capacidades en `_capabilities.py`.
6. Paper trading solo se permite cuando la capacidad está declarada y probada como paper; por defecto, todo adaptador desconocido es denegado.
7. Todas las escrituras LIVE requieren el permiso existente, grant válido y gate inmediato dentro del adaptador. Ningún agente posee credenciales ni grant.
8. El kill switch global y los risk locks tienen prioridad sobre el scheduler, los agentes y el allocator.
9. Procesos, experimentos y sesiones deben ser identificables tras restart; nunca se mata un PID sin verificar identidad.
10. Logs no contienen secretos, tokens ni material de firma.

## 11. Evidencia e ingreso contable

Cada resultado lleva un nivel inequívoco:

- `RESEARCH`: hipótesis o cálculo preliminar.
- `BACKTEST`: simulación histórica.
- `PAPER`: ejecución simulada/forward.
- `LIVE_UNRECONCILED`: operación real aún no conciliada.
- `REALIZED_RECONCILED`: operación real conciliada.
- `CASH_RECEIVED`: retiro/payout confirmado en la cuenta o wallet destino.

Los niveles no se promueven automáticamente. El valor mostrado como “ganancia” debe etiquetarse y filtrarse por nivel.

Los experimentos y sesiones paper se guardan en el almacén del laboratorio, no como eventos de ingreso del ledger. Solo hechos financieros reconciliados generan eventos apropiados en `cores/ledger` (por ejemplo, operación/fee/payout según corresponda). Una equity curve de simulación no se registra como `exchange_trade` real ni como `payout_received`.

## 12. API y visibilidad propuestas

Los nombres son tentativos y deben alinearse con convenciones de routers existentes antes de implementarse:

- `GET /api/income-lab/strategies`
- `POST /api/income-lab/strategies`
- `GET /api/income-lab/experiments`
- `POST /api/income-lab/experiments`
- `GET /api/income-lab/experiments/{run_id}`
- `GET /api/income-lab/evaluations/{strategy_id}`
- `POST /api/income-lab/strategies/{strategy_id}/paper-start`
- `POST /api/income-lab/strategies/{strategy_id}/paper-stop`
- `GET /api/income-lab/sessions`
- `GET /api/income-lab/health`

Las APIs de escritura son internas y capability-gated. No se expone ningún endpoint LIVE dentro de las fases definidas aquí. Atlas debe mostrar estado, evidencia, costos, drawdown, gates y fecha de actualización; no solo PnL.

## 13. Scheduler y operación

El scheduler canónico está en `core/scheduler/jobs.py`. Los trabajos futuros deben:

- tener handler real, ID estable y ejecución idempotente;
- usar locks para evitar dos evaluaciones concurrentes del mismo run;
- persistir inicio, fin, estado y traceback;
- aplicar límites de CPU/memoria/tiempo;
- poder reanudarse tras restart sin duplicar operaciones;
- detenerse ante kill switch, falta de datos o lock de riesgo.

No programar agentes ni backtests intensivos en el proceso principal del API. Los workers de investigación deben estar aislados y ser cancelables.

## 14. Roadmap de implementación

Cada fase se considera incompleta hasta tener prueba reproducible, evidencia observable y actualización de los registros canónicos. Se limita cada cambio a la mínima cantidad de archivos y se reutiliza primero lo existente.

| Fase | Entregable | Criterio de salida |
|---|---|---|
| F0 — Especificación | Este documento, decisiones registradas y límites | Revisión de arquitectura y alcance aprobados |
| F1 — Evaluation Gate | Contratos mínimos + siete gates sobre fixtures sintéticos deterministas. Implementado: `core/quant/contracts.py`, `core/quant/evaluation.py`, `config/income_lab_gates.json`, `tests/test_income_lab_evaluation.py` (33 tests verdes con ruff) | Tests de leakage, costos, OOS, walk-forward, drawdown, DSR y decisión reproducible; sin API ni trading |
| F2 — Data Lab | Catálogo de datasets, manifiestos/hash, Parquet + DuckDB en entorno aislado. Implementado F2.1: `core/quant/data_lab.py` (ingesta pública read-only de klines Binance Spot, velas cerradas UTC, JSONL canónico inmutable, hash SHA-256, manifiesto de procedencia, detección de gaps/duplicados/desorden/OHLC inválido/valores no finitos). Implementado F2.2: publicación atómica (staging + rename; fallo deja `datasets/` vacío y staging limpio), reintentos acotados con `Retry-After` ante HTTP 429, backoff exponencial acotado (1/2/4 s, tope 8 s, máx. 3 reintentos) ante HTTP 5xx y errores transitorios de red, parada sin reintento ante HTTP 418, log JSONL por ingesta en `logs/binance_spot_public/<SYMBOL>/<INTERVAL>/` con parámetros, estado HTTP, filas y resultado. Validado con descargas reales (solo lectura, sin credenciales): BTC/USDT y ETH/USDT, intervalo 1d UTC, 1.500 velas cerradas (2022-11-07 → 2026-12-15), paginación 1000+500 velas en 2 solicitudes GET; segunda descarga del mismo rango devolvió el mismo manifiesto sin reescribir archivos. Tests: `tests/test_income_lab_data_lab.py` (38 offline + 2 live opt-in con `OWNEX_INCOME_LAB_LIVE_TEST=1`). Implementado backtest reproducible de TSMOM (`core/quant/backtest_tsmom.py`): señal trailing 365d sobre cierres diarios UTC, long/flat, peso igual entre activos con señal positiva, rebalanceo en cierre de fin de mes UTC con ejecución al open siguiente, costos provisionales 10 bps fee + 5 bps slippage por lado (no aprobados), reporte JSON determinista con hash SHA-256 escrito de forma atómica e inmutable. Validado sobre los datasets reales BTC/USDT y ETH/USDT (1.111 días, 37 rebalanceos, 26 trades, hash de reporte `sha256:8a416ced47e5…`); es simulación BACKTEST, no evidencia de ingresos ni aprobación del Evaluation Gate. Tests: `tests/test_income_lab_backtest_tsmom.py` (11 offline + 1 real opt-in). Modelo de costos/fills especificado en `docs/architecture/OWNEX_INCOME_LAB_COST_FILL_MODEL.md` (propuesta, pendiente de aprobación humana). Pendiente: Parquet/DuckDB en entorno cuantitativo aislado, catálogo multi-fuente, aprobación del modelo de costos/fills, integración con Evaluation Gate y split train/OOS/walk-forward | Reproducir un dataset y detectar gaps/duplicados/timestamps corruptos |
| F3 — Strategy adapters | Conectar el backtest actual y FreqAI; simulador local Polymarket; paper Hummingbot solo tras añadir modo paper seguro | Cada familia tiene datos y modelo de fills apropiados; capability matrix actualizada |
| F4 — Orquestador persistente | LabRun durable, workers supervisados, lifecycle iniciar/pausar/reanudar/detener, sesiones paper, exposición/correlación y límites globales. Implementado parcial: `core/quant/capital.py` (CapitalPolicy con Decimal exacto), `core/quant/runtime.py` (LabRun en SQLite, start/pause/resume/stop/emergency-stop idempotentes, leases, heartbeat, recovery, solo modo SUPERVISED), `tests/test_income_lab_runtime.py` (26 tests verdes). Pendiente: workers supervisados, sesiones paper, exposición/correlación y límites globales | Restart/recovery, heartbeat, leases, idempotencia, stop y risk lock probados sin duplicar workers/sesiones |
| F5 — Frontend | Wizard de presupuesto/riesgo/autonomía + dashboard Income Lab responsive | Iniciar/pausar/reanudar/detener con estado backend persistente y observabilidad real |
| F6 — Research agents | Agentes Scout/Researcher/Critic/Validator con sandbox y propuestas | Generan experimentos reproducibles; no tienen permisos de órdenes ni merge |
| F7 — Forward paper | Al menos 30 días de forward paper y muestra definida por familia | Reporte de estabilidad, net PnL paper, costos reales estimados, fallos y límites; revisión humana |

**Ninguna fase de esta hoja de ruta activa LIVE.** Un proyecto futuro de LIVE requiere una especificación separada, revisión de seguridad, evidencia de paper suficiente y aprobación humana explícita.

## 15. Criterios de aceptación global

OWNEX Income Lab no se declara DONE hasta que:

- [ ] Estrategia, dataset, experimento y resultado tienen IDs/versiones persistentes.
- [ ] Un run puede reproducirse con el mismo código, datos, costos y parámetros.
- [ ] Los siete gates producen resultados explicables y versionados.
- [ ] Leakage/lookahead y resultados no finitos bloquean aprobación.
- [ ] La simulación modela el tipo de ejecución correcto para cada familia.
- [ ] No se puede iniciar paper sobre un adaptador sin capacidad paper verificada.
- [ ] Risk lock y kill switch prevalecen sobre todos los componentes.
- [ ] Reiniciar OWNEX no duplica sesiones ni pierde resultados.
- [ ] Atlas expone el estado real del backend y sus limitaciones.
- [ ] Simulado, paper, real no conciliado, realizado y cobrado se muestran separados.
- [ ] Tests, logs y una ejecución end-to-end reproducible acompañan cada fase.

## 16. Decisiones pendientes antes de F1/F2

1. **Universo inicial:** mantener BTC/USDT Spot como baseline FreqAI y añadir Polymarket binario como experimento independiente; Hummingbot queda bloqueado hasta paper seguro.
2. **Política de gates:** aprobar umbrales iniciales por familia, no una regla universal.
3. **Datos:** confirmar proveedores/retención/licencia y frecuencia; OHLCV frente a L2 depende de la estrategia.
4. **Persistencia:** metadata en DB canónica + Parquet/DuckDB para datos/analítica; evaluar MLflow solo cuando haga falta.
5. **Presupuesto de cómputo:** límites por experimento, concurrencia y ejecución de agentes.
6. **UI:** decidir si Income Lab vive como sección dentro de Investment Hub/Atlas o como vista propia de OWNEX.
7. **Promoción LIVE:** fuera de este alcance y requiere aprobación explícita futura.

## 18. Capital configurable: no existe un monto universal de 25 USD

El laboratorio debe admitir un presupuesto elegido por el usuario, expresado en la moneda de cuenta o de simulación. **25 USDT no es el límite ni el monto obligatorio de OWNEX Income Lab.** Es únicamente el valor inicial del piloto FreqAI documentado en `core/investment/freqai/README.md`; el stake máximo de 10 USDT también pertenece a ese perfil concreto.

Requisitos:

- El usuario puede ingresar cualquier importe positivo permitido por precisión monetaria, fuente de capital y venue. No se codifica un mínimo global ni se impone un máximo global de 25 USD.
- Capital configurado, capital disponible, capital reservado, capital asignado, capital comprometido y capital efectivamente utilizado son campos separados.
- No se asigna automáticamente todo el saldo visible de una cuenta. El usuario indica explícitamente el presupuesto máximo que autoriza para el laboratorio y para cada estrategia.
- Un perfil puede trabajar con 10 USD, 25 USD, 100 USD, 1.000 USD o un importe mayor, siempre que el mercado y el adaptador permitan el tamaño mínimo y la precisión correspondiente. Estos ejemplos no constituyen una recomendación de inversión.
- Antes de aceptar un presupuesto se comprueban mínimos de orden/notional, cantidad mínima, step size, fees, spread, gas, costes de conversión, liquidez y posibilidad de diversificar. Si el importe no permite una ejecución válida, la UI explica por qué y ofrece investigación/backtest sin ejecución.
- La política monetaria usa decimal exacto (Decimal/fixed-point), nunca igualdad o acumulación basada en floats binarios.
- El tamaño de cada posición se deriva de límites de riesgo absolutos y porcentuales, no de porcentajes de capital elegidos por un agente.
- Cada estrategia recibe un subpresupuesto y un límite de exposición. La suma de asignaciones no puede superar el presupuesto autorizado menos reservas y costes estimados.
- Cambiar el capital no reescribe experimentos previos; una nueva política crea una versión nueva de configuración y se aplica a nuevas sesiones.
- Las cuentas conectadas pueden mostrar saldo de solo lectura, pero el saldo total nunca se considera presupuesto autorizado por defecto.

### Contrato CapitalPolicy (conceptual)

| Campo | Propósito |
|---|---|
| `policy_id/version` | Identidad inmutable de la política |
| `source_account_ref` | Cuenta/wallet seleccionada, si existe; nunca incluye credenciales |
| `budget_amount` / `budget_currency` | Importe máximo autorizado por el usuario |
| `reserved_amount` | Reserva no asignable |
| `allocated_amount` | Suma de subpresupuestos vigentes |
| `max_per_strategy` | Techo absoluto y/o porcentual por estrategia |
| `max_open_exposure` | Exposición agregada permitida |
| `daily_loss_limit` / `weekly_loss_limit` | Límites de pérdida absolutos y porcentuales |
| `max_drawdown` | Límite de drawdown del presupuesto de la sesión |
| `venue_constraints_snapshot` | Mínimos, precision, fees y restricciones consultadas |
| `created_by/approved_at` | Usuario y confirmación explícita |

No se debe aceptar capital sin moneda, ámbito (paper/live-review), fuente o tipo de saldo y versión de límites. La política de Income Lab no puede debilitar la política interna de un adaptador; siempre prevalece el límite más estricto.

## 19. Modo semiautomático continuo (hasta detenerlo)

La opción principal del producto será **“Iniciar laboratorio supervisado”**. Una vez iniciada, la sesión permanece activa en backend hasta que el usuario la pause o detenga explícitamente. Cerrar el navegador, cambiar de página o apagar el frontend no detiene por sí solo el worker. El estado y los trabajos pendientes deben persistir y recuperarse tras reinicios.

### Alcance de autonomía

Mientras el modo esté activo, OWNEX puede:

1. Buscar fuentes y proponer hipótesis nuevas.
2. Preparar experimentos y ejecutar backtests dentro de límites de cómputo.
3. Ejecutar los siete gates, revisión adversarial y re-evaluaciones programadas.
4. Ordenar candidatas por robustez, evidencia, capacidad y riesgo.
5. Iniciar o mantener paper trading solo para adaptadores declarados y probados como paper.
6. Monitorear sesiones paper, alertar sobre anomalías, detener nuevas entradas por límites y preparar informes.
7. Reintentar tareas de investigación idempotentes con límites finitos y registrar cada intento.

No puede, por iniciativa propia:

- habilitar LIVE, crear/renovar grants, cambiar permisos o quitar el kill switch;
- cambiar el capital autorizado, superar subpresupuestos o ampliar límites de riesgo;
- mover, depositar o retirar fondos;
- promover resultados sintéticos/backtest a PnL real;
- desplegar código, instalar dependencias en el entorno principal o fusionar ramas;
- reanudar una estrategia bloqueada por riesgo sin revisión/reseteo humano.

### Controles de sesión

| Acción | Comportamiento |
|---|---|
| **Iniciar** | Crea una `LabRun` persistente, valida políticas/capacidades y arranca el worker |
| **Pausar** | No programa nuevas investigaciones ni nuevas entradas; deja que los trabajos cancelables terminen y conserva el estado |
| **Reanudar** | Continúa desde el checkpoint, comprobando versión de política, salud y locks |
| **Detener** | Deja de crear trabajos, cancela tareas cancelables, detiene paper sessions de forma ordenada y marca la sesión como STOPPED; no se auto-reinicia |
| **Parada de emergencia** | Activa el kill switch global de órdenes reales, bloquea nuevas entradas y escala la intervención; no borra evidencia ni locks |

La parada normal no debe deshabilitar protecciones de riesgo. Si un paper engine tiene posiciones simuladas abiertas, su comportamiento de cierre debe estar definido por la política de sesión; la UI debe explicarlo antes de detener. Cualquier futura sesión LIVE necesitaría una especificación y autorización separadas.

### Persistencia y recuperación

- `LabRun` almacena `run_id`, estado, configuración y `CapitalPolicy` versionados, hora de inicio, último heartbeat, worker/lease, checkpoint, próximo ciclo, límites de recursos, resumen y causa de parada.
- Workers fuera del proceso FastAPI; scheduler coordina los ciclos y colas persistentes.
- Leases y claves de idempotencia impiden doble ejecución tras restart o reconexión.
- Heartbeat periódico y detección de worker huérfano; si no hay certeza del estado, pasar a `NEEDS_ATTENTION` y no crear nuevos trabajos/órdenes.
- Stop/Pause son operaciones idempotentes. La UI muestra “solicitud enviada” hasta recibir confirmación del backend; nunca finge que una parada se completó.
- “Hasta que lo detengas” significa continuidad mientras el servicio anfitrión esté disponible y saludable. Si la máquina/servidor está apagado, sin red o en mantenimiento, la UI debe mostrarlo como no disponible, no como activo.

### Estados de LabRun

`IDLE → STARTING → ACTIVE ↔ PAUSED → STOPPING → STOPPED`

Estados laterales: `DEGRADED`, `NEEDS_ATTENTION`, `FAILED`. Cualquier estado no reconocido falla cerrado.

### Límites de trabajo continuo

El usuario puede configurar máximos de workers simultáneos, experimentos nuevos por ciclo/día, horas de cómputo, memoria, almacenamiento, llamadas API y presupuesto de proveedores IA. “Continuo” no significa loops ilimitados: cada tarea tiene timeout, presupuesto, reintentos finitos y criterios de parada. Al agotarse un presupuesto no financiero, se pausa la actividad que lo consume y se informa al usuario sin alterar capital.

## 20. Experiencia de usuario y frontend

La especificación visual y de interacción complementaria vive en `docs/architecture/OWNEX_INCOME_LAB_UX_SPEC.md`. Es parte de esta arquitectura y no una app separada.

Decisiones obligatorias:

- Una página propia integrada en Investment Hub, accesible desde la navegación existente; no una segunda aplicación ni una consola de terminal.
- Vista simple por defecto. Los términos cuantitativos, parámetros y logs avanzados se muestran en secciones “Detalles”.
- Wizard corto para definir presupuesto, límites, mercados, estrategia y nivel de autonomía antes de iniciar.
- Un único estado global visible y botones primarios para Iniciar, Pausar, Reanudar y Detener; la parada de emergencia se separa visual y funcionalmente.
- Dashboard de actividad continua: uptime, último heartbeat, etapa actual, workers, siguiente ciclo, investigaciones, estrategias en prueba, sesiones paper y alertas.
- Capital, exposición y resultados separados por evidencia: backtest, paper, real sin conciliar, real conciliado y dinero recibido.
- Toda cifra monetaria muestra moneda, fuente, fecha/antigüedad y procedencia. No se muestran ROI o rentabilidades esperadas sin evidencia.
- Accesible y responsive para desktop y móvil; acciones peligrosas requieren confirmación contextual, y controles críticos no dependen de hover.
- Reutiliza `AppLayout.vue`, `AppSidebar.vue`, `InvestmentHub.vue`, `Trading.vue`, `src/lib/api.ts`, componentes `src/components/ui/` y tokens de `src/design/OWNEX_DesignSystem.md`; no instala un template nuevo.
- La vista no debe ampliar aún más `InvestmentHub.vue` (ya es una página grande con múltiples tabs): implementar una página/componente dedicado y una ruta hija del Investment Hub cuando empiece la fase de frontend.
- No reutilizar los importes fijos o mensajes ROI estáticos de componentes de inversión existentes como datos ni como UX. Todo importe y resultado viene de configuración/estado real del backend.

## 21. Criterios de aceptación UX y operación continua

- [ ] Un usuario puede completar el setup desde el frontend sin editar archivos de configuración ni conocer Freqtrade/VectorBT/Hummingbot.
- [ ] El usuario puede establecer un presupuesto propio no limitado a 25 USDT y ver restricciones reales de cada venue antes de iniciar.
- [ ] Ningún saldo conectado se convierte automáticamente en presupuesto autorizado.
- [ ] El usuario inicia el modo semiautomático una sola vez y ve el ciclo continuar aunque cierre el navegador.
- [ ] Pausar, reanudar, detener y emergencia producen estados backend confirmados y sobreviven al reinicio.
- [ ] El dashboard informa heartbeat, worker, último/ próximo ciclo, trabajos activos, alertas y motivo de degradación.
- [ ] No hay ejecuciones duplicadas tras restart/retry.
- [ ] El laboratorio no habilita LIVE ni cambia límites/grants al estar en modo semiautomático.
- [ ] La UI no presenta backtest/paper como dinero real ni mezcla monedas.
- [ ] La vista funciona en desktop y móvil, con estados loading/empty/error/offline y teclado/lectores de pantalla.

## 22. Referencias técnicas

- OWNEX canonical components: `docs/architecture/CANONICAL_COMPONENTS.md`
- OWNEX architecture map: `docs/architecture/ARCHITECTURE_MAP.md`
- FreqAI pilot and operational constraints: `core/investment/freqai/README.md`
- Adapter capability matrix: `core/investment/adapters/_capabilities.py`
- Permission ladder: `cores/connections/permissions.py`
- Quant research adapter: `core/investment/adapters/quant_research_adapter.py`
- Hummingbot adapter: `core/investment/adapters/hummingbot_adapter.py`
- Polymarket CLOB adapter: `core/investment/adapters/polymarket_clob_adapter.py`
- Freqtrade: https://github.com/freqtrade/freqtrade
- Hummingbot: https://github.com/hummingbot/hummingbot
- VectorBT: https://github.com/polakowo/vectorbt
- Backtrader: https://github.com/mementum/backtrader
- FinRL: https://github.com/AI4Finance-Foundation/FinRL
- Quant Desk 24/7 (referencia de metodología, no runtime aprobado): https://github.com/Carm1ne6/quant-desk-24-7

---

**Declaración de estado:** este documento define una arquitectura propuesta. No significa que los módulos descritos ya estén implementados, conectados, probados o sean rentables.
