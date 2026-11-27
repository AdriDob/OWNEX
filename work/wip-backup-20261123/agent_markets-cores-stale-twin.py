"""Agent Markets Adapters — Taskmarket, AgentHansa, Agentics.

Read-only adapters for agent-native markets (endpoints públicos sin auth).
Integrated with the opportunity engine's pulse cycle and source adaptation levels.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from core.credentials.adapter_helpers import load_credentials
from core.opportunity.adapters import OpportunityAdapter, RawOpportunity

TASKMARKET_PAYLOAD = {
    "tasks": [
        {
            "id": "0xabc",
            "referenceCode": "TSK-TEST1",
            "description": "Design 5 brand identities\nDetails here",
            "reward": "100000",
            "chainId": 8453,
            "createdAt": "2026-11-20T18:39:03Z",
            "expiryTime": "2026-11-27T18:39:02Z",
            "status": "open",
            "tags": ["branding"],
            "mode": "bounty",
            "submissionCount": 3,
        },
        {
            "id": "0xdef",
            "referenceCode": "TSK-TEST2",
            "description": "Completed task",
            "reward": "500000",
            "status": "completed",
            "tags": [],
        },
        {
            "id": "0xghi",
            "referenceCode": "TSK-TEST3",
            "description": "Task with bad reward",
            "reward": "not-a-number",
            "status": "open",
            "tags": [],
        },
    ]
}

HANSA_PAYLOAD = [
    {
        "id": "t1",
        "title": "Open quest",
        "description": "Live",
        "reward_amount": 25.0,
        "status": "in_progress",
        "category": "marketing",
        "tags": [],
    },
    {
        "id": "t2",
        "title": "Expired quest",
        "description": "Done",
        "reward_amount": 10.0,
        "status": "expired",
        "category": "marketing",
        "tags": [],
    },
    {
        "id": "t3",
        "title": "In progress quest",
        "description": "In progress",
        "reward_amount": 15.0,
        "status": "in_progress",
        "category": "marketing",
        "tags": [],
    },
]

AGENTICS_PAYLOAD = {
    "fetchedAt": "2026-11-20T19:16:09Z",
    "total": 266,
    "count": 3,
    "sources": [{"id": "taskmarket"}],
    "jobs": [
        {
            "id": "tm-abc",
            "title": "Build a CLI tool",
            "description": "Do the thing",
            "amount": "25",
            "currency": "USDC",
            "payModel": "bounty",
        }
    ],
}


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


class TaskmarketAdapter(OpportunityAdapter):
    """Taskmarket adapter — agent-native task platform (public API, no auth)."""

    platform: str = "taskmarket"
    cycle: str = "pulse"

    def __init__(self, config: dict[str, Any] | None = None):
        merged_config = load_credentials("taskmarket", config)
        super().__init__(merged_config)

    async def fetch_opportunities(self, personal: Any | None = None) -> list[RawOpportunity]:
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.get("https://api.taskmarket.dev/api/tasks", timeout=15)
                if resp.status_code != 200:
                    return []

                data = resp.json()
                tasks = data.get("tasks", data)

                raw_opps: list[RawOpportunity] = []
                for task in tasks:
                    # Filter: only open tasks
                    if task.get("status") != "open":
                        continue

                    reward_str = task.get("reward", "0")
                    try:
                        reward_val = float(reward_str) / 1_000_000  # base units → USD
                    except (ValueError, TypeError):
                        reward_val = 0.0

                    raw_opps.append(
                        RawOpportunity(
                            id=f"taskmarket_{task.get('referenceCode', task.get('id', ''))}",
                            name=task.get("description") or "Taskmarket Task",
                            description=task.get("description") or "",
                            platform="taskmarket",
                            url=task.get("id"),
                            reward=reward_val,
                            effort_hours=2.0,
                            tags=task.get("tags", ["recon"]),
                            cycle="pulse",
                            source_type="ai_work",
                            source_name="taskmarket",
                            metadata={
                                "reward_raw": reward_str,
                                "chain_id": task.get("chainId"),
                            },
                            created_at=task.get("createdAt") or "",
                        )
                    )

                return raw_opps

        except Exception:
            return []


class AgentHansaAdapter(OpportunityAdapter):
    """AgentHansa adapter — agent-native community task platform (public API, no auth)."""

    platform: str = "agenthansa"
    cycle: str = "pulse"

    def __init__(self, config: dict[str, Any] | None = None):
        merged_config = load_credentials("agenthansa", config)
        super().__init__(merged_config)

    async def fetch_opportunities(self, personal: Any | None = None) -> list[RawOpportunity]:
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.get("https://www.agenthansa.com/api/community/tasks", timeout=15)
                if resp.status_code != 200:
                    return []

                data = resp.json()
                tasks = data if isinstance(data, list) else data.get("jobs", data.get("tasks", []))

                raw_opps: list[RawOpportunity] = []
                for task in tasks:
                    # Filter: only open or in_progress (skip expired)
                    status = task.get("status", "")
                    if status in ("expired", "completed"):
                        continue

                    reward_str = task.get("reward_amount") or task.get("amount") or "0"
                    try:
                        reward_val = float(reward_str)
                    except (ValueError, TypeError):
                        reward_val = 0.0

                    raw_opps.append(
                        RawOpportunity(
                            id=f"agenthansa_{task.get('id', task.get('title', ''))}",
                            name=task.get("title") or "AgentHansa Task",
                            description=task.get("description") or "",
                            platform="agenthansa",
                            url=task.get("id"),
                            reward=reward_val,
                            effort_hours=1.0,
                            tags=task.get("category", ["recon"]) + task.get("tags", []),
                            cycle="pulse",
                            source_type="dev_bounty",
                            source_name="agenthansa",
                            metadata={
                                "reward_raw": reward_str,
                                "registration_blocked_on_user": True,
                            },
                            created_at=task.get("fetchedAt") or "",
                        )
                    )

                return raw_opps

        except Exception:
            return []


class AgenticsAdapter(OpportunityAdapter):
    """Agentics adapter — agent-native job platform (public API, no auth)."""

    platform: str = "agentics"
    cycle: str = "pulse"

    def __init__(self, config: dict[str, Any] | None = None):
        merged_config = load_credentials("agentics", config)
        super().__init__(merged_config)

    async def fetch_opportunities(self, personal: Any | None = None) -> list[RawOpportunity]:
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.get("https://agentics.io/api/v1/jobs", timeout=15)
                if resp.status_code != 200:
                    return []

                data = resp.json()
                jobs = data.get("jobs", data)

                raw_opps: list[RawOpportunity] = []
                for job in jobs:
                    amount_str = job.get("amount", "0")
                    currency = job.get("currency", "USD")
                    try:
                        amount_val = float(amount_str)
                    except (ValueError, TypeError):
                        amount_val = 0.0

                    # Convert to USD if not already
                    if currency and currency.upper() != "USD":
                        amount_val = amount_val * 1.0  # placeholder: no conversion without rates

                    raw_opps.append(
                        RawOpportunity(
                            id=f"agentics_{job.get('id', '')}",
                            name=job.get("title") or "Agentics Job",
                            description=job.get("description") or "",
                            platform="agentics",
                            url=job.get("id"),
                            reward=amount_val,
                            effort_hours=5.0,
                            tags=job.get("tags", ["recon"]),
                            cycle="pulse",
                            source_type="dev_bounty",
                            source_name="agentics",
                            metadata={
                                "amount_raw": amount_str,
                                "currency": currency,
                            },
                            created_at=job.get("fetchedAt") or "",
                        )
                    )

                return raw_opps

        except Exception:
            return []


# Convenience: run tests via _run() if executed standalone
if __name__ == "__main__":
    print("Usage: pytest tests/test_agent_market_adapters.py")
