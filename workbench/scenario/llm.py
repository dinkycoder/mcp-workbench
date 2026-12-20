"""Model adapters: one small interface over three ways to get a "next move".

Slice 3 lets a language model, not a script, choose which directorate tools to
call. Enterprise networks expose models in different ways, so the workbench
speaks to three providers through one interface:

``scripted``
    No model at all. A fixed plan that walks the same storyline as slice 1.
    It needs no network and no key, so it is the default and what the tests
    use. It is also the clearest way to see the loop's shape.

``anthropic``
    The Anthropic Messages API through the official ``anthropic`` SDK
    (optional extra: ``pip install .[anthropic]``). The default model is
    ``claude-opus-5-5``; a gateway can serve another name via ``--model``.

``openai``
    Any OpenAI-compatible chat-completions endpoint through the official
    ``openai`` SDK (optional extra: ``pip install .[openai]``). Many enterprise
    gateways (and self-hosted model servers) speak this shape; point
    ``--base-url`` at yours and name the model it serves.

Every provider runs the same tool loop (see ``driver.py``)::

    model sees: system prompt, task, tool list
    repeat:
        model answers with text and/or tool calls
        the HOST runs each call through its approval gate and returns results
    until the model stops calling tools

The two wire formats differ in the details, which is why the adapters exist:

=================  ==================================  ==================================
                   Anthropic Messages                   OpenAI-compatible chat
=================  ==================================  ==================================
tool definition    ``{name, description, input_schema}``  ``{type: function, function: {...}}``
tool call          ``tool_use`` content block            ``message.tool_calls[]`` (JSON string)
tool result        ``tool_result`` block in a user turn  a ``role: tool`` message
"stop, I refuse"   ``stop_reason == "refusal"``          ``message.refusal``
=================  ==================================  ==================================

Keys: an adapter reads its key from an environment variable you name
(``--api-key-env``), never from a flag, a file in the repo or the trace. With
no variable named, each SDK falls back to its own default resolution
(``ANTHROPIC_API_KEY`` / ``OPENAI_API_KEY``, or a signed-in profile).
"""

from __future__ import annotations

import importlib.util
import json
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

PROVIDERS = ("scripted", "anthropic", "openai")
DEFAULT_ANTHROPIC_MODEL = "claude-opus-5-5"
DEFAULT_MAX_TOKENS = 16000
# Server-side refusal fallbacks (Anthropic API): if the model declines a turn on
# policy grounds, the API re-runs it on a fallback model inside the same call.
FALLBACK_BETA = "server-side-fallback-2026-07-01"

Stop = Literal["tool_use", "end", "refusal", "max_tokens"]


class LLMConfigError(ValueError):
    """The model configuration is incomplete or the SDK is not installed."""


@dataclass(frozen=True)
class ToolSpec:
    """A tool the model may call: name, description and JSON Schema for its input."""

    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    """One tool call the model asked for. ``arguments`` is None if they did not parse."""

    id: str
    name: str
    arguments: dict[str, Any] | None
    raw_arguments: str = ""


@dataclass
class ModelTurn:
    """What the model said this turn, normalised across providers."""

    stop: Stop
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # fallbacks, refusal category, usage
    usage: dict[str, int] = field(default_factory=dict)


class ModelSession(Protocol):
    """A conversation with one model. The driver calls ``step`` until it ends."""

    label: str

    async def step(self) -> ModelTurn: ...

    def add_tool_results(self, results: list[tuple[ToolCall, str, bool]]) -> None:
        """Give the model the outcome of each call: (call, text, is_error)."""


