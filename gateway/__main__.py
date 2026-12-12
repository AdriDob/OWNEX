"""Run the OWNEX Remote Gateway: ``python -m gateway [--port N] [--host IP]``.

Refuses to start unless the gateway is enabled in config
(``~/.ownex/gateway/config.json`` → ``{"enabled": true}`` or
``OWNEX_GATEWAY_ENABLED=1``). Generates the local TLS identity on first run.
Binds the LAN address by default; ``--host 127.0.0.1`` restricts to local.
"""

from __future__ import annotations

import argparse
import sys


def main() -> int:
    parser = argparse.ArgumentParser(prog="ownex-gateway")
    parser.add_argument("--host", default=None, help="Bind address (default: first private LAN IP)")
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--no-tls", action="store_true", help="Disable TLS (local testing only)")
    args = parser.parse_args()

    from gateway.certs import ensure_identity
    from gateway.config import is_enabled, lan_addresses, load_config

    if not is_enabled():
        print("OWNEX Gateway is DISABLED. Enable it first:\n")
        print("  echo '{\"enabled\": true}' > ~/.ownex/gateway/config.json")
        print("  # or: OWNEX_GATEWAY_ENABLED=1 python -m gateway")
        return 2

    cfg = load_config()
    port = args.port or int(cfg.get("port", 8443))
    host = args.host or (lan_addresses()[0] if lan_addresses() else "127.0.0.1")

    ssl_kwargs: dict = {}
    if not args.no_tls:
        ident = ensure_identity()
        ssl_kwargs = {"ssl_certfile": ident["cert"], "ssl_keyfile": ident["key"]}
        print(f"[gateway] TLS cert fingerprint: {ident['fingerprint']}")

    import uvicorn

    print(f"[gateway] listening on https://{host}:{port} (device API under /v1, management under /manage)")
    uvicorn.run("gateway.app:app", host=host, port=port, **ssl_kwargs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
