"""Release review for text that people outside the fund wrote or that quotes them.

A company's own explanation or a lesson is useful inside the fund as soon as it
arrives. It must not reach a limited partner before a named person has read it.
:func:`mark_reviewed` records that decision **for the exact wording**: the record
is keyed by a hash of the text, so an edited text needs a new review.

Records live in the tenant's state store. A review says "may be used outside the
fund"; it does not say the statement is true.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any

KIND = "text_review"
NONE, NEEDS_REVIEW, REVIEWED = "none", "needs_review", "reviewed"


def _store() -> Any:
    from impact_vision.impact.state_store import get_state_store

    return get_state_store()


def _key(company: str, field: str, text: str) -> str:
    return hashlib.sha256("\x1f".join((company, field, text.strip())).encode()).hexdigest()


def review_of(company: str, field: str, text: str) -> dict[str, Any] | None:
    """The review of this exact wording, or None."""
    if not text.strip():
        return None
    found: dict[str, Any] | None = _store().get("default", KIND, _key(company, field, text))
    return found


def status_of(company: str, field: str, text: str) -> str:
    if not text.strip():
        return NONE
    return REVIEWED if review_of(company, field, text) else NEEDS_REVIEW


def mark_reviewed(company: str, field: str, text: str, reviewer: str) -> dict[str, Any]:
    """Release one text for external editions. Needs the reviewer's name."""
    if not reviewer.strip():
        raise ValueError("A review needs the reviewer's name")
    if not text.strip():
        raise ValueError("There is no text to review")
    record = {"company": company, "field": field, "reviewer": reviewer.strip(),
              "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    _store().put("default", KIND, _key(company, field, text), record)
    return record


def withdraw_review(company: str, field: str, text: str) -> None:
    _store().delete("default", KIND, _key(company, field, text))


__all__ = ["NEEDS_REVIEW", "NONE", "REVIEWED", "mark_reviewed", "review_of", "status_of", "withdraw_review"]
