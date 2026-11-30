"""DeepSeek Harness-OWNEX Adapter

Purpose: Define the adapter module that integrates DeepSeek Harness as a first-class provider in the OWNEX AI Runtime (OAR), enabling Harness to be selected by the SmartRouter alongside existing providers (OpenCode, Ollama, FCC, etc.).
"""

from __future__ import annotations

from typing import AsyncGenerator, Any, Dict, Optional

import httpx
import logging

logger = logging.getLogger("deepseek_harness_adapter")


class DeepSeekHarnessAdapter:
    """Adapter connecting DeepSeek Harness to OAR provider interface."""

    @property
    def provider_id(self) -> str:
        """Unique provider identifier."""
        return "deepseek_harness"

    @property
    def name(self) -> str:
        """Human-readable name."""
        return "deepseek_harness"

    @property
    def supported_models(self) -> list[str]:
        """List of model IDs this adapter supports."""
        return [
            "opencode/deepseek-v4-flash-free",  # Primary: OpenCode free model
            "qwen3-coder:8b",  # Secondary: Ollama local model
        ]

    def get_model_capabilities(self, model_id: str) -> dict | None:
        """Get capabilities for a specific model."""
        # Map model IDs to capabilities
        if model_id == "opencode/deepseek-v4-flash-free":
            return {
                "chat": True,
                "streaming": True,
                "reasoning": True,
                "code": True,
                "json_mode": True,
                "long_context": True,
                "structured_output": True,
                "max_context_tokens": 32768,
                "max_output_tokens": 4096,
                "supports_parallel_tools": False,
                "tool_call_format": "openai",
                "reasoning_effort_levels": ["low", "medium", "high"],
            }
        elif model_id == "qwen3-coder:8b":
            return {
                "chat": True,
                "streaming": True,
                "reasoning": True,
                "code": True,
                "json_mode": True,
                "long_context": True,
                "max_context_tokens": 32768,
                "max_output_tokens": 4096,
                "supports_parallel_tools": False,
                "tool_call_format": "openai",
                "reasoning_effort_levels": ["low", "medium", "high"],
            }
        return None

    async def check_health(self) -> dict:
        """Check DeepSeek Harness process health."""
        try:
            import httpx

            # Query Harness health endpoint (loopback)
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get("http://127.0.0.1:3080/api/health")

                if resp.status_code == 200:
                    data = resp.json()
                    return {
                        "provider_id": "deepseek_harness",
                        "healthy": data.get("status") == "healthy",
                        "latency_ms": float(data.get("latency_ms", 0)),
                        "success_count": data.get("success_count", 0),
                        "error_count": data.get("error_count", 0),
                        "quality_score": data.get("quality_score", 1.0),
                        "uptime_seconds": data.get("uptime_seconds", 0.0),
                    }

            # Return unhealthy if cannot reach or non-200 response
            return {
                "provider_id": "deepseek_harness",
                "healthy": False,
                "latency_ms": 0.0,
                "error_count": 1,
                "last_error": f"HTTP {resp.status_code}" if resp else "Health check failed",
            }

        except Exception as e:
            logger.warning(f"Harness health check failed: {e}")
            return {
                "provider_id": "deepseek_harness",
                "healthy": False,
                "latency_ms": 0.0,
                "error_count": 1,
                "last_error": str(e),
            }

    async def chat(self, request: dict) -> dict:
        """Send chat completion via DeepSeek Harness."""
        try:
            import httpx

            # Forward request to Harness web API
            payload = {
                "model": request.get("model", "opencode/deepseek-v4-flash-free"),
                "messages": request.get("messages", []),
                "max_tokens": request.get("max_tokens", 1024),
                "temperature": request.get("temperature", 0.7),
                "stream": False,
            }

            headers = {"Content-Type": "application/json"}

            async with httpx.AsyncClient(timeout=120) as client:
                resp = await client.post(
                    "http://127.0.0.1:3080/v1/chat/completions",
                    json=payload,
                    headers=headers,
                )

                if resp.status_code != 200:
                    return {
                        "content": "",
                        "provider_id": "deepseek_harness",
                        "model_id": request.get("model", "none"),
                        "task_type": request.get("task_type", "chat"),
                        "cost_usd": 0.0,  # Zero-cost mode
                        "latency_ms": 0,
                        "finish_reason": "error",
                        "metadata": {"error": resp.text},
                    }

                data = resp.json()
                choice = data.get("choices", [{}])[0]
                content = choice.get("message", {}).get("content", "")

                # Extract token usage if available
                usage = data.get("usage", {})
                tokens_in = usage.get("prompt_tokens", 0) if usage else 0
                tokens_out = usage.get("completion_tokens", 0) if usage else 0

                # Estimate latency
                latency_ms = int(resp.headers.get("x-response-time-ms", 0))

                return {
                    "content": content.strip() if content else "",
                    "provider_id": "deepseek_harness",
                    "model_id": request.get("model", "opencode/deepseek-v4-flash-free"),
                    "task_type": request.get("task_type", "chat"),
                    "prompt_tokens": tokens_in,
                    "completion_tokens": tokens_out,
                    "total_tokens": tokens_in + tokens_out,
                    "cost_usd": 0.0,  # Always 0 in zero-cost mode
                    "estimated_latency_ms": latency_ms,
                    "latency_ms": latency_ms,
                    "finish_reason": choice.get("finish_reason", "stop"),
                    "provider": "deepseek_harness",
                    "model": request.get("model"),
                    "fallbacks_used": 0,
                }

        except Exception as e:
            logger.error(f"Harness chat failed: {e}")
            return {
                "content": "",
                "provider_id": "deepseek_harness",
                "model_id": request.get("model", "none"),
                "task_type": request.get("task_type", "chat"),
                "cost_usd": 0.0,
                "latency_ms": 0,
                "finish_reason": "error",
                "metadata": {"error": str(e)},
            }

    async def chat_stream(self, request: dict) -> AsyncGenerator[str, None]:
        """Stream chat completion via DeepSeek Harness."""
        try:
            import httpx

            # Forward request to Harness web API
            payload = {
                "model": request.get("model", "opencode/deepseek-v4-flash-free"),
                "messages": request.get("messages", []),
                "max_tokens": request.get("max_tokens", 1024),
                "temperature": request.get("temperature", 0.7),
                "stream": True,
            }

            async with httpx.AsyncClient(timeout=120) as client:
                async with client.stream(
                    "POST",
                    "http://127.0.0.1:3080/v1/chat/completions",
                    json=payload,
                    headers={"Content-Type": "application/json"},
                ) as resp:
                    if resp.status_code != 200:
                        logger.error(f"Harness stream error: {resp.status_code}")
                        return

                    async for line in resp.iter_lines():
                        if not line.strip() or line.startswith(":"):
                            continue
                        if line.strip() == "data: [DONE]":
                            continue
                        if line.startswith("data: "):
                            try:
                                data = json.loads(line[6:])
                                delta = data.get("choices", [{}])[0].get("delta", {})
                                if content := delta.get("content"):
                                    yield content
                            except Exception:
                                continue

        except Exception as e:
            logger.error(f"Harness stream failed: {e}")

    async def embed(self, texts: list[str], model: str | None = None) -> list[list[float]]:
        """Generate embeddings (may not be supported)."""
        # Embeddings not supported by current DeepSeek Harness configuration.
        # Use chat completion models instead.
        return [[0.0] * 768 for _ in range(len(texts))]

    async def close(self) -> None:
        """Cleanup resources."""
        # No persistent resources to close for Harness adapter
        # Harness process management is external to this adapter
        logger.info("DeepSeekHarnessAdapter closed")