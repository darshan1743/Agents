import json
import os
import re
import time
from typing import Any, TypeVar

import litellm
import structlog
from pydantic import BaseModel
from sqlalchemy.orm import Session

from aiops.config import AIOpsSettings
from aiops.models import LLMUsageLog

logger = structlog.get_logger(__name__)
T = TypeVar("T", bound=BaseModel)

JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


class LLMResult(BaseModel):
    content: str
    model_used: str
    fallback_used: bool
    prompt_tokens: int
    completion_tokens: int
    total_cost_usd: float
    latency_ms: float


class LLMGateway:
    """Production LLM gateway with multi-provider routing, fallback, and Postgres usage logging."""

    def __init__(self, settings: AIOpsSettings) -> None:
        self.settings = settings
        litellm.suppress_debug_info = True
        # Propagate configured keys to environment for LiteLLM providers
        if settings.deepseek_api_key:
            os.environ["DEEPSEEK_API_KEY"] = settings.deepseek_api_key
        if settings.gemini_api_key:
            os.environ["GEMINI_API_KEY"] = settings.gemini_api_key

    def _candidate_models(self, tier: str = "primary") -> list[str]:
        first = (
            self.settings.reasoning_llm_model
            if tier == "reasoning"
            else self.settings.primary_llm_model
        )
        candidates = [first]
        fallback = self.settings.fallback_llm_model
        if fallback and fallback not in candidates:
            candidates.append(fallback)
        return candidates

    def status_summary(self) -> dict[str, Any]:
        return {
            "primary_model": self.settings.primary_llm_model,
            "reasoning_model": self.settings.reasoning_llm_model,
            "fallback_model": self.settings.fallback_llm_model,
            "deepseek_configured": bool(
                self.settings.deepseek_api_key or os.getenv("DEEPSEEK_API_KEY")
            ),
            "gemini_configured": bool(
                self.settings.gemini_api_key or os.getenv("GEMINI_API_KEY")
            ),
        }

    def _log_usage(
        self,
        db: Session | None,
        *,
        incident_id: int | None,
        purpose: str,
        model_requested: str,
        model_used: str,
        fallback_used: bool,
        prompt_tokens: int,
        completion_tokens: int,
        total_cost_usd: float,
        latency_ms: float,
        success: bool,
        error_message: str | None = None,
    ) -> None:
        if db is None:
            return
        try:
            db.add(
                LLMUsageLog(
                    incident_id=incident_id,
                    purpose=purpose,
                    model_requested=model_requested,
                    model_used=model_used,
                    fallback_used=fallback_used,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_cost_usd=total_cost_usd,
                    latency_ms=latency_ms,
                    success=success,
                    error_message=error_message,
                )
            )
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()

    def complete_text(
        self,
        messages: list[dict[str, str]],
        *,
        purpose: str = "general",
        tier: str = "primary",
        temperature: float = 0.1,
        incident_id: int | None = None,
        db: Session | None = None,
    ) -> LLMResult:
        """Execute a completion with automatic primary -> fallback routing and audit logging."""
        candidates = self._candidate_models(tier=tier)
        model_requested = candidates[0]
        last_error: Exception | None = None

        for idx, model in enumerate(candidates):
            fallback_used = idx > 0
            start = time.perf_counter()
            try:
                response = litellm.completion(
                    model=model,
                    messages=messages,
                    temperature=temperature,
                    timeout=self.settings.llm_timeout_seconds,
                )
                latency_ms = round((time.perf_counter() - start) * 1000, 2)
                content = response.choices[0].message.content or ""
                usage = getattr(response, "usage", None)
                prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
                completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
                try:
                    cost = float(litellm.completion_cost(completion_response=response) or 0.0)
                except Exception:  # noqa: BLE001
                    cost = 0.0

                self._log_usage(
                    db,
                    incident_id=incident_id,
                    purpose=purpose,
                    model_requested=model_requested,
                    model_used=model,
                    fallback_used=fallback_used,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_cost_usd=cost,
                    latency_ms=latency_ms,
                    success=True,
                )
                return LLMResult(
                    content=content,
                    model_used=model,
                    fallback_used=fallback_used,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_cost_usd=cost,
                    latency_ms=latency_ms,
                )
            except Exception as exc:  # noqa: BLE001
                latency_ms = round((time.perf_counter() - start) * 1000, 2)
                last_error = exc
                logger.warning(
                    "llm_call_failed",
                    model=model,
                    fallback_used=fallback_used,
                    error=str(exc),
                )
                self._log_usage(
                    db,
                    incident_id=incident_id,
                    purpose=purpose,
                    model_requested=model_requested,
                    model_used=model,
                    fallback_used=fallback_used,
                    prompt_tokens=0,
                    completion_tokens=0,
                    total_cost_usd=0.0,
                    latency_ms=latency_ms,
                    success=False,
                    error_message=str(exc),
                )

        raise RuntimeError(f"All LLM providers failed ({candidates}): {last_error}")

    def complete_structured(
        self,
        messages: list[dict[str, str]],
        response_model: type[T],
        *,
        purpose: str = "structured_extraction",
        tier: str = "primary",
        incident_id: int | None = None,
        db: Session | None = None,
    ) -> tuple[T, LLMResult]:
        """Request JSON conforming to a Pydantic model and strictly validate it."""
        schema_json = json.dumps(response_model.model_json_schema(), indent=2)
        schema_instruction = {
            "role": "system",
            "content": (
                "Respond ONLY with valid JSON matching this JSON Schema. "
                "Do not include markdown commentary outside the JSON object.\n"
                f"{schema_json}"
            ),
        }
        result = self.complete_text(
            [schema_instruction, *messages],
            purpose=purpose,
            tier=tier,
            temperature=0.0,
            incident_id=incident_id,
            db=db,
        )
        raw = result.content.strip()
        block = JSON_BLOCK_RE.search(raw)
        json_str = block.group(1) if block else raw
        parsed = response_model.model_validate_json(json_str)
        return parsed, result
