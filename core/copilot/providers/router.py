from __future__ import annotations

import logging
from typing import Any

from core.copilot.providers.base import BaseProvider, ProviderResponse
from core.copilot.providers.devin_provider import DevinProvider
from core.copilot.providers.fcc_provider import FCCProvider
from core.copilot.providers.freebuff_provider import FreebuffProvider
from core.copilot.providers.nvidia_provider import NvidiaProvider  # Nuevo proveedor
from core.copilot.providers.ollama_provider import OllamaProvider
from core.copilot.providers.omniroute_provider import OmniRouteProvider
from core.copilot.providers.opencode_provider import OpenCodeProvider

logger = logging.getLogger("orion.copilot.providers.router")

TASK_CODE = "code"
TASK_REASON = "reason"
TASK_CHAT = "chat"
TASK_SYSTEM = "system"


class ProviderRouter:
    """Routes queries to the best available LLM provider based on task type.

    Priority chain (free first, same free models as the IDE / MERLIN):
      all -> OmniRoute (oc/deepseek-v4-flash-free) -> OpenCode -> FCC -> NVIDIA -> Ollama
      system -> deterministic (internal)
    """

    def __init__(self) -> None:
        self._providers: list[BaseProvider] = [
            OmniRouteProvider(),  # Free models, same as the IDE (oc/deepseek-v4-flash-free)
            OpenCodeProvider(),
            FCCProvider(),
            NvidiaProvider(),
            OllamaProvider(),
            DevinProvider(),  # Free AI agent with tools (devin CLI)
            FreebuffProvider(),  # GitHub autonomous coding agent
        ]
        self._health_cache: dict[str, bool] = {}
        self.last_stream_provider: str | None = None

    @property
    def providers(self) -> list[BaseProvider]:
        return self._providers

    def get_provider(self, name: str) -> BaseProvider | None:
        for p in self._providers:
            if p.name == name:
                return p
        return None

    async def route(self, task_type: str = TASK_CHAT, messages: list[dict[str, str]] | None = None, **kwargs: Any) -> ProviderResponse:
        messages = messages or []
        if task_type == TASK_SYSTEM:
            return ProviderResponse(content="", provider="system", model="deterministic")

        # Ordered candidates per task type; first healthy provider wins,
        # and we fall through to the next one when it returns an error.
        candidates: list[BaseProvider] = []

        def add(name: str) -> None:
            if (p := self.get_provider(name)) and p not in candidates:
                candidates.append(p)

        add("omniroute")  # Free models, same as IDE/MERLIN — all tasks
        if task_type == TASK_CODE:
            add("opencode")
        if task_type in (TASK_REASON, TASK_CODE):
            add("fcc")
        if task_type != TASK_CODE:
            add("nvidia")
        add("ollama")

        last_error = "all providers unavailable"
        for provider in candidates:
            try:
                if not await provider.check():
                    logger.warning("%s unavailable, falling back", provider.name)
                    continue
                result = await provider.chat(messages, **kwargs)
                if result.error:
                    logger.warning("%s returned error (%s), falling back", provider.name, result.error)
                    last_error = result.error
                    continue
                return result
            except Exception as exc:
                logger.warning("%s chat failed: %s, falling back", provider.name, exc)
                last_error = str(exc)
                continue

        return ProviderResponse(content="", provider="none", error=last_error)

    @staticmethod
    async def _iter_chat_stream(provider: Any, messages: list[dict[str, str]], **kwargs: Any):
        """Yield tokens from provider.chat_stream.

        Providers implement chat_stream as an async generator function, so
        calling it returns an async_generator (not awaitable). Handle both
        shapes defensively.
        """
        import inspect

        stream = provider.chat_stream(messages, **kwargs)
        if inspect.isawaitable(stream):
            stream = await stream
        async for token in stream:
            yield token

    async def route_stream(self, task_type: str = TASK_CHAT, messages: list[dict[str, str]] | None = None, **kwargs: Any):
        messages = messages or []
        self.last_stream_provider = None

        candidates: list[BaseProvider] = []

        def add(name: str) -> None:
            if (p := self.get_provider(name)) and p not in candidates:
                candidates.append(p)

        add("omniroute")  # Free models, same as IDE/MERLIN — all tasks
        if task_type == TASK_REASON:
            add("fcc")
        add("ollama")

        for provider in candidates:
            if not hasattr(provider, "chat_stream"):
                continue
            try:
                if not await provider.check():
                    logger.warning("%s unavailable for stream, falling back", provider.name)
                    continue
            except Exception as exc:
                logger.warning("%s stream check failed: %s", provider.name, exc)
                continue
            self.last_stream_provider = provider.name
            produced = False
            try:
                async for token in self._iter_chat_stream(provider, messages, **kwargs):
                    produced = True
                    yield token
            except Exception as exc:
                logger.warning("%s stream failed: %s", provider.name, exc)
            if produced:
                return
            logger.warning("%s stream produced no tokens, falling back", provider.name)


_router: ProviderRouter | None = None


def get_provider_router() -> ProviderRouter:
    global _router
    if _router is None:
        _router = ProviderRouter()
    return _router
