# OWNEX Income Lab — Modelo de costos y fills (spec)

> **Estado:** PROPUESTA TÉCNICA — pendiente de aprobación humana. Nada de este documento está aprobado todavía.
> **Ámbito:** simulación BACKTEST y PAPER del Income Lab (ver `OWNEX_INCOME_LAB_SPEC.md` §8).
> **Restricciones:** solo Spot, sin apalancamiento, sin venta en descubierto, sin órdenes reales, sin credenciales, sin modo LIVE.
> **No es evidencia de ingresos.** Un backtest con costo modelado es RESEARCH/BACKTEST, nunca `REALIZED_RECONCILED`.

## 1. Propósito

Definir de forma explícita y verificable cómo se calculan los costos y cómo se simulan los fills, para que dos experimentos con los mismos parámetros den el mismo resultado y para que ningún experimento use costos "cero" o costos implícitos.

Regla base: el resultado neto descuenta siempre el costo completo. Si falta el modelo de costos o de fills, el experimento no se ejecuta (fail-closed).

## 2. Principios

1. **Una sola fuente de verdad.** Cada experimento declara `cost_model_id` y `fill_model_id`. Los parámetros viven en ese ID versionado y se copian al reporte del experimento. No hay números de costo dispersos en el código.
2. **Explícito antes que implícito.** Fee, spread, slippage e impacto se declaran por separado. Un solo número agregado solo se permite si el modelo documenta qué componentes incluye.
3. **Conservador por defecto.** Si un componente no se puede medir con los datos disponibles, se agrega un colchón explícito, no se ignora.
4. **Reproducible.** El mismo dataset (mismo hash), el mismo `cost_model_id`, el mismo `fill_model_id` y los mismos parámetros producen el mismo hash de reporte.
5. **Sin suposiciones de precio favorable.** Nunca se asume fill en el mejor precio de la vela (high/low) sin datos de trades reales.
6. **Cero costo no es un caso válido** para aprobar una estrategia. Solo se permite como escenario de diagnóstico etiquetado `DIAGNOSTIC_ONLY`.

## 3. Componentes del costo

| Componente | Símbolo | Cómo se mide | Estado en v0 (baseline 1d Spot) |
|---|---|---|---|
| Comisión del exchange | `fee_bps` por lado | Tarifa publicada taker/maker del venue y tier de cuenta | 10 bps fijos (taker estándar Binance Spot), sin descuentos |
| Spread | `spread_bps` | Mitad del spread L1 en el momento del fill | No medible con velas 1d; se absorbe en el colchón de slippage |
| Slippage | `slippage_bps` por lado | Diferencia entre precio esperado y precio ejecutado | 5 bps fijos provisionales |
| Impacto de mercado | `impact_bps` | Función del tamaño de la orden frente a la profundidad o el volumen | No modelado en v0; se controla por límite de capacidad (§6) |
| Funding / borrow | — | Solo aplica a derivados o venta en descubierto | No aplica (Spot long/flat) |
| Gas / bridge / settlement | — | Red donde se liquida | No aplica (USDT en Binance Spot) |
| Retiro / conversión | — | Costo de convertir a moneda destino | Solo se agrega si el objetivo es rendimiento realizable en otra moneda |

Reglas adicionales:

- Los descuentos (BNB, tier VIP, rebates de maker) solo cuentan si están verificados en la cuenta y registrados en el snapshot de restricciones del venue. Por defecto no se asumen.
- El costo de una operación es `Σ |Δw| × one_way_rate`, donde `Δw` es el cambio de peso de cada activo en el rebalanceo y `one_way_rate = (fee_bps + slippage_bps) / 10_000`. Entrada y salida se cobran por separado.
- El costo se aplica el día del fill, contra el retorno bruto de ese día.
- El costo nunca es negativo. Un costo negativo o no finito bloquea el experimento (`core/quant/evaluation.py`, control `blocking.non_negative_costs`).

## 4. Modelo de fill

Con velas diarias (OHLC) solo hay precios de open, high, low y close. El fill model debe declarar exactamente qué precio usa.

### 4.1 Reglas v0 (baseline, `fill_model_id = binance-spot-open-next-bar-v0`)

1. La señal se calcula con velas cerradas hasta el cierre de la vela `d` (fin de mes UTC para TSMOM).
2. La orden se ejecuta al **open de la vela `d+1`**, por el 100 % del tamaño objetivo.
3. No se usan high ni low para mejorar el precio de entrada o salida.
4. No se simulan órdenes limit ni fills intrabar sin datos de trades (`aggTrades`).
5. La posición se mantiene hasta el open del siguiente rebalanceo. Si el dataset termina antes, se cierra al último close con costo de salida.
6. El retorno del día de fill combina dos tramos: del cierre anterior al open con los pesos viejos, y del open al close con los pesos nuevos. El costo se descuenta ese día.
7. No hay fills parciales ni rechazos en backtest v0: el tamaño se asume completo. Esto exige controlar la capacidad (§6).
8. Latencia: una barra (la señal del cierre `d` no se puede ejecutar antes del open de `d+1`). No se modela latencia sub-minuto.

### 4.2 Reglas para PAPER y para modelos futuros

- Fills parciales, rechazos, cancelaciones y latencia señal→orden→ack→fill se miden en PAPER con órdenes simuladas o en backtest con datos de trades (`aggTrades`) y libro (L2).
- Un modelo de fill con órdenes limit requiere datos de trades: el nivel tocado por el high/low no prueba que la orden se haya ejecutado.
- Para market-making y arbitraje de dos patas se reportan por separado probabilidad de fill de cada pata, fills no pareados, exposición residual y costo de deshacer inventario.

## 5. Modelo v0 vigente para backtest (provisional)

Implementado en `core/quant/backtest_tsmom.py`:

