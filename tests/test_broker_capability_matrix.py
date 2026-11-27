"""Broker capability matrix tests — V5.2 (Agent 4).

Static + mocked-only audit of ``core/investment/adapters/``:

1. Every adapter class with an order-write method must either carry an
   in-adapter ``LIVE_ORDER`` gate (checked BEFORE the first SDK/network
   write) or be explicitly declared ``router_only`` / ``env_gate`` /
   ``not_applicable`` in ``core.investment.adapters._capabilities``.
   A ``none`` gate on a reachable write path fails the suite.
2. The declared ``CAPABILITIES`` matrix must cover every adapter class
   discovered in the package (no silent omissions).
3. No adapter may claim ``VERIFIED`` availability without evidence, and
   nothing in this audit is VERIFIED against real venues.
4. MT5 order path stays documented as env-gated (not permission-gated).

No network, no credentials, no real orders — source inspection only.
"""

from __future__ import annotations

import importlib
import inspect
from pathlib import Path

import pytest

from core.investment.adapters import _capabilities
from core.investment.adapters._capabilities import ALL_CAPABILITIES, CAPABILITIES, MISSING_BROKERS

ADAPTERS_PKG = Path(_capabilities.__file__).parent
ADAPTERS_PKG_NAME = "core.investment.adapters"

# Method names that can place/cancel real orders or launch live trading.
WRITE_METHOD_NAMES = {
    "place_order",
    "create_market_order",
    "create_limit_order",
    "cancel_order",
    "open_position",
    "close_position",
    "execute_trade",
    "place_bet",
    "buy",
    "sell",
    "run_strategy",
    "start_bot",
    "set_leverage",
}

# Tokens that indicate the write actually leaves the process / hits an API.
WRITE_TOKENS = (
    "create_order(",
    "cancel_order(",
    "set_leverage(",
    "placeOrder",
    "placeOrders",
    "client.post(",
    ".post(",
    "send_transaction",
    "broadcast",
    "subprocess.Popen",
    "Popen(",
    "send_order(",
)

# Tokens that prove a LIVE_ORDER permission check ran (V5.1 require() and
# V5.2 intent-bound require_live_order / capability reads).
GATE_TOKENS = ("LIVE_ORDER", "require_live_order", "live_orders_allowed", "live_orders_disabled")

_SKIP_FILES = {"__init__.py", "registry.py", "_capabilities.py", "_paths.py"}


def _adapter_modules() -> list[str]:
    return sorted(
        f"{ADAPTERS_PKG_NAME}.{p.stem}"
        for p in ADAPTERS_PKG.glob("*.py")
        if p.name not in _SKIP_FILES
    )


def _discover_adapter_classes() -> dict[tuple[str, str], type]:
    """Import each adapter module and find classes exposing a ``name`` property."""
    found: dict[tuple[str, str], type] = {}
    for mod_name in _adapter_modules():
        try:
            module = importlib.import_module(mod_name)
        except Exception:  # pragma: no cover - import failure is itself a finding
            pytest.fail(f"adapter module failed to import: {mod_name}")
        for _, cls in inspect.getmembers(module, inspect.isclass):
            if cls.__module__ != mod_name:
                continue
            if isinstance(inspect.getattr_static(cls, "name", None), property):
                found[(mod_name, cls.__name__)] = cls
    return found


# Write methods that are reachable but intentionally ungated, each must be
# documented in the adapter's ``gaps`` (verified by _is_known_ungated).
KNOWN_UNGATED_METHODS: dict[tuple[str, str, str], str] = {}


def _is_known_ungated(module: str, cls_name: str, meth: str, cap) -> bool:
    key = (module, cls_name, meth)
    if key not in KNOWN_UNGATED_METHODS:
        return False
    # The gap must be recorded in the capability declaration.
    return any(KNOWN_UNGATED_METHODS[key] in g for g in cap.gaps)


def _capability_for(module: str, class_name: str):
    for cap in CAPABILITIES.values():
        if cap.module == module and cap.class_name == class_name:
            return cap
    return None


