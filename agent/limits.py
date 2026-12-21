"""What one visitor may use. The page limits how many visitors come; this limits each visit.

Together with the time limit these bounds cap what a single session can cost, whatever a visitor
sends. The final stop for money is outside this code: a spend limit on the Claude workspace.
"""

from __future__ import annotations

import os

SESSION_SECONDS = int(os.environ.get("SESSION_SECONDS", "360"))
WARNING_SECONDS = 45
MAX_TURNS = int(os.environ.get("MAX_TURNS", "60"))
MAX_TEXT = 500
JOIN_SECONDS = 45


def accept_text(text: str) -> str | None:
    """The page allows 500 characters, but a visitor can bypass the page. None means ignore it."""
    text = text.strip()
    return text if 0 < len(text) <= MAX_TEXT else None
