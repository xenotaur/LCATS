"""LLMBackend Protocol and BackendResponse for unified LLM API access."""

from __future__ import annotations

import dataclasses

from typing import Any, Callable, Optional, Protocol, runtime_checkable

# How a model's output divides between hidden reasoning and the answer
# (WI-SF-0139). A backend records the most precise unit its provider exposes:
# tokens when usage reports a reasoning token count, otherwise characters
# when the message carries a reasoning field. When neither is available the
# split is recorded as unavailable, never as zero.
OUTPUT_SPLIT_TOKENS = "tokens"
OUTPUT_SPLIT_CHARACTERS = "characters"
OUTPUT_SPLIT_UNITS = frozenset({OUTPUT_SPLIT_TOKENS, OUTPUT_SPLIT_CHARACTERS})


def output_split(
    unit: Optional[str] = None,
    *,
    reasoning: Optional[int] = None,
    answer: Optional[int] = None,
    source: Optional[str] = None,
) -> dict[str, Any]:
    """Return a JSON-serializable record of how one output was spent.

    Args:
        unit: ``OUTPUT_SPLIT_TOKENS``, ``OUTPUT_SPLIT_CHARACTERS``, or None
            when the split is unavailable.
        reasoning: Reasoning size in ``unit``.
        answer: Answer size in ``unit`` (content plus tool-call arguments).
        source: Where the numbers came from, for example
            ``"usage.completion_tokens_details.reasoning_tokens"``.

    Raises:
        ValueError: If ``unit`` is not a known unit, or a known unit is given
            without a reasoning size.
    """

    if unit is None:
        return {"available": False}
    if unit not in OUTPUT_SPLIT_UNITS:
        raise ValueError(f"unknown output split unit: {unit!r}")
    if reasoning is None:
        raise ValueError("an available output split needs a reasoning size")
    data: dict[str, Any] = {
        "available": True,
        "unit": unit,
        "reasoning": reasoning,
        "answer": answer,
    }
    if source is not None:
        data["source"] = source
    return data


class TruncatedResponseError(RuntimeError):
    """Raised when a backend's response was cut off before completion.

    Typically caused by hitting the max_tokens ceiling mid-generation while a
    tool_use block was still being produced, leaving `tool_result` incomplete
    or holding malformed JSON (e.g. a string field cut off mid-value with no
    closing quote/bracket). Callers should retry the same request with a
    higher `max_tokens`, not attempt to parse or repair the existing result.

    input_tokens/output_tokens carry the usage the provider already reported
    for this (truncated) call, and raw_content carries any provider content
    available before normalization. Callers can therefore preserve both
    billed usage and failure evidence when the response cannot be returned as
    a BackendResponse.

    output_split (optional, see ``output_split()``) records how the output
    divided between reasoning and answer, and reasoning_content carries any
    reasoning text the provider returned. Both stay None for backends that do
    not report them. reasoning_content is kept apart from raw_content, which
    holds only the message content and tool calls.
    """

    def __init__(
        self,
        message: str,
        *,
        stop_reason: str,
        max_tokens: int,
        input_tokens: int = 0,
        output_tokens: int = 0,
        raw_content: str = "",
        output_split: Optional[dict[str, Any]] = None,
        reasoning_content: Optional[str] = None,
    ):
        super().__init__(message)
        self.stop_reason = stop_reason
        self.max_tokens = max_tokens
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.raw_content = raw_content
        self.output_split = output_split
        self.reasoning_content = reasoning_content


class NoToolCallError(RuntimeError):
    """Raised when a forced tool_choice call completes without calling the tool.

    The model responded (often with free-text content matching or nearly
    matching the requested schema) but the backend never invoked the
    forced tool - a `tool_choice` reliability gap seen on some local-model
    runtimes (see `WI-LLM-0051`). The provider still generated and billed
    the output tokens in that free-text response even though the call
    failed from the caller's perspective; input_tokens/output_tokens carry
    that usage so callers with cost/usage tracking (or a benchmark harness
    computing latency/throughput) don't silently record it as zero, the
    same rationale as TruncatedResponseError above.

    raw_content is the plain message content, which callers may parse as the
    answer, so reasoning text is never added to it; it goes in
    reasoning_content, next to the optional output_split.
    """

    def __init__(
        self,
        message: str,
        *,
        input_tokens: int = 0,
        output_tokens: int = 0,
        raw_content: str = "",
        output_split: Optional[dict[str, Any]] = None,
        reasoning_content: Optional[str] = None,
    ):
        super().__init__(message)
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.raw_content = raw_content
        self.output_split = output_split
        self.reasoning_content = reasoning_content


