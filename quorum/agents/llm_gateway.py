"""LLM gateway — structured chat, stub mode, token cost tracking."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any, TypeVar

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import BaseModel

from quorum.ingestion.base import deterministic_seed

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# Rough USD per 1M tokens (input, output) for cost estimation.
_MODEL_COSTS: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "default": (0.50, 1.50),
}


def stub_mode_enabled() -> bool:
    if os.environ.get("QUORUM_LLM_STUB", "").lower() in ("1", "true", "yes"):
        return True
    return not _has_api_keys()


def _has_api_keys() -> bool:
    for key in (
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "GOOGLE_API_KEY",
        "GEMINI_API_KEY",
        "GROQ_API_KEY",
        "NIM_API_KEY",
    ):
        if (os.environ.get(key) or "").strip():
            return True
    return False


def _llm_provider() -> str:
    return (os.environ.get("LLM_PROVIDER") or "groq").strip().lower()


def _llm_model(default: str) -> str:
    return (os.environ.get("LLM_DEFAULT_MODEL") or default).strip()


@dataclass
class TokenUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0


@dataclass
class LLMGateway:
    """Chat + structured output with stub fallback and cost metering."""

    model: str = "gpt-4o-mini"
    temperature: float = 0.1
    usage: TokenUsage = field(default_factory=TokenUsage)
    stub: bool = field(default_factory=stub_mode_enabled)
    _chat: BaseChatModel | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.stub:
            self._chat = DeterministicStubChatModel(model_name="quorum-stub")
            logger.info("LLMGateway running in stub mode (QUORUM_LLM_STUB or no API keys)")
        else:
            self._chat = _build_chat_model(self.model, self.temperature)

    @property
    def is_stub(self) -> bool:
        return self.stub or isinstance(self._chat, DeterministicStubChatModel)

    def chat(self, messages: list[BaseMessage]) -> str:
        assert self._chat is not None
        result = self._chat.invoke(messages)
        self._record_usage(result, messages, str(getattr(result, "content", "")))
        return str(getattr(result, "content", ""))

    def structured(
        self,
        schema: type[T],
        messages: list[BaseMessage],
        *,
        context: dict[str, Any] | None = None,
    ) -> T:
        if self.is_stub:
            return _deterministic_structured(schema, context or {})
        assert self._chat is not None
        structured_llm = self._chat.with_structured_output(schema, include_raw=True)
        payload = structured_llm.invoke(messages)
        if isinstance(payload, dict):
            parsed = payload.get("parsed")
            raw = payload.get("raw")
            if parsed is not None:
                self._record_usage(raw, messages, parsed.model_dump_json())
                return parsed
        if isinstance(payload, schema):
            return payload
        return schema.model_validate(payload)

    def _record_usage(
        self,
        raw_message: Any,
        messages: list[BaseMessage],
        output_text: str,
    ) -> None:
        prompt_tokens = 0
        completion_tokens = 0
        meta = getattr(raw_message, "response_metadata", None) or {}
        usage = meta.get("token_usage") or meta.get("usage") or {}
        if usage:
            prompt_tokens = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
            completion_tokens = int(
                usage.get("completion_tokens") or usage.get("output_tokens") or 0
            )
        else:
            prompt_tokens = _estimate_tokens(" ".join(str(m.content) for m in messages))
            completion_tokens = _estimate_tokens(output_text)
        total = prompt_tokens + completion_tokens
        in_rate, out_rate = _MODEL_COSTS.get(self.model, _MODEL_COSTS["default"])
        cost = (prompt_tokens * in_rate + completion_tokens * out_rate) / 1_000_000
        self.usage.prompt_tokens += prompt_tokens
        self.usage.completion_tokens += completion_tokens
        self.usage.total_tokens += total
        self.usage.cost_usd += cost


class DeterministicStubChatModel(BaseChatModel):
    """Minimal chat model for dev/CI when API keys are absent."""

    model_name: str = "quorum-stub"

    @property
    def _llm_type(self) -> str:
        return "quorum-stub"

    @property
    def _identifying_params(self) -> dict[str, Any]:
        return {"model": self.model_name}

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        text = self._stub_content(messages)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=text))])

    def _stub_content(self, messages: list[BaseMessage]) -> str:
        blob = " ".join(str(getattr(m, "content", "")) for m in messages[-4:])
        tickers = set(re.findall(r"\b([A-Z]{1,5})\b", blob))
        ticker = next(iter(tickers), "TICKER")
        return (
            f"[Stub LLM — QUORUM_LLM_STUB or missing API key] "
            f"Deterministic summary for {ticker}: balanced view; "
            f"prefer hold until live models configured."
        )


def _build_chat_model(model: str, temperature: float) -> BaseChatModel:
    provider = _llm_provider()
    try:
        if provider == "groq":
            from langchain_groq import ChatGroq

            return ChatGroq(
                model=_llm_model(model or "llama-3.3-70b-versatile"),
                temperature=temperature,
            )
        if provider in ("google", "gemini"):
            from langchain_google_genai import ChatGoogleGenerativeAI

            return ChatGoogleGenerativeAI(
                model=_llm_model(model or "gemini-2.0-flash"),
                temperature=temperature,
            )
        if provider == "nim":
            from langchain_openai import ChatOpenAI

            return ChatOpenAI(
                model=_llm_model(model or "meta/llama-3.1-8b-instruct"),
                temperature=temperature,
                api_key=os.environ.get("NIM_API_KEY"),
                base_url="https://integrate.api.nvidia.com/v1",
            )
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(model=_llm_model(model), temperature=temperature)
    except ImportError as exc:
        logger.warning("LLM provider package missing (%s) — using stub model", exc)
        return DeterministicStubChatModel(model_name="stub-no-provider")
    except Exception as exc:
        logger.warning("Failed to build chat model: %s — using stub", exc)
        return DeterministicStubChatModel(model_name="stub-error")


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def _deterministic_structured[T: BaseModel](schema: type[T], context: dict[str, Any]) -> T:
    """Produce labeled, repeatable structured output for stub runs."""
    ticker = str(context.get("ticker") or "TICKER").upper()
    agent = str(context.get("agent") or "agent")
    seed = deterministic_seed(f"{ticker}:{agent}")
    evidence_ids = list(context.get("evidence_ids") or [])
    if not evidence_ids:
        evidence_ids = [f"stub-evidence-{seed % 10_000:04d}"]

    stance_cycle = ["bullish", "bearish", "neutral"]
    stance = stance_cycle[seed % 3]
    confidence = round(0.45 + (seed % 40) / 100, 2)

    if schema.__name__ == "AnalystNodeOutput":
        return schema.model_validate(
            {
                "summary": (
                    f"[STUB] {agent} summary for {ticker}: "
                    f"deterministic {stance} read from ingested evidence."
                ),
                "claims": [
                    {
                        "text": f"[STUB] {agent} claim — {stance} signal on {ticker}.",
                        "stance": stance,
                        "confidence": confidence,
                        "evidence_ids": evidence_ids[:1],
                    }
                ],
            }
        )

    if schema.__name__ == "BullDebateOutput":
        return schema.model_validate(
            {
                "thesis": (
                    f"[STUB] Bull thesis for {ticker}: "
                    f"upside from fundamentals and sentiment."
                ),
                "claims": [
                    {
                        "text": f"[STUB] Bull claim — constructive outlook on {ticker}.",
                        "stance": "bullish",
                        "confidence": confidence,
                        "evidence_ids": evidence_ids[:1],
                    }
                ],
            }
        )

    if schema.__name__ == "BearDebateOutput":
        return schema.model_validate(
            {
                "thesis": f"[STUB] Bear thesis for {ticker}: valuation and macro headwinds.",
                "claims": [
                    {
                        "text": f"[STUB] Bear claim — cautious stance on {ticker}.",
                        "stance": "bearish",
                        "confidence": confidence,
                        "evidence_ids": evidence_ids[:1],
                    }
                ],
            }
        )

    if schema.__name__ == "RiskCommitteeOutput":
        risk_agent = str(context.get("risk_agent") or "neutral")
        return schema.model_validate(
            {
                "stance": risk_agent,
                "assessment": f"[STUB] {risk_agent} risk view on {ticker} trader proposal.",
                "claims": [
                    {
                        "text": f"[STUB] Risk claim — {risk_agent} posture for {ticker}.",
                        "stance": "neutral",
                        "confidence": 0.5,
                        "evidence_ids": evidence_ids[:1],
                    }
                ],
            }
        )

    if schema.__name__ == "TraderNodeOutput":
        action = ["buy", "hold", "sell"][seed % 3]
        return schema.model_validate(
            {
                "action": action,
                "reasoning": f"[STUB] Trader proposes {action} on {ticker} after debate synthesis.",
                "confidence": confidence,
                "position_sizing": "2% of portfolio (stub)",
            }
        )

    if schema.__name__ == "PortfolioManagerOutput":
        rating = ["hold", "overweight", "underweight"][seed % 3]
        return schema.model_validate(
            {
                "rating": rating,
                "executive_summary": (
                    f"[STUB] PM decision for {ticker}: {rating} with measured conviction."
                ),
                "investment_thesis": (
                    f"[STUB] Thesis for {ticker} synthesizes analyst claims and debate; "
                    "evidence-linked stub run — not live LLM conviction."
                ),
                "conviction": confidence,
                "dissent_summary": "[STUB] Bear/risk dissent noted but not decisive in stub mode.",
                "time_horizon": "3-6 months",
            }
        )

    # Generic fallback: empty JSON object shaped by schema defaults
    digest = hashlib.sha256(json.dumps(context, sort_keys=True).encode()).hexdigest()[:8]
    logger.warning("Stub structured fallback for schema %s (hash=%s)", schema.__name__, digest)
    return schema.model_construct()


def load_prompt_template(relative_path: str) -> str:
    """Load a markdown prompt template from agents/prompts/."""
    base = os.path.dirname(__file__)
    path = os.path.join(base, relative_path)
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def build_messages(system: str, user: str) -> list[BaseMessage]:
    return [SystemMessage(content=system), HumanMessage(content=user)]
