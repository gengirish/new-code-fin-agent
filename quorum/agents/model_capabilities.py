"""Declarative per-model capability table.

This is the single place that knows which model ids reject which API
parameters and which structured-output method they require. `llm_gateway`
consults ``get_capabilities(model_name)`` instead of hardcoding model-name
``if`` ladders, so adding a model — or a newly discovered provider quirk —
means editing this table, not the client code.

Rules for editing this file:

* **Never add a model id from memory.** Quorum has already been taken down
  once by stale ids in the routing table (see the note in `llm_tiers.py`).
  An id belongs here only if it is already served in this repo's routes or
  was confirmed against the provider's live ``GET /v1/models``. An unknown
  id falls through to `_DEFAULT`, which is the permissive/current behaviour,
  so leaving a model out is always safe.
* **Every entry carries a comment saying _why_.** These quirks are
  non-obvious and un-guessable: cite the provider doc or the observed 400.

Resolution order is exact id, then regex pattern, then `_DEFAULT`. The
patterns are deliberately forward-compatible: a new dated snapshot of a
known family (``claude-sonnet-4-6-20260101``) inherits the family's quirks
without anyone editing the table.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

StructuredMethod = Literal[
    "function_calling",  # tool/function call carrying the schema (LangChain default)
    "json_mode",  # response_format={"type": "json_object"}
    "json_schema",  # response_format={"type": "json_schema", ...}
    "none",  # no structured output; caller must parse free text
]


@dataclass(frozen=True)
class ModelCapabilities:
    """What a model accepts at the API level.

    Only flags Quorum has (or plausibly will have) a code path branching on
    live here — this is a quirk registry, not a model catalog.
    """

    # Sampling parameters. Claude 4.6+ removed them entirely and 400s if any
    # is sent; the gateway omits `temperature` for those models.
    accepts_temperature: bool
    accepts_top_p: bool
    accepts_top_k: bool
    # Tool/function calling. `structured()` rides on the tools API via
    # LangChain's `with_structured_output`, so a model without it cannot
    # produce typed claims and must fall back to free-text `chat()`.
    supports_tools: bool
    supports_tool_choice: bool
    supports_json_mode: bool
    supports_json_schema: bool
    preferred_structured_method: StructuredMethod


# Unknown models get today's behaviour: send temperature, use the tools API
# for structured output. Anything added below must be a *narrowing* of this,
# justified by an observed provider error.
_DEFAULT = ModelCapabilities(
    accepts_temperature=True,
    accepts_top_p=True,
    accepts_top_k=True,
    supports_tools=True,
    supports_tool_choice=True,
    supports_json_mode=True,
    supports_json_schema=True,
    preferred_structured_method="function_calling",
)

# Anthropic models from Claude 4.6 onward removed the sampling parameters
# (temperature / top_p / top_k). Sending `temperature` returns
# 400 "`temperature` is deprecated for this model". Tool calling and the
# tool-schema structured-output path are unaffected. Migrated verbatim from
# the `_NO_SAMPLING_MODEL_PREFIXES` set that used to live in llm_gateway.py.
_CLAUDE_NO_SAMPLING = ModelCapabilities(
    accepts_temperature=False,
    accepts_top_p=False,
    accepts_top_k=False,
    supports_tools=True,
    supports_tool_choice=True,
    # Anthropic has no `response_format`; structured output is tools-only.
    supports_json_mode=False,
    supports_json_schema=False,
    preferred_structured_method="function_calling",
)

# Claude 4.5 and earlier still accept the sampling parameters — Haiku 4.5 is
# the live `standard`-tier route and is explicitly excluded from the
# no-sampling families above. Structured output is still tools-only.
_CLAUDE_SAMPLING_OK = ModelCapabilities(
    accepts_temperature=True,
    accepts_top_p=True,
    accepts_top_k=True,
    supports_tools=True,
    supports_tool_choice=True,
    supports_json_mode=False,
    supports_json_schema=False,
    preferred_structured_method="function_calling",
)


# Exact-id matches take precedence over pattern matches.
# Only ids that appear in this repo's routing table (`llm_tiers.py`) are listed.
_BY_ID: dict[str, ModelCapabilities] = {
    # Live `premium` route. Claude 5 family — no sampling parameters.
    "claude-sonnet-5": _CLAUDE_NO_SAMPLING,
    # Priced in MODEL_COSTS and used as an override target; same 4.6+ family.
    "claude-opus-5": _CLAUDE_NO_SAMPLING,
    # Live `standard` route and the fallback for every tier. Still accepts
    # temperature — the gateway has always passed it and no 400 was observed.
    "claude-haiku-4-5": _CLAUDE_SAMPLING_OK,
    # Legacy ids retained in MODEL_COSTS for historical run pricing; the 3.5
    # generation predates the sampling-parameter removal.
    "claude-3-5-haiku-latest": _CLAUDE_SAMPLING_OK,
    "claude-3-5-sonnet-latest": _CLAUDE_SAMPLING_OK,
}

# Forward-compat patterns: a dated snapshot of a known family
# (e.g. "claude-sonnet-4-6-20260101") inherits the family's quirks with no
# edit here. Each pattern reproduces one prefix from the old
# `_NO_SAMPLING_MODEL_PREFIXES` tuple, so behaviour is unchanged.
_BY_PATTERN: list[tuple[re.Pattern[str], ModelCapabilities]] = [
    (re.compile(r"^claude-opus-4-6"), _CLAUDE_NO_SAMPLING),
    (re.compile(r"^claude-opus-4-7"), _CLAUDE_NO_SAMPLING),
    (re.compile(r"^claude-opus-4-8"), _CLAUDE_NO_SAMPLING),
    (re.compile(r"^claude-opus-5"), _CLAUDE_NO_SAMPLING),
    (re.compile(r"^claude-sonnet-4-6"), _CLAUDE_NO_SAMPLING),
    (re.compile(r"^claude-sonnet-5"), _CLAUDE_NO_SAMPLING),
    (re.compile(r"^claude-fable-5"), _CLAUDE_NO_SAMPLING),
    (re.compile(r"^claude-mythos-5"), _CLAUDE_NO_SAMPLING),
]

# Gateways and routers prefix a model id with the publisher namespace
# (OpenRouter-style "anthropic/claude-sonnet-5", Bedrock-style
# "us.anthropic.claude-..."). The underlying model has the same quirks, so
# strip the namespace before lookup. Only namespaces whose official models we
# actually encode are stripped — a third-party finetune published under some
# other vendor has unknown quirks and must keep _DEFAULT.
#
# NOTE: NVIDIA NIM serves ids that *contain* a slash as part of the model name
# itself ("openai/gpt-oss-20b", "meta/llama-3.3-70b-instruct"). Those vendors
# are deliberately absent from this tuple so their ids are looked up whole.
_NAMESPACE_PREFIXES = ("anthropic/", "us.anthropic.", "eu.anthropic.")


def _normalize(model_name: str) -> str:
    normalized = str(model_name).strip().lower()
    for prefix in _NAMESPACE_PREFIXES:
        if normalized.startswith(prefix):
            return normalized[len(prefix) :]
    return normalized


def get_capabilities(model_name: str) -> ModelCapabilities:
    """Resolve capabilities by exact id, then pattern, then permissive default."""
    normalized = _normalize(model_name)
    exact = _BY_ID.get(normalized)
    if exact is not None:
        return exact
    for pattern, caps in _BY_PATTERN:
        if pattern.match(normalized):
            return caps
    return _DEFAULT
