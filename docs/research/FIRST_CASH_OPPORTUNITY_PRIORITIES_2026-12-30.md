# FIRST CASH — estrategia y shortlist operativa
**Fecha de verificación:** 2026-12-30  
**Base de trabajo:** OWNEX `main` en `4eb7acbeadabc099dc0bd57652e4a4645b488723`  
**Rama:** `research/first-cash-opportunities-20261230`  
**Estado:** investigación inicial; no representa ingresos ni garantiza aceptación.

## 1. Objetivo

Maximizar la probabilidad de obtener el **primer cobro neto y verificable en el menor tiempo razonable**. La estrategia cubre cualquier categoría técnica remunerada, con preferencia por bug bounty con recompensa individual fija por severidad o por hallazgo.

No optimizar por:
- máximo anunciado del programa;
- suma de pools o premios compartidos;
- tarifas nominales sin tareas disponibles;
- oportunidades que no permiten demostrar residencia, elegibilidad o retirada;
- inventario de candidatos sin PoC, entrega, aceptación y pago.

La contabilidad sigue siendo: **ingreso externo verificado = USD 0 hasta que el dinero llegue a una cuenta o wallet controlada por el usuario**.

## 2. Modelo de selección: First Cash

Evaluar cada oportunidad con evidencia y marcar UNKNOWN cuando falte información. No inferir probabilidades ni importes monetarios.

| Factor | Pregunta que debe resolver |
|---|---|
| Recompensa individual | ¿Hay pago fijo por severidad/tarea o solo máximo/pool? |
| Elegibilidad Argentina | ¿El programa admite residentes argentinos? ¿Qué ID/KYC exige? |
| Ruta de cobro | ¿Qué método/token se paga y puede recibirse/retirarse desde Argentina? |
| Tiempo de caja | ¿Cuándo se responde, triagea, recompensa y finalmente procesa el pago? Separar los cuatro tiempos. |
| Barrera de acceso | ¿Requiere reputación mínima, invitación, entrevista, título o prueba de habilidad? |
| Ejecutabilidad | ¿Scope concreto, código accesible, stack compatible, tests locales y PoC reproducible? |
| Competencia/duplicados | ¿Cantidad de investigadores, reportes, auditorías, issues conocidos y antigüedad? |
| Economía neta | Recompensa individual × probabilidad sustentada de aceptación − fees/costes; dividido por horas humanas. |

Un SLA de triage o resolución **no** es una promesa de fecha de pago. Una recompensa denominada en USD pero abonada en token no equivale a USD retirables hasta cotizarla y comprobar la salida.

## 3. Bug bounty — programas con recompensa individual por severidad

### Obyte — investigar primero el scope JavaScript/Web & App

- Programa: https://immunefi.com/bug-bounty/obyte/information/
- Scope: https://immunefi.com/bug-bounty/obyte/scope/
- Stack/programa: JavaScript, wallet, core library y agentes autónomos.
- Tabla Web/App publicada: Critical **USD 2.500**, High **USD 1.700**, Medium **USD 1.000**, importes flat por severidad.
- Pago: GBYTE, BTC o USDT en BSC, denominados en USD.
- El programa declara que no requiere KYC para procesar el bounty y exige PoC.
- Página consultada: 27 Nov 2026; muestra 11 activos en scope, USD 94.500 pagados en 399 reportes y mediana de resolución de 20 horas.
- **Lectura:** candidato inicial atractivo por recompensa Web/App concreta, activos JavaScript y actividad histórica. Los 20 h son resolución, no tiempo de pago. La retirada desde Argentina y los targets exactos a inspeccionar siguen pendientes.
- Primera tarea de investigación: enumerar repos oficiales vinculados a Core Library, Wallet y agentes en scope; revisar releases, auditorías, issues/known issues y cambios recientes. No escanear dominios fuera de scope.

### DAWN USD.infra Vault — candidato estrecho Solana/Rust/Next.js

- Programa: https://immunefi.com/bug-bounty/dawn/information/
- Stack y scope descrito: Rust/Axum `infrafi-api`, indexer Rust, `infrafi-web` Next.js público, `infrafi-manager` React interno/VPN; además tres activos on-chain.
- Tabla publicada tanto para Smart Contract como Web/App: Low **USD 1.000**, Medium **USD 2.000**, High **USD 3.500** flat; Critical USD 25.000 mínimo / 50.000 máximo.
- Pago: USDC en Solana; denominación USD.
- El programa declara que no requiere KYC para procesar el bounty y exige PoC.
- Página consultada: 20 Nov 2026; 7 activos en scope. Un feed obsoleto/overstated está expresamente marcado como known issue y fuera de una línea útil de investigación.
- **Lectura:** encaja con Solana y permite una recompensa de nivel bajo/medio individual; el alcance de manager interno está restringido por VPN y no se debe intentar acceder. Verificar qué activos públicos y repos son efectivamente in-scope antes de invertir tiempo.

### Threshold Network — Web/App con pagos flat, pero el DAO decide el token

