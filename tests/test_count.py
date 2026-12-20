import math

from app.htmlutil import parse_count, parse_duration


def test_parse_count_accepts_integer_and_zero():
    assert parse_count(12) == 12
    assert parse_count(0) == 0
    assert parse_count(None) is None


def test_parse_count_rejects_bool_nan_infinity_negative_and_fraction():
    assert parse_count(True) is None
    assert parse_count(False) is None
    assert parse_count(math.nan) is None
    assert parse_count(math.inf) is None
    assert parse_count(-1) is None
    assert parse_count(1.5) is None


def test_parse_count_rejects_abbreviated_and_garbage_strings():
    assert parse_count("1,2K") is None
    assert parse_count("1.2K") is None
    assert parse_count("1.2M") is None
    assert parse_count("12abc") is None
    assert parse_count("abc") is None


def test_parse_count_requires_locale_for_separated_numbers():
    assert parse_count("1.234") is None
    assert parse_count("1,234") is None
    assert parse_count("1,234", locale="en-US") == 1234
    assert parse_count("1.234", locale="vi-VN") == 1234
    assert parse_count("1.234", locale="en-US") is None
    assert parse_count("1234") == 1234


def test_parse_duration_keeps_valid_seconds():
    assert parse_duration(15) == 15
    assert parse_duration(15.0) == 15
    assert parse_duration("15") == 15
    assert parse_duration(0) == 0
    assert parse_duration(-3) is None
    assert parse_duration(True) is None
