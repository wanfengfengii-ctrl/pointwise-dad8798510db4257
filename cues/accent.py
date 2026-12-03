from dataclasses import dataclass

from scores.meter import ScoreBeat


@dataclass(frozen=True)
class CuePosition:
    beat: int
    bar: int
    bar_beat: int
    accent: str


def classify_beat(beat_map: tuple[ScoreBeat, ...], beat: int) -> CuePosition:
    if not 1 <= beat <= len(beat_map):
        raise RuntimeError('cue falls outside its frozen edition')
    score_beat = beat_map[beat - 1]
    if score_beat.beat != beat:
        raise RuntimeError('frozen score has inconsistent beat numbering')
    return CuePosition(beat, score_beat.bar, score_beat.bar_beat, score_beat.accent)
