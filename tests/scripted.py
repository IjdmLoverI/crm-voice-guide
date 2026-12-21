"""A stand-in for Claude that plays a fixed script, so conversations can be tested exactly."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from livekit.agents import llm, tts
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS

Step = dict[str, Any] | Callable[[llm.ChatContext], dict[str, Any]]


def say(text: str) -> dict[str, Any]:
    return {"text": text, "calls": []}


def call(name: str, text: str = "", **arguments: Any) -> dict[str, Any]:
    return {"text": text, "calls": [(name, arguments)]}


class ScriptedLLM(llm.LLM):
    def __init__(self, *steps: Step) -> None:
        super().__init__()
        self.steps = list(steps)
        self.contexts: list[llm.ChatContext] = []

    def chat(self, *, chat_ctx, tools=None, conn_options=DEFAULT_API_CONNECT_OPTIONS, **_):
        self.contexts.append(chat_ctx.copy())
        return _Stream(self, chat_ctx=chat_ctx, tools=tools or [], conn_options=conn_options)


class _Stream(llm.LLMStream):
    async def _run(self) -> None:
        script: ScriptedLLM = self._llm  # type: ignore[assignment]
        assert script.steps, "the conversation went on longer than the script"
        step = script.steps.pop(0)
        step = step(self._chat_ctx) if callable(step) else step
        calls = [
            llm.FunctionToolCall(name=name, arguments=json.dumps(args), call_id=f"call_{id(args)}")
            for name, args in step["calls"]
        ]
        delta = llm.ChoiceDelta(role="assistant", content=step["text"] or None, tool_calls=calls)
        self._event_ch.send_nowait(llm.ChatChunk(id="scripted", delta=delta))


class SilentTTS(tts.TTS):
    """Speaks in silence, but for as long as a real voice would need."""

    RATE = 24000

    def __init__(self) -> None:
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False), sample_rate=self.RATE, num_channels=1
        )

    def synthesize(self, text, *, conn_options=DEFAULT_API_CONNECT_OPTIONS):
        return _Silence(tts=self, input_text=text, conn_options=conn_options)


class _Silence(tts.ChunkedStream):
    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        output_emitter.initialize(
            request_id="silence", sample_rate=SilentTTS.RATE, num_channels=1, mime_type="audio/pcm"
        )
        seconds = max(0.3, len(self.input_text) / 16)
        output_emitter.push(b"\0\0" * int(SilentTTS.RATE * seconds))
        output_emitter.flush()