class TransientProviderError(RuntimeError):
    """A provider or network failure that may be retried once.

    Backends or test doubles can use this type when they can distinguish a
    temporary transport/service failure from a deterministic model failure.
    The experiment runner also recognizes common built-in transport errors.
    """

    def __init__(
        self,
        message: str,
        *,
        input_tokens: int = 0,
        output_tokens: int = 0,
        raw_content: str = "",
    ):
        super().__init__(message)
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.raw_content = raw_content


@dataclasses.dataclass
class BackendResponse:
    """Normalized result of an LLMBackend.complete() call.

    Attributes:
        text: Free-text model output. Empty string when `tool` was provided.
        tool_result: Structured tool-use output. None when no tool was used.
        model: Exact model string echoed back by the provider's API response.
        input_tokens: Number of input/prompt tokens reported by the API.
        output_tokens: Number of output/completion tokens reported by the API.
        cache_creation_input_tokens: Input tokens used to write a new prompt
            cache entry, when the backend supports and enabled caching for
            this call. None when the backend/call doesn't report this (e.g.
            caching not in use, or the provider omits the field entirely).
        cache_read_input_tokens: Input tokens served from an existing prompt
            cache entry (a cache hit), when the backend supports and enabled
            caching for this call. None under the same conditions as
            cache_creation_input_tokens. A real, present value of 0 (as
            opposed to None) is a genuine cache miss, not evidence caching
            wasn't attempted (WI-PILOT-0057).
        raw: The raw, provider-specific SDK response object, for debugging.
        output_split: How the output divided between reasoning and answer
            (see ``output_split()``), when the backend reports it. None when
            the backend does not measure it at all.
    """

    text: str
    tool_result: Optional[dict]
    model: str
    input_tokens: int
    output_tokens: int
    cache_creation_input_tokens: Optional[int] = None
    cache_read_input_tokens: Optional[int] = None
    raw: Any = dataclasses.field(repr=False, default=None)
    output_split: Optional[dict[str, Any]] = None


@runtime_checkable
class LLMBackend(Protocol):
    """Structural protocol for a single-call LLM backend.

    Implementations adapt a specific provider SDK (OpenAI, Anthropic, ...)
    to this normalized call shape so callers can switch providers by
    swapping the backend instance, without touching prompt or call-site code.
    """

    def complete(
        self,
        *,
        system: str,
        messages: list,
        model: str,
        temperature: float = 0.2,
        max_tokens: int = 4096,
        tool: Optional[dict] = None,
    ) -> BackendResponse:
        """Run one completion call and return a normalized response.

        Args:
            system: System prompt text.
            messages: Chat messages excluding the system prompt, e.g.
                [{"role": "user", "content": "..."}].
            model: Provider-specific model identifier.
            temperature: Sampling temperature.
            max_tokens: Maximum tokens to generate.
            tool: Optional single tool schema. When provided, the backend
                forces the model to call this tool and returns its
                arguments in `BackendResponse.tool_result`. When None, the
                backend requests free-form JSON-friendly text output in
                `BackendResponse.text`.

        Returns:
            A BackendResponse with normalized fields.
        """
        ...


@runtime_checkable
class RequestRecordingBackend(Protocol):
    """Optional capability: report the provider request a call actually builds.

    A backend that supports this exposes a `request_recorder` attribute. It is
    None by default; when a caller sets it to a callable, the backend invokes
    that callable once per `complete()` call with a JSON-serializable
    description of the provider request, before the request is sent, so a
    request is reported even when the call then raises. The description never
    includes the system prompt or the messages.

    This is deliberately a separate, optional Protocol and not part of
    `LLMBackend`: adding a required member to the runtime-checkable
    `LLMBackend` would stop every existing backend and test double from
    conforming.
    """

    request_recorder: Optional[Callable[[dict[str, Any]], None]]