- Programa: https://immunefi.com/bug-bounty/thresholdnetwork/information/
- Scope: https://immunefi.com/bug-bounty/thresholdnetwork/scope/
- Tabla Web/App: Medium **USD 1.000** flat; High **USD 1.000** flat; Critical **USD 1.000–2.000**.
- Pago denominado USD, normalmente USDC, pero el DAO puede abonar en T; el investigador no elige el activo.
- El programa declara que no requiere KYC. Reportes High/Critical pueden retrasarse hasta 14 días para fondeo del DAO.
- Hay issues conocidos y auditorías previas que deben excluirse.
- **Lectura:** posible vía de pago fija y baja barrera de KYC, pero no elegir activo y demoras potenciales reducen la velocidad de caja. La vista de scope Web/App aún necesita extracción de activos y dominios exactos; no elegir un target por el listado Smart Contract.

### Hydration — Rust/Polkadot, recompensas sólidas pero más técnicas

- Programa: https://immunefi.com/bug-bounty/hydration/information/
- Scope: https://immunefi.com/bug-bounty/hydration/scope/
- Pago en HDX sobre Polkadot, denominado USD.
- Blockchain/DLT: Low **USD 1.000** flat; Medium **USD 2.500** flat; High **USD 5.000–10.000**; Critical **USD 15.000 mínimo** hasta USD 222.222.
- Web/App: Medium **USD 1.000** flat; High **USD 5.000** flat; Critical USD 5.000–15.000.
- Sin KYC para procesar el bounty; PoC obligatorio; sólo runtime pallets presentes en mainnet están dentro del scope.
- Página consultada: 30 Nov 2026; 73 activos en scope, USD 1M total pagado, mediana de resolución 4 días. El pago se efectúa en HDX, no USDC.
- **Lectura:** buena recompensa individual, pero runtime/pallets Rust y conversión HDX aumentan esfuerzo y riesgo de caja. No tratar la mediana de resolución como fecha de pago.

### Flux Finance — buen payout fijo Solidity, no asumir que sea rápido

- Programa: https://immunefi.com/bug-bounty/fluxfinance/information/
- Smart contracts: Low **USD 1.000** flat; Medium **USD 10.000** flat; High **USD 25.000** flat; Critical mínimo USD 25.000 y máximo USD 550.000 según fondos afectados.
- Pago: USDC en Ethereum. El programa declara no requerir KYC para procesar el bounty.
- PoC obligatorio; sólo local forks, no mainnet ni testnet público. Excluye issues conocidos de Compound V2 hasta el commit que define el programa.
- **Lectura:** coincide con Solidity/DeFi y pagos en stablecoin, pero es fork de Compound V2 y el análisis exige distinguir con precisión cambios propios de Flux frente a issues heredados. Más adecuado como línea de valor alto que como única apuesta de primer cobro.

### Raydium — Solana, payout elevado y entorno técnico exigente

- Programa: https://immunefi.com/bug-bounty/raydium/information/
- Medium **USD 5.000** flat; High USD 5.000–40.000; Critical mínimo USD 50.000 y máximo USD 505.000.
- Pago en RAY, SOL o USDC sobre Solana; el programa declara no requerir KYC.
- PoC de código obligatorio y tests en forks locales; issues incluidos en auditorías publicadas de CLMM/Hybrid AMM no son elegibles.
- **Lectura:** buen payout por hallazgo, pero concentrar horas sólo cuando se haya mapeado el código posterior a auditorías y las exclusiones.

### Instadapp — stablecoins y buen mínimo High, alcance amplio

- Programa: https://immunefi.com/bug-bounty/instadapp/information/
- Pago en USDC/USDT/DAI; KYC no requerido por el programa; PoC obligatorio.
- Smart contracts: High mínimo USD 5.000, Critical mínimo USD 10.000; el máximo crítico depende de fondos afectados. Incluye Avocado y Fluid; auditorías Fluid publicadas con fecha 8 Sep 2026.
- **Lectura:** conservar en backlog de investigación profunda; no asumir que el máximo es alcanzable ni re-auditar issues existentes.

### Referencia adicional: GitHub Security Bug Bounty

- Recompensas: https://bounty.github.com/rewards
- Guía general publicada: Low USD 250, Medium USD 2.000, High USD 5.000, Critical USD 10.000. La propia página advierte que son guías generales y no garantía del importe final.
- La política de incorporación permite a investigadores nuevos hasta cuatro reportes iniciales para construir señal, sujeto al resto de reglas.
- **Lectura:** buena vía Web/API/infra, pero el importe se decide por producto e impacto y compite con investigadores de experiencia. Tratarlo como línea paralela y revisar el scope público concreto antes de pruebas.

## 4. Carriles de caja fuera de bug bounty

### Outlier — opción puente con calendario semanal explícito

