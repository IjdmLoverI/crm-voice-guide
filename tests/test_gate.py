import pytest

from gate import ConfirmationGate, NotConfirmed

FORM = {"first_name": "Maya", "last_name": "Stone"}


def test_refuses_without_a_read_back():
    with pytest.raises(NotConfirmed, match="has not heard"):
        ConfirmationGate().check(FORM)


def test_refuses_until_the_visitor_answers():
    gate = ConfirmationGate()
    gate.user_spoke()
    gate.reviewed(FORM)
    with pytest.raises(NotConfirmed, match="has not answered"):
        gate.check(FORM)


def test_allows_after_an_answer():
    gate = ConfirmationGate()
    gate.reviewed(FORM)
    gate.user_spoke()
    gate.check(FORM)


def test_a_change_after_the_read_back_needs_a_new_one():
    gate = ConfirmationGate()
    gate.reviewed(FORM)
    gate.user_spoke()
    changed = {**FORM, "first_name": "Mia"}
    with pytest.raises(NotConfirmed, match="changed"):
        gate.check(changed)
    gate.reviewed(changed)
    with pytest.raises(NotConfirmed, match="has not answered"):
        gate.check(changed)
    gate.user_spoke()
    gate.check(changed)


def test_reset_forgets_the_confirmation():
    gate = ConfirmationGate()
    gate.reviewed(FORM)
    gate.user_spoke()
    gate.reset()
    with pytest.raises(NotConfirmed):
        gate.check(FORM)
