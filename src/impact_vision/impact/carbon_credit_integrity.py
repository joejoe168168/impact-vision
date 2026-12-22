"""ICVCM/VCMI & Paris Agreement Article 6.4 (PACM) carbon-credit integrity screen (as of 2026-12)."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

_ICVCM_URL = "https://icvcm.org/assessment-status/"
# Dates printed on the two ICVCM tables, both read on 2026-12-22.
_PROGRAMS_AS_OF = "2026-10-27"
_METHODOLOGIES_AS_OF = "2026-12-15"


def _program(label: str) -> dict[str, str]:
    return {"status": "eligible", "as_of": _PROGRAMS_AS_OF, "label": label, "source": _ICVCM_URL}


# All 13 programmes ICVCM lists as CCP-Eligible. Eligibility is only the first of
# two ticks: the methodology version must be CCP-Approved as well.
CCP_ELIGIBLE_PROGRAMS = {
    "verra_vcs": _program("Verra Verified Carbon Standard"),
    "gold_standard": _program("Gold Standard for the Global Goals"),
    "acr": _program("ACR (formerly American Carbon Registry)"),
    "car": _program("Climate Action Reserve"),
    "art_trees": _program("Architecture for REDD+ Transactions (ART TREES)"),
    "biocarbon_standard": _program("BioCarbon Standard"),
    "cercarbono": _program("Cercarbono"),
    "equitable_earth": _program("Equitable Earth (formerly ERS)"),
    "global_carbon_council": _program("Global Carbon Council"),
    "isometric": _program("Isometric"),
    "plan_vivo": _program("Plan Vivo Foundation"),
    "puro_earth": _program("Puro.earth"),
    "rainbow": _program("Rainbow (formerly Riverse)"),
}

# Crediting systems ICVCM does not list as CCP-Eligible. Article 6.4 units have
# their own UN rules, screened below; they cannot carry a CCP label.
NON_CCP_PROGRAMS = {
    "unfccc_pacm": {
        "status": "not_ccp_listed",
        "as_of": _PROGRAMS_AS_OF,
        "label": "UNFCCC Paris Agreement Crediting Mechanism (Article 6.4ERs)",
        "source": "https://unfccc.int/process-and-meetings/the-paris-agreement/article-64-mechanism",
    },
}

PROGRAM_ALIASES = {
    "verra": "verra_vcs",
    "vcs": "verra_vcs",
    "verra_vcs": "verra_vcs",
    "verra vcs": "verra_vcs",
    "verified carbon standard": "verra_vcs",
    "gold standard": "gold_standard",
    "gold_standard": "gold_standard",
    "gs": "gold_standard",
    "gs4gg": "gold_standard",
    "acr": "acr",
    "american carbon registry": "acr",
    "car": "car",
    "climate action reserve": "car",
    "art": "art_trees",
    "trees": "art_trees",
    "art_trees": "art_trees",
    "art trees": "art_trees",
    "biocarbon": "biocarbon_standard",
    "biocarbon standard": "biocarbon_standard",
    "biocarbon registry": "biocarbon_standard",
    "biocarbon_standard": "biocarbon_standard",
    "biocarbon_fund": "biocarbon_standard",  # this app's old id; the World Bank BioCarbon Fund is unrelated
    "cercarbono": "cercarbono",
    "equitable earth": "equitable_earth",
    "equitable_earth": "equitable_earth",
    "ers": "equitable_earth",
    "global carbon council": "global_carbon_council",
    "global_carbon_council": "global_carbon_council",
    "gcc": "global_carbon_council",
    "plan vivo": "plan_vivo",
    "plan vivo foundation": "plan_vivo",
    "plan_vivo": "plan_vivo",
    "rainbow": "rainbow",
    "riverse": "rainbow",
    "isometric": "isometric",
    "puro": "puro_earth",
    "puro.earth": "puro_earth",
    "puro_earth": "puro_earth",
    "pacm": "unfccc_pacm",
    "unfccc pacm": "unfccc_pacm",
    "unfccc_pacm": "unfccc_pacm",
    "article 6 4": "unfccc_pacm",
    "article_6_4": "unfccc_pacm",
    "6 4er": "unfccc_pacm",
    "6 4ers": "unfccc_pacm",
    "6.4er": "unfccc_pacm",
    "6.4ers": "unfccc_pacm",
}



def _approved(label: str, versions: tuple[str, ...], condition: str = "") -> dict[str, Any]:
    return {
        "status": "approved",
        "versions": versions,
        "condition": condition,
        "as_of": _METHODOLOGIES_AS_OF,
        "label": label,
        "source": _ICVCM_URL,
    }


def _undecided(label: str, reason: str) -> dict[str, str]:
    return {"status": "not_approved", "reason": reason, "as_of": _METHODOLOGIES_AS_OF, "label": label,
            "source": _ICVCM_URL}


# CCP approval attaches to a methodology *version*. Any version not named here is
# not approved. This is a subset of the ICVCM table; other IDs stay unconfirmed.
CCP_APPROVED_METHODOLOGIES: dict[str, dict[str, Any]] = {
    "vm0042": _approved("VM0042 Improved Agricultural Land Management", ("2.2",)),
    "vm0047": _approved("VM0047 Afforestation, Reforestation and Revegetation", ("1.0", "1.1")),
    "vm0048": _approved("VM0048 Reducing Emissions from Deforestation and Forest Degradation", ("1.0",)),
    "acr-ifm": _approved(
        "ACR Improved Forest Management on Non-Federal U.S. Forestlands", ("1.3", "2.0", "2.1"),
        "Non-Federal U.S. Forestlands methodology only; the Canadian and small-landowner methodologies are undecided",
    ),
    "art-trees": _approved(
        "ART TREES", ("2.0",), "non-HFLD crediting only; HFLD and removals crediting are under remedial action",
    ),
    "isometric-biochar": _approved("Isometric Biochar Production and Storage", ("1.0",)),
}

# Listed by name because they are often presented as CCP-approved.
CCP_NOT_APPROVED_METHODOLOGIES: dict[str, dict[str, str]] = {
    "vm0007": _undecided(
        "VM0007 REDD+ Methodology Framework", "not on the ICVCM list; Verra project REDD+ is approved under VM0048 v1.0",
    ),
    "gs-reforestation": _undecided("Gold Standard Afforestation/Reforestation", "v2.1 still under assessment"),
    "car-us-forest": _undecided("Climate Action Reserve U.S. Forest Protocol", "v5.1 still under assessment"),
    "puro-biochar": _undecided(
        "Puro.earth Biochar", "2022 edition v3.0 withdrawn; 2025 edition v2.0 still under assessment",
    ),
}

# Labels that cover several methodologies with different ICVCM outcomes.
CCP_AMBIGUOUS_METHODOLOGIES: dict[str, str] = {
    "gs-methane": (
        "name the methodology and version: Gold Standard landfill gas, manure biogas and rice "
        "methodologies are assessed one by one"
    ),
}

METHODOLOGY_ALIASES = {
    "vm-0042": "vm0042",
    "vm0042": "vm0042",
    "vm-0047": "vm0047",
    "vm0047": "vm0047",
    "vm-0048": "vm0048",
    "vm0048": "vm0048",
    "vm-0007": "vm0007",
    "vm0007": "vm0007",
    "gs-ar": "gs-reforestation",
    "gs-reforestation": "gs-reforestation",
    "gs-afforestation": "gs-reforestation",
    "gs-methane": "gs-methane",
    "acr ifm": "acr-ifm",
    "acr-ifm": "acr-ifm",
    "car forest": "car-us-forest",
    "car-us-forest": "car-us-forest",
    "art trees": "art-trees",
    "art-trees": "art-trees",
    "trees": "art-trees",
    "puro biochar": "puro-biochar",
    "puro-biochar": "puro-biochar",
    "isometric biochar": "isometric-biochar",
    "isometric-biochar": "isometric-biochar",
    "acm-0002": "acm0002",
    "acm0002": "acm0002",
    "ams-i.d": "ams-i.d",
    "ams-id": "ams-i.d",
    "ams i.d": "ams-i.d",
}

# Methodologies explicitly rejected by ICVCM for CCP labelling due to weak additionality
# (e.g. legacy CDM grid-connected renewable electricity generation).
CCP_REJECTED_METHODOLOGIES = {
    "acm0002": {
        "status": "rejected",
        "as_of": _METHODOLOGIES_AS_OF,
        "label": "ACM0002 Grid-connected electricity generation from renewable sources",
        "source": _ICVCM_URL,
    },
    "ams-i.d": {
        "status": "rejected",
        "as_of": _METHODOLOGIES_AS_OF,
        "label": "AMS-I.D Grid-connected renewable electricity generation (small-scale)",
        "source": _ICVCM_URL,
    },
}


def normalize_program(name: str) -> str:
    key = " ".join(str(name or "").strip().lower().replace("-", "_").replace(".", " ").split())
    key = key.replace(" ", "_") if key in PROGRAM_ALIASES else key
    compact = " ".join(str(name or "").strip().lower().replace("_", " ").replace("-", " ").split())
    return PROGRAM_ALIASES.get(compact, PROGRAM_ALIASES.get(key, key))


_VERSION = re.compile(r"[\s,_(-]*(?:\bv(?:er(?:sion)?)?\.?\s*(\d+(?:\.\d+)*)|(?<=\s)(\d+\.\d+))\)?\s*$", re.IGNORECASE)


def split_methodology_version(methodology_id: str) -> tuple[str, str]:
    """``"VM0042 v2.2"`` -> ``("VM0042", "2.2")``; no version -> ``(id, "")``."""
    raw = str(methodology_id or "").strip()
    match = _VERSION.search(raw)
    return (raw[: match.start()], match.group(1) or match.group(2)) if match else (raw, "")


def _version_key(version: str) -> str:
    """Compare ``v1``, ``1.0`` and ``Version 1.0`` as the same version."""
    number = re.sub(r"^\s*(?:version|ver|v)?\.?\s*", "", str(version or ""), flags=re.IGNORECASE).strip()
    return number + ".0" if number.isdigit() else number


def normalize_methodology(methodology_id: str) -> str:
    raw = split_methodology_version(methodology_id)[0].lower().rstrip(".")
    compact = raw.replace(" ", "-")
    return METHODOLOGY_ALIASES.get(raw, METHODOLOGY_ALIASES.get(compact, compact))


class CarbonCredit(BaseModel):
    program: str
    methodology_id: str
    methodology_version: str = Field(
        default="", description="Version used to issue the credit, e.g. '2.2'; may also be given in methodology_id"
    )
    trees_crediting: Literal["non_hfld", "hfld", "removals"] | None = Field(
        default=None, description="ART TREES only: crediting approach; only non-HFLD is CCP-approved"
    )
    vintage: int
    volume_tco2e: float = Field(gt=0)
    ccp_labelled: bool | None = None
    article_6_authorized: bool = False
    corresponding_adjustment: bool | None = None
    omge_2pct_cancelled: bool | None = None
    sop_5pct_adaptation_levy: bool | None = None
    host_country_loa: bool | None = None
    project_type: str = ""


CCPStatus = Literal["ccp_labelled", "ccp_eligible_program", "check_version", "not_eligible", "unknown"]
MethodologyStatus = Literal["approved", "check_version", "not_approved", "rejected", "unlisted"]


class MethodologyCheck(BaseModel):
    """What ICVCM decided about one credit's methodology and version."""

    methodology_id: str
    version: str = ""
    status: MethodologyStatus
    note: str = ""
    as_of: str = _METHODOLOGIES_AS_OF
    source: str = _ICVCM_URL


