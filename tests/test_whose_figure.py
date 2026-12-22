"""Whose figure is it? Comparable-programme evidence is context, and only the
company's own forward targets become draft covenants (methodology 2.3.0)."""

from __future__ import annotations

from impact_vision.impact.expected_impact import (
    _not_own_target,
    assess_expected_impact,
    read_outcomes,
    suggest_conditions,
)
from impact_vision.impact.text_sections import SectionLocator

DOC = """# Solution
The platform supplies weaned fingerlings, feed and field technicians to fish farms.

# Evidence to date (industry and comparable programmes, not results of this programme)
Jieda reported that more than 1,000 farming households had converted successfully to pellet feed by early 2023.
Production cost is 29% lower for pellet-fed fish than for live-bait fish (trade press, not verified).
Shexian county reported that its base will supply more than 2 million feed-trained fry in 2026.

## Technology milestones
By 2022 it had sold 15,000 t, with more than 1,000 farmers succeeding.

# Targets
By year 3 the programme targets 1,300 to 2,700 farm households served.
The programme targets lagging provinces such as Hubei.
"""


def test_section_locator_keeps_long_markdown_headings_and_nesting():
    loc = SectionLocator(DOC)
    assert loc.is_comparable("Jieda reported that more than 1,000 farming households had converted")
    assert loc.is_comparable("By 2022 it had sold 15,000 t")  # nested under the comparable heading
    assert not loc.is_comparable("The platform supplies weaned fingerlings")
    assert loc.in_targets("By year 3 the programme targets 1,300 to 2,700 farm households served.")


def test_comparable_reach_is_context_not_reach():
    inp = read_outcomes([], DOC, sector="aquaculture", full_text=DOC, company_name="PerchCo")
    assert inp.reach is None
    assert inp.context_reach and inp.context_reach[0].value == 1000
    assert inp.depth is not None and inp.depth.context  # an external effect size, labelled


def test_comparable_reach_kept_but_flagged_when_exclusion_is_off(monkeypatch):
    from impact_vision.impact import expected_impact as ei

    original = ei.params()
    patched = {**original, "comparable_evidence": {"exclude_from_reach": False, "exclude_from_targets": True}}
    monkeypatch.setattr(ei, "params", lambda: patched)
    block = assess_expected_impact([], DOC, sector="aquaculture", full_text=DOC, company_name="PerchCo")
    assert block["reach_from_context"] is True
    assert "comparable-evidence section" in block["outcomes"][0]["factors"][0]["why"]


def test_only_own_forward_quantified_targets_become_covenants():
    block = assess_expected_impact([], DOC, sector="aquaculture", full_text=DOC, company_name="PerchCo")
    reasons = {t["reason"] for t in block["targets_set_aside"]}
    assert reasons == {"comparable evidence"}  # Shexian and the 2022 milestone both sit under it
    covenants = [c["text"] for c in suggest_conditions(block) if c["source"] == "stated target"]
    assert covenants and all("2,700" in c for c in covenants)
    assert not any("Shexian" in c or "2022" in c or "lagging provinces" in c for c in covenants)


def test_past_facts_and_third_party_statements_are_not_targets():
    assert _not_own_target("By 2022 it had sold 15k t, with > 1,000 farmers succeeding.", comparable=False) == \
        "past fact"
    assert _not_own_target("Shexian county in Anhui reported that its base will supply 2 million fry in 2026.",
                           comparable=False) == "third party"
    assert _not_own_target("Jieda will double feed output to 50,000 t by 2028.", comparable=False,
                           company_name="PerchCo") == "third party"
    assert _not_own_target("PerchCo will train 500 farmers by 2028.", comparable=False,
                           company_name="PerchCo") == ""
    assert _not_own_target("By year 3 the programme targets 2,700 households.", comparable=False) == ""
    assert _not_own_target("We will reach 10,000 farmers by 2030.", comparable=False) == ""
