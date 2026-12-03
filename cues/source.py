from dataclasses import dataclass
from fractions import Fraction

from scores.durations import encode_rational


@dataclass(frozen=True)
class CueSource:
    order_id: str | None
    beat_length: Fraction

    def as_dict(self):
        return {
            'kind': 'initial' if self.order_id is None else 'tempo',
            'order_id': self.order_id,
            'beat_length': encode_rational(self.beat_length),
        }


def initial_source(beat_length: Fraction) -> CueSource:
    return CueSource(None, beat_length)


def changed_source(order_id: str, beat_length: Fraction) -> CueSource:
    return CueSource(order_id, beat_length)
