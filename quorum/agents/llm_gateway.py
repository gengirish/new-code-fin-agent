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

from quorum.agents.llm_tiers import (
    MODEL_COSTS,
    NIM_DEFAULT_MODEL,
    LLMTier,
    ResolvedModel,
    anthropic_api_keys,
    resolve_tier,
    tier_for_node,
    tier_route_candidates,
)
from quorum.ingestion.base import deterministic_seed

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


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


@dataclass
class TokenUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0


@dataclass
class LLMGateway:
    """Chat + structured output with stub fallback and cost metering."""

    tier: LLMTier = "standard"
    model: str = ""
    provider: str = ""
    temperature: float = 0.1
    usage: TokenUsage = field(default_factory=TokenUsage)
    stub: bool = field(default_factory=stub_mode_enabled)
    _chat: BaseChatModel | None = field(default=None, repr=False)
    _resolved: ResolvedModel | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.stub:
            self._chat = DeterministicStubChatModel(model_name="quorum-stub")
            logger.info("LLMGateway running in stub mode (QUORUM_LLM_STUB or no API keys)")
        else:
            resolved = resolve_tier(self.tier)
            self._resolved = resolved
            self.provider = self.provider or resolved.provider
            self.model = self.model or resolved.model
            if resolved.provider == "stub":
                self.stub = True
                self._chat = DeterministicStubChatModel(model_name="quorum-stub")
                logger.info("LLMGateway stub — no provider keys for tier=%s", self.tier)
            else:
                self._chat = _build_chat_model(resolved.provider, self.model, self.temperature)
                logger.info(
                    "LLMGateway tier=%s provider=%s model=%s",
                    self.tier,
                    self.provider,
                    self.model,
                )

    @property
    def is_stub(self) -> bool:
        return self.stub or isinstance(self._chat, DeterministicStubChatModel)

    def chat(self, messages: list[BaseMessage]) -> str:
        assert self._chat is not None

        def _run(chat: BaseChatModel) -> str:
            result = chat.invoke(messages)
            self._record_usage(result, messages, str(getattr(result, "content", "")))
            return str(getattr(result, "content", ""))

        return self._invoke_with_failover(_run)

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

        def _run(chat: BaseChatModel) -> T:
            structured_llm = chat.with_structured_output(schema, include_raw=True)
            payload = structured_llm.invoke(messages)
            if isinstance(payload, dict):
                parsed = payload.get("parsed")
                raw = payload.get("raw")
                if parsed is not None:
                    self._record_usage(raw, messages, parsed.model_dump_json())
                    return parsed
                parsing_error = payload.get("parsing_error")
                if parsing_error is not None:
                    recovered = _recover_oversized_claims(schema, parsing_error)
                    if recovered is not None:
                        logger.warning(
                            "Recovered %s from parsing_error (claims truncated)",
                            schema.__name__,
                        )
                        self._record_usage(raw, messages, recovered.model_dump_json())
                        return recovered
            if isinstance(payload, schema):
                return payload
            return schema.model_validate(payload)

        try:
            return self._invoke_with_failover(_run)
        except Exception as exc:
            recovered = _recover_oversized_claims(schema, exc)
            if recovered is not None:
                logger.warning(
                    "Recovered %s after tool schema overflow (claims truncated)",
                    schema.__name__,
                )
                return recovered
            raise

    def _invoke_with_failover(self, invoke_fn: Any) -> Any:
        assert self._chat is not None
        try:
            return invoke_fn(self._chat)
        except Exception as exc:
            if _is_truncated_output_error(exc):
                return self._retry_truncated(invoke_fn, exc)
            if _is_model_unavailable_error(exc):
                return self._invoke_on_next_route(invoke_fn, exc)
            if self.provider != "anthropic" or not _is_rate_limit_error(exc):
                raise
            for api_key in anthropic_api_keys()[1:]:
                try:
                    backup = _build_chat_model(
                        "anthropic",
                        self.model,
                        self.temperature,
                        api_key=api_key,
                    )
                    logger.warning("Anthropic rate limit — retrying with backup API key")
                    return invoke_fn(backup)
                except Exception as backup_exc:
                    if not _is_rate_limit_error(backup_exc):
                        raise
            raise

    def _retry_truncated(self, invoke_fn: Any, original: Exception) -> Any:
        """Cut-off JSON is transient — retry the same model once, then change route.

        Reasoning models occasionally stop mid-token and hand back an unparseable
        fragment. The provider SDK parses structured output inside the chat model,
        so this surfaces as a hard exception outside LangChain's include_raw net.
        """
        logger.warning(
            "Truncated structured output from %s/%s — retrying", self.provider, self.model
        )
        try:
            return invoke_fn(self._chat)
        except Exception as retry_exc:
            if not _is_truncated_output_error(retry_exc):
                raise
        return self._invoke_on_next_route(invoke_fn, original)

    def _invoke_on_next_route(self, invoke_fn: Any, original: Exception) -> Any:
        """A retired/unknown model must not kill the run — walk the tier's remaining routes."""
        for provider, model in tier_route_candidates(self.tier):
            if (provider, model) == (self.provider, self.model):
                continue
            try:
                chat = _build_chat_model(provider, model, self.temperature)
                logger.warning(
                    "Model %s/%s unavailable (%s) — failing over to %s/%s",
                    self.provider,
                    self.model,
                    original,
                    provider,
                    model,
                )
                result = invoke_fn(chat)
            except Exception as next_exc:
                if _is_model_unavailable_error(next_exc) or _is_truncated_output_error(next_exc):
                    continue
                raise
            # Pin the working route so later calls on this gateway skip the dead model.
            self.provider, self.model, self._chat = provider, model, chat
            return result
        raise original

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
        in_rate, out_rate = MODEL_COSTS.get(self.model, MODEL_COSTS["default"])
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