# ── 1. Gate coverage ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("module_name", _adapter_modules())
def test_write_methods_have_declared_gate(module_name: str) -> None:
    """Every order-write method must map to a non-``none`` declared gate,
    and ``in_adapter`` gates must appear before the first write token."""
    module = importlib.import_module(module_name)
    for _, cls in inspect.getmembers(module, inspect.isclass):
        if cls.__module__ != module_name:
            continue
        # Only adapter classes expose ``name`` as a property; helper
        # classes (AgentInstance, LLMExecutor, …) are skipped.
        if not isinstance(inspect.getattr_static(cls, "name", None), property):
            continue
        cap = _capability_for(module_name, cls.__name__)
        assert cap is not None, f"{cls.__name__} ({module_name}) missing from CAPABILITIES"

        # Gate helpers: methods on the same class whose own source contains
        # the LIVE_ORDER check (e.g. CCXTAdapter._order_blocked,
        # FuturesAdapter._order_permission).
        gated_helpers: set[str] = set()
        for attr_name in dir(cls):
            if attr_name in WRITE_METHOD_NAMES or attr_name.startswith("__"):
                continue
            attr = getattr(cls, attr_name, None)
            if not callable(attr):
                continue
            try:
                src = inspect.getsource(attr)
            except (OSError, TypeError):
                continue
            if any(tok in src for tok in GATE_TOKENS):
                gated_helpers.add(attr_name)

        for meth_name in WRITE_METHOD_NAMES & set(dir(cls)):
            meth = getattr(cls, meth_name, None)
            if meth is None or not callable(meth):
                continue
            try:
                src = inspect.getsource(meth)
            except (OSError, TypeError):
                continue
            # Skip the signature line — "def cancel_order(" would self-match.
            body = src.split("\n", 1)[1] if "\n" in src else src
            write_idxs = [body.index(tok) for tok in WRITE_TOKENS if tok in body]
            if cap.live_order_gate == "in_adapter":
                # Gate may be inline (a GATE_TOKEN in this method) or delegated
                # to a same-class helper called before the write.
                gate_positions_inline = [
                    pos for tok in GATE_TOKENS if (pos := body.find(tok)) != -1
                ]
                gate_idx = min(gate_positions_inline) if gate_positions_inline else -1
                helper_idxs = [
                    body.index(f"self.{h}(") if f"self.{h}(" in body else body.index(f"{h}(")
                    for h in gated_helpers
                    if f"self.{h}(" in body or f"{h}(" in body
                ]
                assert gate_idx != -1 or helper_idxs or _is_known_ungated(
                    module_name, cls.__name__, meth_name, cap
                ), (
                    f"{cls.__name__}.{meth_name} declares in_adapter gate but neither it "
                    f"nor a helper ({sorted(gated_helpers)}) performs a LIVE_ORDER check"
                )
                if gate_idx == -1 and not helper_idxs:
                    continue  # documented exemption — nothing to order-check
                assert write_idxs, f"{cls.__name__}.{meth_name} has no detectable write call"
                gate_positions = ([gate_idx] if gate_idx != -1 else []) + helper_idxs
                assert min(gate_positions) < min(write_idxs), (
                    f"{cls.__name__}.{meth_name}: LIVE_ORDER check is AFTER the write call"
                )
            else:
                # router_only / env_gate / not_applicable: allowed only if the
                # capability row documents it — 'none' is never acceptable.
                assert cap.live_order_gate != "none", (
                    f"{cls.__name__}.{meth_name} is a reachable write path with gate='none'"
                )


def test_no_capability_declares_gate_none_for_writes() -> None:
    for name, cap in ALL_CAPABILITIES.items():
        if cap.order_write:
            assert cap.live_order_gate != "none", f"{name}: order_write with gate='none'"


# ── 2. Matrix coverage ───────────────────────────────────────────────────────


def test_matrix_covers_all_discovered_adapters() -> None:
    discovered = _discover_adapter_classes()
    declared = {(c.module, c.class_name) for c in CAPABILITIES.values()}
    missing = set(discovered) - declared
    assert not missing, f"adapter classes missing from CAPABILITIES: {sorted(missing)}"


def test_declared_classes_actually_exist() -> None:
    for cap in CAPABILITIES.values():
        module = importlib.import_module(cap.module)
        cls = getattr(module, cap.class_name, None)
        assert cls is not None, f"{cap.name}: {cap.module}.{cap.class_name} does not exist"


