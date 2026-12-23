"""What an LP report leaves out, read from the report's own data.

A self-check, not verification: it can say that a source is missing, not that a
source is right. It looks only at the figures and texts in the view. There is no
parameter to waive a check, and any ``self_check``, ``complete`` or ``verified``
key a caller puts in the view is ignored; ``render_lp_report`` runs it again.
"""
from __future__ import annotations

from typing import Any

# In the order shown. Each has a string ``rpt_gap_<code>``.
CHECKS = ("no_result", "no_target", "not_comparable", "no_prior", "no_source", "no_explanation", "restated_no_reason",
          "no_stakeholders", "no_negatives", "no_lessons")


def self_check(view: dict[str, Any]) -> list[dict[str, Any]]:
    """``[{"code", "companies"}]`` for every check that found a gap."""
    found: dict[str, list[str]] = {code: [] for code in CHECKS}
    for c in view.get("companies") or []:
        name = str(c["company"])
        rows = c.get("comparisons") or []
        several = len(rows) > 1

        def add(code: str, row: dict[str, Any] | None = None) -> None:
            label = f"{name} ({row['outcome']})" if row and several else name
            if label not in found[code]:
                found[code].append(label)

        if not rows:
            add("no_result")
        for r in rows:
            exp, act = r.get("expected"), r.get("actual")
            if not act:
                add("no_result", r)
                continue
            if not exp:
                add("no_target", r)
            elif r.get("variance_pct") is None:
                add("not_comparable", r)
            if not r.get("prior"):
                add("no_prior", r)
            if not (str(act.get("source") or "").strip() or act.get("source_on_file") is True):
                add("no_source", r)
            # The external edition holds only whether a reason exists, not its wording.
            if any(x.get("reason_on_file") is False or ("reason" in x and not str(x["reason"] or "").strip())
                   for x in r.get("restated") or []):
                add("restated_no_reason", r)
        # A withheld explanation counts as missing: this reader doesn't get one.
        for v in c.get("variance") or []:
            if v.get("outside_range") and not str(v.get("company_explanation") or "").strip():
                add("no_explanation")
        negatives = c.get("negatives") or {}
        if not negatives.get("reported") and not negatives.get("material"):
            add("no_negatives")
        if not c.get("surveys"):
            add("no_stakeholders")
        if not c.get("lessons"):
            add("no_lessons")
    return [{"code": code, "companies": names} for code, names in found.items() if names]


__all__ = ["CHECKS", "self_check"]
