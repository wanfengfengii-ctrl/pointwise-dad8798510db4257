from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class Phase:
    beat: int = 0
    progress: Fraction = Fraction(0)


@dataclass(frozen=True)
class BeatBoundary:
    beat: int
    at: Fraction


def advance_phase(phase: Phase, start: Fraction, elapsed: Fraction, beat_length: Fraction,
                  total_beats: int) -> tuple[Phase, list[BeatBoundary]]:
    beat, progress = phase.beat, phase.progress
    boundaries = []
    if beat == 0:
        beat = 1
        boundaries.append(BeatBoundary(beat, start))
    while beat < total_beats:
        needed = (1 - progress) * beat_length
        if elapsed < needed:
            return Phase(beat, progress + elapsed / beat_length), boundaries
        start += needed
        elapsed -= needed
        beat += 1
        progress = Fraction(0)
        boundaries.append(BeatBoundary(beat, start))
    progress = min(Fraction(1), progress + elapsed / beat_length)
    return Phase(beat, progress), boundaries