- FAQ oficial: https://outlier.ai/faq
- Política de ubicaciones: https://outlier.ai/legal/flexible-working-guidelines
- Argentina figura entre los países habilitados en la política de acceso consultada.
- Onboarding general: 30–90 minutos, skill screenings e identity verification; onboarding específico varía por proyecto.
- Pago semanal los martes por trabajos del ciclo anterior; métodos publicados: PayPal, AirTM y ACH. Tarifa visible antes de aceptar cada proyecto y varía por ubicación/experiencia.
- **Lectura:** no es un bug bounty ni garantiza que exista proyecto disponible inmediatamente, pero hoy tiene una ruta geográfica y un calendario de pagos mucho más explícitos. Mantenerlo como carril paralelo para primer cobro.

### DataAnnotation — potencial alto, pero filtro de entrada importante

- FAQ: https://www.dataannotation.tech/faqs
- Paga por PayPal; la FAQ indica depósito dentro de unos días después de solicitarlo. Publica rangos de coding de USD 40–150+/h, sujetos a calificación y disponibilidad.
- Starter Assessment sólo puede realizarse una vez; aprobación habitualmente en unos días. FAQ indica bachelor’s degree o experiencia real equivalente como requisito base. Existe una publicación Full Stack en Argentina, pero solicita bachelor’s degree completed/in progress.
- **Lectura:** no poner tarifas promocionadas en el plan hasta pasar el assessment y confirmar elegibilidad real. Una sola oportunidad de assessment exige preparar la prueba, no presentarla apresuradamente.

### Mercor — no asumir disponibilidad local ni primer pago rápido

- Contratos y pagos: https://talent.docs.mercor.com/policies/contracts
- FAQ: https://talent.docs.mercor.com/support/project
- Contratos horarios pagan semanalmente los miércoles; primera transferencia sujeta a retención de 7 días por Stripe; llegada general 3–7 días hábiles. Requiere contrato, onboarding y registro horario con Insightful. Work trials: pago programado 1–2 semanas tras entrega.
- **Lectura:** seguir sólo con proyecto y elegibilidad Argentina confirmados; no tratar como cobro inmediato.

## 5. Plataformas de pago: separar aceptación del reporte y disponibilidad del retiro

- HackerOne: https://docs.hackerone.com/en/articles/8395720-payment-preferences
  - Wallet USDC ERC-20: mínimo USD 15; procesamiento habitual 1–2 días desde que se inicia el payout.
  - También PayPal y transferencia bancaria. Para cobrar requiere identidad verificada, método y tax form aprobado.
  - Los métodos disponibles dependen de país/banco en la configuración. El soporte de retiro concreto en Argentina todavía debe confirmarse dentro de la cuenta. Documento ID aceptable depende del país; no afirmar que el DNI argentino está aprobado antes de completar Veriff.
- Bugcrowd: https://docs.bugcrowd.com/researchers/payments/setting-up-payment-methods/
  - Bank transfer y PayPal; Bitcoin sólo para investigadores seleccionados. Tras aceptación/recompensa, la plataforma publica pago el miércoles siguiente.
  - Transferencia/PayPal específicas para Argentina aún requieren validación dentro de la cuenta.
- HackenProof:
  - AMLBot Web anuncia USD 50–500 pero pide 100 puntos de reputación y tiene 98 hackers/157 submissions.
  - NonKyc.io anuncia USD 50–5.000, pero pide 100 puntos, cobra USD 5 por envío y prohíbe reportes AI-generated/unverified; la sección de tickets de soporte fue expresamente excluida.
  - **Decisión:** no priorizarlos para primer cobro si la cuenta no tiene 100 puntos.

## 6. Próxima secuencia de ejecución

1. **Cerrar primero la ruta de cobro:** comprobar una vez en cada plataforma elegida identidad, tax forms, métodos disponibles desde Argentina, mínimo, fees y retiro final. Guardar evidencia de la pantalla/política, sin suponer.
2. **Bug bounty sprint 1:** revisar Obyte (Core Library, Wallet y agentes de scope) y DAWN (sólo `infrafi-api` / `infrafi-web` públicos). Identificar repos exactos, commits, auditorías, known issues y tests. Comparar superficie real y tiempo probable de PoC.
3. **Bug bounty sprint 2:** mapear los activos Web/App de Threshold y el código de Hydration. Elegir sólo después de verificar el objetivo exacto y exclusions.
4. Mantener Flux/Raydium/Instadapp como proyectos de mayor valor que requieren una hipótesis y PoC técnica concreta.
5. Mantener Outlier como carril paralelo de primer ingreso, sujeto a onboarding y tareas disponibles.
6. Producir un paquete de PoC reproducible y reporte borrador editable; el usuario valida. No enviar reportes, ejecutar transacciones ni hacer disclosure sin aprobación expresa.

## 7. Correcciones técnicas de OWNEX necesarias para que el ranking no engañe

Estas son observaciones sobre el estado de `main` consultado, no cambios aplicados en este documento:

1. `core/opportunity/source_discovery.py::_is_argentina_compatible()` usa substring matching sobre `"ar"`, `"usd"`, `"crypto"`, `"usdc"` y similares. Esto genera falsos positivos: encontrar “ar” o “crypto” en una descripción no demuestra elegibilidad del país ni cash-out. Separar:
   - `country_eligibility = CONFIRMED | POSSIBLE | UNKNOWN | BLOCKED`
   - `payout_route = CONFIRMED | POSSIBLE | UNKNOWN | BLOCKED`
   - evidencia URL, fecha, quote breve y quién verificó. Nunca elevar a CONFIRMED mediante keyword matching.
