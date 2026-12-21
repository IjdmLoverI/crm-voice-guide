import pytest

from limits import MAX_TEXT, accept_text


@pytest.mark.parametrize("text", ["Add Maya Stone", "x" * MAX_TEXT, "  Привіт  "])
def test_normal_messages_pass(text):
    assert accept_text(text) == text.strip()


@pytest.mark.parametrize("text", ["", "   \n", "x" * (MAX_TEXT + 1), "word " * 50_000])
def test_empty_and_oversized_messages_are_ignored(text):
    assert accept_text(text) is None