def check_methodology(credit: CarbonCredit) -> MethodologyCheck:
    """Look up a methodology *version*. A missing version is never an approval."""
    method = normalize_methodology(credit.methodology_id)
    version = _version_key(credit.methodology_version or split_methodology_version(credit.methodology_id)[1])

    def result(status: MethodologyStatus, note: str) -> MethodologyCheck:
        return MethodologyCheck(methodology_id=credit.methodology_id, version=version, status=status, note=note)

    if method in CCP_REJECTED_METHODOLOGIES:
        return result("rejected", "ICVCM: does not meet the Core Carbon Principles")
    if method in CCP_NOT_APPROVED_METHODOLOGIES:
        return result("not_approved", f"not CCP-approved: {CCP_NOT_APPROVED_METHODOLOGIES[method]['reason']}")
    if method in CCP_AMBIGUOUS_METHODOLOGIES:
        return result("check_version", f"check version: {CCP_AMBIGUOUS_METHODOLOGIES[method]}")
    entry = CCP_APPROVED_METHODOLOGIES.get(method)
    if entry is None:
        return result("unlisted", "not in this app's subset of the ICVCM table; look it up")
    approved = ", ".join(f"v{v}" for v in entry["versions"])
    if not version:
        return result("check_version", f"check version: only {approved} is CCP-approved and no version was given")
    if version not in entry["versions"]:
        return result("not_approved", f"v{version} is not CCP-approved (approved: {approved})")
    if method == "art-trees":
        if credit.trees_crediting is None:
            return result("check_version", "check version: only non-HFLD crediting is CCP-approved; state the approach")
        if credit.trees_crediting != "non_hfld":
            return result("not_approved", "HFLD and removals crediting are not CCP-approved (remedial action)")
    return result("approved", entry["condition"])