2. `cores/direct_work_engine/income_target.py::workitem_to_opportunity()` rellena `currency="USDC"`, `payment_method="crypto"` e `international_payment=True` como defaults. Eso puede fabricar compatibilidad. Usar UNKNOWN/None cuando la fuente no lo informa y conservar el método real sólo si hay evidencia.
3. El motor debe distinguir `fixed_per_severity`, `fixed_per_task`, `range_per_severity`, `program_maximum`, `shared_pool`, `discretionary` y `unknown`; un máximo no puede convertirse en reward individual.
4. Debe separar tiempo de respuesta, triage, decisión/recompensa y transferencia efectiva. No copiar la mediana de resolución como “time to payout”.
5. Los candidatos deben pasar un gate de Argentina y de cash-out antes de recibir puntuación de “first cash”. Un pago on-chain sin KYC no prueba que la conversión/retiro en Argentina esté resuelta.

## 8. Límites de esta verificación

- Esta investigación no confirma que el usuario ya tenga cuentas, identidad aprobada, disponibilidad de proyectos, reputación ni un payout habilitado.
- Los programas pueden cambiar alcance, cantidades o términos; volver a verificar la página al inicio de cada sprint y guardar snapshot/fecha.
- No se estiman probabilidades de hallazgo/aceptación sin un análisis del código/activos específicos.
- No hay ingreso nuevo ni reporte externo enviado. WorkBank operativo y `main` permanecen sin cambios por esta tarea.


## 9. Primer chequeo del repositorio Obyte (30 Dec 2026)

Repository oficial: https://github.com/byteball/ocore  
Wallet oficial: https://github.com/byteball/obyte-gui-wallet

- `byteball/ocore` es público, JavaScript, MIT y no está archivado. El repositorio declara ser la core library utilizada por GUI wallet, headless wallet, relay y hub.
- GitHub informa un push reciente en 30 Dec 2026. El commit más reciente observado fue `c2d46e507929a4eadf0c5087571fd24a102a1403` (`reject duplicate device addresses in new multisigs`). La actividad del mismo día contiene varios cambios de seguridad/validación de multisig.
- Issue #308, “Light mode skips signature verification”, está abierto y públicamente descrito desde 14 Sep 2026: https://github.com/byteball/ocore/issues/308. **No es un hallazgo nuevo ni debe reutilizarse como reporte bounty.** Debe añadirse al registro de known/public issues para evitar una búsqueda duplicada.
- El README indica `npm install` y `npm test` para trabajar en el repo, con pruebas AVA. Se debe confirmar que la versión y dependencias actuales permiten correr la suite sin alterar el sistema.
- El historial no demuestra que un reporte nuevo sea aceptado ni que el pago a Argentina esté resuelto. El contador de reportes pagados y la mediana de resolución son señales históricas del programa, no garantía de pago ni tasa personal de aceptación.

**Siguiente paso técnico sugerido:** hacer un triage read-only de los cambios recientes de multisig y de los demás targets de Obyte incluidos en la scope, comparando los commits de las últimas semanas con pruebas existentes y advisories. Excluir explícitamente issue #308 y cualquier hallazgo ya publicado. Toda PoC debe correr localmente contra el código clonado; no hacer fuzzing de nodos en producción ni interactuar con wallets de terceros.


## 10. Segunda verificación comparativa para el primer cobro (30 Dec 2026)

### Obyte — ventaja: código público localizable

