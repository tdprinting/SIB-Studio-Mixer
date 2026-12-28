"""Sample ranges shared by playback, effect look-ahead, and take capture."""
from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple


class Span(NamedTuple):
    position: int
    frames: int
    wraps: bool


@dataclass(frozen=True, slots=True)
class TransportBlock:
    spans: tuple[Span, ...]
    next_position: int
    ended: bool


def advance(position: int, frames: int, loop: tuple[int, int] | None) -> int:
    """Move through a loop in constant time, including any remainder after wrapping."""
    if loop is None or position + frames < loop[1]:
        return position + frames
    first, last = loop
    return first + (frames - max(0, last - position)) % (last - first)


def block(position: int, frames: int, loop: tuple[int, int] | None = None,
          stop: int | None = None) -> TransportBlock:
    """Map a device block onto half-open song ranges. Samples after stop are silence."""
    spans = []
    if loop is not None and position >= loop[1] and (stop is None or position < stop):
        position = loop[0]
    while frames:
        count = frames
        if stop is not None:
            count = min(count, stop - position)
        if loop is not None:
            count = min(count, loop[1] - position)
        if count <= 0:
            break
        end = position + count
        wraps = loop is not None and end == loop[1] and end != stop
        spans.append(Span(position, count, wraps))
        position = loop[0] if wraps else end
        frames -= count
    return TransportBlock(tuple(spans), position, stop is not None and position >= stop)
