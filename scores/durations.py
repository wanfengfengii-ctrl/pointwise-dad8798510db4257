from fractions import Fraction
import re


_RATIONAL = re.compile(r'[+-]?[0-9]+(?:/\+?[0-9]+)?')


def parse_rational(value: object) -> Fraction:
    if type(value) is int:
        return Fraction(value)
    if not isinstance(value, str) or not _RATIONAL.fullmatch(value):
        raise ValueError('expected an integer or a ratio of integers')
    numerator, separator, denominator = value.partition('/')
    divisor = int(denominator) if separator else 1
    if divisor == 0:
        raise ValueError('the denominator must be positive')
    return Fraction(int(numerator), divisor)


def parse_beat_length(value: object) -> Fraction:
    length = parse_rational(value)
    if length <= 0:
        raise ValueError('beat_length must be positive')
    return length


def encode_rational(value: Fraction) -> str:
    return str(value)