- Página oficial de programa e información: https://immunefi.com/bug-bounty/obyte/information/
- La tabla Web/App es individual y fija: Medium USD 1.000, High USD 1.700 y Critical USD 2.500. El Critical Smart Contract/Web-App está limitado a USD 2.500; el máximo de USD 50.000 corresponde al caso extraordinario de Blockchain/DLT definido por el programa, no a la recompensa típica.
- Payout directo de la Obyte Foundation denominado en USD y entregado en GBYTE, BTC o USDT; el programa declara que no requiere KYC. Esto no confirma por sí solo la retirada desde Argentina ni elimina los requisitos de la plataforma de cash-out elegida.
- La página de scope incluye 11 activos: Core Library, Wallet, Counterstake y varios Autonomous Agents. Impactos y exclusiones deben verificarse por categoría antes de analizar cada activo.
- GitHub API verificó `byteball/ocore` público, no archivado, JavaScript/MIT, con HEAD `c2d46e507929a4eadf0c5087571fd24a102a1403` al 30 Dec 2026 19:35 UTC. Los cambios recientes modifican `wallet_defined_by_keys.js`, `arbiter_contract.js`, `wallet.js` y `prosaic_contract.js`, con validaciones recientes de multisig/cosigner.
- Observación de triage, NO vulnerabilidad: `validateWalletDefinitionTemplate()` no está exportada, pero sí es llamada por `handleOfferToCreateNewWallet()` dentro de `wallet_defined_by_keys.js`. `wallet.js` despacha los mensajes entrantes `create_new_wallet` a ese handler; por lo tanto, el nuevo rechazo de direcciones duplicadas sí queda activo en el flujo de invitaciones entrantes.
- Ruta distinta: la creación local pasa por `createWalletByDevices()` → `createWallet()` → `addWallet()` y no invoca `validateWalletDefinitionTemplate()`. Sin embargo, la GUI oficial (`src/js/controllers/create.js`) normaliza `self.cosigners` con `lodash.uniq()` y rechaza la selección cuando el número de cosigners distintos no coincide con el configurado. La ruta normal de interfaz, por tanto, sí bloquea cosigners duplicados. La capa de `ocore`/API queda sin la misma defensa de validación; esto es una observación de defensa en profundidad, no una vulnerabilidad demostrada: no hay actualmente un escenario remoto de atacante ni impacto bounty probado. No reportar sin demostrar un consumidor no confiable que alcance la API y un impacto realista.
- No se identificó en el listado consultado de `test/` un test específico para `wallet_defined_by_keys.js`; la ausencia de cobertura no equivale a una vulnerabilidad ni a un bounty elegible.
- Issue público #308 (`Light mode skips signature verification`) existe desde 14 Sep 2026 y debe quedar excluido como conocido. Su descripción habla de un falso `is_spent` local y recuperable al cambiar de hub/reimportar; no presentarlo como robo de fondos ni como hallazgo nuevo.
- El panel muestra contadores que varían entre las representaciones consultadas (aprox. USD 94.4k/396 reportes frente a USD 94.5k/399). No usar el contador ni la mediana de resolución como predicción del tiempo personal de aceptación o pago.

### DAWN USD.infra — ventaja: recompensas Web/App más altas en Low/Medium

- Página oficial: https://immunefi.com/bug-bounty/dawn/information/
- Pagos en USDC sobre Solana, denominados en USD; el programa declara que no requiere KYC.
- Recompensa individual publicada para Web/App y Smart Contract: Low USD 1.000, Medium USD 2.000 y High USD 3.500; Critical USD 25.000–50.000. Los niveles Critical no deben usarse como expectativa de primer cobro.
- Scope explícito: API pública de lectura (`GET /project`, `GET /project/metrics`, `GET /nav/*`, `GET /vault/solana/nav`, `GET /health`), dashboard público Next.js, configuración/integración del vault de DAWN, USD.infra mint/pause y exchange-rate publisher BNB Chain.
- Excluir indexer interno, manager detrás de WireGuard, rutas admin protegidas, internals del programa Loopscale, Squads V4, Pyth/Chainlink y dependencias. Los known issues publicados (LocalStorage JWT del manager, ripcord no-kill-switch, replay sin timestamp, admin seed operacional, roles planos y feed antiguo) no son elegibles.
- La página declara una auditoría Adevar del 25 Jun 2026; cualquier problema abierto/no resuelto documentado en esa auditoría queda fuera. No se localizó un repositorio público de `infrafi-api` o `infrafi-web` en esta pasada; no concluir que no exista, pero exigir el repositorio/commit exacto antes de invertir horas.

### Ingreso paralelo — usar el carril de coding, no una publicación irrelevante

- Se encontraron listados oficiales de Outlier para `General Inbound (Coding)` y `Coding Expert - LATAM`, ambos con Argentina incluida como ubicación remota. El primero anuncia hasta USD 30/h y pago por PayPal o AirTM; el techo no es una tarifa garantizada ni confirma asignación inmediata.
- La FAQ oficial indica onboarding general de 30–90 minutos, verificación de identidad, proyectos con onboarding específico y pagos semanales los martes por trabajo del ciclo anterior. No hay garantía de que se asigne un proyecto luego de registrarse.
- La imagen de una publicación `Arabic Writer — Earn $7.50/hr` no acredita una oportunidad de coding ni debe usarse como evidencia de tarifa para este perfil.
- Enlaces: https://app.outlier.ai/opportunities/4705643005 y https://app.outlier.ai/opportunities/4549070005 ; pagos y onboarding: https://outlier.ai/faq

### Priorización actualizada

1. Mantener Outlier Coding / Coding Expert LATAM como carril paralelo de primer ingreso, sujeto a screening y asignación.
2. Primer sprint técnico provisional: Obyte Core Library / Wallet, porque el código del repositorio está disponible para reproducir tests y trazar los cambios recientes. Revisar sólo activos e impactos que el scope oficial admite; descartar de antemano #308 y todo issue/advisory divulgado.
3. Mantener DAWN como candidato de payout superior, pero no iniciar análisis profundo hasta obtener y verificar código/commit del API/dashboard o seleccionar uno de los activos on-chain de DAWN con tooling local disponible. No tocar Loopscale internals.
4. Antes de cualquier reporte, confirmar en la cuenta real de payout el método de recepción/retiro desde Argentina. “No KYC” en el programa no garantiza que exchange, wallet o rampa fiat no solicite identidad.
5. No hay vulnerabilidad nueva confirmada, PoC, reporte enviado ni pago recibido por esta segunda pasada. Ingresos externos verificados: USD 0.



