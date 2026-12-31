# OpenCode via local OmniRoute

## Estado

OWNEX utiliza la instancia local de OmniRoute como gateway OpenAI-compatible para acceder a modelos de OpenCode configurados en la máquina. El runner de investigación no debe depender de la API pública de OpenCode ni asumir que un modelo gratuito está disponible desde clientes HTTP externos.

## Configuración local

| Variable | Valor predeterminado / uso |
|----------|----------------------------|
| `OPENCODE_BASE_URL` | `http://localhost:20128/v1` |
| `OPENCODE_API_KEY` | Opcional, según la autenticación configurada en OmniRoute |
| `OPENCODE_MODEL` | `oc/nemotron-3.5-lightning-free` |
| `OWNEX_SECURITY_RESEARCH_MODEL` | Override opcional usado solo por el motor de investigación |

Ejemplo de configuración en el entorno local (no guardar credenciales en Git):

```bash
export OPENCODE_BASE_URL="http://localhost:20128/v1"
export OPENCODE_API_KEY="omniroute"
export OPENCODE_MODEL="oc/nemotron-3.5-lightning-free"
```

El gateway debe estar levantado localmente y publicar el modelo elegido. OWNEX no inicia OmniRoute ni otro servicio adicional.

## Verificación

Antes de usar el proveedor, OWNEX comprueba la disponibilidad del gateway mediante `/models` y después usa `/chat/completions`. Si no está disponible, el ciclo queda registrado como incompleto y se reintenta en una ejecución posterior. No se convierte una revisión fallida en una auditoría limpia.

La selección del modelo de investigación es:

1. `OWNEX_SECURITY_RESEARCH_MODEL`
2. `OPENCODE_MODEL`
3. `oc/nemotron-3.5-lightning-free`

## API pública de OpenCode

La API actual de OpenCode Console usa endpoints bajo `https://opencode.ai/inference/openai/v1` y requiere una API key para clientes externos. Los modelos de chat del nivel gratuito solo están disponibles dentro de OpenCode; no debe configurarse esa API como un endpoint HTTP gratuito de OWNEX. Para el uso local gratuito, utilizar el gateway OmniRoute documentado arriba.

## Seguridad

- Las llamadas del runner envían prompts de revisión de código, nunca herramientas al modelo.
- La respuesta del modelo permanece como hipótesis no verificada.
- OWNEX valida IDs y rangos de líneas contra los fragmentos proporcionados.
- Ningún hallazgo se confirma automáticamente ni se envía a Immunefi.
- Si el proveedor falla, el job se conserva para reintento sin marcar cobertura como completa.
