import re
import time

import pytest

from easyradius.core import passwords
from easyradius.core.errors import AppError


@pytest.mark.parametrize(
    "text",
    ["", "sunshine", "sunshine2027!", "a1b2c3", "1234", "___", "كلمةسر١٢٣", "word word 7 ", "x\n", "²a²", "a-b_c"],
)
def test_the_ending_is_taken_off(text):
    assert passwords._without_ending(text) == re.sub(r"[\d\W_]+\Z", "", text)


def test_a_common_password_with_an_ending_is_refused():
    for bad in ("password1234", "password2027!!"):
        with pytest.raises(AppError) as found:
            passwords.check_policy(bad)
        assert found.value.code == "password_too_common"
    passwords.check_policy("blue-window-river-42")


def test_a_very_long_ending_takes_no_time():
    """A pattern with "+$" needed time that grew with the square of the length."""
    began = time.perf_counter()
    passwords._without_ending("1" * 200_000 + "a")
    passwords._without_ending("a" + "1" * 200_000)
    assert time.perf_counter() - began < 2
