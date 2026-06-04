from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class ObservationMaskMode(StrEnum):
    HEAD = "head"
    HEAD_TAIL = "head_tail"


@dataclass(slots=True)
class MaskedObservation:
    original_chars: int
    returned_chars: int
    was_truncated: bool
    text: str


def mask_observation_text(
    text: str,
    limit_chars: int,
    mode: ObservationMaskMode = ObservationMaskMode.HEAD_TAIL,
) -> MaskedObservation:
    if limit_chars <= 0:
        raise ValueError("limit_chars must be positive")

    original_chars = len(text)
    if original_chars <= limit_chars:
        return MaskedObservation(
            original_chars=original_chars,
            returned_chars=original_chars,
            was_truncated=False,
            text=text,
        )

    if mode == ObservationMaskMode.HEAD:
        marker = _truncation_marker(original_chars, limit_chars)
        head_budget = max(1, limit_chars - len(marker))
        if head_budget + len(marker) > limit_chars:
            return _head_only_fallback(text=text, limit_chars=limit_chars)
        masked = text[:head_budget] + marker
        return MaskedObservation(
            original_chars=original_chars,
            returned_chars=len(masked),
            was_truncated=True,
            text=masked,
        )

    marker = _truncation_marker(original_chars, limit_chars)
    remaining = max(0, limit_chars - len(marker))
    if remaining <= 1:
        return _head_only_fallback(text=text, limit_chars=limit_chars)
    head_budget = max(1, int(remaining * 0.7))
    tail_budget = max(0, remaining - head_budget)
    masked = text[:head_budget] + marker + text[-tail_budget:] if tail_budget else text[:head_budget] + marker
    return MaskedObservation(
        original_chars=original_chars,
        returned_chars=len(masked),
        was_truncated=True,
        text=masked,
    )


def masking_runtime_hints(
    limit_chars: int,
    mode: ObservationMaskMode = ObservationMaskMode.HEAD_TAIL,
) -> dict[str, str | int]:
    return {
        "observation_limit_chars": limit_chars,
        "observation_mask_mode": str(mode),
    }


def _truncation_marker(original_chars: int, limit_chars: int) -> str:
    hidden_chars = max(0, original_chars - limit_chars)
    return f"\n...[truncated {hidden_chars} chars]...\n"


def _head_only_fallback(text: str, limit_chars: int) -> MaskedObservation:
    if limit_chars <= 3:
        masked = text[:limit_chars]
    else:
        masked = text[: max(1, limit_chars - 3)] + "..."
    return MaskedObservation(
        original_chars=len(text),
        returned_chars=len(masked),
        was_truncated=True,
        text=masked,
    )
