# OWNEX Income Lab — evaluación de estrategias externas

> **Estado:** evaluación de investigación; no implica importación ni aprobación para paper.
> **Fecha:** 2026-12-16
> **Repositorio evaluado:** [Carm1ne6/quant-strategies](https://github.com/Carm1ne6/quant-strategies)
> **Revisión fijada:** `main` en `0338f66b88e6244a773ae98d2e17332cb0e8c92e` (2026-12-11).
> **Fuentes adicionales (bloque 2026-12-16):** [RitOnchain/awesome-claude-trading](https://github.com/RitOnchain/awesome-claude-trading) y [51bodila/quant-trading-math](https://github.com/51bodila/quant-trading-math); revisiones y licencias en §8.
> **Contrato OWNEX:** `core/quant/contracts.py` en la rama `feat/ownex-income-lab-f1`.

## 1. Resultado ejecutivo

El repositorio externo aporta implementaciones de señales cuantitativas, bots de datos y procedimientos de investigación. No es un motor listo para operar en Binance Spot: las estrategias se ejecutan principalmente sobre acciones/ETF estadounidenses con datos de Yahoo Finance, y el repositorio declara explícitamente sesgo de supervivencia en su universo de 65 acciones.

**Orden recomendado para investigación inicial:**

1. **AQR Time-Series Momentum (TSMOM)** — primera candidata de la familia `TREND`; tiene reglas compactas y una adaptación spot long/flat claramente definible.
2. **Turtle Trading** — segunda candidata `TREND`; proporciona entradas, salidas y stops explícitos, pero la variante Spot debe eliminar el corto y revisar piramidación/exposición.
3. **AQR Century Trend** — mantener como comparador/variante de robustez de TSMOM, no como estrategia independiente prioritaria porque comparte la misma idea de tendencia multi-horizonte.

Esto es una **priorización de ingeniería**, no un resultado de rentabilidad. Ninguna de las tres se considera validada, rentable o aprobada para paper por aparecer en el repositorio externo. Cada adaptación de Spot debe tener un `strategy_id`, versión, reglas y evidencia propios.

## 2. Criterio de comparación con `StrategySpec`

El contrato OWNEX exige declarar:

- `strategy_id`, `version` y una familia válida de `StrategyFamily`.
- `market_scope`, hipótesis y reglas explícitas de entrada/salida.
- `data_requirements` y `source_provenance`.
- `cost_model_id` y `risk_profile_id` no vacíos.
- `execution_adapter` no vacío y compatible con el mercado/modo solicitado.
- `created_by`.

La validación del contrato comprueba que estos campos estén declarados y que la familia pertenezca al enum. No demuestra por sí misma que los datos, costes, hipótesis o adaptador sean correctos.

Un experimento posterior debe crear un `ExperimentRun` inmutable con, entre otros, `dataset_id`, `dataset_hash`, `code_commit`, `parameters_hash`, motor/versión, rango temporal, `cost_model_id` y `fill_model_id`. El Evaluation Gate también exige procedencia, control de lookahead, holdout intacto y `n_trials` declarado. No se debe fabricar evidencia para completar campos faltantes.

## 3. Comparación de las 14 entradas

| Entrada externa | Clasificación para OWNEX | Qué implementa la ficha externa | Evaluación / decisión |
|---|---|---|---|
| `aqr-tsmom` | `TREND` | Signo del retorno de 12 meses por instrumento; tamaño inverso a volatilidad EWMA; rebalanceo mensual. Usa 16 ETF como sustitutos de futuros. | **Prioridad 1.** Reglas relativamente simples. La versión original es long/short; para Binance Spot crear una variante long/flat distinta. La versión original no equivale a una estrategia cripto Spot. |
| `turtle-trading` | `TREND` | Breakouts de 20/55 días, ATR/N, piramidación cada 0,5 N, stops 2 N y salidas por canales opuestos. | **Prioridad 2.** Buena candidata para probar reglas de salida y sensibilidad de fills. La ficha usa ETF sustitutos, admite cortos y hasta 2x gross; adaptar a Spot exige una versión nueva y límites propios, no copiar esos límites. |
| `aqr-century-trend` | `TREND` | Blend de señales de 1, 3 y 12 meses, volatilidad objetivo y rebalanceo mensual sobre ETF. | **Prioridad 3 / comparador.** Útil para comparar horizontes frente a TSMOM. No duplicar como estrategia independiente en la primera cohorte sin justificar diversificación incremental. |
| `aqr-momentum-rank` | Sin mapeo automático; posible subtipo de `TREND` | Momentum cross-sectional 2–12 meses, rank-weighted, long/short sobre 65 acciones. | **Diferir.** No es idéntico a time-series trend. Requiere decidir y documentar un subtipo cross-sectional y modelar borrow/short antes de clasificarlo. |
| `aqr-betting-against-beta` | Sin familia exacta actual | Factor BAB: long baja beta y short alta beta, ambos lados escalados a beta 1. | **Diferir.** Factor long/short, no tendencia clásica ni arbitraje estadístico por defecto. Requiere taxonomía/subtipo y costes de corto. |
| `pairs-trading-gatev` | `STAT_ARB` | Selección por distancia de pares, periodo de formación de 12 meses y trading de 6 meses; entrada cuando spread supera 2 desviaciones. | **Fase posterior.** La familia `STAT_ARB` no tiene perfil aprobado en el gate actual. Requiere costes de préstamo, ejecución de ambas patas y controles de disponibilidad/supervivencia del universo. |
| `avellaneda-lee-stat-arb` | `STAT_ARB` | Reversión de residuos sector-hedged, estimación OU y entradas/salidas por s-score. | **Fase posterior.** La propia ficha declara que su implementación no incluye borrow ni financiación. No evaluar con el perfil `TREND`; primero definir perfil STAT_ARB y costes de ambos lados. |
| `bollerslev-variance-risk-premium` | Sin familia exacta actual | Regresión de retorno futuro del S&P sobre VRP; regla propia alterna SPY y cash según predicción. | **Diferir.** No es una probabilidad de precio objetivo por el solo hecho de predecir retornos; no asignar `TARGET_PRICE_PROB` sin redefinir formalmente esa familia/objetivo. |
| `worldquant-101-alphas` | Una `StrategySpec` por alpha; familia según fórmula | Runner de 86 fórmulas sobre aproximadamente 65 acciones; usa OHLCV y cuatro años. Algunas fórmulas se omiten por datos ausentes y el VWAP puede ser aproximado. | **Fuente de hipótesis, no una estrategia única.** No registrar las 86 como una sola StrategySpec. Cada fórmula requiere reglas, familia, features, prueba y `n_trials` propios; controlar data mining y DSR. |
| `aqr-carry-currency` | Sin familia FX carry dedicada | Carry de nueve monedas contra USD, con diferencial de tasa a tres meses y rebalanceo mensual. | **Fuera de la primera cohorte.** Requiere mercado FX, tasas por moneda con frescura/procedencia controlada y un perfil de familia que hoy no existe. |
| `bridgewater-all-weather` | Capa de asignación de cartera, no señal alfa | Asigna riesgo entre cuatro entornos macro y grupos de ETF; rebalanceo mensual. | **No va al StrategySpec de señal.** Considerar más adelante como referencia para PortfolioPolicy/asignación, con validación independiente. |
| `fama-french-factors` | Benchmark / atribución de factores | Reconstruye SMB/HML, usa proxies ETF y mide exposiciones factoriales. | **Herramienta de benchmark/riesgo**, no candidata inicial de señal. Puede ayudar a explicar exposiciones y comparar resultados. |
| `thorp-kelly-sizing` | Sizing / política de posición, no señal | Calculadora Kelly y sizing fraccional sobre ETF; la ficha usa 0,5 Kelly por defecto y permite hasta 2x gross. | **No va al StrategySpec.** No delegar la autoridad de capital a Kelly ni permitir que reemplace `CapitalPolicy`, límites globales o aprobaciones humanas. |
| `almgren-chriss-execution` | Ejecución / modelo de impacto, no señal | Programa temporal de ejecución que intercambia coste esperado por riesgo; requiere supuestos de impacto y spread. | **Referencia para F3**, no estrategia candidata. Los parámetros asumidos deben calibrarse y validarse; no equivale a un fill model real. |

## 4. Primeras StrategySpec propuestas

Estas son plantillas de diseño; no son estrategias implementadas. Solo TSMOM tiene un `StrategySpec` declarativo creado: `config/income_lab_strategies/tsmom-binance-spot-long-flat.v0.1.0.json`, cargado por `core/quant/strategy_catalog.py` con estado `PROPOSED_NOT_READY_FOR_EXPERIMENT`. No es evidencia, no está aprobado para experimento ni para paper, y sus bloqueos están listados en el propio archivo.

### 4.1 TSMOM — prioridad 1

- **Familia:** `TREND` (perfil de gate actual: `directional_liquid`).
- **Hipótesis:** la persistencia de tendencia a 12 meses puede aportar una señal direccional; la señal debe ser refutable fuera de muestra y neta de costes.
- **Mercado inicial sugerido:** Binance Spot, barras diarias, universo pequeño y versionado de pares líquidos.
- **Reglas de la variante Spot:** retorno pasado de 12 meses positivo = exposición long; retorno no positivo = cash. Esto elimina el lado short de la fuente, por lo tanto debe registrarse como variante propia y no como reproducción exacta de TSMOM.
- **Datos:** OHLCV completo, UTC, velas cerradas, timestamps monotónicos, gaps/duplicados detectados, origen/proveedor, snapshot de universo y hash del dataset. No usar el universo ETF de Yahoo como si fuera cripto.
- **Costos:** fee real por tier de cuenta, spread, slippage, impacto según liquidez y restricciones de notional mínimo. Spot no tiene funding; si se crea una variante Perpetual, funding y reglas de liquidación deben añadirse en otro coste/riesgo profile.
- **Riesgo:** usar un `risk_profile_id` autorizado y `CapitalPolicy`; no heredar el 40% de volatilidad objetivo de la implementación de referencia como límite de riesgo de OWNEX.
- **Adaptador:** backtest aislado primero; después, únicamente un adaptador paper cuya capacidad esté verificada. No LIVE.
- **Proveniencia:** paper AQR citado por la skill externa, commit revisado del repositorio, URL/ruta de la implementación de referencia y commit OWNEX de la reimplementación.

### 4.2 Turtle — prioridad 2

- **Familia:** `TREND`.
- **Hipótesis:** breakouts de canales pueden capturar tendencias persistentes; la pérdida debe limitarse por reglas N/ATR evaluadas en muestras no vistas.
- **Reglas de fuente a preservar en la reproducción:** entradas System 1 (20 días) y System 2 (55 días), N basado en true range, adiciones cada 0,5 N, stops 2 N y salidas 10/20 días.
- **Variante Binance Spot:** solo long/cash; no short. Cualquier decisión de limitar o retirar piramidación, cambiar sizing o canales crea una nueva versión y debe anotarse como desviación del sistema de origen.
- **Datos/costos/riesgo/adaptador:** mismos controles de integridad de TSMOM; además verificar que el OHLCV sea suficiente para true range y que min-notional, fee, spread y slippage no hagan inviable la frecuencia de operación.

### 4.3 Century Trend — prioridad 3 / benchmark

- **Familia:** `TREND`.
- **Hipótesis:** comparar un blend de 1/3/12 meses contra TSMOM de 12 meses.
- **Uso inicial:** experimento comparativo con el mismo dataset, universo, costes y periodos temporales de TSMOM. Mantenerlo como candidato separado solo si aporta estabilidad/diversificación fuera de muestra; la similitud conceptual no demuestra independencia estadística.
- **Variante Spot:** la señal short original también debe convertirse explícitamente en long/cash o evaluarse con un adaptador distinto habilitado para cortos.

## 5. Bloqueos transversales antes de importar

1. **Datos incompatibles con el objetivo cripto:** el repositorio externo usa principalmente `yfinance`, ETF/acciones y tasas de fuentes públicas. No aporta una serie histórica verificable de Binance Spot/Perpetual para OWNEX.
2. **Sesgo del universo de acciones:** `strategies/_lib/universes.py` declara una lista fija de 65 large caps actuales y advierte sesgo de supervivencia. No usarla para afirmar resultados históricos libres de sesgo.
3. **Costes incompletos:** el helper compartido de backtest tiene un default de 5 bps; no sustituye el modelo por mercado de fees, spread, slippage, impacto, borrow o funding. Algunas fichas declaran explícitamente omisiones de financiación/borrow.
4. **Fill model:** las posiciones calculadas al close no prueban que la orden se habría ejecutado al precio supuesto. OWNEX debe asignar un `fill_model_id` verificable y probar gaps, latencia, liquidez y min-notional.
5. **Validación y multiplicidad:** las estrategias WorldQuant representan muchas hipótesis; `n_trials` debe reflejar todos los ensayos/selecciones relevantes, no solo el alpha finalmente elegido.
6. **Calibración de familia/frecuencia:** hoy el gate tiene perfil `directional_liquid` para `FREQAI`, `TREND` y `MEAN_REVERSION`; `STAT_ARB`, `MARKET_MAKING`, `BINARY_ARB`, `TARGET_PRICE_PROB` y `RL` no tienen perfil y deben devolver `NEEDS_MORE_DATA`. Los umbrales están marcados como provisionales. El perfil actual usa `periods_per_year=365`; no reutilizarlo para datos de acciones con 252 sesiones sin un perfil/calibración apropiado.
7. **Licencias y atribución:** el repositorio declara licencia MIT, pero las fichas identifican fuentes, proyectos dependientes y en el caso de WorldQuant indican que las fórmulas siguen siendo propiedad de sus autores/WorldQuant. No copiar en bloque: revisar licencia de cada dependencia/artefacto y reimplementar desde la fuente publicada con atribución adecuada.

## 6. Criterio de aceptación para la primera cohorte

Una estrategia de la primera cohorte no pasa a experimento solo por aparecer en esta lista. Antes de crear un `StrategySpec` definitivo se debe cumplir:

- Familia válida y semánticamente correcta, sin encajar a la fuerza señales no equivalentes.
- Mercado, venue, tipo Spot/Perpetual, símbolos, timeframe y dirección (long/flat o long/short) explícitos.
- Hipótesis, reglas, parámetros y desviaciones frente a la publicación documentados y versionados.
- Dataset reproducible con proveedor, timestamp, cobertura, universo, hash y revisión de calidad.
- `cost_model_id`, `fill_model_id`, `risk_profile_id` y `execution_adapter` presentes y compatibles con el scope.
- Separación train/OOS intacta, walk-forward, perturbaciones, `n_trials` completo y controles de lookahead.
- Gates F1 superados para la familia/perfil correspondiente antes de `APPROVE_PAPER`; sin excepción por resultados promocionales.
- Paper únicamente con capital y límites explícitamente autorizados; ningún avance a LIVE forma parte de este shortlist.

## 7. Fuentes revisadas

- Repositorio externo: https://github.com/Carm1ne6/quant-strategies
- Revisión fijada: https://github.com/Carm1ne6/quant-strategies/commit/0338f66b88e6244a773ae98d2e17332cb0e8c92e
- Contratos OWNEX: `core/quant/contracts.py`.
- Gate OWNEX: `core/quant/evaluation.py` y `config/income_lab_gates.json`.
- Código compartido de backtest externo: https://github.com/Carm1ne6/quant-strategies/blob/0338f66b88e6244a773ae98d2e17332cb0e8c92e/strategies/_lib/bt.py
- Universo externo: https://github.com/Carm1ne6/quant-strategies/blob/0338f66b88e6244a773ae98d2e17332cb0e8c92e/strategies/_lib/universes.py
- Las reglas, datos y desviaciones de cada estrategia se describen en su `strategies/<name>/SKILL.md` dentro de la revisión fijada.

## 8. Ampliación 2026-12-16: dos repositorios externos adicionales

Revisión de solo lectura de dos repositorios de GitHub. No se copió código ni se añadieron dependencias. Las revisiones quedaron fijadas por commit y licencia verificada en el propio archivo `LICENSE`.

| Repositorio | Revisión fijada | Licencia verificada | Qué aporta en realidad |
|---|---|---|---|
| [RitOnchain/awesome-claude-trading](https://github.com/RitOnchain/awesome-claude-trading) | `4c1ddb2f9cc33f467e179cd5efd3461968863919` (2026-12-09) | Doble: MIT para código (`code/`, `.claude/`) y CC BY 4.0 para contenido escrito (Markdown, tablas, prompts) | 44 fichas de estrategia en inglés (más traducciones `zh-CN/`, `ja/`), 13 backtests Python ejecutables en `code/strategies/`, guía `backtesting/` (pitfalls, métricas, checklist) y `code/qtlib.py` |
| [51bodila/quant-trading-math](https://github.com/51bodila/quant-trading-math) | `19e52378e8ac499bd833d51c35bb6efbadf4315c` (2026-12-10) | MIT (`LICENSE`, copyright 2026 51bodila) | 10 niveles de matemática cuantitativa: `qtmath/level01_probability.py` … `level10_research_ml.py`, `data/formulas.csv`/`.json` (50 fórmulas), `tests/` y un cliente MCP opcional |

### 8.1 `awesome-claude-trading` — evidencia estructural

- Fichas de estrategia: 44 archivos Markdown en `strategies/` (sin contar `README.md`), repartidas en commodities, crypto, currencies, equities, market-microstructure, multi-asset y options-volatility. Coincide con la afirmación del README.
- Backtests ejecutables: 13 scripts en `code/strategies/` (coincide con el README). El helper `code/qtlib.py` toma barras de Yahoo Finance, ejecuta con pesos objetivo y cobra costos sobre rotación (default 10 bps, 20 bps en el backtest cripto), y ofrece `rebalance_monthly`, `rank_long_only`, `rank_long_short` y un hold-out del 30 % en el reporte.
- Fichas cripto: solo 3 (`crypto/crypto-trend-following.md`, `crypto/crypto-cross-sectional-factors.md`, `crypto/funding-rate-basis.md`). El resto del catálogo es acciones, ETF, FX, commodities y opciones.
- El backtest cripto (`code/strategies/crypto_trend.py`) usa OHLC diario de Yahoo (`BTC-USD`, `ETH-USD`), media móvil de 50 días, volatilidad objetivo 40 % anual y costos de 20 bps. **No** usa klines de Binance ni velas UTC, y no cubre funding, slippage ni min-notional.

| Entrada de `awesome-claude-trading` | Clasificación OWNEX | Evaluación / decisión |
|---|---|---|
| `crypto-trend-following` (50 días + volatilidad objetivo) | `TREND` | **Fuente de hipótesis, no candidata nueva.** Es una variante de filtro de tendencia más corta que el TSMOM de 12 meses ya propuesto. Solo comparar si se declara como variante distinta; el 40 % de volatilidad objetivo es sizing de la fuente y no debe heredarse como riesgo OWNEX. |
| `crypto-cross-sectional-factors` (size y momentum 1–4 semanas) | Sin familia exacta (cross-sectional) | **Diferir.** Requiere universo cross-sectional, datos de market cap y sesgo de supervivencia declarado por la propia ficha; en Spot no hay lado short. |
| `funding-rate-basis` (spot long + perp short) | Sin familia exacta (carry) | **Fuera de alcance actual.** Necesita perpetuales, funding ladder y dos patas; incompatible con el piloto Binance Spot long/flat. Anotar como referencia futura. |
| `multi-asset/time-series-momentum` (ficha TSMOM) | `TREND` | **Duplicado conceptual** del `aqr-tsmom` ya evaluado en §3. Usar como segunda fuente de reglas/fallos conocidos para el mismo `StrategySpec` (`tsmom-binance-spot-long-flat`), no como estrategia adicional. |
| Resto de fichas (acciones, ETF, FX, commodities, opciones, microestructura) | Sin mapeo al piloto Spot | **No aplica** al primer cohorte; el mercado y los datos no coinciden con Binance Spot. |
| `backtesting/pitfalls.md`, `backtesting/metrics.md`, `backtesting/checklist.md` | Material de método | **Uso interno de investigación.** Sirven como checklist de revisión del Evaluation Gate; no son código ni evidencia de resultados. |

### 8.2 `quant-trading-math` — evidencia estructural y utilidad para el Gate

Cifras verificadas en la revisión fijada `19e52378`:

- `data/formulas.csv` y `data/formulas.json`: 50 fórmulas.
- `qtmath/level01`…`level10`: 166 definiciones `def`, de las cuales 150 son públicas (sin guion bajo) y 16 privadas. El README declara 152 funciones Python: la cifra de la descripción externa (148) y el badge (152) no coinciden con el conteo de `level*.py`, así que **no se toma ninguna de las dos como verdad**; el inventario real es el conteo de código.
- Tests: `pytest --collect-only` recolecta **226 tests** en `tests/` (coincide con el README). No se ejecutaron.
- Dependencias declaradas: numpy y scipy. No están en `requirements` de OWNEX y no se agregaron.
- Incluye `qtmath/mcp_server.py` (servidor MCP) y `qtmath/check.py` (CLI `qtmath-check`). **Ninguno se va a usar**: el Gate es código propio y no se conecta a MCP.

Funciones con relación directa a los controles actuales del Evaluation Gate:

| Función (archivo) | Uso en el Gate OWNEX |
|---|---|
| `deflated_sharpe_ratio`, `probabilistic_sharpe_ratio`, `expected_max_sharpe` (`level10_research_ml.py`) | Corresponden a `min_dsr=0.95` y al control de múltiples pruebas (`n_trials`) del perfil `directional_liquid`. Candidatas a verificación independiente de la implementación propia. |
| `walk_forward_splits` (`level10_research_ml.py`) | Comparar con `min_walk_forward_windows=3` y `min_positive_walk_forward_ratio=0.6`. |
| `sharpe_t_stat`, `sharpe_t_stat_autocorr`, `sharpe_p_value`, `periods_for_t_stat` (`level02_statistics.py`) | Significancia del Sharpe, incluida autocorrelación; hoy no hay control de autocorrelación en el Gate. Posible mejora futura documentada. |
| `prob_at_least_one_false_win`, `bonferroni_alpha`, `expected_false_wins`, `tests_for_false_win_prob` (`level02_statistics.py`) | Cuantificar falsos positivos por múltiples pruebas; complementa `n_trials`. |
| `max_drawdown` (`level08_portfolio_risk.py`) | Verificación cruzada de `max_drawdown_pct=8`. |
| `parametric_var`, `kelly_continuous` (`level08_portfolio_risk.py`) | Referencia de riesgo y sizing. **No** reemplazan `CapitalPolicy` ni autorizan tamaño de posición. |

**Decisión:** ningún código externo se incorpora todavía. Antes de reutilizar una fórmula habría que reimplementarla o aislarla con tests propios, comparar sus convenciones (anualización 252 vs 365, `rf`, convención de periodos) con el perfil `directional_liquid`, y medir el efecto con fixtures deterministas. Cualquier cambio de umbrales del Gate sigue una decisión humana aparte.

### 8.3 Cobertura de familias `StrategyFamily` en `awesome-claude-trading`

Conteo de tarjetas revisado en la revisión `4c1ddb2f`: 44 fichas en total (sin contar `README.md` por carpeta).

| Familia OWNEX | Tarjetas relacionadas en el repo | Estado para el piloto Binance Spot long/flat |
|---|---|---|
| `TREND` | `crypto/crypto-trend-following`, `multi-asset/time-series-momentum`, `multi-asset/dual-momentum`, `multi-asset/trend-filter-asset-allocation`, `currencies/currency-momentum`, `commodities/commodity-momentum`, `equities/industry-momentum` | Única familia con fichas cripto utilizables |
| `MEAN_REVERSION` | `equities/short-term-reversal` (acciones), `equities/pairs-trading` (convergencia de pares) | Requiere venta en descubierto y universo de acciones |
| `STAT_ARB` | `equities/pairs-trading`, `equities/pca-statistical-arbitrage` | Requiere cortos y datos de acciones; `STAT_ARB` no tiene perfil de Gate aprobado |
| `MARKET_MAKING` | `market-microstructure/market-making` | Requiere libro L2, tarifas maker y colas de inventario; familia sin perfil de Gate |
| `BINARY_ARB` | Sin tarjeta específica de arbitraje de conjunto completo (`YES + NO < 1`). `prediction-market-mispricing` menciona arbitraje entre venues como forma de arbitraje | No cubierto |
| `TARGET_PRICE_PROB` | `market-microstructure/prediction-market-mispricing` (probabilidad propia vs precio en Polymarket/Kalshi) | Familia sin perfil de Gate; requiere datos de mercados de predicción |
| `RL` | No hay tarjetas de aprendizaje por refuerzo (`grep` de "reinforcement" sin coincidencias en `strategies/`) | No cubierto |
| `FREQAI` | No hay tarjetas; FreqAI es framework propio de OWNEX | No aplica al repo |

### 8.4 Candidatas con la ficha completa exigida

Campos: identificador, repo y commit de origen, familia, compatibilidad con `StrategySpec`, datos/temporalidad, costos, evidencia de backtest, riesgos de leakage/overfitting/selección, complejidad de integración, tests adicionales y decisión.

| Campo | `crypto-trend-following` | `multi-asset/time-series-momentum` | `crypto-cross-sectional-factors` | `funding-rate-basis` | `equities/pairs-trading` | `market-making` | `prediction-market-mispricing` |
|---|---|---|---|---|---|---|---|
| Origen | `awesome-claude-trading` @ `4c1ddb2f` — `code/strategies/crypto_trend.py` | mismo repo @ `4c1ddb2f` — `strategies/multi-asset/time-series-momentum.md` | mismo repo @ `4c1ddb2f` — `strategies/crypto/crypto-cross-sectional-factors.md` | mismo repo @ `4c1ddb2f` — `strategies/crypto/funding-rate-basis.md` | mismo repo @ `4c1ddb2f` — `code/strategies/pairs_trading.py` | mismo repo @ `4c1ddb2f` — `strategies/market-microstructure/market-making.md` | mismo repo @ `4c1ddb2f` — `strategies/market-microstructure/prediction-market-mispricing.md` |
| Familia | `TREND` | `TREND` | Sin familia exacta (cross-sectional) | Sin familia exacta (carry) | `STAT_ARB` | `MARKET_MAKING` | `TARGET_PRICE_PROB` |
| Compatibilidad `StrategySpec` | Alta como variante declarada de `tsmom-binance-spot-long-flat`: mismo `market_scope` Spot long/flat; requiere `strategy_id` y `version` propios y quitar el sizing de volatilidad objetivo | Baja: es la misma idea del TSMOM ya propuesto (`aqr-tsmom`); sirve como segunda fuente de reglas, no como spec nuevo | Baja: falta `market_scope` multi-activo con ranking relativo y datos de capitalización | Nula en Spot long/flat: exige perpetuales y dos patas | Media: exige cortos, que el piloto no permite | Baja: exige cotizaciones propias, inventario y datos L2 | Media: exige datos de Polymarket/Kalshi y calibración de probabilidades |
| Datos y temporalidad | OHLC diario; el script usa Yahoo (`BTC-USD`, `ETH-USD`); OWNEX usaría datasets Data Lab Binance Spot 1d UTC | OHLC mensual/diario, universo multi-activo (el repo usa ETF) | OHLC semanal/mensual + capitalización y universo vivo | Funding de perpetuales + spot (dos patas) | Precios diarios de dos acciones/ETF | Libro L2, trades, estado de inventario | Precios de contratos binarios y eventos |
| Costos y slippage | Script: 10 bps por rotación (20 bps en el backtest cripto); OWNEX aplicaría su modelo provisional documentado (15 bps por lado) | Sin costos en la ficha | No modelados en la ficha | No modelados | Script con costos por rotación (`code/qtlib.py`) | Tarifas maker/taker y adverse selection no cuantificadas | Fees y spread mencionados, sin cifra |
| Evidencia de backtest | Script ejecutable con hold-out del 30 % en `code/qtlib.py`; es evidencia del autor, no independiente | Ninguna en el repo | Ninguna | Ninguna | Script ejecutable; evidencia del autor | Ninguna | Ninguna |
| Riesgos de leakage / overfitting / selección | `MA(50)` y vol objetivo 40 % sin OOS externo; riesgo de usar el close de señal como precio de fill si se adapta mal; universo de 2 activos | Duplicado del TSMOM ya evaluado; sesgo de selección de parámetros | Sesgo de supervivencia declarado por la ficha; rotación de universo | Dependencia de funding y de dos patas simultáneas | Selección de pares ex post; rupturas estructurales | Adverse selection; colas de inventario | Calibración de probabilidad y sesgo de favorito-longshot |
| Complejidad de integración | Baja: variante del motor TSMOM | Nula (ya existe la spec) | Alta | Alta | Alta | Alta | Alta |
| Tests adicionales que necesitaría | Timing open `d+1`, exposición ≤ 1, costos, no lookahead, comparación contra TSMOM de 365d | Ninguno nuevo | Universo con supervivencia, ranking sin lookahead | Dos patas, funding, inventario | Cortos y préstamo, costos de borrow | Datos L2, latencia, fills parciales | Calibración de probabilidades, fees, liquidez |
| Decisión | **Investigar primero** solo como variante declarada y con OOS propio | **Reserva** como referencia de reglas y fallos conocidos | **Reserva** | **Descartar** para Spot long/flat | **Reserva** hasta que exista perfil `STAT_ARB` | **Reserva** | **Reserva** |

### 8.5 Métodos de `quant-trading-math`: supuestos, límites y posible ubicación en OWNEX

| Método (`archivo`) | Supuestos | Limitaciones | Ubicación posible en OWNEX |
|---|---|---|---|
| `sharpe_ratio`, `annualize_sharpe` (`level08`) | Retornos i.i.d., `rf` constante | Escala por raíz del número de periodos; la convención 252 vs 365 cambia el valor | Contraste de `sharpe_ratio` del Gate |
| `sharpe_t_stat`, `sharpe_t_stat_autocorr`, `sharpe_p_value`, `periods_for_t_stat` (`level02`) | Aproximación normal/asintótica; la variante con autocorrelación corrige el error estándar | No prueba causalidad ni reemplaza OOS | Mejora futura del Gate (hoy sin control de autocorrelación) |
| `probabilistic_sharpe_ratio`, `deflated_sharpe_ratio`, `expected_max_sharpe` (`level10`) | Aproximación normal para el máximo esperado de `n_trials` pruebas | Depende de que `n_trials` sea honesto; sensible a colas y a la longitud de la muestra | Control `min_dsr` (G7) |
| `prob_at_least_one_false_win`, `bonferroni_alpha`, `expected_false_wins`, `tests_for_false_win_prob` (`level02`) | Pruebas independientes o corrección de Bonferroni | Conservador con pruebas correlacionadas | Complemento de `n_trials` en el Gate |
| `walk_forward_splits` (`level10`) | Ventanas contiguas y ordenadas | No purga ni aplica embargo por sí sola | Comparar con `min_walk_forward_windows` (G5) |
| `lag_signal`, `strategy_returns` (`level10`) | Serie ordenada por tiempo | No detecta leakage por uso de datos futuros en features | Checklist de la revisión adversarial |
| `survivorship_bias` (`level10`) | Estima el impacto de excluir activos delisted | Solo cuantifica; no corrige el dataset | Investigación de universe snapshot |
| `max_drawdown` (`level08`) | Curva de equity compuesta | No mide duración bajo agua | Verificación cruzada de G4 |
| `parametric_var`, `parametric_es` (`level08`) | Distribución normal de retornos | Subestima colas gruesas | Métrica de riesgo referencial; el perfil usa drawdown |
| `kelly_bet_fraction`, `kelly_continuous` (`level08`) | Edge y volatilidad estimados con precisión | Sobreapuesta si el edge está sobreestimado | Referencia de riesgo. **No** define tamaño: manda `CapitalPolicy` |
| `fit_gaussian_hmm`, `hmm_filter`, `stationary_distribution`, `expected_duration` (`level10`) | Proceso de Markov oculto gaussiano | Requiere scipy/numpy; riesgo de sobreajuste de estados | Investigación de régimen, no Gate |

Referencias de método de `awesome-claude-trading` (solo lectura, sin código importado): `backtesting/pitfalls.md`, `backtesting/metrics.md`, `backtesting/checklist.md`, `risk/kelly.md` (recomienda medio Kelly o menos), `risk/position-sizing.md`, `risk/drawdowns-and-crashes.md`.

**Selección priorizada para la próxima etapa (pequeña y justificada):**

1. `crypto-trend-following` como **variante declarada** de TSMOM (filtro 50 días) en `StrategySpec` propio, con OOS separado y comparación contra el TSMOM de 365 días. Bloqueos: costos aprobados, split train/OOS definido, decisión humana de universo.
2. Métodos `sharpe_t_stat_autocorr`, `prob_at_least_one_false_win` y `deflated_sharpe_ratio` como **verificación independiente** del Gate en pruebas con fixtures deterministas. Bloqueos: reimplementación propia con tests, decisión humana antes de tocar umbrales.
3. `equities/pairs-trading` queda en reserva solo como referencia hasta que exista perfil `STAT_ARB` y capacidad de cortos; no entra al piloto.

Ninguna de estas decisiones modifica el código, los umbrales ni el estado `READY` de ninguna estrategia.

## 9. Fuentes adicionales revisadas (bloque 2026-12-16)

- https://github.com/RitOnchain/awesome-claude-trading (revisión `4c1ddb2f9cc33f467e179cd5efd3461968863919`); `LICENSE`, `README.md`, `strategies/**/*.md`, `code/qtlib.py`, `code/strategies/*`, `backtesting/*`, `risk/*`.
- https://github.com/51bodila/quant-trading-math (revisión `19e52378e8ac499bd833d51c35bb6efbadf4315c`); `LICENSE`, `README.md`, `qtmath/level*.py`, `tests/` (226 tests recolectados, no ejecutados), `data/formulas.csv`.

## 10. Backlog de investigación 2026-12-17: arbitraje entre venues y prediction markets

Fuente: seis publicaciones de X (red social) compartidas por el usuario. **Grado de verificación bajo:** los posts originales no se recuperaron completos; el material llega por páginas públicas y espejos. Las cifras de rentabilidad son afirmaciones de los autores, no resultados independientes. Este bloque es solo un registro de investigación: no agrega dependencias, no incorpora código, no cambia contratos ni umbrales y no habilita trading.

| # | Autor / tema | Qué propone | Estado de verificación | Relevancia para OWNEX |
|---|---|---|---|---|
| 1 | CryptoMavka — bots en Polymarket (mercados BTC de 5 y 15 min) | Miles de operaciones pequeñas comprando resultados de probabilidad muy baja; afirma > USD 512.000 | Sin verificar; faltan pérdidas, comisiones y capital real | `TARGET_PRICE_PROB`: microoperaciones y análisis de wallets |
| 2 | Goaty — prediction markets | Estrategias en Polymarket (liquidaciones especiales); una revisión independiente encontró afirmaciones exageradas | Post exacto no recuperado | Sin evaluación hasta identificar el mecanismo |
| 3 | 0xvacola — motor NEX y baja latencia | Matching NEX, latencias y diferencias entre feeds; pruebas con 6 fuentes desde AWS Irlanda y > 1 M de ticks | Parcial | Infraestructura de datos y frescura de precios, no estrategia |
| 4 | xMayeth — arbitraje Polymarket + Totalis | Comprar YES en una plataforma y NO en otra si la suma cuesta < USD 1; ejemplo: YES 24,5¢ + NO 64,8¢ = 89,3¢ (10,7¢ nominal). Bot de consulta y alertas | Parcial; el propio post advierte reglas de resolución y horarios distintos | `BINARY_ARB`: primer candidato de arbitraje entre venues |
| 5 | Recogard — repositorios y agentes | Agentes con estrategias, simuladores con datos históricos, análisis de wallets, bots de arbitraje/MM, dashboards | Post no recuperado; herramientas sin auditar | Dataset, backtesting y análisis de wallets |
| 6 | 0xTria — `arb.sh` y Perp DEX | Monitor de perpetuos y MCP para funding, spreads, costos de apertura/cierre y backtests de pares; afirma 62 exchanges y 46 Perp DEX; ≈ USD 760 semanales | Afirmaciones del autor, no validadas | `STAT_ARB` fuera de Spot: funding y spreads entre Perp DEX |

### 10.1 Tres líneas de investigación propuestas (backlog, no habilitadas)

1. **Cross-Venue Arbitrage Lab** (prioridad 1, candidato xMayeth):
   - Detectar precios incompatibles entre plataformas de predicción y calcular beneficio neto tras comisiones, spread y liquidez.
   - Modelar por separado las reglas de resolución, el oráculo y los horarios de cierre de cada mercado. Una suma < USD 1 no es arbitraje libre de riesgo.
   - Primera etapa: detección y simulación sin órdenes reales.
   - Bloqueos: perfil de Gate `BINARY_ARB` no existe (`families.BINARY_ARB = null`); datos históricos de ambas plataformas no disponibles en el Data Lab actual; sin modelo de resolución ni de costos aprobado.

2. **Perpetual Funding Arbitrage Lab** (prioridad 1, candidato 0xTria):
   - Comparar funding, spread, profundidad, comisiones y slippage entre venues; construir un monitor de solo lectura.
   - Primera etapa: monitor y backtest de pares con costos reales.
   - Bloqueos: el Data Lab actual solo ingiere Spot 1d; faltan datos de derivados (funding, open interest, L2); requiere modelo de dos patas y de inventario; familia `STAT_ARB` sin perfil de Gate.

3. **Prediction Market Intelligence** (prioridad 2, candidatos Recogard y CryptoMavka):
   - Analizar wallets, datasets históricos y patrones repetitivos; medir si las ganancias publicadas sobreviven a comisiones.
   - Primera etapa: investigación documental y datasets de solo lectura.
   - Bloqueos: ningún agente con permiso de ejecución sin auditoría de permisos y controles; sin fuente de datos aprobada.

### 10.2 Pendiente antes de avanzar

- Recuperar el texto original de los posts de Goaty, Recogard y CryptoMavka; sin eso no se evalúan mecanismos.
- Verificar por cuenta propia las cifras publicadas (comisiones, pérdidas, capital usado, drawdown).
- Decidir si el Income Lab admite derivados y mercados de predicción en el alcance; hoy el alcance aprobado es Binance Spot long/flat.
- Cualquier perfil de Gate para `BINARY_ARB` o `STAT_ARB` es una decisión humana aparte.

---

**Decisión:** incorporar TSMOM y Turtle como primeras hipótesis de investigación tras diseñar variantes compatibles con Spot; usar Century Trend como comparador. No importar todavía las demás entradas como estrategias ejecutables. Esta decisión no cambia permisos, capital autorizado, riesgo global ni el alcance de F1/F4. El bloque 2026-12-16 agrega fuentes de consulta y verificación (catálogo de estrategias y fórmulas estadísticas), sin nuevas dependencias, sin código importado y sin cambios al Gate. El bloque 2026-12-17 suma tres líneas al backlog de investigación (§10), no autorizadas y no implementadas.
