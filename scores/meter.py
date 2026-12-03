from dataclasses import dataclass
import re


_METER = re.compile(r'([0-9]+)/([0-9]+)')


@dataclass(frozen=True)
class Meter:
    numerator: int
    denominator: int

    @classmethod
    def parse(cls, value: object):
        match = _METER.fullmatch(value) if isinstance(value, str) else None
        if match is None:
            raise ValueError('meter must have the form numerator/denominator')
        numerator, denominator = map(int, match.groups())
        if numerator < 1 or denominator < 1 or denominator & (denominator - 1):
            raise ValueError('meter requires a positive numerator and a power-of-two denominator')
        return cls(numerator, denominator)

    def __str__(self):
        return f'{self.numerator}/{self.denominator}'


@dataclass(frozen=True)
class Bar:
    meter: Meter
    beats: int

    def as_dict(self):
        return {'meter': str(self.meter), 'beats': self.beats}


@dataclass(frozen=True)
class ScoreBeat:
    beat: int
    bar: int
    bar_beat: int
    accent: str


def normalize_bars(value: object) -> tuple[Bar, ...]:
    if not isinstance(value, list) or not value:
        raise ValueError('bars must be a nonempty array')
    bars = []
    for item in value:
        if not isinstance(item, dict):
            raise ValueError('each bar must be an object')
        meter = Meter.parse(item.get('meter'))
        beats = item.get('beats')
        if type(beats) is not int or beats < 1:
            raise ValueError('each bar needs a positive integer beat count')
        bars.append(Bar(meter, beats))
    return tuple(bars)


def build_beat_map(bars: tuple[Bar, ...]) -> tuple[ScoreBeat, ...]:
    beats = []
    for bar_number, bar in enumerate(bars, 1):
        for bar_beat in range(1, bar.beats + 1):
            accent = 'strong' if bar_beat == 1 else 'weak'
            beats.append(ScoreBeat(len(beats) + 1, bar_number, bar_beat, accent))
    return tuple(beats)
