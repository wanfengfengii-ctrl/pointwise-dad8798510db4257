from fractions import Fraction
from typing import Protocol

from scores.durations import parse_rational


class LocalClock(Protocol):
    def __call__(self, run_id: str) -> Fraction | None:
        """Return a device acceptance time or use the persisted local watermark."""
        ...


def parse_local_time(value: object) -> Fraction:
    at = parse_rational(value)
    if at < 0:
        raise ValueError('local time must be nonnegative')
    return at


def elapsed_since(watermark: Fraction, at: Fraction) -> Fraction:
    elapsed = at - watermark
    if elapsed < 0:
        raise ValueError('local time cannot move backwards')
    return elapsed