_MODEL_GONE_MARKERS = (
    "end of life",
    "no longer available",
    "model_not_found",
    "model not found",
    "does not exist",
    "decommissioned",
    "deprecated",
    "has been retired",
)


# Anthropic model families that removed the sampling parameters (temperature /
# top_p / top_k) and return 400 if any is sent. Everything from Claude 4.6 onward
# except Haiku 4.5, which still accepts them. Matched by prefix so dated snapshot
# ids (e.g. "claude-sonnet-4-6-20260101") are covered too.
_NO_SAMPLING_MODEL_PREFIXES = (
    "claude-opus-4-6",
    "claude-opus-4-7",
    "claude-opus-4-8",
    "claude-opus-5",
    "claude-sonnet-4-6",
    "claude-sonnet-5",
    "claude-fable-5",
    "claude-mythos-5",
)


def _anthropic_accepts_temperature(model: str) -> bool:
    """False for Claude models that reject `temperature` with a 400."""
    normalized = str(model).strip().lower()
    return not normalized.startswith(_NO_SAMPLING_MODEL_PREFIXES)


_TRUNCATED_OUTPUT_MARKERS = (
    "eof while parsing",
    "unterminated string",
    "invalid json",
    "json_invalid",
    "expecting value",
    "unexpected end of json",
)


def _is_truncated_output_error(exc: BaseException) -> bool:
    """True when the model returned a cut-off / unparseable JSON payload."""
    return any(marker in str(exc).lower() for marker in _TRUNCATED_OUTPUT_MARKERS)


def _is_model_unavailable_error(exc: BaseException) -> bool:
    """True for permanent model-level failures (410 Gone, 404 unknown model)."""
    msg = str(exc).lower()
    if "error code: 410" in msg or "'status': 410" in msg:
        return True
    if "error code: 404" in msg or "'status': 404" in msg:
        return True
    return any(marker in msg for marker in _MODEL_GONE_MARKERS)


