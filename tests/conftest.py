"""Shared fixtures for CATEYE test suite."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest

# Ensure the repo root precedes tests/ on sys.path so the real `core` package
# is not shadowed by the tests/core fixtures directory when pytest is invoked
# via the console script (which does not add the cwd to sys.path).
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

# ── HOME isolation (must run before ANY project module is imported) ──────
# Many stores resolve ``~/.orion`` / ``~/.ownex`` via ``Path.home()`` or
# ``os.path.expanduser`` — at call time OR frozen at import. Redirecting HOME
# here, before test modules (and the modules they import) are loaded, makes
# every one of those resolutions land in a throwaway dir instead of the
# user's real home. ORION_*/HERMES_* env vars are redirected for the same
# reason. The real home stays available as ORIGINAL_HOME for fixtures that
# legitimately need it (e.g. go toolchain paths).
_REAL_HOME = Path.home()
_SESSION_HOME = Path(tempfile.mkdtemp(prefix="ownex_pytest_home_"))
os.environ.setdefault("ORIGINAL_HOME", str(_REAL_HOME))
os.environ["HOME"] = str(_SESSION_HOME)
os.environ["ORION_HOME"] = str(_SESSION_HOME / ".orion")
os.environ["ORION_DATA_DIR"] = str(_SESSION_HOME / ".orion" / "data")
os.environ["ORION_LOGS"] = str(_SESSION_HOME / ".orion" / "logs")
os.environ["HERMES_HOME"] = str(_SESSION_HOME / ".hermes")
# Go toolchain binaries live under the REAL home — modules that resolve
# GOPATH/~/go at import must still find them.
os.environ.setdefault("GOPATH", str(_REAL_HOME / "go"))

os.environ.setdefault("CATEYE_CSRF_DISABLED", "1")

# Isolate test DB: never touch the real database/catseye.db
os.environ["DATABASE_URL"] = f"sqlite:////tmp/cateye_test_{os.getpid()}.db"

from database.db import DATABASE_URL as _DB_URL  # noqa: E402

if "catseye.db" in _DB_URL:
    raise RuntimeError(f"Refusing to run tests against the real database (DATABASE_URL={_DB_URL!r}). Set DATABASE_URL to a temp path first.")


@pytest.fixture(scope="session", autouse=True)
def _cleanup_test_db() -> None:
    """Remove the per-PID temp test DB after the session."""
    yield
    for suffix in ("", "-shm", "-wal"):
        p = Path(f"/tmp/cateye_test_{os.getpid()}.db{suffix}")
        if p.exists():
            p.unlink()


@pytest.fixture(scope="session", autouse=True)
def _init_test_db() -> None:
    """Create all tables once for the session.

    TestClient(app) without a `with:` block does not run the lifespan, so
    db.init_db() never fires and tables like `users`/`memory_records` are missing
    when tests query the DB directly (e.g. tests/test_learning.py fixture).
    """
    from cores.learning import profile as _learning_models  # noqa: F401
    from cores.targets import models as _targets_models  # noqa: F401
    from database import models  # noqa: F401 — register metadata
    from database.db import Base, engine

    Base.metadata.create_all(bind=engine)


@pytest.fixture(scope="session", autouse=True)
def _set_license_key() -> None:
    """Generate a dev Ed25519 key pair at test time for license generation."""
    if "CATEYE_LICENSE_PRIVATE_KEY" not in os.environ:
        from base64 import b64encode

        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        key = Ed25519PrivateKey.generate()
        priv_raw = key.private_bytes_raw()
        os.environ["CATEYE_LICENSE_PRIVATE_KEY"] = b64encode(priv_raw).decode()
        os.environ["CATEYE_LICENSE_PUBLIC_KEY"] = b64encode(key.public_key().public_bytes_raw()).decode()


@pytest.fixture(scope="session", autouse=True)
def _isolated_ownex_data_dir(tmp_path_factory: pytest.TempPathFactory):
    """Point OWNEX_DATA_DIR at a session temp dir for the whole suite.

    api.main pins OWNEX_DATA_DIR=~/.ownex at import time, which makes every
    store that resolves paths lazily (core.investment._paths, economy events,
    payment trails, live pipeline, ...) share the user's REAL state during
    tests. This fixture overrides it once per session; tests that need a
    different dir keep using monkeypatch.setenv as before.

    Modules that froze a path at import time are NOT covered — that is a
    known residual risk tracked in docs/v5.1.
    """
    session_dir = tmp_path_factory.mktemp("ownex_session_data")
    saved = {k: os.environ.get(k) for k in ("OWNEX_DATA_DIR", "CATEYE_DATA_DIR")}
    os.environ["OWNEX_DATA_DIR"] = str(session_dir)
    os.environ["CATEYE_DATA_DIR"] = str(session_dir)
    # get_config() is a process-wide singleton that may already have been
    # created during test collection (before this fixture ran). OWNEXConfig
    # froze data_dir to the pre-fixture env, so every get_config().data_dir
    # consumer (connections stores, etc.) would still hit real user state.
    # Reset it now that OWNEX_DATA_DIR points at the session temp dir.
    try:
        from cores.env import config as _env_config

        _env_config._CONFIG_INSTANCE = None
    except Exception:
        pass
    yield session_dir
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


@pytest.fixture(scope="session", autouse=True)
def _guard_real_stores_untouched():
    """Fail the session if any test wrote to the user's real OWNEX stores.

    Snapshots ~/.ownex and ~/.orion store files before the suite and asserts
    they are byte-identical afterwards. This is the V5.1 FASE 4 isolation
    proof: a green suite must not modify persistent user state.

    Skip guard when OWNEX_STORE_GUARD=0 (useful for local development with
    daemons/autopilots continuously writing to ~/.ownex).
    """
    import os

    if os.environ.get("OWNEX_STORE_GUARD", "") == "0":
        pytest.skip("Guard disabled via OWNEX_STORE_GUARD=0")
        return

    import hashlib

    # Real persistent roots. Huge/irrelevant subtrees are excluded by name;
    # oversized files are fingerprinted by size+mtime instead of content hash
    # so the guard stays cheap on multi-GB stores while still detecting
    # create/modify/delete of every file.
    # NOTE: repo ``data/`` is intentionally NOT watched — it is the dev
    # server's live store (a running uvicorn process writes it continuously),
    # so changes there cannot be attributed to the test suite. Isolation for
    # that root relies on OWNEX_DATA_DIR being set before stores resolve it.
    skip_dirs = {"targets", "backups", "database", "evidence_vault", "__pycache__"}
    max_hash_bytes = 64 * 1024 * 1024
    # _REAL_HOME was captured before HOME was redirected — the guard must
    # watch the user's REAL stores, not the isolated session home.
    real_home = Path(os.environ.get("ORIGINAL_HOME", str(Path.home()))).resolve()
    roots = [
        real_home / ".ownex",
        real_home / ".orion",
        real_home / ".local" / "share" / "OWNEX",
    ]

    def _fingerprint(f: Path) -> str:
        try:
            size = f.stat().st_size
        except OSError:
            return "unreadable"
        if size > max_hash_bytes:
            st = f.stat()
            return f"meta:{size}:{st.st_mtime_ns}"
        return "sha256:" + hashlib.sha256(f.read_bytes()).hexdigest()

    def _snapshot() -> dict[str, str]:
        snap: dict[str, str] = {}
        for root in roots:
            if not root.exists():
                continue
            for f in sorted(root.rglob("*")):
                if not f.is_file():
                    continue
                try:
                    rel_parts = f.relative_to(root).parts[:-1]
                except ValueError:
                    continue
                if skip_dirs & set(rel_parts):
                    continue
                snap[str(f)] = _fingerprint(f)
        return snap

    before = _snapshot()
    yield
    after = _snapshot()
    changed = sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p))
    if changed:
        raise AssertionError(
            "Test suite modified real user stores (~/.ownex, ~/.orion, ~/.local/share/OWNEX):\n" + "\n".join(changed[:50])
        )

    # Real persistent roots. Huge/irrelevant subtrees are excluded by name;
    # oversized files are fingerprinted by size+mtime instead of content hash
    # so the guard stays cheap on multi-GB stores while still detecting
    # create/modify/delete of every file.
    # NOTE: repo ``data/`` is intentionally NOT watched — it is the dev
    # server's live store (a running uvicorn process writes it continuously),
    # so changes there cannot be attributed to the test suite. Isolation for
    # that root relies on OWNEX_DATA_DIR being set before stores resolve it.
    skip_dirs = {"targets", "backups", "database", "evidence_vault", "__pycache__"}
    max_hash_bytes = 64 * 1024 * 1024
    # _REAL_HOME was captured before HOME was redirected — the guard must
    # watch the user's REAL stores, not the isolated session home.
    real_home = Path(os.environ.get("ORIGINAL_HOME", str(Path.home())))
    roots = [
        real_home / ".ownex",
        real_home / ".orion",
        real_home / ".local" / "share" / "OWNEX",
    ]

    def _fingerprint(f: Path) -> str:
        try:
            size = f.stat().st_size
        except OSError:
            return "unreadable"
        if size > max_hash_bytes:
            st = f.stat()
            return f"meta:{size}:{st.st_mtime_ns}"
        return "sha256:" + hashlib.sha256(f.read_bytes()).hexdigest()

    def _snapshot() -> dict[str, str]:
        snap: dict[str, str] = {}
        for root in roots:
            if not root.exists():
                continue
            for f in sorted(root.rglob("*")):
                if not f.is_file():
                    continue
                if skip_dirs & set(f.relative_to(root).parts[:-1]):
                    continue
                snap[str(f)] = _fingerprint(f)
        return snap

    before = _snapshot()
    yield
    after = _snapshot()
    changed = sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p))
    if changed:
        raise AssertionError("Test suite modified real user stores (~/.ownex, ~/.orion, ~/.local/share/OWNEX):\n" + "\n".join(changed[:50]))


# ── Path fixtures ─────────────────────────────────────────────────


@pytest.fixture(scope="session")
def project_root() -> Path:
    return Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def go_bin() -> Path:
    # HOME is redirected for the suite — real toolchain lives under the
    # original home.
    return Path(os.environ.get("ORIGINAL_HOME", str(Path.home()))) / "go" / "bin"


@pytest.fixture
def recon_tools(go_bin: Path) -> dict[str, Path | None]:
    """Resolve all recon tool paths."""
    from cores.recon.tools import _resolve_tool

    return {
        "subfinder": _resolve_tool("subfinder"),
        "katana": _resolve_tool("katana"),
        "httpx": _resolve_tool("httpx"),
    }


# ── Test data factories ───────────────────────────────────────────


@pytest.fixture
def target_factory() -> dict[str, Any]:
    """Create a minimal target payload."""
    return {
        "name": "test-target.example.com",
        "domain": "example.com",
    }


@pytest.fixture
def endpoint_factory() -> dict[str, Any]:
    """Create a minimal endpoint payload."""
    return {
        "path": "/api/test",
        "method": "GET",
        "params": {},
    }


@pytest.fixture
def finding_factory() -> dict[str, Any]:
    """Create a minimal finding payload."""
    return {
        "vulnerability_type": "information_disclosure",
        "severity": "medium",
        "description": "Test finding description",
    }


@pytest.fixture
def report_factory() -> dict[str, Any]:
    """Create a minimal report payload."""
    return {
        "format": "hackerone_json",
        "severity": "medium",
        "vulnerability": "information_disclosure",
    }


@pytest.fixture
def verdict_factory() -> dict[str, Any]:
    """Create a confirmed verdict payload."""
    return {
        "hot_path_id": "0:endpoint:GET:/api/test",
        "status": "confirmed",
        "confidence": 0.85,
        "reason": "Test verdict reason",
    }


@pytest.fixture
def evidence_factory() -> dict[str, Any]:
    """Create a minimal evidence entry."""
    return {
        "type": "request_response",
        "request": "GET /api/test HTTP/1.1",
        "response": "HTTP/1.1 200 OK",
        "signals": ["test_signal"],
    }


@pytest.fixture
def scan_context_factory() -> dict[str, Any]:
    """Create a full scan context for pipeline testing."""
    return {
        "target_id": 1,
        "target_name": "test-target.example.com",
        "baseline_token": None,
        "probe_token": None,
        "endpoints": [
            {"path": "/api/users", "method": "GET", "params": {"id": "1"}},
            {"path": "/api/admin", "method": "POST", "params": {"action": "delete"}},
            {"path": "/api/data", "method": "GET", "params": {}},
        ],
    }