## 11. Fbuff follow-up — Obyte is only partially reviewed (30 Dec 2026)

Fbuff reported that it reviewed only `import.oscript` and `import-governance.oscript`, did not have Obyte Core installed, could not run tests, and found no clear issue in those two scripts. This is a **bounded no-finding**, not a completed review of the Obyte program.

The official Immunefi scope has 11 assets and explicitly includes:
- Core Library
- GUI Wallet
- Counterstake bridge smart contracts and autonomous agents
- Kivach, Prophet, Pythagorean, OSWAP, Tokens, Obyte City, Obyte Friends and Obyte Coop agents.

Official program page: https://immunefi.com/bug-bounty/obyte/information/  
Official scope: https://immunefi.com/bug-bounty/obyte/scope/

Reward schedule currently published:
- Smart Contract and Web/App: Medium USD 1,000; High USD 1,700; Critical USD 2,500 flat.
- Blockchain/DLT: Medium USD 1,000; High USD 1,700; Critical normally USD 2,500; the USD 50,000 maximum is reserved for total network shutdown or unauthorized transaction execution from other users' accounts without private keys.
- Payout: GBYTE, BTC or USDT on BSC, denominated in USD; the program says no KYC is required for payout processing.
- Every severity requires a PoC. Testing against mainnet or public testnet deployed code is prohibited; use local forks/local test harnesses only.
- The program page reports USD 94.4k paid across 396 reports and a 19-hour median resolution. This is historical program activity, not the user's probability of acceptance or the time until cash reaches their account.

Public code repositories:
- Core Library: https://github.com/byteball/ocore
- GUI Wallet: https://github.com/byteball/obyte-gui-wallet

**Decision:** do not label Obyte fully reviewed or abandon it yet. The Core Library and GUI Wallet are explicit in-scope assets and were not covered by Fbuff's reported script-only pass. Complete a pinned local checkout, dependency install and test run, then perform scoped source review and build reproducible PoCs. Keep public issue #308 excluded. Do not use unavailable tests/tooling as a reason to declare the full target clean.

## 12. Alternative public-code targets if Obyte core review closes without a finding

### Raydium CLMM — strongest next Solana/Rust candidate

- Official program: https://immunefi.com/bug-bounty/raydium/information/
- Scope: https://immunefi.com/bug-bounty/raydium/scope/
- Published Smart Contract rewards: Medium USD 5,000 flat; High USD 5,000–40,000; Critical USD 50,000 minimum / USD 505,000 maximum based on 10% of direct funds at risk.
- Payout assets: RAY, SOL or USDC on Solana; program states no KYC for payout processing.
- The program was updated 22 Dec 2026, shows USD 3.5M total paid and a one-day median resolution. Neither metric promises an individual award or payout date.
- Public source: https://github.com/raydium-io/raydium-clmm
- Repository HEAD inspected: `7eb1844e23285189be168f7735ef558fba802c36` (23 Dec 2026). README gives a reproducible Rust/Solana/Anchor setup (Rust 1.86, Solana 2.3.0, Anchor 0.32.1); program source and tests are present.
- Eligibility filter: all issues marked in the OtterSec CLMM review are explicitly excluded. Keep any reportable hypothesis outside those known issues, map the exact asset and impact to Immunefi scope, and test only on local forks.
- A 27 Oct 2026 change introduced/renamed `create_customizable_pool_v2` and removed an earlier permission-PDA gate. This is a code-change surface for review, **not evidence of a vulnerability**. Its exact in-scope mapping and audit coverage must be established before spending time on it.

### Hydration — public Rust runtime, but heavier build cost

- Official program: https://immunefi.com/bug-bounty/hydration/information/
- Source: https://github.com/galacticcouncil/hydration-node
- Published rewards: Blockchain/DLT Low USD 1,000, Medium USD 2,500, High USD 5,000–10,000; Web/App Medium USD 1,000 and High USD 5,000. Paid in HDX, denominated in USD. Program states no KYC is required.
- Repository HEAD inspected: `e016c80e2c7f07d9c4975a597fdd2da89b4f6d3e` (29 Dec 2026); it is public and actively updated.
- Only runtime pallets deployed on mainnet and developed by Galactic Council are eligible. The repository is a large Cargo workspace with many crates and a custom Polkadot SDK branch, so compile/setup effort is materially higher. Prefer a single scoped pallet with isolated tests, not a blind workspace-wide audit.

### Instadapp / Fluid — public Solidity + Foundry, higher severity threshold

