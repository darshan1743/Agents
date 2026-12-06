from types import SimpleNamespace

import litellm
from pydantic import BaseModel
from sqlalchemy import select

from aiops.config import AIOpsSettings
from aiops.db import AIOpsSessionLocal
from aiops.llm.gateway import LLMGateway
from aiops.models import LLMUsageLog


class SampleDiagnosis(BaseModel):
    root_cause: str
    confidence: float


def _fake_response(content: str, prompt_tokens: int = 50, completion_tokens: int = 20):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        ),
    )


def test_llm_gateway_fallback_and_structured_output(monkeypatch) -> None:
    calls: list[str] = []

    def fake_completion(*, model, messages, temperature, timeout):
        calls.append(model)
        if model.startswith("deepseek/"):
            raise RuntimeError("DeepSeek rate limit simulated")
        return _fake_response('```json\n{"root_cause": "pool_leak", "confidence": 0.92}\n```')

    monkeypatch.setattr(litellm, "completion", fake_completion)
    monkeypatch.setattr(litellm, "completion_cost", lambda completion_response: 0.0004)

    settings = AIOpsSettings(
        primary_llm_model="deepseek/deepseek-chat",
        fallback_llm_model="gemini/gemini-2.5-flash",
    )
    gateway = LLMGateway(settings=settings)
    assert litellm.suppress_debug_info is True

    with AIOpsSessionLocal() as db:
        parsed, result = gateway.complete_structured(
            messages=[{"role": "user", "content": "Diagnose QueuePool timeout"}],
            response_model=SampleDiagnosis,
            purpose="rca_test",
            db=db,
        )
        assert parsed.root_cause == "pool_leak"
        assert parsed.confidence == 0.92
        assert result.model_used == "gemini/gemini-2.5-flash"
        assert result.fallback_used is True
        assert calls == ["deepseek/deepseek-chat", "gemini/gemini-2.5-flash"]

        logs = list(db.scalars(select(LLMUsageLog).order_by(LLMUsageLog.id)).all())
        assert len(logs) == 2
        assert logs[0].success is False
        assert logs[1].success is True
        assert logs[1].fallback_used is True
        assert logs[1].total_cost_usd == 0.0004
