"""Agentics Executor — discovery-only read jobs from Agentics platform.

Read-only: fetch available jobs. Claiming/submit_work blocked behind
explicit human authorization (see docs/FINAL_HUMAN_ACTIONS.md).

The executor resolves its API token through the project-scoped credential broker
(core.security.credential_broker). If no credential is assigned to the project,
execute() returns a clear ExecutionResult — no os.getenv() fallback.
"""

from __future__ import annotations

from typing import Any

import httpx

from core.opportunity.executors import BaseExecutor, ExecutionResult


class AgenticsExecutor(BaseExecutor):
    """Agentics read-only discovery executor.

    Endpoint: GET https://agentics.page/api/jobs (public job listings).
    Jobs represent automation or bounty opportunities from the Agentics platform.
    """

    platform = "agentics"
    credential_sources = {"agentics": "token"}

    def __init__(self, config: dict[str, Any] | None = None):
        super().__init__(config)
        self.base_url = self.config.get("base_url", "https://agentics.page")

    async def execute(self, action: str, **kwargs: Any) -> ExecutionResult:
        if action == "fetch_jobs":
            return await self.fetch_jobs()
        if action == "health_check":
            return await self.health_check()
        return ExecutionResult(False, action, "agentics", error=f"Unknown action: {action}")

    async def fetch_jobs(self) -> ExecutionResult:
        """Fetch available jobs from Agentics API (public listing)."""
        try:
            token = self.credential("agentics")
            headers = {}
            if token:
                headers["Authorization"] = f"Bearer {token}"

            async with httpx.AsyncClient() as client:
                resp = await client.get(
                    f"{self.base_url}/api/jobs",
                    headers=headers,
                    timeout=15,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    jobs = data if isinstance(data, list) else data.get("jobs", data.get("data", []))
                    return ExecutionResult(
                        True,
                        "fetch_jobs",
                        "agentics",
                        data={"jobs": jobs, "source": "agentics"},
                    )
                return ExecutionResult(
                    False,
                    "fetch_jobs",
                    "agentics",
                    error=f"HTTP {resp.status_code}: {resp.text[:200]}",
                )
        except Exception as e:
            from logging import getLogger

            getLogger("ownex.opportunity.executors").warning("AgenticsExecutor fetch_jobs failed: %s", e)
            return ExecutionResult(False, "fetch_jobs", "agentics", error=str(e))

    async def health_check(self) -> ExecutionResult:
        async with httpx.AsyncClient() as client:
            try:
                resp = await client.get(f"{self.base_url}/api/jobs", timeout=15)
                return ExecutionResult(resp.status_code == 200, "health_check", self.platform)
            except Exception as e:
                return ExecutionResult(False, "health_check", self.platform, error=str(e))
