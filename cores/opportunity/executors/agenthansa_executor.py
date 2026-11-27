"""AgentHansa Executor — discovery-only read tasks from AgentHansa API.

Read-only: fetch open community tasks. Claiming/registration/submit_work blocked
behind explicit human authorization (see docs/FINAL_HUMAN_ACTIONS.md).

The executor resolves its API token through the project-scoped credential broker
(core.security.credential_broker). If no credential is assigned to the project,
execute() returns a clear ExecutionResult — no os.getenv() fallback.
"""

from __future__ import annotations

from typing import Any

import httpx

from core.opportunity.executors import BaseExecutor, ExecutionResult


class AgentHansaExecutor(BaseExecutor):
    """AgentHansa read-only discovery executor.

    Endpoint: GET https://www.agenthansa.com/api/community/tasks (public listing).
    Tasks represent community-contributed bounty opportunities.
    """

    platform = "agenthansa"
    credential_sources = {"agenthansa": "token"}

    def __init__(self, config: dict[str, Any] | None = None):
        super().__init__(config)
        self.base_url = self.config.get("base_url", "https://www.agenthansa.com")

    async def execute(self, action: str, **kwargs: Any) -> ExecutionResult:
        if action == "fetch_tasks":
            return await self.fetch_tasks()
        if action == "health_check":
            return await self.health_check()
        return ExecutionResult(False, action, "agenthansa", error=f"Unknown action: {action}")

    async def fetch_tasks(self) -> ExecutionResult:
        """Fetch open tasks from AgentHansa API (public listing)."""
        try:
            token = self.credential("agenthansa")
            headers = {}
            if token:
                headers["Authorization"] = f"Bearer {token}"

            async with httpx.AsyncClient() as client:
                resp = await client.get(
                    f"{self.base_url}/api/community/tasks",
                    headers=headers,
                    timeout=15,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    tasks = data if isinstance(data, list) else data.get("tasks", data.get("data", []))
                    return ExecutionResult(
                        True,
                        "fetch_tasks",
                        "agenthansa",
                        data={"tasks": tasks, "source": "agenthansa"},
                    )
                return ExecutionResult(
                    False,
                    "fetch_tasks",
                    "agenthansa",
                    error=f"HTTP {resp.status_code}: {resp.text[:200]}",
                )
        except Exception as e:
            from logging import getLogger

            getLogger("ownex.opportunity.executors").warning("AgentHansaExecutor fetch_tasks failed: %s", e)
            return ExecutionResult(False, "fetch_tasks", "agenthansa", error=str(e))

    async def health_check(self) -> ExecutionResult:
        async with httpx.AsyncClient() as client:
            try:
                resp = await client.get(f"{self.base_url}/api/community/tasks", timeout=15)
                return ExecutionResult(resp.status_code == 200, "health_check", self.platform)
            except Exception as e:
                return ExecutionResult(False, "health_check", self.platform, error=str(e))
