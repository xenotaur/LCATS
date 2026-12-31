"""OpenAIBackend: LLMBackend adapter for the OpenAI chat completions API."""

from __future__ import annotations

import copy
import json

from typing import Any, Callable, Optional

from lcats.llm import backend


class OpenAIBackend:
    """LLMBackend implementation backed by the OpenAI chat completions API."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        reasoning_effort: Optional[str] = None,
    ):
        """Construct an OpenAI-backed LLMBackend.

        Args:
            api_key: Optional API key. When omitted, the OpenAI SDK reads
                the OPENAI_API_KEY environment variable.
            base_url: Optional API base URL override. Local runtimes that
                expose an OpenAI-compatible chat completions endpoint
                (Ollama's `http://localhost:11434/v1`, vLLM, LM Studio, ...)
                can be driven through this same backend by pointing it here
                instead of api.openai.com - no separate backend class needed.
            reasoning_effort: Optional reasoning-length setting (for example
                ``"low"``) sent as the chat completions ``reasoning_effort``
                parameter on every call. Omitted from the request when None,
                so existing requests are unchanged. Servers and models differ:
                one may honor it, ignore it, or reject an unsupported value
                (WI-SF-0139).

        Raises:
            ImportError: If the `openai` package is not installed.
        """
        import openai

        self._client = openai.OpenAI(api_key=api_key, base_url=base_url)
        self.reasoning_effort = reasoning_effort
        # Optional request capture (see backend.RequestRecordingBackend). Off
        # by default; callers opt in by setting a callable.
        self.request_recorder: Optional[Callable[[dict[str, Any]], None]] = None

    def complete(
        self,
        *,
        system: str,
        messages: list,
        model: str,
        temperature: float = 0.2,
        max_tokens: int = 4096,
        tool: Optional[dict] = None,
    ) -> backend.BackendResponse:
        """See lcats.llm.backend.LLMBackend.complete."""
        all_messages = [{"role": "system", "content": system}, *messages]
        kwargs = dict(
            model=model,
            messages=all_messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        if self.reasoning_effort is not None:
            kwargs["reasoning_effort"] = self.reasoning_effort
        if tool is not None:
            kwargs["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool["name"],
                        "description": tool.get("description", ""),
                        "parameters": tool["input_schema"],
                        "strict": tool.get("strict", False),
                    },
                }
            ]
            kwargs["tool_choice"] = {
                "type": "function",
                "function": {"name": tool["name"]},
            }
        else:
            kwargs["response_format"] = {"type": "json_object"}

        if self.request_recorder is not None:
            # Report the request as built, before sending it, so a failed
            # call (truncation, no tool call, provider error) still leaves a
            # record. The messages (system prompt and story text) are left out.
            self.request_recorder(_describe_request(kwargs))

        response = self._client.chat.completions.create(**kwargs)
        choice = response.choices[0]
        split = _output_split(choice.message, response.usage)
        reasoning_text = _reasoning_text(choice.message)

        if tool is not None:
            if choice.finish_reason == "length":
                usage = response.usage
                raise backend.TruncatedResponseError(
                    f"OpenAI response for model {model!r} was truncated at "
                    f"the max_tokens limit ({max_tokens}) before the tool "
                    f"call for {tool['name']!r} finished generating; its "
                    "arguments may be incomplete or invalid JSON.",
                    stop_reason=choice.finish_reason,
                    max_tokens=max_tokens,
                    input_tokens=usage.prompt_tokens if usage else 0,
                    output_tokens=usage.completion_tokens if usage else 0,
                    raw_content=_capture_message(choice.message),
                    output_split=split,
                    reasoning_content=reasoning_text,
                )
            tool_calls = choice.message.tool_calls
            if not tool_calls:
                # Include the model's own free-text response (if any) in the
                # error rather than discarding it - a forced tool_choice
                # that a backend/model silently ignores (e.g. some local
                # OpenAI-compatible runtimes) still often produces real text
                # explaining what it did instead, which is otherwise lost:
                # BackendResponse is never constructed on this path, so
                # nothing else captures choice.message.content. This
                # preview is truncated (2000 chars) for the error message
                # only - it is not a substitute for a full raw-output
                # capture, and callers should not treat it as proof the
                # full response was schema-conformant or complete (review
                # finding, PR #249).
                content_preview = (choice.message.content or "")[:2000]
                usage = response.usage
                raise backend.NoToolCallError(
                    f"API returned no tool calls for tool {tool['name']!r}; "
                    f"finish_reason: {choice.finish_reason!r}; "
                    f"content: {content_preview!r}",
                    input_tokens=usage.prompt_tokens if usage else 0,
                    output_tokens=usage.completion_tokens if usage else 0,
                    raw_content=choice.message.content or "",
                    output_split=split,
                    reasoning_content=reasoning_text,
                )
            raw_arguments = tool_calls[0].function.arguments
            try:
                tool_result = json.loads(raw_arguments)
            except json.JSONDecodeError as error:
                usage = response.usage
                error.raw_content = raw_arguments
                error.input_tokens = usage.prompt_tokens if usage else 0
                error.output_tokens = usage.completion_tokens if usage else 0
                error.output_split = split
                error.reasoning_content = reasoning_text
                raise
            text = ""
        else:
            text = choice.message.content or ""
            tool_result = None

        usage = response.usage
        return backend.BackendResponse(
            text=text,
            tool_result=tool_result,
            model=response.model,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            raw=response,
            output_split=split,
        )


def _capture_message(message: object) -> str:
    """Serialize available provider message content for failure diagnostics."""

    tool_calls = []
    for call in getattr(message, "tool_calls", None) or []:
        function = getattr(call, "function", None)
        tool_calls.append(
            {
                "id": getattr(call, "id", None),
                "type": getattr(call, "type", None),
                "function": {
                    "name": getattr(function, "name", None),
                    "arguments": getattr(function, "arguments", None),
                },
            }
        )
    return json.dumps(
        {
            "content": getattr(message, "content", None),
            "tool_calls": tool_calls,
        },
        sort_keys=True,
        default=str,
    )


# Message fields OpenAI-compatible servers use for reasoning text, in the order
# they are checked. Ollama returns ``reasoning``; vLLM and DeepSeek-style APIs
# return ``reasoning_content``.
_REASONING_FIELDS = ("reasoning", "reasoning_content")


def _reasoning_field(message: object) -> tuple[Optional[str], Optional[str]]:
    """Return ``(field name, text)`` of the message's reasoning, if any.

    A non-empty field wins over an empty one, so an empty ``reasoning`` does
    not hide a filled ``reasoning_content``. An empty field is still returned
    when it is the only one: the server sent it, empty.
    """

    empty: tuple[Optional[str], Optional[str]] = (None, None)
    for name in _REASONING_FIELDS:
        value = getattr(message, name, None)
        if isinstance(value, str):
            if value:
                return name, value
            if empty[0] is None:
                empty = (name, value)
    return empty


def _reasoning_text(message: object) -> Optional[str]:
    """Return the reasoning text a message carries, or None if it has none."""

    return _reasoning_field(message)[1]


def _answer_characters(message: object) -> int:
    """Return the answer length: content plus every tool call's arguments."""

    total = len(getattr(message, "content", None) or "")
    for call in getattr(message, "tool_calls", None) or []:
        function = getattr(call, "function", None)
        arguments = getattr(function, "arguments", None)
        if isinstance(arguments, str):
            total += len(arguments)
    return total


def _output_split(message: object, usage: object) -> dict[str, Any]:
    """Return how one response's output divided between reasoning and answer.

    Uses the reasoning token count when usage reports one, otherwise the
    character lengths of the reasoning field and the answer, otherwise
    records the split as unavailable (never as zero). A reported count of
    zero is not trusted when the message carries reasoning text: some servers
    fill the usage details with a placeholder 0, and recording that would
    claim no reasoning when there was some.
    """

    field, text = _reasoning_field(message)
    details = getattr(usage, "completion_tokens_details", None)
    reasoning_tokens = getattr(details, "reasoning_tokens", None)
    completion_tokens = getattr(usage, "completion_tokens", None)
    count_reported = isinstance(reasoning_tokens, int) and not isinstance(
        reasoning_tokens, bool
    )
    if count_reported and not (reasoning_tokens == 0 and text):
        answer = (
            completion_tokens - reasoning_tokens
            if isinstance(completion_tokens, int)
            else None
        )
        return backend.output_split(
            backend.OUTPUT_SPLIT_TOKENS,
            reasoning=reasoning_tokens,
            answer=answer,
            source="usage.completion_tokens_details.reasoning_tokens",
        )
    if field is not None:
        return backend.output_split(
            backend.OUTPUT_SPLIT_CHARACTERS,
            reasoning=len(text),
            answer=_answer_characters(message),
            source=f"message.{field}",
        )
    return backend.output_split()


def _describe_request(kwargs: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of the provider request without the messages."""

    return {
        key: copy.deepcopy(value) for key, value in kwargs.items() if key != "messages"
    }
