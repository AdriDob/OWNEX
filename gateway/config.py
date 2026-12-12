"""Gateway configuration — disabled by default.

Enable by writing ``{"enabled": true}`` to ``~/.ownex/gateway/config.json``
or setting ``OWNEX_GATEWAY_ENABLED=1``. The service binds the LAN address
only when started explicitly (``python -m gateway``); it is never mounted
into the main backend app.
"""

from __future__ import annotations

import contextlib
import json
import os
import socket
from pathlib import Path

DEFAULT_PORT = 8443
PAIRING_TTL_SECONDS = 120
DEVICE_TOKEN_TTL_SECONDS = 30 * 24 * 3600  # 30 days
RATE_LIMIT_PER_MINUTE = 60
RATE_LIMIT_MUTATION_PER_MINUTE = 12


def data_dir() -> Path:
    d = Path(os.environ.get("OWNEX_GATEWAY_DIR", Path.home() / ".ownex" / "gateway"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def config_path() -> Path:
    return data_dir() / "config.json"


def load_config() -> dict:
    cfg: dict = {"enabled": False, "port": DEFAULT_PORT}
    with contextlib.suppress(OSError, json.JSONDecodeError):
        cfg.update(json.loads(config_path().read_text()))
    if os.environ.get("OWNEX_GATEWAY_ENABLED") == "1":
        cfg["enabled"] = True
    return cfg


def is_enabled() -> bool:
    return bool(load_config().get("enabled"))


def lan_addresses() -> list[str]:
    """Private LAN IPv4 addresses of this host (no public interfaces)."""
    addrs: list[str] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip.startswith(("192.168.", "10.", "172.")) and ip not in addrs:
                addrs.append(ip)
    except OSError:
        pass
    if not addrs:
        # Fallback: inspect all interfaces via connect-less UDP trick.
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("192.168.1.1", 80))
            ip = s.getsockname()[0]
            s.close()
            if ip.startswith(("192.168.", "10.", "172.")):
                addrs.append(ip)
        except OSError:
            pass
    return addrs


def instance_id() -> str:
    """Stable per-install instance id (created once)."""
    p = data_dir() / "instance_id"
    if p.exists():
        return p.read_text().strip()
    import secrets

    iid = secrets.token_hex(8)
    p.write_text(iid)
    return iid
