"""The rule that a contact is saved only after the visitor heard it and agreed.

The prompt asks the model to confirm before saving, but a prompt is a request, not a guarantee.
This class is the guarantee: the save tool calls `check()` and refuses until

1. the form has been read back to the visitor,
2. nothing on the form has changed since that read-back, and
3. the visitor has spoken (or typed) at least once after it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


class NotConfirmed(Exception):
    """Saving is not allowed yet. The message tells the model what to do next."""


@dataclass
class ConfirmationGate:
    user_turns: int = 0
    _reviewed: dict[str, str] | None = None
    _reviewed_at_turn: int = -1

    def user_spoke(self) -> None:
        self.user_turns += 1

    def reviewed(self, values: Mapping[str, str]) -> None:
        self._reviewed = dict(values)
        self._reviewed_at_turn = self.user_turns

    def reset(self) -> None:
        self._reviewed = None
        self._reviewed_at_turn = -1

    def check(self, values: Mapping[str, str]) -> None:
        if self._reviewed is None:
            raise NotConfirmed(
                "Not saved. The visitor has not heard the form yet: call read_back_form, "
                "say the values aloud and ask whether to save."
            )
        if self._reviewed != dict(values):
            raise NotConfirmed(
                "Not saved. The form changed after the last read-back: call read_back_form "
                "again, say the new values and ask whether to save."
            )
        if self.user_turns <= self._reviewed_at_turn:
            raise NotConfirmed(
                "Not saved. You read the form back but the visitor has not answered yet: "
                "ask whether to save and wait for the answer."
            )
