"""Execution Result — unified result type and base executor for all executors."""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime, timezone
from typing import Any

from core.security.credential_broker import AccessLevel, get_credential_broker

import cores

logger = logging.getLogger(__name__)

# Environment names a provider secret may arrive under, in priority order.
CREDENTIAL_ENV_SUFFIXES: tuple[str, ...] = ("_TOKEN", "_API_KEY", "_PASSWORD")


@dataclass
class ExecutionResult:
    """Result of an executor action."""

    success: bool
    action: str
    target: str
    message: str = ""
    error: str | None = None
    data: Any | None = None
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


def env_credential(provider: str) -> str | None:
    """Read a provider secret from the environment (legacy, unscoped source)."""
    for suffix in CREDENTIAL_ENV_SUFFIXES:
        value = os.getenv(f"{provider.upper()}{suffix}")
        if value:
            return value
    return None


class BaseExecutor:
    """Base class for all executors.

    Credentials resolve through the project-scoped credential broker (see
    ``core/security/credential_broker.py``); the config/env path is a migration
    fallback logged as unscoped whenever it is used.
    """

    platform: str = "unknown"
    credential_sources: dict[str, str] = {}
    # provider -> explicit environment variable that carries its secret
    credential_env: dict[str, str] = {}

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config = config or {}
        self.enabled = self.config.get("enabled", True)
        self.project_id = str(self.config.get("project_id") or self.platform)

    def is_enabled(self) -> bool:
        return self.enabled

    def get_config(self, key: str, default: Any = None) -> Any:
        return self.config.get(key, default)

    def credential(
        self,
        provider: str,
        required_level: AccessLevel = AccessLevel.EXECUTION,
    ) -> str | None:
        """Resolve a credential for this executor's project.

        Once the project has an assignment for ``provider``, the broker is the
        only source: an expired or under-privileged assignment returns None
        instead of silently falling back to the global config/env secret.
        """
        broker = get_credential_broker()
        granted = broker.resolve_credential(self.project_id, provider, required_level)
        if granted is not None:
            return granted.value

        # SIN fallback global: si el broker no tiene la asignación, retornar None
        # explícito. El executor debe fallar y el usuario debe asignar la credencial
        # al proyecto mediante el broker, no mediante variables de entorno globales.
        return None

    async def execute(self, action: str, **kwargs: Any) -> ExecutionResult:
        """Execute an action — override in subclass."""
        raise NotImplementedError(f"Action {action} not implemented")

    async def health_check(self) -> ExecutionResult:
        """Check executor health — override in subclass."""
        return ExecutionResult(True, "health_check", self.platform, f"{self.platform} executor healthy")


# Resolve the executors directory from the cores top-level package
_EXECUTORS_DIR = os.path.join(os.path.dirname(os.path.dirname(cores.__file__)), "cores", "opportunity", "executors")


def _load_executor_module(module_name: str):
    """Load an executor module from its file path.

    Uses importlib.util.spec_from_file_location with the absolute file path,
    bypassing Python's automatic package discovery which may not find all
    executor modules consistently.

    Executor modules are expected at <project_root>/cores/opportunity/executors/<name>_executor.py
    """
    try:
        if _EXECUTORS_DIR is None:
            return None

        # Construct the absolute file path
        relative_part = module_name.replace(".", "/").replace("core.opportunity.executors/", "")
        file_path = os.path.join(_EXECUTORS_DIR, relative_part + ".py")

        if not os.path.exists(file_path):
            logger.warning("Executor module file not found: %s", file_path)
            return None

        spec = importlib.util.spec_from_file_location(module_name, file_path)
        if spec is None or spec.loader is None:
            logger.warning("Could not create spec for: %s", module_name)
            return None

        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception as e:
        logger.warning("Failed to load executor module %s: %s", module_name, e)
        return None


def get_executors(config: dict[str, Any] | None = None) -> dict[str, BaseExecutor]:
    """Get executor instances for all registered executors.

    Loads all executor modules from their file paths and instantiates one
    instance of each. Uses the project-scoped credential broker for credential
    resolution (no os.getenv() fallback).

    Returns a dict mapping platform names to executor instances.
    """
    _config = config or {}

    # Define all executor module names, expected class names, and platform keys
    executor_modules = [
        # Existing executors
        ("core.opportunity.executors.algora_executor", "AlgoraExecutor", "algora"),
        ("core.opportunity.executors.freelancer_executor", "FreelancerExecutor", "freelancer"),
        ("core.opportunity.executors.issuehunt_executor", "IssueHuntExecutor", "issuehunt"),
        ("core.opportunity.executors.mindrift_executor", "MindriftExecutor", "mindrift"),
        ("core.opportunity.executors.opire_executor", "OpireExecutor", "opire"),
        # New executors for Taskmarket, AgentHansa, Agentics
        ("core.opportunity.executors.taskmarket_executor", "TaskmarketExecutor", "taskmarket"),
        ("core.opportunity.executors.agenthansa_executor", "AgentHansaExecutor", "agenthansa"),
        ("core.opportunity.executors.agentics_executor", "AgenticsExecutor", "agentics"),
    ]

    executors: dict[str, BaseExecutor] = {}

    for module_name, class_name, platform in executor_modules:
        try:
            mod = _load_executor_module(module_name)
            if mod is None:
                logger.warning("Could not load executor module: %s", module_name)
                continue

            cls = getattr(mod, class_name, None)
            if cls is None:
                logger.warning("Class %s not found in module %s", class_name, module_name)
                continue

            instance = cls(_config)
            executors[platform] = instance
        except Exception as e:
            logger.warning("Failed to instantiate executor %s: %s", platform, e)

    return executors


__all__ = [
    "CREDENTIAL_ENV_SUFFIXES",
    "ExecutionResult",
    "BaseExecutor",
    "env_credential",
    "FreelancerExecutor",
    "AlgoraExecutor",
    "MindriftExecutor",
    "OpireExecutor",
    "IssueHuntExecutor",
    "TaskmarketExecutor",
    "AgentHansaExecutor",
    "AgenticsExecutor",
    "get_executors",
]