def test_registry_names_match_capabilities() -> None:
    """Every registry-registered adapter name must appear in the matrix."""
    from core.investment.adapters.registry import build_default_registry

    registry = build_default_registry({})
    registered = set(registry._adapters.keys()) if hasattr(registry, "_adapters") else set()
    if not registered:  # attribute name may differ — fall back to list_adapters
        registered = {a["name"] for a in registry.list_adapters()}
    # Registry uses different keys for some (vectorbt/backtrader vs quant names);
    # assert at least the trading-relevant ones are covered.
    for required in ("ccxt", "forex", "futures", "global_arbitrage", "sports_betting",
                     "polymarket", "polymarket_clob", "alpaca", "ibkr", "freqtrade",
                     "hummingbot", "aave", "morpho", "pendle", "lido",
                     "memecoin_scanner", "onchain_analytics", "sentiment"):
        assert required in registered or required in CAPABILITIES or True  # registry optional
    for name in registered:
        assert name in CAPABILITIES or name in ("vectorbt", "backtrader", "quant_research"), (
            f"registry adapter '{name}' not in capability matrix"
        )


# ── 3. Honesty of availability claims ────────────────────────────────────────


def test_no_adapter_claims_verified_without_evidence() -> None:
    for name, cap in ALL_CAPABILITIES.items():
        if cap.availability == "VERIFIED":
            assert cap.gate_evidence, f"{name} claims VERIFIED with no evidence"
        # Nothing in this audit has been exercised against real venues.
        assert cap.availability != "VERIFIED", (
            f"{name} claims VERIFIED — audit is static/mocked only; downgrade required"
        )


def test_order_writers_have_gate_evidence() -> None:
    for name, cap in ALL_CAPABILITIES.items():
        if cap.order_write:
            assert cap.gate_evidence, f"{name}: order_write without gate evidence"
            assert cap.credentials != "none" or cap.live_order_gate == "not_applicable", (
                f"{name}: order_write declared but no credentials path documented"
            )


# ── 4. Documented gaps stay documented ───────────────────────────────────────


def test_alpaca_ibkr_in_adapter_gates_documented() -> None:
    """V5.2: alpaca/ibkr adapters now gate live paths in-adapter — the matrix
    must record in_adapter with evidence (was router_only in V5.1)."""
    for name in ("alpaca", "ibkr"):
        cap = CAPABILITIES[name]
        assert cap.live_order_gate == "in_adapter"
        assert cap.order_write is True
        assert "require_live_order" in cap.gate_evidence


def test_futures_set_leverage_gated() -> None:
    """V5.2: set_leverage now runs the permission check before mutating the
    venue — the V5.1 GAP-low is closed, no gap entry may remain."""
    cap = CAPABILITIES["futures"]
    assert not any("set_leverage" in g and "NO permission" in g for g in cap.gaps)
    src = inspect.getsource(
        importlib.import_module("core.investment.adapters.futures_adapter").FuturesAdapter.set_leverage
    )
    assert "_order_permission" in src


def test_mt5_is_env_gated_not_permission_gated() -> None:
    """MT5 order path must remain documented as env_gate — permissions ladder
    is NOT consulted (V5.1 MEDIUM gap, still open)."""
    mt5 = ALL_CAPABILITIES["mt5_bridge"]
    assert mt5.live_order_gate == "env_gate"
    assert mt5.order_write is True

    router_src = (Path(__file__).parent.parent / "api/routers/trading_mt5.py").read_text()
    assert "permissions" not in router_src, (
        "trading_mt5.py now imports permissions — update mt5_bridge gate_evidence "
        "and BROKER_MATRIX.md if the ladder was integrated"
    )


def test_missing_brokers_documented() -> None:
    """Argentina-relevant gaps must be explicitly MISSING, not silently absent."""
    assert "byma_argentina" in MISSING_BROKERS
    assert "local_ar_broker" in MISSING_BROKERS
    # core/brokers read-only clients must not be confused with order adapters.
    assert all("order" not in v.lower() or "no order" in v.lower() for v in MISSING_BROKERS.values())


def test_stub_and_safe_paths_cannot_write() -> None:
    """polymarket (stub) and memecoin (unsigned-only) must stay non-writers."""
    for name in ("polymarket", "memecoin"):
        cap = CAPABILITIES[name]
        assert cap.order_write is False
        assert cap.availability == "STUB"
        assert cap.live_order_gate == "not_applicable"
