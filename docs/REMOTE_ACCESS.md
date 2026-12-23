# OWNEX — Acceso local y remoto (Workspace)

OWNEX es **Local-First**: el motor (FastAPI + scheduler + EventBus + WorkBank)
corre en esta máquina. El Workspace Vue es la ventana de control — se sirve
desde el propio backend, no necesita build separado en producción.

## Local

| URL | Qué es |
|---|---|
| `http://localhost:8000/workspace/` | Workspace oficial (SPA compilada desde `workspace/dist`) |
| `http://localhost:8000/api/docs` | OpenAPI de la API |
| `http://localhost:5173` | Solo desarrollo (Vite dev server con proxy `/api`) |

`/ ` redirige browsers a `/workspace/`; la UI legacy (`frontend/dist`) ya no
se sirve.

## Supervisión del proceso

`ownex-backend.service` (systemd **user**, enabled):

```bash
systemctl --user status ownex-backend.service
systemctl --user restart ownex-backend.service   # tras cambios de código
journalctl --user -u ownex-backend.service -f    # logs
```

`Restart=always` + `RestartSec=10` — el backend se recupera solo si crashea.

## Acceso desde otros dispositivos

### Mismo Wi-Fi (LAN)

El servicio escucha en `0.0.0.0:8000`. Desde otro dispositivo en la misma red:

```
http://<IP-de-esta-PC>:8000/workspace/
```

**Ojo WSL2**: si OWNEX corre dentro de WSL2 con NAT, la IP de WSL no es
alcanzable desde otros dispositivos. Opciones:

- **Tailscale (recomendado)**: instalar Tailscale en la PC y en cada
  dispositivo; acceder por la IP 100.x del tailnet
  (`http://100.123.166.30:8000/workspace/`). Funciona dentro y fuera de casa.
- **netsh portproxy** en Windows (admin):
  `netsh interface portproxy add v4tov4 listenport=8000 listenaddress=0.0.0.0 connectport=8000 connectaddress=<IP-WSL>`
  + regla de firewall inbound TCP 8000.

### Desde internet

**No publicar el puerto 8000 directamente.** Usar Tailscale/WireGuard.
Si algún día hace falta exposición pública: HTTPS obligatorio + cookies
`Secure` (hoy la cookie se marca `secure` solo cuando el request llega por
HTTPS — verificar `request.url.scheme` tras un proxy).

## Autenticación

- Login device-based: `POST /api/auth/login` devuelve token + cookie
  `ownex-session` (httpOnly, SameSite=lax, 30 días).
- REST: `Authorization: Bearer <token>` o la cookie.
- SSE (`/api/workspace/events`) y WebSocket (`/api/ws/*`): `?token=` —
  EventSource no puede mandar headers.
- CSRF: los POST desde cookie requieren el header CSRF que inyecta
  `workspace/src/lib/csrf.ts`; Bearer-only clientes no lo necesitan.

## Realtime

`GET /api/workspace/events` (SSE) streamea todos los eventos del EventBus
canónico: replay de 30 + heartbeat 15s. La UI se suscribe vía
`workspace/src/stores/events.ts`.