- Official program: https://immunefi.com/bug-bounty/instadapp/information/
- Scope: https://immunefi.com/bug-bounty/instadapp/scope/
- Published rewards: Smart Contract High USD 5,000 minimum and Critical USD 10,000 minimum (Critical 10% of directly affected funds, capped at USD 500,000); Web/App High USD 5,000 minimum and Critical USD 5,000 minimum. Paid in USDC, USDT or DAI on Ethereum; program states no KYC is required.
- Public contracts: https://github.com/Instadapp/fluid-contracts-public
- The repository contains contracts, deployments, tests and Foundry configuration; README describes `forge build` and `forge test`. Public mirror HEAD inspected: `404d73f91e6806f881f8dabeb30494f93f9e99b7` (5 Nov 2026).
- Audit issues in previous Fluid audits are ineligible; program lists consolidated audit documentation completed 8 Sep 2026 and says vulnerabilities must exist in deployed contracts. Use deployment manifests to map code to deployed in-scope assets; review the post-audit delta, not already-audited findings.
- No Medium Smart Contract tier is listed on the current information page, making the entry threshold higher than Raydium or Hydration.

### Flux Finance — keep lower priority for first cash

- Official program: https://immunefi.com/bug-bounty/fluxfinance/information/
- Public source: https://github.com/flux-finance/contracts
- Although the current program lists USD 1,000 Low, USD 10,000 Medium and USD 25,000 High flat rewards paid in USDC with no KYC, the public contracts repository's only commit is dated 7 Feb 2023. The program expressly excludes known Compound V2 issues up to its fork commits.
- The stale source and inherited-known-issue filter make it a weaker first-cash target than active, testable source repositories.

## 13. Updated execution decision

1. Outlier Coding is being handled independently by the user; no further application work is assigned to this research track.
2. Finish the **unreviewed Obyte Core Library and GUI Wallet** scope before declaring the whole Obyte target closed. Fbuff's two-AA-script pass is insufficient.
3. If Obyte Core/Wallet yields no valid finding after tests and bounded source review, move to **Raydium CLMM** as next target because it combines a public Rust/Anchor repo, a USD 5,000 flat Medium award, USDC among payout choices, and no program KYC requirement. The local payout/cash-out route from Argentina still needs user-account verification. Before testing, map every code path to an explicit Immunefi scope asset and reconcile audit exclusions and prohibited test dependencies.
4. Keep Hydration as a second Rust candidate and Instadapp Fluid as the next Solidity candidate. Deprioritize Flux.
5. No new finding, PoC, report submission or external payment is claimed here. External verified income remains USD 0.

## 14. Obyte Core / GUI Wallet — focused continuation after Fbuff's partial AA review

### Program conditions rechecked on 30 Dec 2026

Official information page: https://immunefi.com/bug-bounty/obyte/information/  
Official scope: https://immunefi.com/bug-bounty/obyte/scope/

- Scope contains 11 assets, including the **Core Library**, **Wallet**, Counterstake Bridge contracts/agents and several named agents.
- Published individual rewards for Smart Contract and Websites/Applications: Medium USD 1,000 flat, High USD 1,700 flat; Critical is 10% of directly affected funds, capped at USD 2,500 (not an unconditional fixed USD 2,500). Blockchain/DLT Medium USD 1,000 and High USD 1,700 flat; Critical is calculated as 10% of funds directly affected, with a USD 2,500 minimum and USD 50,000 maximum. The USD 50,000 upper outcome is restricted to unrecoverable network shutdown or unauthorized execution of transactions from other users' accounts without their keys; other Blockchain/DLT Critical reports are capped at USD 2,500.
- Payout is denominated in USD and delivered as GBYTE, BTC or USDT on BSC. The program states KYC is not required for payout processing.
- PoC is mandatory for every severity. No mainnet or public-testnet testing; test on local forks. The program also prohibits testing with pricing oracles/third-party smart contracts, denial-of-service against assets, and automated service testing that generates significant traffic.
- Reported historical total paid / median resolution are program-level history only, not personal acceptance probability or time-to-cash.

### Exact public source revisions inspected

- Core Library byteball/ocore, master HEAD c2d46e507929a4eadf0c5087571fd24a102a1403 (30 Dec 2026).
- GUI Wallet byteball/obyte-gui-wallet, master HEAD 5973cb5c67ac09833c5d7fa9ab6ababfc9b5b46e (30 Dec 2026).
- Ocore README explicitly prescribes npm install and npm test; the actual package script is yarn ava --timeout=60s --concurrency=1 --fail-fast --verbose. GUI package test is grunt test-coveralls; GUI README is legacy and suggests Node 16/build tools, so record actual compatibility rather than assuming it works on the current host.
- Do not install the GUI's declared Git dependency by allowing it to silently track ocore/master. Pin or locally link the exact Core revision above so the tested source matches the reviewed source. Do not launch a wallet against public network services.

### High-priority recent code paths — hypotheses to test, not findings