class CreditIntegrityResult(BaseModel):
    credit_score: int
    ccp_status: CCPStatus
    vcmi_claim_tier: Literal["compliant", "at_risk", "non_compliant"]
    flags: list[str] = Field(default_factory=list)
    methodology_checks: list[MethodologyCheck] = Field(default_factory=list)
    citations: list[str] = Field(
        default_factory=lambda: ["ICVCM Core Carbon Principles", "VCMI Claims Code"]
    )


def screen_credits(
    credits: list[CarbonCredit], claim_text: str | None = None
) -> CreditIntegrityResult:
    if not credits:
        return CreditIntegrityResult(
            credit_score=0,
            ccp_status="unknown",
            vcmi_claim_tier="non_compliant",
            flags=["no credits supplied"],
        )
    flags: list[str] = []
    scores: list[int] = []
    statuses: list[CCPStatus] = []
    checks: list[MethodologyCheck] = []
    citations = ["ICVCM Core Carbon Principles", "VCMI Claims Code"]
    saw_pacm = False
    for credit in credits:
        program = normalize_program(credit.program)
        program_known = program in CCP_ELIGIBLE_PROGRAMS
        check = check_methodology(credit)
        checks.append(check)
        method_rejected = check.status == "rejected"
        status: CCPStatus
        if method_rejected:
            status = "not_eligible"
            score = 25
            flags.append(
                f"ICVCM CCP-rejected methodology (additionality risk): {credit.methodology_id}"
            )
        elif program in NON_CCP_PROGRAMS:
            status = "not_eligible"
            score = 55
            flags.append(f"{credit.program} is not an ICVCM CCP-eligible programme; its units carry no CCP label")
        elif check.status == "check_version":
            # Holds even if the unit is said to be labelled: the claim cannot be
            # reconciled with the ICVCM table until the version is known.
            status = "check_version" if program_known else "unknown"
            score = 50 if program_known else 30
            flags.append(f"{credit.methodology_id}: {check.note}")
            if credit.ccp_labelled is not True:
                flags.append("the unit is not CCP-labelled")
        elif check.status == "not_approved":
            status = "ccp_eligible_program" if program_known and not credit.ccp_labelled else "unknown"
            score = 45 if program_known else 30
            flags.append(f"{credit.methodology_id}: {check.note}; the unit is not CCP-labelled on this basis")
            if credit.ccp_labelled:
                flags.append(f"claimed CCP label contradicts the ICVCM table for {credit.methodology_id}")
        elif credit.ccp_labelled is True:
            status = "ccp_labelled"
            score = 85
        elif program_known and check.status == "approved":
            # Eligible programme + approved methodology is not the same as a
            # CCP label on the issued unit.
            status = "ccp_eligible_program"
            score = 70
            flags.append(
                f"{credit.methodology_id} v{check.version} is CCP-approved but the unit is not CCP-labelled"
            )
        elif program_known:
            status = "ccp_eligible_program"
            score = 55
        else:
            status = "unknown"
            score = 30
        if check.status == "approved" and check.note:
            flags.append(f"{credit.methodology_id}: {check.note}")
        if program == "unfccc_pacm":
            saw_pacm = True
            if credit.omge_2pct_cancelled is False:
                flags.append(
                    "PACM 6.4ER missing mandatory 2% Overall Mitigation in Global Emissions (OMGE) cancellation"
                )
                score -= 15
            if credit.sop_5pct_adaptation_levy is False:
                flags.append(
                    "PACM 6.4ER missing mandatory 5% Share of Proceeds (SOP) adaptation levy"
                )
                score -= 10
            if (
                not method_rejected
                and credit.corresponding_adjustment is True
                and credit.omge_2pct_cancelled is not False
                and credit.sop_5pct_adaptation_levy is not False
            ):
                score = max(score, 85 if (credit.ccp_labelled or credit.host_country_loa) else 78)
            elif credit.corresponding_adjustment is not True and not credit.article_6_authorized:
                flags.append(
                    "PACM 6.4ER without host-country Corresponding Adjustment is a mitigation contribution unit (not eligible for offsetting claims without CA)"
                )
                score -= 10
        statuses.append(status)
        if credit.vintage < 2016:
            flags.append("pre-2016 vintage")
            score -= 20
        if credit.vintage > 2026:
            flags.append(f"future vintage {credit.vintage}")
            score -= 10
        if check.status == "unlisted" and program not in NON_CCP_PROGRAMS:
            flags.append(f"non-CCP or unconfirmed methodology: {credit.methodology_id}")
        if credit.article_6_authorized and credit.corresponding_adjustment is not True:
            flags.append("Article 6 authorization lacks confirmed corresponding adjustment")
        scores.append(max(0, score))
    if saw_pacm:
        citations.append("UNFCCC Paris Agreement Article 6.4 (PACM)")
    if claim_text:
        from impact_vision.impact.greenwashing import assess_greenwashing
        from impact_vision.impact.models import Company

        review = assess_greenwashing(
            Company(
                name="Carbon-credit claim",
                description=claim_text,
                impact_themes=["carbon credits"],
            ),
            [{"text": claim_text}],
        )
        flags.extend(f"greenwashing: {flag}" for flag in review.flags)
        if review.overall_score >= 40 or any(
            term in claim_text.lower()
            for term in ("carbon neutral", "climate positive", "zero impact", "fully offset")
        ):
            flags.append(
                "neutrality claim wording requires substantiation under the greenwashing review policy"
            )
    weighted = round(
        sum(score * credit.volume_tco2e for score, credit in zip(scores, credits, strict=True))
        / sum(c.volume_tco2e for c in credits)
    )
    if all(s == "ccp_labelled" for s in statuses):
        status = "ccp_labelled"
    elif all(s in {"ccp_labelled", "ccp_eligible_program"} for s in statuses):
        status = "ccp_eligible_program"
    elif all(s in {"ccp_labelled", "ccp_eligible_program", "check_version"} for s in statuses):
        status = "check_version"
    elif all(s == "not_eligible" for s in statuses):
        status = "not_eligible"
    else:
        status = "unknown"
    tier: Literal["compliant", "at_risk", "non_compliant"] = (
        "compliant"
        if weighted >= 75 and not any("neutrality" in f for f in flags)
        else "at_risk"
        if weighted >= 50
        else "non_compliant"
    )
    return CreditIntegrityResult(
        credit_score=weighted,
        ccp_status=status,
        vcmi_claim_tier=tier,
        flags=sorted(set(flags)),
        methodology_checks=checks,
        citations=citations,
    )


__all__ = [
    "CCP_AMBIGUOUS_METHODOLOGIES",
    "CCP_APPROVED_METHODOLOGIES",
    "CCP_ELIGIBLE_PROGRAMS",
    "CCP_NOT_APPROVED_METHODOLOGIES",
    "CCP_REJECTED_METHODOLOGIES",
    "METHODOLOGY_ALIASES",
    "NON_CCP_PROGRAMS",
    "PROGRAM_ALIASES",
    "CarbonCredit",
    "CreditIntegrityResult",
    "MethodologyCheck",
    "check_methodology",
    "normalize_methodology",
    "normalize_program",
    "screen_credits",
    "split_methodology_version",
]
