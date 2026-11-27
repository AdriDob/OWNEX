"""Taskmarket Executor — discovery-only read tasks from TaskMarket API.

Read-only: fetch open tasks. Claiming/registration/submit_work blocked behind
explicit human authorization (see docs/FINAL_HUMAN_ACTIONS.md).

The executor resolves its API token through the project-scoped credential broker
(core.security.credential_broker). If no credential is assigned to the project,
execute() returns a clear ExecutionResult — no os.getenv() fallback.
"""

from __future__ import annotations

from typing import Any

import httpx

from core.opportunity.executors import BaseExecutor, ExecutionResult


class TaskmarketExecutor(BaseExecutor):
    """Taskmarket (Daydreams) read-only discovery executor.

    Endpoint: GET https://api.taskmarket.dev/api/tasks (no auth required for fetch).
    Rewards are escrowed USDC on-chain; claiming/registration requires agent
    identity — NOT performed by this executor.
    """

    platform = "taskmarket"
    credential_sources = {"taskmarket": "token"}

    def __init__(self, config: dict[str, Any] | None = None):
        super().__init__(config)
        self.base_url = self.config.get("base_url", "https://api.taskmarket.dev")

    async def execute(self, action: str, **kwargs: Any) -> ExecutionResult:
        if action == "fetch_tasks":
            return await self.fetch_tasks()
        if action == "health_check":
            return await self.health_check()
        return ExecutionResult(False, action, "taskmarket", error=f"Unknown action: {action}")

    async def fetch_tasks(self) -> ExecutionResult:
        """Fetch open tasks from Taskmarket API (public, no auth required)."""
        try:
            # If a token is assigned to this project, use it in headers;
            # otherwise the API accepts unauthenticated calls for public data.
            token = self.credential("taskmarket")
            headers = {}
            if token:
                headers["Authorization"] = f"Bearer {token}"

            async with httpx.AsyncClient() as client:
                resp = await client.get(
                    f"{self.base_url}/api/tasks",
                    headers=headers,
                    timeout=15,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    tasks = data if isinstance(data, list) else data.get("tasks", data.get("data", []))
                    return ExecutionResult(
                        True,
                        "fetch_tasks",
                        "taskmarket",
                        data={"tasks": tasks, "source": "taskmarket"},
                    )
                return ExecutionResult(
                    False,
                    "fetch_tasks",
                    "taskmarket",
                    error=f"HTTP {resp.status_code}: {resp.text[:200]}",
                )
        except Exception as e:
            from logging import getLogger

            getLogger("ownex.opportunity.executors").warning("TaskmarketExecutor fetch_tasks failed: %s", e)
            return ExecutionResult(False, "fetch_tasks", "taskmarket", error=str(e))

    async def health_check(self) -> ExecutionResult:
        async with httpx.AsyncClient() as client:
            try:
                resp = await client.get(f"{self.base_url}/api/tasks", timeout=15)
                return ExecutionResult(resp.status_code == 200, "health_check", self.platform)
            except Exception as e:
                return ExecutionResult(False, "health_check", self.platform, error=str(e))
