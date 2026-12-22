"""Does a figure look like a typing mistake? Asked before it is filed.

The checks only ask. They never change a value, and a figure that is right stays
right once somebody confirms it and says why. Thresholds are screening choices:

* about 1,000 times last year or the plan (500 to 2,000 times, either way):
  a thousands separator or a unit slip;
* more than 50% away from last year, when the difference is 10 or more;
* ten times the plan or a tenth of it. Missing a plan is normal and has its own
  question, so only an extreme distance is asked about;
* a share outside 0-100%, a fall of more than 100%, a negative count;
* the same non-zero figure of 10 or more as last year: possibly copied forward.
"""
from __future__ import annotations

import math
from typing import Any, Literal

Kind = Literal["amount", "share", "change"]
LARGE_CHANGE = 0.5
SMALL_DIFFERENCE = 10
PLAN_FACTOR = 10
SCALE_LOW, SCALE_HIGH = 500, 2000


def _show(value: float) -> str:
    return f"{value:,.6g}" if abs(value) < 1 else f"{value:,.2f}".rstrip("0").rstrip(".")


def _times(value: float, reference: float) -> float:
    """How many times apart two figures are, in either direction; 0 when a ratio means nothing."""
    if value == 0 or reference == 0 or (value < 0) != (reference < 0):
        return 0.0
    ratio = abs(value / reference)
    return max(ratio, 1 / ratio)


def check_figure(value: float, *, previous: float | None = None, previous_period: str = "",
                 plan: float | None = None, kind: Kind = "amount", lang: str = "en") -> list[dict[str, Any]]:
    """Questions to ask about one figure: ``[{"code", "text"}]``, empty when it looks ordinary.

    ``kind``: an ``amount`` (count, tonnes, money), a ``share`` (0-100%) or a
    percentage ``change``.
    """
    from impact_vision.impact.report_templates.design.strings import translator

    t = translator(lang)
    out: list[dict[str, Any]] = []

    def ask(code: str, **args: str) -> None:
        out.append({"code": code, "text": t(f"rpt_chk_{code}", value=_show(value), **args)})

    if not math.isfinite(value):
        raise ValueError("The figure must be a finite number")
    if kind == "share" and not 0 <= value <= 100:
        ask("share")
    elif kind == "change" and value < -100:
        ask("fall")
    elif kind == "amount" and value < 0:
        ask("negative")
    scale = False
    for reference, name in ((previous, "last"), (plan, "plan")):
        if reference is None or scale:
            continue
        times = _times(value, reference)
        against = {"reference": _show(reference), "period": previous_period}
        if kind == "amount" and SCALE_LOW <= times <= SCALE_HIGH:
            ask(f"scale_{name}", **against)
            scale = True
        elif kind != "amount" and 50 <= times <= 200 and min(abs(value), abs(reference)) < 1:
            ask("fraction", **against)
            scale = True
        elif name == "plan":
            if kind == "amount" and times >= PLAN_FACTOR:
                ask("plan", **against)
        elif value == reference:
            if abs(value) >= SMALL_DIFFERENCE:
                ask("same", **against)
        elif kind == "amount" and abs(value - reference) >= SMALL_DIFFERENCE \
                and abs(value - reference) > LARGE_CHANGE * abs(reference):
            ask("large", **against)
        elif kind != "amount" and abs(value - reference) > LARGE_CHANGE * 100:
            ask("large", **against)
    return out


__all__ = ["check_figure"]