Recent Core commits around 25–30 Dec 2026 include:
- ce3a84775f434bda4df23542d4df28f3917df7d9: stricter validation of signing paths for new shared addresses.
- 78d22c1752bb9dc45ef17bc39827c8d11ad5e5f5: re-derive shared addresses when arbiter/prosaic contracts are shared with cosigners.
- 11edef2b33f8026550adf0e40466603a3ad55f4c: do not trust a forwarded flag from non-cosigners for private payment-chain forwarding.
- 7fc014d682f0b6bb45a00e59be5de6cadbcca0f5: reject shared arbiter contracts that already include a unit before the signing stage.
- 753dc10318457a13ff8bfb015ef1adbcd6728267: fix incoming/outgoing classification for cosigners.
Recent GUI commits include:
- 91106d94eea476ecdbd825fc6df718e48f41263d: resolve payment inputs from a light vendor by unit hash when signing arbiter/prosaic contracts; unresolved inputs are not trusted.
- 262718327472e73e5a3dcdea5fcfceb8d6fdeffa: check MCI freshness in oracle conditions offered in contracts.
- 5973cb5c67ac09833c5d7fa9ab6ababfc9b5b46e: show unpaired cosigners in multisig approval prompts and reject duplicate devices in the GUI.

These are security-relevant changes that have not been examined by Fbuff's two-AA-script review. They do not establish that a vulnerability exists. The investigation should compare the changed logic with surrounding callers, data models, message authentication, and regression tests.

### Required local work package

1. Clone both repositories in a separate temporary directory and pin the exact commit SHAs above. Keep the OWNEX repository and WorkBank runtime untouched.
2. Install dependencies without launching network-connected Obyte services. Run Ocore's documented test command and the GUI's test command where the toolchain permits. Capture literal output and exit codes.
3. Identify whether the repository has targeted regression tests for checkSharedAddress, determineIfIncludesMeAndRewriteDeviceAddress, the non-cosigner forwarded path, handlePrivatePaymentChains, and light-wallet readSpentOutput. Do not claim test absence from search snippets alone; inspect the complete test tree.
4. Review the Core and GUI security-sensitive diffs and the complete call chains. Test, in local fixtures only:
   - a malicious non-cosigner trying to suppress forwarding to the user's other cosigners;
   - forged/mismatched shared addresses attached to arbiter/prosaic contract messages;
   - signer maps with nested branches, duplicate device identities, unrelated address paths, and addressless secret/merkle branches;
   - light-wallet payment inputs whose source unit is missing, unpublished, voided, or returned with a mismatched hash;
   - contract role classification for offeror/acceptor and cosigner flows;
   - stale/future MCI conditions and negated/nested oracle definitions.
5. For every possible issue, prove attacker control, reachability, security boundary crossed, and an eligible Immunefi impact. A malformed message rejection, missing test, UI warning, or theoretical state mismatch is not enough.
6. Produce a reproducible local PoC and a draft report only for a confirmed, in-scope impact. Do not submit, disclose, or contact the project without explicit human approval.
7. If installation or tests fail, identify the exact environmental blocker and continue bounded static review. Do not mark the whole Obyte program clean because one package cannot be installed.
8. Deliver a report with pinned SHAs, setup/toolchain, literal test output, reviewed files/call chains, hypotheses accepted/rejected, PoC results, scope mapping, known-issue checks, and unresolved blockers.

## 15. Raydium CLMM — fallback qualification and restrictions

Official program: https://immunefi.com/bug-bounty/raydium/information/  
Official scope: https://immunefi.com/bug-bounty/raydium/scope/  
Public code: https://github.com/raydium-io/raydium-clmm

- Current program page (last updated 22 Dec 2026) lists Smart Contract Medium USD 5,000 flat; High USD 5,000–40,000; Critical USD 50,000 minimum / USD 505,000 maximum based on 10% of directly affected funds. Payout can be RAY, SOL or USDC on Solana; program says no KYC is required and every report needs code PoC.
- Tests must be on local forks only. The rules also prohibit testing with pricing oracles or third-party smart contracts. Do not run the repository's Anchor.toml test-validator configuration unreviewed: it is configured to clone mainnet accounts and includes external program/account dependencies. Build isolated mocks/local fixtures that comply with the program rules before testing.
- The bounty page explicitly excludes CLMM vulnerabilities marked in the OtterSec security review. Raydium's audit index also lists a Sec3 Q2 2026 CLMM re-audit covering Limit Order, Dynamic Fee and Single Asset Fee. Treat those reviewed surfaces/findings as excluded unless the current program terms say otherwise; do not re-discover known issues.
- Repo master inspected at 7eb1844e23285189be168f7735ef558fba802c36 (23 Dec 2026). It is public Rust/Anchor, but its README setup instructions are stale relative to Anchor.toml (README says Solana 2.3.0 / Anchor 0.32.1; config says Solana 3.1.10 / Anchor 1.0.2).
- The 27 Oct 2026 create_customizable_pool_v2 change removed a permission-PDA check intentionally and introduced a new pool seed index. Its dedicated test checks different seed indices, rejects zero, and exercises a legacy pool after the layout change. This is not evidence of a vulnerability. The corresponding path was not present in the explicit asset-path list inspected in the repo's SECURITY.md; obtain exact Immunefi scope confirmation before spending time on that instruction.
- Conclusion: Raydium remains the strongest higher-payout Rust fallback, but it is not the immediate target until scope, audit deltas, and compliant local test harness are mapped. Obyte Core/Wallet remains first because it is clearly in scope, active, public, and has a straightforward package test command.
