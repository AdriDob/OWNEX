# OWNEX Workspace — Anexo de requisitos (incorporado)

## 1. Centro de notificaciones — exclusivamente in-app
- Nada de emails, Telegram, Discord, WhatsApp, SMS ni push del SO.
- Bandeja interna persistente conectada al EventBus de OWNEX.
- Backend almacena eventos aunque el navegador esté cerrado; al reabrir se recuperan pendientes. No prometer alertas con navegador cerrado.
- UI: campana con contador, bandeja completa, toasts en tiempo real, historial persistente, leídas/todas, archivar, fijar, buscar/filtrar, agrupar repetidos, silenciar categorías, severidad, abrir módulo relacionado, evidencias, vincular con conversaciones Devin.
- Categorías: Earn, Pagos, Invest, Wallets, Riesgo, Conectores, Sistema, Devin, Seguridad, Human Gate.
- Engine separado: **Notification Engine** (registra/presenta eventos) vs **Financial Data Engine** (conecta/normaliza/conciliación). Devin consume ambos, no garantiza integridad.

## 2. Universal Investment Connection Center (INVEST → CONEXIONES)
Conexión independiente de Devin: OWNEX recopila/normaliza/conciliación; Devin analiza.

### Categorías de proveedores
- Brokers argentinos: IOL, PPI, Cocos, Balanz, Bull Market Brokers, otros.
- Brokers internacionales: Interactive Brokers, otros.
- Exchanges cripto: Binance, Bybit, OKX, Kraken, Coinbase, otros.
- Wallets: MetaMask/EVM, Solana, Bitcoin, Ledger, otras.
- Fintech/billeteras AR: Lemon, Ripio, Belo, Buenbit, Mercado Pago, Ualá, Prex.
- Polymarket y copy trading: integrar en el mismo modelo de conexiones/posiciones.
- Catálogo ≠ conexión disponible: cada proveedor documenta método de acceso y limitaciones.

### APIs verificadas para empezar
- IOL: REST + WebSocket oficial — developers.iolinversiones.com
- PPI: API oficial gratuita (habilitar desde cuenta) — itatppi.github.io/ppi-official-api-docs
- IBKR: Web API oficial — interactivebrokers.com/campus
- Binance/Bybit/OKX: APIs oficiales (balances/posiciones read + trading separado)
- MetaMask: SDK multichain (EVM + Solana)
- Belo: su API pública es tesorería empresarial — NO asumir cuenta personal.
- Sin scraping de sesiones ni automatización de logins. Fallback: importar CSV/XLSX marcados como "importado, pendiente de validación".

### Funcionalidades por conexión
Ficha: proveedor, tipo, id interno, moneda base, país, método, permisos, estado, última sync, errores, verificación. Datos: balance total/disponible/bloqueado, tenencias, posiciones, operaciones, historial, depósitos/retiros, comisiones, PnL. Acciones: agregar, credenciales, validar, sincronizar, desconectar, revocar, inspeccionar errores.

### Arquitectura de adaptadores
Contrato común para todos los proveedores; Normalization Engine (balances, transactions, positions, trades, deposits/withdrawals, provenance, reconciliation).

### Seguridad obligatoria
- Solo lectura primero. Sin retiros/transferencias. Sin seed phrases. Sin claves privadas de wallets. Devin nunca ve secretos. Vault en backend, secretos enmascarados en frontend. Permisos consulta vs trading separados. Autorización humana reforzada. Auditoría de conexiones.
- Wallets on-chain: registrar dirección pública sin firmante; balances vía RPC separados de firma.

### Patrimonio unificado
Pantalla consolidada: patrimonio por moneda, equivalente USD/ARS, distribución por plataforma/activo, capital disponible/comprometido, evolución histórica, movimientos entre cuentas, diferencias sin reconciliar. Conversión con cotización+fuente+timestamp. Evitar duplicar patrimonio en movimientos internos.

### Orden de implementación
1. Notification Engine in-app + persistencia
2. Connection Center + registro de proveedores
3. IOL y PPI
4. Binance, Bybit, OKX
5. MetaMask, EVM, Solana, Bitcoin
6. Interactive Brokers
7. Brokers/billeteras AR restantes + Polymarket/copy trading
8. Normalización financiera y reconciliación global