@dataclass(frozen=True)
class LLMConfig:
    """Which model to use and how to reach it. Holds a key's *name*, never a key."""

    provider: str = "scripted"
    model: str | None = None
    base_url: str | None = None
    api_key_env: str | None = None
    effort: str | None = "medium"  # Anthropic output_config.effort; "none" omits it
    fallbacks: bool | None = None  # None: on for the Anthropic API, off behind a gateway
    max_turns: int = 16

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None, **overrides: Any) -> LLMConfig:
        """Read ``WORKBENCH_LLM_*`` variables, then apply non-None overrides (CLI flags)."""
        env = dict(os.environ if env is None else env)
        fallbacks_env = env.get("WORKBENCH_LLM_FALLBACKS", "").strip().lower()
        values: dict[str, Any] = {
            "provider": env.get("WORKBENCH_LLM_PROVIDER") or "scripted",
            "model": env.get("WORKBENCH_LLM_MODEL") or None,
            "base_url": env.get("WORKBENCH_LLM_BASE_URL") or None,
            "api_key_env": env.get("WORKBENCH_LLM_API_KEY_ENV") or None,
            "effort": env.get("WORKBENCH_LLM_EFFORT") or "medium",
            "fallbacks": {"on": True, "default": True, "off": False}.get(fallbacks_env),
            "max_turns": int(env.get("WORKBENCH_LLM_MAX_TURNS") or 16),
        }
        values.update({k: v for k, v in overrides.items() if v is not None})
        config = cls(**values)
        config.validate()
        return config

    def validate(self) -> None:
        if self.provider not in PROVIDERS:
            raise LLMConfigError(f"provider must be one of {', '.join(PROVIDERS)}, not {self.provider!r}")
        if self.provider == "openai" and not self.model:
            raise LLMConfigError("The openai provider needs a model name (--model or WORKBENCH_LLM_MODEL): "
                                 "use the name your gateway serves.")
        if self.api_key_env and not os.environ.get(self.api_key_env):
            raise LLMConfigError(f"The environment variable {self.api_key_env} (named by --api-key-env) is not set.")
        if self.max_turns < 1:
            raise LLMConfigError("max_turns must be at least 1")

    def check_sdk(self) -> None:
        """Fail early, before any agent starts, if the provider's SDK is not installed."""
        if self.provider in ("anthropic", "openai") and importlib.util.find_spec(self.provider) is None:
            raise LLMConfigError(f"The {self.provider} provider needs the optional extra: pip install .[{self.provider}] "
                                 "(or pip install -r requirements-llm.lock from your package mirror)")

    @property
    def resolved_model(self) -> str:
        if self.provider == "anthropic":
            return self.model or DEFAULT_ANTHROPIC_MODEL
        return self.model or "scripted-storyline"

    @property
    def use_fallbacks(self) -> bool:
        """Server-side fallbacks are an Anthropic API feature; a gateway may not offer them."""
        if self.provider != "anthropic":
            return False
        return self.fallbacks if self.fallbacks is not None else self.base_url is None

    def describe(self) -> dict[str, Any]:
        """Safe to show and log: no key, only the name of the variable that holds it."""
        return {
            "provider": self.provider,
            "model": self.resolved_model,
            "base_url": self.base_url,
            "api_key_env": self.api_key_env,
            "effort": self.effort if self.provider == "anthropic" else None,
            "fallbacks": self.use_fallbacks,
            "max_turns": self.max_turns,
        }


def _key(config: LLMConfig) -> str | None:
    return os.environ[config.api_key_env] if config.api_key_env else None


def _tool_text(text_parts: list[str]) -> str:
    return "\n".join(t for t in text_parts if t).strip()


# --------------------------------------------------------------------------
# Anthropic Messages API
# --------------------------------------------------------------------------
class AnthropicSession:
    """A tool-use conversation over the Anthropic Messages API."""

    def __init__(self, config: LLMConfig, system: str, task: str, tools: list[ToolSpec], client: Any = None) -> None:
        if client is None:
            try:
                import anthropic
            except ImportError as exc:
                raise LLMConfigError("The anthropic provider needs the optional extra: pip install .[anthropic]") from exc
            kwargs: dict[str, Any] = {}
            if config.base_url:
                kwargs["base_url"] = config.base_url
            if (key := _key(config)) is not None:
                kwargs["api_key"] = key
            client = anthropic.AsyncAnthropic(**kwargs)
        self.client = client
        self.config = config
        self.label = f"anthropic:{config.resolved_model}"
        self.system = system
        self.tools = [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools]
        self.messages: list[dict[str, Any]] = [{"role": "user", "content": task}]

    async def step(self) -> ModelTurn:
        request: dict[str, Any] = {
            "model": self.config.resolved_model,
            "max_tokens": DEFAULT_MAX_TOKENS,
            "system": self.system,
            "tools": self.tools,  # tool_choice stays "auto": the model decides
            "messages": self.messages,
        }
        # Thinking is left to the model's default (adaptive on current Claude
        # models); effort is the knob for how hard it thinks.
        if self.config.effort and self.config.effort != "none":
            request["output_config"] = {"effort": self.config.effort}
        if self.config.use_fallbacks:
            response = await self.client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **request)
        else:
            response = await self.client.messages.create(**request)

        notes: list[str] = []
        for block in response.content:
            if block.type == "fallback":
                notes.append(f"fallback: {block.from_.model} declined, {block.to.model} continued")
        usage = {"input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens}

        # Check the stop reason before reading the content.
        if response.stop_reason == "refusal":
            details = getattr(response, "stop_details", None)
            category = getattr(details, "category", None) if details else None
            notes.append(f"refusal (category: {category or 'unspecified'})")
            return ModelTurn(stop="refusal", text=_tool_text([b.text for b in response.content if b.type == "text"]),
                             notes=notes, usage=usage)

        # Pass the assistant content back unchanged (thinking blocks included):
        # the next request must carry exactly what the model produced.
        self.messages.append({"role": "assistant", "content": response.content})
        text = _tool_text([b.text for b in response.content if b.type == "text"])
        calls = [ToolCall(b.id, b.name, dict(b.input), json.dumps(b.input)) for b in response.content if b.type == "tool_use"]
        if response.stop_reason == "max_tokens":
            return ModelTurn(stop="max_tokens", text=text, notes=notes, usage=usage)
        return ModelTurn(stop="tool_use" if calls else "end", text=text, tool_calls=calls, notes=notes, usage=usage)

    def add_tool_results(self, results: list[tuple[ToolCall, str, bool]]) -> None:
        # All results for one turn go back together, in one user message.
        self.messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": call.id, "content": text, "is_error": is_error}
            for call, text, is_error in results
        ]})