| Campo | Valor |
|---|---|
| `cost_model_id` | `provisional:binance-spot-taker-v0` |
| `fee_bps` | 10.0 (taker estándar) |
| `slippage_bps` | 5.0 |
| `one_way_rate` | 0.0015 (15 bps por lado) |
| `spread_bps` | incluido en `slippage_bps` |
| `impact_bps` | no modelado (controlado por capacidad) |
| `fill_model` implícito | `binance-spot-open-next-bar-v0` (open de la vela siguiente) |
| Costo ida y vuelta | 30 bps sobre el notional operado |
| Estado | `PROVISIONAL_NOT_APPROVED` |

Consecuencias de este estado:

- Los resultados de backtest con este modelo son válidos para investigación interna y comparación entre experimentos.
- No son aptos para `APPROVE_PAPER` ni para presentarse como rentabilidad esperada.
- El Evaluation Gate aplica además estrés de costos `cost_stress_multiplier = 2.0` sobre el tramo OOS (`config/income_lab_gates.json`).

## 6. Control de capacidad (impacto no modelado)

Mientras el impacto no se modele de forma numérica, la capacidad se controla con un límite explícito:

1. El notional operado en cada rebalanceo no debe superar un porcentaje declarado del volumen de la vela del día del fill. Valor provisional propuesto: **1 % del `quote_volume` de la vela `d`**; debe aprobarse antes de experimentar.
2. Si un rebalanceo real (con el capital de la sesión) supera ese porcentaje, el experimento se marca `CAPACITY_EXCEEDED` y no se usa como evidencia.
3. El reporte guarda el notional simulado, el volumen de la vela y el porcentaje de participación por rebalanceo.

## 7. Escenarios obligatorios de costo

Todo experimento que aspire a pasar el Gate se evalúa, como mínimo, en estos escenarios, y reporta los resultados por separado:

| Escenario | Descripción | Uso |
|---|---|---|
| `base` | `cost_model_id` aprobado vigente | Resultado principal |
| `stress_x2` | Costos multiplicados por 2 (regla del Gate) | Debe seguir siendo neto positivo |
| `adverse_fill` | Slippage x3 y fill al peor precio permitido por el modelo | Diagnóstico de fragilidad |
| `zero_cost` | Sin costos | Solo diagnóstico `DIAGNOSTIC_ONLY`; nunca se usa para aprobar |

Un resultado que solo es positivo con `zero_cost` se descarta.

## 8. Versionado e identificadores

- `cost_model_id`: `binance-spot-taker-<fee_bps>bps-<slippage_bps>bps-v<major>` para modelos aprobados. El prefijo `provisional:` indica que el modelo no está aprobado.
- `fill_model_id`: `binance-spot-open-next-bar-v0`, `binance-spot-limit-touch-v0` (requiere `aggTrades`), etc.
- Los dos IDs se declaran en `StrategySpec.cost_model_id` y en `ExperimentRun.cost_model_id` / `ExperimentRun.fill_model_id`.
- Un cambio de parámetros crea un ID nuevo. Nunca se edita un ID existente.
- El reporte del backtest copia los parámetros completos del modelo y su estado (`PROVISIONAL_NOT_APPROVED` o `APPROVED`), y entra en el hash determinista del reporte.

## 9. Bloqueos fail-closed

El experimento no puede ejecutarse ni evaluarse si se cumple alguno de estos puntos:

1. `cost_model_id` o `fill_model_id` vacío, o con prefijo `pending:`.
2. `fee_bps` o `slippage_bps` negativos o no finitos.
3. Un trade con `cost < 0` o con costo 0 y turnover > 0.
4. Fill calculado con el `high` o el `low` de la vela sin dataset de trades.
5. Fill en la misma vela que genera la señal (lookahead).
6. Modelo de costos sin estado declarado (`APPROVED` / `PROVISIONAL_NOT_APPROVED`).
7. Escenario distinto de `base` presentado como resultado principal.

## 10. Verificación exigida antes de experimentar

- [ ] Test unitario de la fórmula de costo (entrada, salida, rebalanceo parcial, ida y vuelta).
- [ ] Test de monotonicidad: mayor costo produce retorno neto menor o igual.
- [ ] Test de reproducibilidad: mismo input y mismo modelo dan el mismo hash de reporte; distinto modelo da hash distinto.
- [ ] Test de timing: la señal del cierre `d` se ejecuta en el open `d+1`; cambiar precios posteriores no cambia la decisión.
- [ ] Test de bloqueo: modelo ausente, negativo o `pending:` rechazado.
- [ ] Test de control de capacidad: rebalanceo por encima del límite marca `CAPACITY_EXCEEDED`.
- [ ] Reporte con escenarios `base`, `stress_x2` y `adverse_fill`.

## 11. Decisiones humanas pendientes

| # | Decisión | Propuesta por defecto |
|---|---|---|
| 1 | Tier de fee y descuentos admitidos (BNB, VIP) | Taker 10 bps sin descuentos |
| 2 | Slippage base por lado | 5 bps |
| 3 | ¿Se admite un modelo sin spread medido? | Sí, con colchón de slippage explícito y etiqueta provisional |
| 4 | Límite de capacidad (% del volumen de la vela) | 1 % del `quote_volume` de la vela `d` |
| 5 | Datos exigidos para pasar a modelo aprobado v1 | `aggTrades` o L2 para medir spread y slippage |
| 6 | ¿Se modela impacto numérico en v1? | Sí, por participación en volumen |
| 7 | Costo de retiro/conversión a moneda destino | No aplica en USDT; agregar si cambia la moneda de cuenta |
| 8 | ¿Se acepta `stress_x2` como escenario mínimo obligatorio? | Sí (ya es regla del Gate) |
