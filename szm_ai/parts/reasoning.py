"""Optional model-backed reasoning part.

The model is deliberately *optional* and *last*.  It is used only when no
deterministic part can answer.  It is given the shared answer format so that a
model response can be normalised into exactly one ``FINAL:`` line.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Optional, Protocol, runtime_checkable

from ..contracts import EngineeringRequest, PartResult

FINAL_LINE_RE = re.compile(r"^[ \t]*FINAL:[ \t]*([^\r\n]*)", re.MULTILINE | re.IGNORECASE)

DEFAULT_SYSTEM_PROMPT = (
    "You are an engineering assistant. Put the single final value or "
    "disposition on the first line as 'FINAL: <value> <unit>'. Put the "
    "reasoning on the following lines. If an input is missing, answer "
    "'FINAL: INSUFFICIENT' and name the missing input."
)


@runtime_checkable
class ModelBackend(Protocol):
    """Anything that can turn a prompt into text (Qwen adapter, Ollama, API)."""

    def generate(self, prompt: str) -> str:
        ...


@dataclass
class CallableBackend:
    """Adapt a plain ``str -> str`` callable to the backend protocol."""

    fn: Callable[[str], str]

    def generate(self, prompt: str) -> str:
        return self.fn(prompt)


class ModelReasoningPart:
    """Wraps an optional model backend behind the normal part contract."""

    name = "reasoning"

    def __init__(
        self,
        backend: Optional[ModelBackend] = None,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    ) -> None:
        self.backend = backend
        self.system_prompt = system_prompt

    def _build_prompt(self, request: EngineeringRequest) -> str:
        parts = [self.system_prompt]
        if request.context.strip():
            parts.append(f"Context:\n{request.context.strip()}")
        parts.append(f"Question:\n{request.question.strip()}")
        return "\n\n".join(parts)

    def handle(self, request: EngineeringRequest) -> Optional[PartResult]:
        if self.backend is None:
            return None
        try:
            raw = self.backend.generate(self._build_prompt(request))
        except Exception as exc:  # a broken backend must not break the assembler
            return PartResult(
                part="reasoning",
                final=None,
                explanation="",
                warnings=(f"model backend failed: {type(exc).__name__}: {exc}",),
                confidence=0.0,
            )
        text = (raw or "").strip()
        if not text:
            return None

        final: Optional[str] = None
        match = FINAL_LINE_RE.search(text)
        if match:
            final = match.group(1).strip() or None
            explanation = (text[: match.start()] + text[match.end() :]).strip()
        else:
            explanation = text
        return PartResult(
            part="reasoning",
            final=final,
            explanation=explanation,
            confidence=0.5,
        )