# --------------------------------------------------------------------------
# OpenAI-compatible chat completions
# --------------------------------------------------------------------------
class OpenAISession:
    """A tool-use conversation over an OpenAI-compatible chat-completions endpoint."""

    def __init__(self, config: LLMConfig, system: str, task: str, tools: list[ToolSpec], client: Any = None) -> None:
        if client is None:
            try:
                import openai
            except ImportError as exc:
                raise LLMConfigError("The openai provider needs the optional extra: pip install .[openai]") from exc
            kwargs: dict[str, Any] = {}
            if config.base_url:
                kwargs["base_url"] = config.base_url
            if (key := _key(config)) is not None:
                kwargs["api_key"] = key
            client = openai.AsyncOpenAI(**kwargs)
        self.client = client
        self.config = config
        self.label = f"openai:{config.resolved_model}"
        self.tools = [{"type": "function", "function": {"name": t.name, "description": t.description,
                                                         "parameters": t.input_schema}} for t in tools]
        self.messages: list[dict[str, Any]] = [{"role": "system", "content": system}, {"role": "user", "content": task}]

    async def step(self) -> ModelTurn:
        response = await self.client.chat.completions.create(
            model=self.config.resolved_model, messages=self.messages, tools=self.tools)
        choice = response.choices[0]
        message = choice.message
        usage = {}
        if response.usage is not None:
            usage = {"input_tokens": response.usage.prompt_tokens, "output_tokens": response.usage.completion_tokens}
        if getattr(message, "refusal", None):
            return ModelTurn(stop="refusal", text=message.refusal, notes=["refusal"], usage=usage)

        calls: list[ToolCall] = []
        for tc in message.tool_calls or []:
            raw = tc.function.arguments or "{}"
            try:
                parsed = json.loads(raw)
                args = parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                args = None
            calls.append(ToolCall(tc.id, tc.function.name, args, raw))
        # Rebuild the assistant message with only standard fields, so a strict
        # gateway does not reject provider-specific extras on the next request.
        assistant: dict[str, Any] = {"role": "assistant", "content": message.content}
        if calls:
            assistant["tool_calls"] = [{"id": c.id, "type": "function",
                                        "function": {"name": c.name, "arguments": c.raw_arguments}} for c in calls]
        self.messages.append(assistant)
        text = (message.content or "").strip()
        if choice.finish_reason == "length":
            return ModelTurn(stop="max_tokens", text=text, usage=usage)
        return ModelTurn(stop="tool_use" if calls else "end", text=text, tool_calls=calls, usage=usage)

    def add_tool_results(self, results: list[tuple[ToolCall, str, bool]]) -> None:
        for call, text, is_error in results:
            self.messages.append({"role": "tool", "tool_call_id": call.id,
                                  "content": f"ERROR: {text}" if is_error else text})


# --------------------------------------------------------------------------
# Scripted: no model, a fixed plan (offline default and test double)
# --------------------------------------------------------------------------
# A plan step is either a list of (tool, arguments) to call in one turn, or a
# string: the final answer. Arguments may be a function of the results so far.
PlanStep = list[tuple[str, dict[str, Any] | Callable[[dict[str, Any]], dict[str, Any]]]] | str


class ScriptedSession:
    """Plays a fixed plan through the same loop a real model uses."""

    def __init__(self, plan: list[PlanStep], label: str = "scripted:storyline") -> None:
        self.plan = list(plan)
        self.label = label
        self.results: dict[str, Any] = {}  # tool name -> last parsed result (or error text)
        self._n = 0

    async def step(self) -> ModelTurn:
        if not self.plan:
            return ModelTurn(stop="end", text="(plan complete)")
        item = self.plan.pop(0)
        if isinstance(item, str):
            return ModelTurn(stop="end", text=item)
        calls = []
        for name, args in item:
            self._n += 1
            resolved = args(self.results) if callable(args) else args
            calls.append(ToolCall(f"call-{self._n}", name, resolved, json.dumps(resolved)))
        return ModelTurn(stop="tool_use", tool_calls=calls)

    def add_tool_results(self, results: list[tuple[ToolCall, str, bool]]) -> None:
        for call, text, is_error in results:
            try:
                self.results[call.name] = text if is_error else json.loads(text)
            except json.JSONDecodeError:
                self.results[call.name] = text


def open_session(config: LLMConfig, system: str, task: str, tools: list[ToolSpec],
                 scripted_plan: list[PlanStep] | None = None) -> ModelSession:
    """Create the session for ``config.provider``."""
    if config.provider == "anthropic":
        return AnthropicSession(config, system, task, tools)
    if config.provider == "openai":
        return OpenAISession(config, system, task, tools)
    if scripted_plan is None:
        raise LLMConfigError("The scripted provider needs a plan.")
    return ScriptedSession(scripted_plan)
