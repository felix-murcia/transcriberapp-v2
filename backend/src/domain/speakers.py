"""Speaker attribution: merge a timed transcript with who-spoke-when into a labelled transcript."""
from dataclasses import dataclass
from typing import Optional, Sequence


@dataclass(frozen=True)
class TimedText:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class SpeakerTurn:
    start: float
    end: float
    speaker: str


def _overlap(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    return max(0.0, min(a_end, b_end) - max(a_start, b_start))


def _speaker_for(segment: TimedText, turns: Sequence[SpeakerTurn]) -> str:
    """Speaker with the most overlap; in a gap, the one whose turn is closest in time."""
    best = max(turns, key=lambda t: _overlap(segment.start, segment.end, t.start, t.end))
    if _overlap(segment.start, segment.end, best.start, best.end) > 0:
        return best.speaker
    middle = (segment.start + segment.end) / 2
    return min(turns, key=lambda t: min(abs(middle - t.start), abs(middle - t.end))).speaker


def label_speakers(segments: Sequence[TimedText], turns: Sequence[SpeakerTurn]) -> Optional[str]:
    """«Hablante N: …» lines, numbered by first appearance; None when there is nothing to label with."""
    if not segments or not turns:
        return None
    numbers: dict = {}
    lines: list = []  # [speaker number, [texts]]
    for segment in sorted(segments, key=lambda s: s.start):
        text = segment.text.strip()
        if not text:
            continue
        number = numbers.setdefault(_speaker_for(segment, turns), len(numbers) + 1)
        if lines and lines[-1][0] == number:
            lines[-1][1].append(text)
        else:
            lines.append([number, [text]])
    return "\n".join(f"Hablante {n}: {' '.join(texts)}" for n, texts in lines)
