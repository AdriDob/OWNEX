"""Expansion sources for agent-native work markets (2026-11-27).

The base catalog already lists most agent-native markets (Agent Hansa,
Daydreams TaskMarket, Agentics, ...) under ``dev_bounty`` with
``source_family="agent_native_markets"``. They are NOT duplicated here
(name dedup would drop them anyway); re-categorizing them into
``agent_markets`` is a separate taxonomy migration.

This module only adds the adapter-backed market missing from the catalog.
The public listing API was verified live on 2026-11-27 (HTTP 200):
https://api.taskmarket.dev/api/tasks
"""

from cores.opportunity.sources_expansion._common import src

AGENT_MARKETS_EXTRA = [
    src(
        "Taskmarket",
        "https://taskmarket.dev",
        "agent_markets",
        "Daydreams TaskMarket: agent-native open tasks with on-chain USDC escrow; public task API, agent registration required to claim (blocked on owner).",
        family="agent_market",
        quality=0.72,
        payout_range="USDC escrow/task",
        priority=7,
        tags=["agent-market", "usdc", "crypto"],
        verified="2026-11-27",
    ),
]