def _is_rate_limit_error(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return "429" in msg or "rate" in msg or "overloaded" in msg or "quota" in msg


def gateway_for_node(node: str, *, temperature: float = 0.1) -> LLMGateway:
    """Build a cost-optimized gateway for a LangGraph node name."""
    return LLMGateway(tier=tier_for_node(node), temperature=temperature)


def _build_chat_model(
    provider: str,
    model: str,
    temperature: float,
    *,
    api_key: str | None = None,
) -> BaseChatModel:
    try:
        if provider == "groq":
            from langchain_groq import ChatGroq

            return ChatGroq(
                model=model or "llama-3.3-70b-versatile",
                temperature=temperature,
            )
        if provider in ("google", "gemini"):
            from langchain_google_genai import ChatGoogleGenerativeAI

            return ChatGoogleGenerativeAI(
                model=model or "gemini-2.0-flash",
                temperature=temperature,
            )
        if provider == "nim":
            from langchain_openai import ChatOpenAI

            return ChatOpenAI(
                model=model or NIM_DEFAULT_MODEL,
                temperature=temperature,
                api_key=os.environ.get("NIM_API_KEY"),
                base_url="https://integrate.api.nvidia.com/v1",
            )
        if provider == "anthropic":
            from langchain_anthropic import ChatAnthropic

            keys = anthropic_api_keys()
            resolved_model = model or "claude-haiku-4-5"
            kwargs: dict[str, Any] = {
                "model": resolved_model,
                "api_key": api_key or (keys[0] if keys else None),
            }
            # Claude 4.6 and later removed the sampling parameters: sending
            # `temperature` returns 400 "`temperature` is deprecated for this model".
            if _anthropic_accepts_temperature(resolved_model):
                kwargs["temperature"] = temperature
            return ChatAnthropic(**kwargs)
        if provider == "openai":
            from langchain_openai import ChatOpenAI

            return ChatOpenAI(model=model or "gpt-4o-mini", temperature=temperature)
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(model=model or "gpt-4o-mini", temperature=temperature)
    except ImportError as exc:
        logger.warning("LLM provider package missing (%s) — using stub model", exc)
        return DeterministicStubChatModel(model_name="stub-no-provider")
    except Exception as exc:
        logger.warning("Failed to build chat model: %s — using stub", exc)
        return DeterministicStubChatModel(model_name="stub-error")


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def _schema_max_claims(schema: type[BaseModel]) -> int | None:
    """Return max claims allowed by schema, if the model defines a claims field."""
    from pydantic.types import MaxLen

    claims_field = schema.model_fields.get("claims")
    if claims_field is None:
        return None
    for constraint in claims_field.metadata:
        if isinstance(constraint, MaxLen):
            return constraint.max_length
    return None


def _is_claims_overflow_error(text: str) -> bool:
    lowered = text.lower()
    return "claims" in lowered and "maximum" in lowered and "tool" in lowered


def _parse_failed_generation(text: str) -> dict[str, Any] | None:
    """Extract JSON object from provider tool-call validation error payloads."""
    match = re.search(r"<function=\w+>(\{.*\})</function>", text, re.DOTALL)
    if match is None:
        match = re.search(
            r"'failed_generation':\s*'(?:<function=\w+>)?(\{.*?\})(?:</function>)?'",
            text,
            re.DOTALL,
        )
    if match is None:
        return None
    raw_json = match.group(1)
    try:
        return json.loads(raw_json)
    except json.JSONDecodeError:
        return None


def _recover_oversized_claims(schema: type[T], exc: BaseException) -> T | None:
    """Truncate extra claims when the LLM overshoots structured-output list limits."""
    blob = str(exc)
    if not _is_claims_overflow_error(blob):
        return None
    data = _parse_failed_generation(blob)
    if not isinstance(data, dict):
        return None
    claims = data.get("claims")
    if not isinstance(claims, list):
        return None
    max_claims = _schema_max_claims(schema)
    if max_claims is None or len(claims) <= max_claims:
        return None
    trimmed = dict(data)
    trimmed["claims"] = claims[:max_claims]
    try:
        return schema.model_validate(trimmed)
    except Exception:
        return None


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
                    f"[STUB] Bull thesis for {ticker}: upside from fundamentals and sentiment."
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
