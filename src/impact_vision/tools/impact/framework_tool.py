"""Tool: Multi-framework ESG/sustainability standards assessment.

Unified tool for SASB, GRI, TCFD/IFRS S2, SFDR PAI, EDCI, and UNPRI frameworks.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from impact_vision.tools.impact.common import normalize_metric_map
from impact_vision.tools.base import BaseTool, ToolExecutionContext, ToolResult



def _gri_status_lines(std, indent: str = "    ") -> list[str]:  # noqa: ANN001
    """Successor / upcoming notes from data/frameworks/updates.yaml (R6)."""
    out = []
    if std.effective_date:
        out.append(f"{indent}In force from {std.effective_date}. Source: {std.source_url}")
    for code, by in std.superseded_disclosures.items():
        out.append(f"{indent}{code} replaced by {by}")
    for note in std.upcoming:
        out.append(f"{indent}Upcoming: {note}")
    return out

class FrameworkInput(BaseModel):
    framework: Literal[
        "sasb",
        "gri",
        "tcfd",
        "sfdr_pai",
        "sfdr2",
        "sfdr_v2",
        "edci",
        "unpri",
        "toc",
        "issb_s1",
        "issb_s2",
        "esrs",
        "vsme",
        "hk_taxonomy",
        "eu_taxonomy",
        "sbti",
        "sbti_finz",
        "hkex_esg",
        "hkfrs_s1",
        "hkfrs_s2",
        "hk_pack",
        "iso_53001",
        "b_corp_v2",
        "impact_frontiers",
        "uk_sdr_impact",
        "issa_5000",
        "asean_taxonomy",
        "tnfd",
        "issb_nature",
        "pcaf",
        "icma_impact",
        "giin_compass",
        "two_x",
        "tisfd",
        "sbtn",
        "just_transition",
        "opim",
        "cdp",
        "all",
    ] = Field(
        description=("Which framework to query. 'all' runs a quick scan across all frameworks.")
    )
    action: Literal["list", "match", "assess", "classify", "migrate"] = Field(
        description=(
            "'list': Show the framework's standards/indicators. "
            "'match': Match a company to relevant topics (SASB/GRI). "
            "'assess': Assess coverage against a framework given company data."
            " 'classify'/'migrate': SFDR v2 proposal classification and migration."
        )
    )
    sector: str = Field(default="", description="Company sector/industry")
    description: str = Field(default="", description="Company description")
    themes: list[str] = Field(default_factory=list, description="Impact themes")
    reported_metrics: dict[str, str] = Field(
        default_factory=dict,
        description="IRIS+ metric ID -> value (used for cross-reference matching)",
    )
    document_text: str = Field(
        default="",
        description="Text content from a document to analyze against the framework",
    )
    category: str = Field(
        default="",
        description="Filter by category within a framework (e.g., 'environment', 'social', 'economic')",
    )
    sfdr2_inputs: dict = Field(
        default_factory=dict,
        description=(
            "Structured inputs for framework='sfdr2' assess (SFDR2Input fields: "
            "current_article, pct_strategy_aligned, has_transition_plan, "
            "invests_in_controversial_weapons, fund_in_ramp_up, position=council|parliament|"
            "commission, impact_objective_predefined, has_impact_theory, toc_validation, "
            "evidence_provenance, ...)"
        ),
    )
    structured_inputs: dict = Field(default_factory=dict)


# One table for every "which frameworks are there?" surface (this tool's
# framework='all' listing and `impact-vision framework list`): key, name, detail.
FRAMEWORK_CATALOG: tuple[tuple[str, str, str], ...] = (
    ("sasb", "SASB Industry-Specific Materiality", "industry-aware topics"),
    ("gri", "GRI Universal + Topic Standards", "30+ standards, 120+ disclosures"),
    ("tcfd", "TCFD / IFRS S2 Climate Disclosure", "4 pillars, 11 disclosures"),
    ("sfdr_pai", "SFDR PAI Indicators", "14 mandatory EU indicators"),
    ("sfdr2", "SFDR 2.0 category preview", "Sustainable / Transition / ESG Basics; proposed law"),
    ("sfdr_v2", "SFDR 2.0 holdings-based eligibility check", "classify / migrate; proposed law"),
    ("edci", "EDCI PE/VC Metrics", "2026 KPI fields incl. non-core"),
    ("unpri", "UN PRI Self-Assessment", "6 principles, 27 actions"),
    ("toc", "Theory of Change", "RS Group Blended Value + GIIN ToC Checklist"),
    ("issb_s1", "IFRS S1 General Sustainability Disclosure", "4 pillars, 12 disclosures"),
    ("issb_s2", "IFRS S2 Climate-related Disclosures", "4 pillars, 13 disclosures, subsumes TCFD"),
    ("esrs", "EU CSRD/ESRS Double Materiality", "12 standards"),
    ("vsme", "EFRAG Voluntary SME Standard", "Basic B1-B11 + Comprehensive C1-C9"),
    ("hk_taxonomy", "Hong Kong Taxonomy for Sustainable Finance", "eligibility / alignment screen"),
    ("eu_taxonomy", "EU Taxonomy alignment (Reg. 2020/852)", "turnover / CapEx / OpEx; (EU) 2026/73 simplification"),
    ("sbti", "SBTi corporate target screen", "Local V1 data checks only; V2 is not evaluated"),
    ("sbti_finz", "SBTi FINZ reference (PE & Impact Funds)", "Local structured-input checklist; not SBTi validation"),
    ("hkex_esg", "HKEX ESG Reporting Code (Appendix C2)", "Part B, Part C A1-A3 / B1-B8 KPIs, Part D climate"),
    ("hkfrs_s1", "HKFRS S1 gap check", "= IFRS S1; English or Traditional Chinese reports"),
    ("hkfrs_s2", "HKFRS S2 climate gap check", "= IFRS S2; English or Traditional Chinese reports"),
    ("hk_pack", "Hong Kong Unified Sustainability Pack", "HKEX C2 + HKFRS S1/S2 + HKMA Taxonomy + HKSSA 5000"),
    ("iso_53001", "ISO/UNDP 53001:2026 & UNDP SDG Impact Standards", "certifiable SDG MSS Clauses 4-10 + 4 UNDP pillars"),
    ("b_corp_v2", "B Lab Standards V2 (New B Corp Certification)", "Foundation + 7 mandatory non-compensatory Impact Topics"),
    ("impact_frontiers", "Impact Frontiers Impact Performance Reporting Norms (IPRN)", "V1 reference and five local disclosure groups; not conformance"),
    ("uk_sdr_impact", "UK FCA SDR Sustainability Impact Label & BlueMark Fund ID", "70% threshold, ToC, naming rule, 4-pillar rating"),
    ("issa_5000", "IAASB ISSA 5000 / HKSSA 5000 Assurance Readiness", "effective 2026-12-15; limited & reasonable assurance"),
    ("asean_taxonomy", "ASEAN Taxonomy v3 & Singapore-Asia Taxonomy (SAT)", "Green / Amber / Red + MAS TRACTION Transition Credits"),
    ("tnfd", "TNFD v1.0 LEAP & ISSB Nature Exposure Draft", "14 disclosures, 4 LEAP steps, GBF Target 15 & FPIC"),
    ("issb_nature", "ISSB Practice Statement 1 Nature-Related Disclosures (ED)", "Oct 2026 BEES Exposure Draft + TNFD LEAP"),
    ("pcaf", "PCAF Part A attribution screen", "Class-specific estimates for selected positions; not full conformance"),
    ("icma_impact", "ICMA Harmonised Impact Reporting & GSS+ / SLBP", "Use-of-Proceeds, Green Enabling & Sustainability-Linked Debt"),
    ("giin_compass", "GIIN COMPASS reference", "Local scale, pace and efficiency proxies, not official calculations"),
    ("two_x", "2X Criteria gender-lens investing standard", "2X Global 2024"),
    ("tisfd", "TISFD Inequality & Social-related Financial Disclosures", "beta, 4 pillars"),
    ("sbtn", "Science Based Targets Network nature readiness", "beta, five steps"),
    ("just_transition", "Just Transition assessment", "19 metrics"),
    ("opim", "Operating Principles for Impact Management", "9 principles"),
    ("cdp", "CDP climate / water / forest questionnaire readiness", "ESG toolbox backed"),
)


class FrameworkTool(BaseTool):
    name = "framework_assess"
    description = (
        "Multi-framework ESG and sustainability standards tool. Supports:\n"
        "- **SASB**: Match company to industry-specific materiality topics across all SASB industries\n"
        "- **GRI**: Browse Universal + Topic Standards (200/300/400 series), match to relevant topics\n"
        "- **TCFD / IFRS S2**: Assess climate disclosure across 4 pillars (Governance, Strategy, Risk, Metrics)\n"
        "- **SFDR PAI**: Check coverage of 14 mandatory EU Principal Adverse Impact indicators\n"
        "- **sfdr2**: SFDR 2.0 category preview (Sustainable / Transition / ESG Basics; "
        "70% threshold + exclusion screen + Art 8/9 migration map; PROPOSED LAW, ~2029)\n"
        "- **EDCI**: Assess 2026 private-markets KPI fields, including non-core fields\n"
        "- **UNPRI**: Self-assess alignment with the 6 Principles for Responsible Investment\n"
        "- **ToC**: Theory of Change assessment using RS Group's Blended Value principles "
        "and GIIN IRIS+ ToC Checklist\n"
        "- **ISSB S1**: IFRS S1 General Sustainability Disclosure readiness (4 pillars, 12 disclosures)\n"
        "- **ESRS**: EU CSRD/ESRS double materiality screening (12 standards)\n"
        "- **HK Taxonomy**: Hong Kong Taxonomy eligibility candidates + alignment % "
        "(structured_inputs.activities)\n"
        "- **eu_taxonomy**: EU Taxonomy alignment % from structured_inputs.activities; cites the "
        "(EU) 2026/73 simplification (10% materiality threshold)\n"
        "- **sbti**: Corporate near-term and net-zero V1 numeric screen; no V2 validation or fallback.\n"
        "- **sbti_finz**: FI Net-Zero local evidence checklist for PE/VC and impact funds, not validation.\n"
        "- **hkex_esg**: HKEX ESG Reporting Code (Listing Rules Appendix C2) gap check on document_text — "
        "Part B mandatory, Part C A1-A3 / B1-B8 KPIs (comply or explain), Part D climate "
        "(structured_inputs.issuer = largecap | main_board | gem; structured_inputs.lang = en | zh-HK)\n"
        "- **hkfrs_s1**: HKFRS S1 (= IFRS S1) gap check on document_text, English or Traditional Chinese\n"
        "- **hkfrs_s2**: HKFRS S2 (= IFRS S2) climate gap check on document_text, English or Traditional Chinese\n"
        "- **hk_pack**: Unified Hong Kong assessment (HKEX Appendix C2 + HKFRS S1 + HKFRS S2 + HKMA Taxonomy)\n"
        "- **iso_53001**: ISO/UNDP 53001:2026 certifiable SDG Management System (Clauses 4-10 + 4 UNDP pillars)\n"
        "- **b_corp_v2**: B Lab Standards V2 screen (Foundation Requirements + 7 mandatory Impact Topics)\n"
        "- **impact_frontiers**: IPRN V1 reference; five local disclosure groups, not official section scores\n"
        "- **uk_sdr_impact**: UK FCA SDR 'Sustainability Impact' label + BlueMark Fund ID 4-pillar rating\n"
        "- **issa_5000**: IAASB ISSA 5000 / HKSSA 5000 sustainability assurance readiness (effective 2026-12-15)\n"
        "- **asean_taxonomy**: ASEAN Taxonomy v3 & MAS Singapore-Asia Taxonomy (Green/Amber/Red) + TRACTION Transition Credits\n"
        "- **tnfd** / **issb_nature**: TNFD v1.0 LEAP + ISSB Oct 2026 Nature Exposure Draft (14 disclosures, FPIC, GBF Target 15)\n"
        "- **pcaf**: Selected Part A exposure estimates with explicit class-specific inputs. No inferred holdings.\n"
        "- **icma_impact**: ICMA Harmonised Framework for Impact Reporting, Green Enabling Projects & SLBP/SLLP\n"
        "- **giin_compass**: GIIN COMPASS reference and local proxies, not official calculations\n"
        "- **VSME**: EFRAG Voluntary SME Standard coverage (Basic B1-B11 + Comprehensive C1-C9); "
        "post-Omnibus-I default reporting set for investee SMEs out of CSRD scope "
        "(use category='basic' or 'comprehensive')\n"
        "- **two_x**: 2X Criteria gender-lens screen (Entrepreneurship/Leadership/Employment/"
        "Supply Chain/Products/Portfolio + mandatory governance & GBVH minimum requirements)\n"
        "- **tisfd**: TISFD (beta) Inequality & Social-related Financial Disclosures readiness "
        "(4 pillars; pay/labour/freedom-of-association/community/inequality; ISSB/GRI/ESRS crosswalk)\n"
        "- **CDP**: CDP climate/water/forest questionnaire readiness (evidence checklist + assess)\n"
        "- **all**: Quick scan across all frameworks\n\n"
        "Actions: 'list' (browse), 'match' (find relevant topics), 'assess' (coverage analysis)"
    )
    input_model = FrameworkInput

    def is_read_only(self, arguments: BaseModel) -> bool:
        return True

    async def execute(self, arguments: BaseModel, context: ToolExecutionContext) -> ToolResult:
        args = (
            arguments
            if isinstance(arguments, FrameworkInput)
            else FrameworkInput.model_validate(arguments)
        )

        if args.reported_metrics:
            normalized, _ = normalize_metric_map(args.reported_metrics)
            args = args.model_copy(update={"reported_metrics": normalized})

        if args.framework == "all" and args.action == "assess":
            return self._assess_all(args)

        handlers = {
            "sasb": self._handle_sasb,
            "gri": self._handle_gri,
            "tcfd": self._handle_tcfd,
            "sfdr_pai": self._handle_sfdr,
            "sfdr2": self._handle_sfdr2,
            "sfdr_v2": self._handle_sfdr_v2,
            "edci": self._handle_edci,
            "unpri": self._handle_unpri,
            "toc": self._handle_toc,
            "issb_s1": self._handle_issb_s1,
            "issb_s2": self._handle_issb_s2,
            "esrs": self._handle_esrs,
            "vsme": self._handle_vsme,
            "hk_taxonomy": self._handle_hk_taxonomy,
            "eu_taxonomy": self._handle_eu_taxonomy,
            "sbti": self._handle_sbti,
            "sbti_finz": self._handle_sbti_finz,
            "hkex_esg": self._handle_hkex_esg,
            "hkfrs_s1": self._handle_hkfrs_s1,
            "hkfrs_s2": self._handle_hkfrs_s2,
            "hk_pack": self._handle_hk_pack,
            "iso_53001": self._handle_iso_53001,
            "b_corp_v2": self._handle_b_corp_v2,
            "impact_frontiers": self._handle_impact_frontiers,
            "uk_sdr_impact": self._handle_uk_sdr_impact,
            "issa_5000": self._handle_issa_5000,
            "asean_taxonomy": self._handle_asean_taxonomy,
            "tnfd": self._handle_tnfd_nature,
            "issb_nature": self._handle_tnfd_nature,
            "pcaf": self._handle_pcaf,
            "icma_impact": self._handle_icma_impact,
            "giin_compass": self._handle_giin_compass,
            "two_x": self._handle_two_x,
            "tisfd": self._handle_tisfd,
            "sbtn": self._handle_sbtn,
            "just_transition": self._handle_just_transition,
            "opim": self._handle_opim,
            "cdp": self._handle_cdp,
            "all": self._handle_all_list,
        }

        handler = handlers.get(args.framework)
        if not handler:
            return ToolResult(output=f"Unknown framework: {args.framework}", is_error=True)

        return handler(args)

    def _handle_sasb(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.sasb import get_sasb_industries, match_sasb_industry

        if args.action == "list":
            industries = get_sasb_industries()
            lines = [f"SASB Standards ({len(industries)} industries):\n"]
            for std in industries:
                lines.append(f"  [{std.sics_code}] {std.industry} ({std.sector})")
                lines.append(f"    Topics: {', '.join(t.name for t in std.topics[:4])}")
                if len(std.topics) > 4:
                    lines.append(f"    ... and {len(std.topics) - 4} more")
            return ToolResult(output="\n".join(lines))

        if args.action == "match":
            matches = match_sasb_industry(args.sector, args.description, args.themes)
            if not matches:
                return ToolResult(
                    output="No SASB industry matches found. Provide more sector/description detail."
                )
            lines = ["SASB Industry Matches:\n"]
            for std, score in matches:
                lines.append(f"  [{std.sics_code}] {std.industry} (score: {score})")
                lines.append(f"    Sector: {std.sector}")
                lines.append(f"    Material topics ({len(std.topics)}):")
                for t in std.topics:
                    iris = f" (IRIS+: {', '.join(t.iris_cross_refs)})" if t.iris_cross_refs else ""
                    lines.append(f"      - {t.name} [{t.dimension}]{iris}")
                    if t.description:
                        lines.append(f"        {t.description}")
                lines.append("")
            return ToolResult(output="\n".join(lines))

        if args.action == "assess":
            return self._handle_sasb(FrameworkInput(**{**args.model_dump(), "action": "match"}))

        return ToolResult(output=f"SASB does not support action: {args.action}", is_error=True)

    def _handle_gri(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.gri import get_gri_standards, match_gri_topics

        if args.action == "list":
            series = args.category or None
            standards = get_gri_standards(series)
            lines = [f"GRI Standards ({len(standards)} standards):\n"]
            current_series = ""
            for std in standards:
                if std.series != current_series:
                    current_series = std.series
                    lines.append(f"\n--- {current_series.upper()} ---")
                lines.append(f"  {std.code}: {std.name}")
                lines.extend(_gri_status_lines(std))
                lines.append(f"    Disclosures: {len(std.disclosures)}")
                if std.disclosures:
                    for d in std.disclosures[:3]:
                        iris = (
                            f" (IRIS+: {', '.join(d.iris_cross_refs)})" if d.iris_cross_refs else ""
                        )
                        lines.append(f"      {d.code}: {d.name}{iris}")
                    if len(std.disclosures) > 3:
                        lines.append(f"      ... and {len(std.disclosures) - 3} more")
            return ToolResult(output="\n".join(lines))

        if args.action in ("match", "assess"):
            matches = match_gri_topics(args.sector, args.description, args.themes)
            universals = get_gri_standards("universal")

            lines = ["GRI Topic Matching:\n"]
            lines.append("UNIVERSAL STANDARDS (always applicable):")
            for u in universals:
                lines.append(f"  {u.code}: {u.name} ({len(u.disclosures)} disclosures)")

            if matches:
                lines.append(f"\nMATERIAL TOPIC STANDARDS ({len(matches)} matched):")
                for std, score in matches:
                    lines.append(f"\n  {std.code}: {std.name} (relevance: {score})")
                    lines.extend(_gri_status_lines(std, indent="    "))
                    for d in std.disclosures[:5]:
                        iris = (
                            f" -> IRIS+: {', '.join(d.iris_cross_refs)}"
                            if d.iris_cross_refs
                            else ""
                        )
                        lines.append(f"    {d.code}: {d.name}{iris}")
            else:
                lines.append(
                    "\nNo material topics matched. Provide more sector/description detail."
                )

            lines.extend(self._gri_index_sections(args, matches))
            return ToolResult(output="\n".join(lines))

        return ToolResult(output=f"GRI does not support action: {args.action}", is_error=True)

    @staticmethod
    def _gri_index_sections(args: FrameworkInput, matches: list) -> list[str]:
        """Disclosure-level quick reference + sector topics from the ohESG GRI index."""
        from impact_vision.impact.toolbox import get_toolbox_tool, search_source_index

        lines: list[str] = []
        try:
            spec = get_toolbox_tool("gri")
        except KeyError:
            return lines
        by_code = {
            record.record_id.rsplit(":", 1)[-1]: record
            for record in spec.source_index
            if record.record_type == "disclosure"
        }
        detail_lines: list[str] = []
        for std, _score in matches[:5]:
            for d in std.disclosures[:5]:
                record = by_code.get(d.code)
                if record and record.summary:
                    detail_lines.append(f"  {d.code} {record.title}: {record.summary}")
        if detail_lines:
            lines.append("\nDISCLOSURE QUICK REFERENCE (ohESG GRI index):")
            lines.extend(detail_lines[:12])

        query = " ".join([args.sector, args.description, *args.themes]).strip()
        if query:
            # The ohESG sector-topic index is bilingual but mostly Chinese, so
            # route English sector terms to the GRI sector standard explicitly.
            sector_routes = {
                "11": ("oil", "gas", "petroleum", "upstream", "midstream"),
                "12": ("coal",),
                "13": (
                    "agriculture",
                    "farming",
                    "aquaculture",
                    "fishing",
                    "fishery",
                    "crop",
                    "livestock",
                ),
                "14": ("mining", "mine", "minerals", "smelter", "quarry"),
            }
            lowered = query.lower()
            matched_series = [
                series
                for series, terms in sector_routes.items()
                if any(t in lowered for t in terms)
            ]
            topics = search_source_index("gri", query, record_types=("topic",), limit=6)
            if not topics and matched_series:
                topics = [
                    record
                    for record in spec.source_index
                    if record.record_type == "topic"
                    and record.record_id.rsplit(":", 1)[-1].split(".")[0] in matched_series
                ][:8]
            if topics:
                sector_names = {
                    "11": "Oil & Gas",
                    "12": "Coal",
                    "13": "Agriculture/Aquaculture/Fishing",
                    "14": "Mining",
                }
                label = (
                    ", ".join(sector_names[s] for s in matched_series)
                    if matched_series
                    else "matched"
                )
                lines.append(f"\nGRI SECTOR TOPICS (ohESG index — {label}):")
                for record in topics:
                    summary = f" — {record.summary}" if record.summary else ""
                    lines.append(f"  {record.record_id.rsplit(':', 1)[-1]} {record.title}{summary}")
                    if record.url:
                        lines.append(f"    {record.url}")
        return lines

    def _handle_tcfd(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.tcfd import assess_tcfd_alignment, get_tcfd_framework

        if args.action == "list":
            fw = get_tcfd_framework()
            lines = ["TCFD / IFRS S2 Climate Disclosure Framework:\n"]
            for pillar in fw.pillars:
                lines.append(f"\n  {pillar.name}")
                lines.append(f"    {pillar.description}")
                for disc in pillar.disclosures:
                    lines.append(f"    [{disc.code}] {disc.name}")
                    if disc.data_requirements:
                        lines.append(f"      Data needed: {', '.join(disc.data_requirements[:3])}")
            return ToolResult(output="\n".join(lines))

        if args.action in ("match", "assess"):
            result = assess_tcfd_alignment(
                args.description, args.reported_metrics, args.document_text
            )
            lines = [f"TCFD / IFRS S2 Assessment (Overall: {result['overall_coverage']}%)\n"]
            for pillar in result["pillars"]:
                bar = _bar(pillar["coverage_pct"])
                lines.append(f"  {pillar['name']}: {pillar['coverage_pct']}% {bar}")
                if pillar["addressed"]:
                    for a in pillar["addressed"]:
                        lines.append(f"    [OK] {a['code']}: {a['name']}")
                if pillar["gaps"]:
                    for g in pillar["gaps"]:
                        lines.append(f"    [GAP] {g['code']}: {g['name']}")
                        if g.get("data_requirements"):
                            lines.append(f"      Need: {', '.join(g['data_requirements'][:3])}")
            return ToolResult(output="\n".join(lines), metadata=result)

        return ToolResult(output=f"TCFD does not support action: {args.action}", is_error=True)

    def _handle_sfdr(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.sfdr_pai import (
            assess_sfdr_compliance,
            get_pai_indicators,
        )

        if args.action == "list":
            indicators = get_pai_indicators()
            lines = [f"SFDR Principal Adverse Impact Indicators ({len(indicators)} mandatory):\n"]
            current_cat = ""
            for ind in indicators:
                if ind.category != current_cat:
                    current_cat = ind.category
                    lines.append(f"\n--- {current_cat.upper()} ---")
                iris = f" (IRIS+: {', '.join(ind.iris_cross_refs)})" if ind.iris_cross_refs else ""
                lines.append(f"  PAI {ind.number}: {ind.name}{iris}")
                lines.append(f"    Metric: {ind.metric}")
                lines.append(f"    Data: {', '.join(ind.data_points[:3])}")
            return ToolResult(output="\n".join(lines))

        if args.action in ("match", "assess"):
            result = assess_sfdr_compliance(
                args.reported_metrics, args.description, args.document_text
            )
            lines = [
                f"SFDR PAI Coverage Screen ({result['coverage_pct']}% | {result['addressed']}/{result['total']} reportable)\n"
            ]
            for ind in result["indicators"]:
                status = {
                    "available": "[DATA]",
                    "proxy": "[PROXY]",
                    "not_applicable": "[N/A]",
                    "mentioned": "[MENTION]",
                    "missing": "[GAP]",
                }.get(ind.get("status", "missing"), "[GAP]")
                lines.append(f"  {status} PAI {ind['number']}: {ind['name']} ({ind['category']})")
                if ind["evidence"]:
                    lines.append(f"    Evidence: {', '.join(ind['evidence'][:3])}")
                if ind["data_points_needed"]:
                    lines.append(f"    Need: {', '.join(ind['data_points_needed'][:3])}")
            return ToolResult(output="\n".join(lines), metadata=result)

        return ToolResult(output=f"SFDR does not support action: {args.action}", is_error=True)

    def _handle_sfdr2(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.sfdr_pai import (
            SFDR2_CATEGORY_DESCRIPTIONS,
            SFDR2_STATUS_NOTE,
            SFDR2Input,
            classify_sfdr2_category,
        )

        if args.action == "list":
            lines = ["SFDR 2.0 Product Categories (PROPOSED LAW)", "=" * 50, ""]
            for key, desc in SFDR2_CATEGORY_DESCRIPTIONS.items():
                lines.append(f"  {key}: {desc}")
            lines += ["", f"Status: {SFDR2_STATUS_NOTE}"]
            return ToolResult(output="\n".join(lines))

        if args.action in ("match", "assess"):
            try:
                sfdr2_input = SFDR2Input.model_validate(
                    {
                        "description": args.description,
                        "document_text": args.document_text,
                        **args.sfdr2_inputs,
                    }
                )
            except Exception as e:  # noqa: BLE001
                return ToolResult(output=f"Invalid sfdr2_inputs: {e}", is_error=True)
            result = classify_sfdr2_category(sfdr2_input)
            payload = result.model_dump(mode="json")
            lines = [
                "SFDR 2.0 CATEGORY PREVIEW (proposed law)",
                "=" * 50,
                f"Candidate category: {result.category}",
                f"  {result.description}",
            ]
            if result.threshold_met is not None:
                lines.append(
                    f"70% strategy-alignment threshold: {'met' if result.threshold_met else 'NOT met'}"
                )
            for item in result.rationale:
                lines.append(f"  - {item}")
            if result.exclusion_flags:
                lines.append("Mandatory-exclusion flags:")
                lines += [f"  ! {flag}" for flag in result.exclusion_flags]
            if result.caveats:
                lines.append("Caveats:")
                lines += [f"  - {c}" for c in result.caveats]
            if result.migration_note:
                lines.append(f"Migration: {result.migration_note}")
            check = result.impact_check
            if check and check.uses_impact_language:
                verdict = "supported" if check.eligible else "NOT supported"
                lines.append(f"'Impact' wording: {verdict}")
                lines += [f"  ! {f}" for f in check.failures]
                lines += [f"  - {e}" for e in check.evidence]
            lines += ["", f"Modelled text: {result.position_label}", f"Status: {result.status}"]
            return ToolResult(output="\n".join(lines), metadata=payload)

        return ToolResult(output=f"sfdr2 does not support action: {args.action}", is_error=True)

    def _handle_sfdr_v2(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.sfdr_recast import (
            MANDATORY_EXCLUSIONS,
            PortfolioHolding,
            SFDR_V2_CATEGORY_LABELS,
            SFDRv2Category,
            classify_sfdr_v2,
            migrate_from_v1,
            sfdr2_facts,
        )

        if args.action == "list":
            payload = {
                "categories": [item.value for item in SFDRv2Category],
                "category_labels": SFDR_V2_CATEGORY_LABELS,
                "threshold": 0.70,
                "mandatory_exclusions": {
                    category.value: sorted(flags)
                    for category, flags in MANDATORY_EXCLUSIONS.items()
                },
                "legal_status": "provisional agreement, not in force",
                "text": sfdr2_facts()["source"],
                "as_of": str(sfdr2_facts()["as_of"]),
            }
            return ToolResult(output=str(payload), metadata=payload)

        try:
            holdings = [
                PortfolioHolding.model_validate(item)
                for item in args.structured_inputs.get("holdings", [])
            ]
            if args.action in {"classify", "assess", "match"}:
                category = SFDRv2Category(
                    args.structured_inputs.get("target_category", "uncategorised")
                )
                result = classify_sfdr_v2(
                    holdings,
                    category,
                    float(args.structured_inputs.get("threshold", 0.70)),
                )
                payload = result.model_dump(mode="json")
            elif args.action == "migrate":
                payload = migrate_from_v1(str(args.structured_inputs.get("article", "")), holdings)
                result = payload.get("result")
                if isinstance(result, BaseModel):
                    payload["result"] = result.model_dump(mode="json")
            else:
                return ToolResult(
                    output=f"sfdr_v2 does not support action: {args.action}",
                    is_error=True,
                )
        except (TypeError, ValueError) as exc:
            return ToolResult(output=f"Invalid sfdr_v2 inputs: {exc}", is_error=True)
        return ToolResult(output=str(payload), metadata=payload)

    def _handle_edci(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.edci import (
            assess_edci_2027_readiness,
            assess_edci_coverage,
            get_edci_metrics,
        )

        if args.category.strip().casefold() in {"2027", "2027-preview"}:
            if args.action == "list":
                preview = [m for m in get_edci_metrics(include_2027_preview=True) if m.reporting_cycle == "2027"]
                return ToolResult(output="EDCI 2027 partial readiness—not a submission\n" + "\n".join(
                    f"{m.id}: {m.name} — {m.description}" for m in preview
                ), metadata={"reporting_cycle": "2027-preview", "fields": [m.model_dump() for m in preview]})
            if args.action in ("match", "assess"):
                preview_result = assess_edci_2027_readiness(
                    description=args.description, document_text=args.document_text, reported_data=args.reported_metrics,
                )
                return ToolResult(
                    output="EDCI 2027 partial readiness—not a submission\n"
                           f"Optional AI use: {preview_result['ai_policy_response_status']}\n"
                           f"Local attribution evidence: {preview_result['pcaf_attribution_status']}\n"
                           f"{preview_result['ilpa_2027_refresh_note']}",
                    metadata=preview_result,
                )

        if args.action == "list":
            cat = args.category or None
            metrics = get_edci_metrics(cat)
            lines = [f"EDCI 2026 Private-Markets KPI Map ({len(metrics)} fields):\n"]
            current_cat = ""
            for m in metrics:
                if m.category != current_cat:
                    current_cat = m.category
                    lines.append(f"\n--- {current_cat.upper()} ---")
                iris = f" (IRIS+: {', '.join(m.iris_cross_refs)})" if m.iris_cross_refs else ""
                gri = f" (GRI: {', '.join(m.gri_cross_refs)})" if m.gri_cross_refs else ""
                requirement = "core" if m.required else "non-core"
                lines.append(f"  {m.id}: {m.name} [{m.unit}; {requirement}]{iris}{gri}")
                lines.append(f"    {m.description}")
            return ToolResult(output="\n".join(lines))

        if args.action in ("match", "assess"):
            result = assess_edci_coverage(
                args.reported_metrics, args.description, args.document_text
            )
            lines = [
                f"EDCI Coverage Screen ({result['coverage_pct']}% | {result['addressed']}/{result['total']})",
                f"Core coverage: {result['required_coverage_pct']}% ({result['required_addressed']}/{result['required_total']})",
                "",
            ]
            for cat_name, cat_data in result["by_category"].items():
                lines.append(
                    f"  {cat_name.upper()}: {cat_data['coverage_pct']}% ({cat_data['addressed']}/{cat_data['total']})"
                )
            lines.append("")
            for m in result["metrics"]:
                status = {
                    "available": "[DATA]",
                    "proxy": "[PROXY]",
                    "heuristic": "[MENTION]",
                    "missing": "[GAP]",
                }.get(m.get("evidence_status", "missing"), "[GAP]")
                lines.append(f"  {status} {m['id']}: {m['name']}")
                if m["evidence"]:
                    lines.append(f"    Evidence: {', '.join(m['evidence'][:3])}")
                xrefs = m.get("cross_references", {})
                refs = []
                if xrefs.get("iris"):
                    refs.append(f"IRIS+: {', '.join(xrefs['iris'])}")
                if xrefs.get("gri"):
                    refs.append(f"GRI: {', '.join(xrefs['gri'])}")
                if xrefs.get("sfdr_pai"):
                    refs.append(f"SFDR PAI: {', '.join(str(x) for x in xrefs['sfdr_pai'])}")
                if refs:
                    lines.append(f"    Cross-refs: {' | '.join(refs)}")
            return ToolResult(output="\n".join(lines), metadata=result)

        return ToolResult(output=f"EDCI does not support action: {args.action}", is_error=True)

    def _handle_unpri(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.unpri import assess_unpri_alignment, get_unpri_principles

        if args.action == "list":
            principles = get_unpri_principles()
            lines = ["UN Principles for Responsible Investment (6 Principles):\n"]
            for p in principles:
                lines.append(f"\n  Principle {p.number}: {p.name}")
                lines.append(f"    {p.full_text}")
                lines.append(f"    Actions ({len(p.actions)}):")
                for a in p.actions:
                    lines.append(f"      {a.id}: {a.description}")
            return ToolResult(output="\n".join(lines))

        if args.action in ("match", "assess"):
            result = assess_unpri_alignment(args.description, args.themes, args.document_text)
            lines = [
                f"UNPRI Alignment ({result['overall_coverage']}% | {result['addressed_actions']}/{result['total_actions']})\n"
            ]
            for p in result["principles"]:
                bar = _bar(p["coverage_pct"])
                lines.append(f"  P{p['number']}: {p['name']}")
                lines.append(f"    Coverage: {p['coverage_pct']}% {bar}")
                if p["addressed_actions"]:
                    lines.append(f"    Addressed: {', '.join(p['addressed_actions'])}")
                if p["gap_actions"]:
                    lines.append("    Gaps:")
                    for g in p["gap_actions"][:3]:
                        lines.append(f"      {g['id']}: {g['question']}")
                lines.append("")
            return ToolResult(output="\n".join(lines), metadata=result)

        return ToolResult(output=f"UNPRI does not support action: {args.action}", is_error=True)

    def _handle_toc(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.theory_of_change import (
            assess_toc_alignment,
            assess_toc_completeness,
            get_giin_toc_checklist,
            get_rs_group_principles,
        )

        if args.action == "list":
            principles = get_rs_group_principles()
            checklist = get_giin_toc_checklist()
            lines = [
                "THEORY OF CHANGE FRAMEWORKS",
                "=" * 50,
                "",
                "RS GROUP BLENDED VALUE PRINCIPLES:",
                "-" * 40,
            ]
            for p in principles:
                lines.append(f"\n  {p.name}")
                lines.append(f"    {p.description[:200]}")
                lines.append(f"    Assessment: {p.assessment_question}")

            lines.append(f"\n\nGIIN IRIS+ THEORY OF CHANGE CHECKLIST ({len(checklist)} steps):")
            lines.append("-" * 40)
            for step in checklist:
                lines.append(f"  Step {step['step']}: {step['name']}")
                lines.append(f"    {step['question']}")

            return ToolResult(output="\n".join(lines))

        if args.action in ("match", "assess"):
            text = f"{args.description} {args.document_text}"
            if not text.strip():
                return ToolResult(
                    output="Provide description or document_text for ToC assessment", is_error=True
                )

            toc_result = assess_toc_alignment(args.description, args.document_text)
            completeness = assess_toc_completeness(document_text=text)

            lines = [
                "THEORY OF CHANGE ASSESSMENT",
                "=" * 50,
                "",
                f"RS Group Principles Alignment: {toc_result['coverage_pct']}% ({toc_result['addressed']}/{toc_result['total_principles']})",
                "-" * 40,
            ]
            for p in toc_result["principles"]:
                status = "[OK]" if p["addressed"] else "[GAP]"
                lines.append(f"  {status} {p['name']}")
                if p["evidence"]:
                    lines.append(f"    Evidence: {', '.join(p['evidence'][:3])}")
                if not p["addressed"]:
                    lines.append(f"    Ask: {p['question']}")

            lines.append(
                f"\nGIIN ToC Checklist: {completeness['coverage_pct']}% ({completeness['addressed']}/8)"
            )
            lines.append("-" * 40)
            for step in completeness["steps"]:
                status = "[OK]" if step["addressed"] else "[GAP]"
                lines.append(f"  {status} Step {step['step']}: {step['name']}")
                if not step["addressed"]:
                    lines.append(f"    Guidance: {step['guidance']}")

            if toc_result["recommendations"]:
                lines.append(f"\nRECOMMENDATIONS ({len(toc_result['recommendations'])}):")
                for r in toc_result["recommendations"][:5]:
                    lines.append(f"  - {r}")

            return ToolResult(
                output="\n".join(lines),
                metadata={
                    "rs_group": toc_result,
                    "giin_checklist": completeness,
                },
            )

        return ToolResult(output=f"ToC does not support action: {args.action}", is_error=True)

    def _handle_issb_s1(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.issb_ifrs_s1 import (
            get_ifrs_s1_framework,
            assess_ifrs_s1_readiness,
        )

        if args.action == "list":
            fw = get_ifrs_s1_framework()
            lines = [
                f"IFRS S1 — General Sustainability Disclosure ({sum(len(p.disclosures) for p in fw.pillars)} disclosures)\n"
            ]
            for pillar in fw.pillars:
                lines.append(f"\n{pillar.name} ({len(pillar.disclosures)} disclosures)")
                lines.append(f"  {pillar.description}")
                for d in pillar.disclosures:
                    lines.append(f"    [{d.code}] {d.name}")
                    if d.guidance:
                        lines.append(f"      {d.guidance[:150]}")
            return ToolResult(output="\n".join(lines))

        if args.action in ("match", "assess"):
            text = f"{args.description} {args.document_text}"
            if not text.strip():
                return ToolResult(
                    output="Provide description or document_text for ISSB S1 assessment",
                    is_error=True,
                )

            result = assess_ifrs_s1_readiness(
                description=text,
                reported_metrics=args.reported_metrics,
                targets_set=any(
                    w in text.lower() for w in ("target", "targets", "goal", "baseline")
                ),
            )

            lines = [
                "IFRS S1 READINESS SCREEN",
                "=" * 50,
                f"Overall Readiness: {result['overall_readiness']}%",
                f"Readiness Level: {result['readiness_level']}",
                "",
            ]
            for pillar_name, info in result["pillar_scores"].items():
                status_icon = "[OK]" if info["score"] >= 50 else "[GAP]"
                lines.append(
                    f"  {status_icon} {pillar_name.replace('_', ' ').title()}: {info['score']}%"
                )

            if result["recommendations"]:
                lines.append(f"\nRecommendations ({len(result['recommendations'])}):")
                for r in result["recommendations"]:
                    lines.append(f"  - {r}")

            return ToolResult(output="\n".join(lines), metadata=result)

        return ToolResult(output=f"ISSB S1 does not support action: {args.action}", is_error=True)

    def _handle_issb_s2(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.issb_ifrs_s2 import (
            get_ifrs_s2_framework,
            assess_ifrs_s2_readiness,
        )

        if args.action == "list":
            fw = get_ifrs_s2_framework()
            lines = [
                f"IFRS S2 — Climate-related Disclosures ({sum(len(p.disclosures) for p in fw.pillars)} disclosures)\n"
            ]
            for pillar in fw.pillars:
                lines.append(f"\n{pillar.name} ({len(pillar.disclosures)} disclosures)")
                lines.append(f"  {pillar.description}")
                for d in pillar.disclosures:
                    tcfd_tag = f" [TCFD: {d.tcfd_equivalent}]" if d.tcfd_equivalent else ""
                    lines.append(f"    [{d.code}] {d.name}{tcfd_tag}")
                    if d.guidance:
                        lines.append(f"      {d.guidance[:150]}")
            return ToolResult(output="\n".join(lines))

        if args.action in ("match", "assess"):
            text = f"{args.description} {args.document_text}"
            if not text.strip():
                return ToolResult(
                    output="Provide description or document_text for ISSB S2 assessment",
                    is_error=True,
                )

            result = assess_ifrs_s2_readiness(
                description=text,
                reported_metrics=args.reported_metrics,
                has_scenario_analysis="scenario" in text.lower(),
                has_transition_plan="transition plan" in text.lower(),
                targets_set=any(
                    w in text.lower()
                    for w in ("target", "targets", "science-based", "science based")
                ),
            )

            lines = [
                "IFRS S2 CLIMATE DISCLOSURE READINESS SCREEN",
                "=" * 50,
                f"Overall Readiness: {result['overall_readiness']}%",
                f"Readiness Level: {result['readiness_level']}",
                f"Note: {result.get('tcfd_equivalence', '')}",
                "",
            ]
            for ps in result["pillar_scores"]:
                pct = ps["score"]
                icon = "[OK]" if pct >= 50 else "[GAP]"
                lines.append(f"  {icon} {ps['pillar']}: {pct}%")

            if result["recommendations"]:
                lines.append(f"\nRecommendations ({len(result['recommendations'])}):")
                for r in result["recommendations"]:
                    lines.append(f"  - {r}")

            return ToolResult(output="\n".join(lines), metadata=result)

        return ToolResult(output=f"ISSB S2 does not support action: {args.action}", is_error=True)

    def _handle_esrs(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.esrs import (
            assess_double_materiality,
            get_esrs_standards,
            get_total_data_points,
        )

        regime = args.structured_inputs.get("regime", "esrs_2023")
        if regime not in ("esrs_2023", "esrs_simplified_2026"):
            return ToolResult(output=f"Unsupported ESRS regime: {regime}", is_error=True)
        if args.action == "list" and regime == "esrs_simplified_2026":
            from impact_vision.impact.frameworks.esrs import (
                load_simplified_datapoints,
                simplified_esrs_metadata,
            )

            meta = simplified_esrs_metadata()
            lines = [meta["legal_instrument"], meta["source_note"]]
            lines += [
                f"  [{row.datapoint_id}] {row.name}" for row in load_simplified_datapoints()
                if row.catalogue_basis == "revised_reference"
            ]
            lines.append(f"Source: {meta['source_url']}")
            return ToolResult(output="\n".join(lines), metadata=meta)

        if args.action == "list":
            standards = get_esrs_standards()
            total = get_total_data_points()
            lines = [
                f"EU CSRD / ESRS Set 1 ({len(standards)} standards, {total} disclosures)\n"
            ]
            current_pillar = ""
            for s in standards:
                if s.pillar != current_pillar:
                    current_pillar = s.pillar
                    lines.append(f"\n--- {current_pillar.upper()} ---")
                lines.append(f"  {s.code}: {s.name} ({len(s.disclosures)} disclosures)")
                lines.append(f"    {s.description[:120]}")
                for d in s.disclosures[:3]:
                    xref = ""
                    if d.iris_cross_refs:
                        xref += f" (IRIS+: {', '.join(d.iris_cross_refs)})"
                    if d.gri_cross_refs:
                        xref += f" (GRI: {', '.join(d.gri_cross_refs)})"
                    lines.append(f"    [{d.code}] {d.name}{xref}")
                if len(s.disclosures) > 3:
                    lines.append(f"    ... and {len(s.disclosures) - 3} more")
            return ToolResult(output="\n".join(lines))

        if args.action in ("match", "assess"):
            result = assess_double_materiality(
                description=args.description,
                document_text=args.document_text,
                sector=args.sector,
                reported_metrics=args.reported_metrics,
                regime=regime,
            )
            coverage = result["overall_coverage_pct"]
            lines = [
                "EU CSRD / ESRS DOUBLE MATERIALITY SCREEN",
                "=" * 50,
                f"Potential material topics: {result['material_topics']}/{result['total_topics']}",
                f"Potential double-material topics: {result['double_material_topics']}",
                result["summary"] if coverage is None else (
                    f"Set 1 checklist signals: {coverage}% "
                    f"({result['disclosures_addressed']}/{result['total_disclosures']})"
                ),
                "",
            ]
            for t in result["topics"]:
                flags = []
                if t["impact_material"]:
                    flags.append("IMPACT")
                if t["financial_material"]:
                    flags.append("FINANCIAL")
                mat_tag = f" [{' + '.join(flags)}]" if flags else ""
                icon = "[OK]" if flags else "[--]"
                lines.append(f"  {icon} {t['topic_code']}: {t['topic_name']}{mat_tag}")
                if t["coverage_pct"] is not None:
                    lines.append(
                        f"    Disclosures: {t['disclosures_addressed']}/{t['disclosures_total']} ({t['coverage_pct']}%)"
                    )
                if t["impact_evidence"]:
                    lines.append(f"    Impact evidence: {', '.join(t['impact_evidence'][:4])}")
                if t["financial_evidence"]:
                    lines.append(
                        f"    Financial evidence: {', '.join(t['financial_evidence'][:3])}"
                    )
                if t["gaps"]:
                    lines.append(f"    Top gaps: {'; '.join(t['gaps'][:2])}")
            return ToolResult(output="\n".join(lines), metadata=result)

        return ToolResult(output=f"ESRS does not support action: {args.action}", is_error=True)

    def _handle_hk_taxonomy(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.hk_taxonomy import (
            hk_taxonomy_metadata,
            list_hk_activities,
            screen_hk_taxonomy,
        )

        meta = hk_taxonomy_metadata()
        phases = "; ".join(
            f"Phase {ph['phase']} ({ph['status']}, {ph['published']})" for ph in meta.get("phases") or []
        )
        if args.action == "list":
            lines = ["Hong Kong Taxonomy for Sustainable Finance (HKMA)", phases, ""]
            current = ""
            for act in list_hk_activities(args.sector if args.sector else ""):
                if act.sector != current:
                    current = act.sector
                    lines.append(f"--- {current} ---")
                lines.append(f"  [{act.activity_id}] {act.name} (phase {act.phase})")
            return ToolResult(output="\n".join(lines), metadata=meta)

        if args.action in ("match", "assess"):
            result = screen_hk_taxonomy(
                args.description or "Company",
                text=f"{args.description} {args.document_text}",
                activities=list(args.structured_inputs.get("activities") or []) or None,
                minimum_safeguards_corporate=args.structured_inputs.get("minimum_safeguards_corporate"),
            )
            lines = ["HONG KONG TAXONOMY SCREEN", "=" * 50, phases, ""]
            if result.candidates:
                lines.append("Eligibility candidates:")
                for c in result.candidates:
                    lines.append(f"  - [{c.activity_id}] {c.name} ({', '.join(c.matched_keywords)})")
            if result.alignment:
                a = result.alignment
                lines.append(
                    f"Aligned: revenue {a.revenue_aligned_pct}% · capex {a.capex_aligned_pct}% · "
                    f"opex {a.opex_aligned_pct}%"
                )
                lines += [f"  ! {f}" for f in a.findings]
            lines += ["", "Next steps:"] + [f"  - {n}" for n in result.next_steps]
            lines.append(f"Source: {result.source_url} (as of {result.as_of})")
            return ToolResult(output="\n".join(lines), metadata=result.model_dump(mode="json"))

        return ToolResult(output=f"hk_taxonomy does not support action: {args.action}", is_error=True)

    def _handle_eu_taxonomy(self, args: FrameworkInput) -> ToolResult:
        """EU Taxonomy (R7): delegated acts and the (EU) 2026/73 simplification from updates.yaml."""
        from typing import get_args

        from impact_vision.impact.frameworks import pack_updates
        from impact_vision.impact.frameworks.eu_taxonomy import (
            NACE_OBJECTIVE_HINTS,
            EconomicActivity,
            EnvObjective,
            assess_taxonomy_alignment,
        )

        tax = pack_updates.load_updates()["eu_taxonomy"]
        simple = tax["simplification"]
        acts = pack_updates.taxonomy_references()
        if args.action == "list":
            lines = ["EU TAXONOMY (Regulation (EU) 2020/852)", "", "Environmental objectives:"]
            lines += [f"  - {o}" for o in get_args(EnvObjective)]
            lines += ["", "Delegated acts recorded (data/frameworks/updates.yaml):"] + [f"  - {a}" for a in acts]
            lines += ["", f"Simplification ({tax['delegated_acts'][0]['id']}):",
                      f"  - {simple['materiality_rule']}", f"  - {simple['opex_rule']}",
                      f"  - {simple['templates']}", f"  - {simple['dnsh']}",
                      "", "NACE hints used when an activity has no objective (rough, not Annex I):"]
            lines += [f"  {code}: {obj}" for code, obj in NACE_OBJECTIVE_HINTS.items()]
            return ToolResult(output="\n".join(lines), metadata={"delegated_acts": tax["delegated_acts"],
                                                                 "simplification": simple})
        if args.action in ("match", "assess"):
            raw = list(args.structured_inputs.get("activities") or [])
            if not raw:
                return ToolResult(
                    output=("eu_taxonomy assess needs structured_inputs.activities: a list of {name, nace_code, "
                            "revenue_share_pct, capex_share_pct, opex_share_pct, eligible, "
                            "substantial_contribution, dnsh_pass, minimum_safeguards}"),
                    is_error=True)
            try:
                activities = [EconomicActivity(**a) for a in raw]
            except Exception as exc:  # noqa: BLE001 - pydantic validation message for the agent
                return ToolResult(output=f"Invalid activity: {exc}", is_error=True)
            result = assess_taxonomy_alignment(
                args.description or "Company", activities,
                minimum_safeguards_corporate=args.structured_inputs.get("minimum_safeguards_corporate"),
            )
            lines = ["EU TAXONOMY ALIGNMENT SCREEN (caller-supplied evidence)", "=" * 50,
                     f"Turnover: eligible {result.revenue_eligible_pct:.1f}% · aligned {result.revenue_aligned_pct:.1f}%",
                     f"CapEx:    eligible {result.capex_eligible_pct:.1f}% · aligned {result.capex_aligned_pct:.1f}%",
                     f"OpEx:     eligible {result.opex_eligible_pct:.1f}% · aligned {result.opex_aligned_pct:.1f}%"]
            lines += [""] + [f"  ! {f}" for f in result.findings]
            lines += ["", "References:"] + [f"  - {r}" for r in result.references]
            return ToolResult(output="\n".join(lines), metadata=result.model_dump(mode="json"))
        return ToolResult(output=f"eu_taxonomy does not support action: {args.action}", is_error=True)

    def _handle_sbti(self, args: FrameworkInput) -> ToolResult:
        """SBTi (R6): which standard versions are accepted today; V1 thresholds, said so."""
        from impact_vision.impact.frameworks import pack_updates
        from impact_vision.impact.frameworks.sbti import SBTiClaim, check_sbti_alignment

        if args.action == "list":
            lines = ["SBTi STANDARDS (data/frameworks/updates.yaml)"]
            for row in pack_updates.load_updates()["sbti"]["standards"]:
                window = " · ".join(x for x in (f"usable from {row['usable_from']}" if row.get("usable_from") else "",
                                                f"usable until {row['usable_until']}" if row.get("usable_until") else "")
                                    if x)
                lines.append(f"  - {row['title']} [{row['verified']}]" + (f" ({window})" if window else ""))
            accepted = [r["title"] for r in pack_updates.sbti_standard_in_force()]
            th = pack_updates.sbti_thresholds()
            lines += ["", f"Accepted for new submissions today: {', '.join(accepted) or 'none recorded'}",
                      f"Supported local subset: {th.get('version')}. {th.get('note', '')}".strip()]
            return ToolResult(output="\n".join(lines), metadata={"thresholds": th, "accepted": accepted})
        if args.action in ("match", "assess"):
            data = {"company_name": args.description or "Company", **args.structured_inputs}
            try:
                result = check_sbti_alignment(SBTiClaim(**data))
            except Exception as exc:  # noqa: BLE001 - pydantic validation message for the agent
                return ToolResult(output=f"Invalid SBTi claim: {exc}", is_error=True)
            lines = ["SBTi TARGET CHECK", "=" * 50, result.scope_note, f"Local screen: {result.overall_alignment}",
                     f"Thresholds: {result.thresholds_version} · accepted today: "
                     f"{', '.join(result.standards_accepted) or 'none recorded'}"]
            lines += [""] + [f"  - {f}" for f in result.findings]
            lines += ["", "Recommendations:"] + [f"  - {r}" for r in result.recommendations]
            lines += ["", "References:"] + [f"  - {r}" for r in result.references]
            return ToolResult(output="\n".join(lines), metadata=result.model_dump(mode="json"))
        return ToolResult(output=f"sbti does not support action: {args.action}", is_error=True)

    def _handle_vsme(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.vsme import assess_vsme, get_vsme_disclosures

        module = (args.category or "comprehensive").strip().lower()
        if module not in {"basic", "comprehensive"}:
            module = "comprehensive"

        if args.action == "list":
            disclosures = get_vsme_disclosures(None if module == "comprehensive" else "basic")
            lines = [
                f"EFRAG Voluntary SME Standard (VSME) — {module.title()} module "
                f"({len(disclosures)} disclosures)\n",
                "Delegated Reg (EU) 2026/1560 (in force 2026-09-24). Default reporting set for "
                "investee SMEs out of CSRD scope and the value-chain cap for partners with "
                "up to 1,000 employees.\n",
            ]
            current = ""
            for d in disclosures:
                tag = f"{d.module}/{d.pillar}"
                if tag != current:
                    current = tag
                    lines.append(f"\n--- {d.module.upper()} · {d.pillar.upper()} ---")
                xref = f" (ESRS: {', '.join(d.esrs_cross_refs)})" if d.esrs_cross_refs else ""
                lines.append(f"  [{d.code}] {d.name}{xref}")
                if d.description:
                    lines.append(f"    {d.description[:120]}")
            return ToolResult(output="\n".join(lines))

        if args.action in ("match", "assess"):
            result = assess_vsme(
                description=args.description,
                document_text=args.document_text,
                sector=args.sector,
                reported_metrics=args.reported_metrics,
                module=module,
            )
            lines = [
                f"EFRAG VSME COVERAGE SCREEN — {result.module.title()} module",
                "=" * 50,
                f"Overall coverage: {result.overall_coverage_pct}% "
                f"({result.basic_addressed + result.comprehensive_addressed}/"
                f"{result.basic_total + result.comprehensive_total})",
                f"Basic: {result.basic_addressed}/{result.basic_total}"
                + (
                    f"  |  Comprehensive: {result.comprehensive_addressed}/{result.comprehensive_total}"
                    if result.comprehensive_total
                    else ""
                ),
                "",
            ]
            for d in result.disclosures:
                icon = "[OK]" if d.addressed else "[GAP]"
                ev = f"  evidence: {', '.join(d.evidence[:3])}" if d.evidence else ""
                lines.append(f"  {icon} {d.code}: {d.name}{ev}")
            if result.gaps:
                lines.append("")
                lines.append(f"Top gaps: {'; '.join(result.gaps[:5])}")
            return ToolResult(output="\n".join(lines), metadata=result.model_dump())

        return ToolResult(output=f"VSME does not support action: {args.action}", is_error=True)

    def _handle_two_x(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.two_x import screen_2x_from_text

        if args.action == "list":
            lines = [
                "2X Criteria (2X Global, 2024) — gender-lens investing standard\n",
                "Dimensions (a company needs two, or one plus a commitment to a second; see the 2X guide):",
                "  1. Entrepreneurship    - women ownership ≥51% OR woman-founded",
                "  2. Leadership          - women in senior mgmt / board ≥30%",
                "  3. Employment          - women workforce ≥30% (sector-specific) + quality indicator",
                "  4. Supply Chain        - women-owned supplier spend / commitments",
                "  5. Products & Services - product disproportionately benefits women",
                "  6. Portfolio (FIs)     - share of portfolio that is 2X-aligned",
                "",
                "Minimum requirements (MANDATORY to qualify):",
                "  - Governance accountability for gender commitments",
                "  - Prevention of gender-based violence & harassment (GBVH)",
                "",
                "Provide structured numbers via reported_metrics (e.g. women_ownership_pct, "
                "women_senior_management_pct, women_board_pct, women_workforce_pct, "
                "women_owned_supplier_pct, portfolio_2x_aligned_pct).",
            ]
            return ToolResult(output="\n".join(lines))

        if args.action in ("match", "assess"):
            result = screen_2x_from_text(
                description=args.description,
                document_text=args.document_text,
                reported_metrics=args.reported_metrics,
            )
            lines = [
                "2X CRITERIA SCREEN (gender-lens investing)",
                "=" * 50,
                result.summary,
                "",
            ]
            for d in result.dimensions:
                icon = "[OK]" if d.met else "[--]"
                lines.append(f"  {icon} {d.dimension}: {d.rationale}")
            lines.append("")
            mr = "[OK]" if result.minimum_requirements_met else "[GAP]"
            lines.append(f"  {mr} Minimum requirements (governance + GBVH)")
            for gap in result.minimum_requirement_gaps:
                lines.append(f"      - {gap}")
            if result.recommendations:
                lines.append("")
                lines.append("Recommendations:")
                for r in result.recommendations:
                    lines.append(f"  - {r}")
            return ToolResult(output="\n".join(lines), metadata=result.model_dump())

        return ToolResult(output=f"2X does not support action: {args.action}", is_error=True)

    def _handle_tisfd(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.tisfd import (
            FRAMEWORK_STATUS,
            assess_tisfd_readiness,
            get_tisfd_disclosures,
        )

        if args.action == "list":
            pillar = args.category or None
            disclosures = get_tisfd_disclosures(pillar)
            lines = [
                f"TISFD — Inequality & Social-related Financial Disclosures [{FRAMEWORK_STATUS}]",
                f"({len(disclosures)} beta recommended disclosures across 4 pillars)\n",
            ]
            current = ""
            for d in disclosures:
                if d.pillar != current:
                    current = d.pillar
                    lines.append(f"\n--- {current.replace('_', ' ').upper()} ---")
                xref = ""
                if d.gri_cross_refs:
                    xref += f" (GRI: {', '.join(d.gri_cross_refs)})"
                if d.esrs_cross_refs:
                    xref += f" (ESRS: {', '.join(d.esrs_cross_refs)})"
                lines.append(f"  [{d.code}] {d.title}{xref}")
                lines.append(f"    {d.description}")
            return ToolResult(output="\n".join(lines))

        if args.action in ("match", "assess"):
            result = assess_tisfd_readiness(
                description=args.description,
                document_text=args.document_text,
                reported_metrics=args.reported_metrics,
            )
            lines = [
                "TISFD READINESS SCREEN (beta)",
                "=" * 50,
                f"Status: {result.status}",
                f"Overall readiness: {result.overall_readiness_pct}% — {result.readiness_level}",
                "",
            ]
            for ps in result.pillar_scores:
                icon = "[OK]" if ps.coverage_pct >= 50 else "[GAP]"
                lines.append(
                    f"  {icon} {ps.pillar.replace('_', ' ').title()}: {ps.coverage_pct}% ({ps.addressed}/{ps.total})"
                )
            if result.recommendations:
                lines.append("")
                lines.append("Recommendations:")
                for r in result.recommendations:
                    lines.append(f"  - {r}")
            lines.append("")
            lines.append(f"NOTE: {result.beta_notice}")
            return ToolResult(output="\n".join(lines), metadata=result.model_dump())

        return ToolResult(output=f"TISFD does not support action: {args.action}", is_error=True)

    def _handle_sbtn(self, args: FrameworkInput) -> ToolResult:
        import json
        from impact_vision.impact.frameworks.sbtn import nature_target_ranges, sbtn_readiness
        from impact_vision.impact.models import Company

        if args.action == "list":
            return ToolResult(
                output="SBTN five steps: Assess, Prioritise, Measure, Act, Track (v2 methods beta)."
            )
        company = Company(
            name=args.structured_inputs.get("company_name", "Company"),
            description=args.description,
            sector=args.sector,
            geography=args.structured_inputs.get("geography", ""),
        )
        payload = sbtn_readiness(company, args.structured_inputs.get("answers", {}))
        if args.structured_inputs.get("pressure"):
            payload["target_range"] = nature_target_ranges(
                args.structured_inputs["pressure"], args.sector
            )
        return ToolResult(output=json.dumps(payload, default=str), metadata=payload)

    def _handle_just_transition(self, args: FrameworkInput) -> ToolResult:
        import json
        from impact_vision.impact.just_transition import JT_METRICS, assess_just_transition
        from impact_vision.impact.models import Company, MetricRecord

        if args.action == "list":
            return ToolResult(output=json.dumps(JT_METRICS), metadata={"metrics": JT_METRICS})
        company = Company(
            name=args.structured_inputs.get("company_name", "Company"),
            description=args.description,
            sector=args.sector,
            geography=args.structured_inputs.get("geography", ""),
        )
        records = [
            MetricRecord.model_validate(row) for row in args.structured_inputs.get("records", [])
        ]
        payload = assess_just_transition(
            company,
            records,
            args.structured_inputs.get("transition_plan"),
            wages=args.structured_inputs.get("wages"),
            wage_geography=args.structured_inputs.get("wage_geography")
            or args.structured_inputs.get("geography"),
        )
        return ToolResult(output=json.dumps(payload, default=str), metadata=payload)

    def _handle_opim(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.ifc_opim import assess_opim_alignment, get_opim_framework

        if args.action == "list":
            principles = get_opim_framework().principles
            lines = ["Operating Principles for Impact Management (9 Principles)\n"]
            for p in principles:
                lines.append(f"  P{p.id}: {p.name}")
                lines.append(f"    {p.description[:120]}")
                if p.verification_requirements:
                    lines.append(f"    Verification: {'; '.join(p.verification_requirements[:2])}")
            return ToolResult(output="\n".join(lines))

        if args.action in ("match", "assess"):
            text = f"{args.description} {args.document_text}".lower()
            result = assess_opim_alignment(
                has_impact_thesis=bool(args.description.strip()) or "impact thesis" in text,
                has_theory_of_change="theory of change" in text or "toc" in text,
                has_impact_policy="impact policy" in text or "esg policy" in text,
                has_external_audit="external audit" in text or "independent verification" in text,
                metrics_count=len(args.reported_metrics),
                sdg_count=text.count("sdg"),
                has_exclusion_screening="exclusion" in text or "negative impact" in text,
            )
            lines = [
                "OPIM ALIGNMENT ASSESSMENT",
                "=" * 50,
                f"Overall readiness: {result['alignment_pct']}%",
                f"Principles addressed: {result['aligned_count']}/{result['total_principles']}",
                "",
            ]
            for p in result.get("principles", []):
                icon = "[OK]" if p.get("aligned") else "[GAP]"
                lines.append(f"  {icon} P{p['principle']}: {p['name']}")
                if p.get("requirements"):
                    lines.append(f"    Requirements: {'; '.join(p['requirements'][:2])}")
            return ToolResult(output="\n".join(lines), metadata=result)

        return ToolResult(output=f"OPIM does not support action: {args.action}", is_error=True)

    def _handle_cdp(self, args: FrameworkInput) -> ToolResult:
        """CDP questionnaire readiness, backed by the ESG toolbox cdp module."""
        from impact_vision.impact.toolbox import (
            assess_tool_readiness,
            build_tool_checklist,
            get_toolbox_tool,
        )

        spec = get_toolbox_tool("cdp")

        if args.action == "list":
            lines = [f"CDP Questionnaire Readiness ({len(spec.requirements)} evidence areas):\n"]
            for req in spec.requirements:
                lines.append(f"  [{req.id}] {req.title}")
                if req.description:
                    lines.append(f"    {req.description}")
                if req.evidence_examples:
                    lines.append(f"    Evidence: {', '.join(req.evidence_examples[:3])}")
            lines.append("\nSources:")
            lines.extend(f"  - {source.title}: {source.url}" for source in spec.sources)
            return ToolResult(output="\n".join(lines))

        if args.action in ("match", "assess"):
            if isinstance(args.structured_inputs.get("responses"), list):
                from impact_vision.impact.frameworks.cdp import parse_cdp_responses

                prog = str(args.structured_inputs.get("program") or args.category or "climate").lower()
                if prog not in {"climate", "water", "forests"}:
                    prog = "climate"
                intake = parse_cdp_responses(
                    company_name=str(args.structured_inputs.get("company_name") or "Company"),
                    program=prog,  # type: ignore[arg-type]
                    raw_responses=args.structured_inputs["responses"],
                    reporting_year=args.structured_inputs.get("reporting_year"),
                )
                payload = intake.model_dump(mode="json")
                lines = [
                    f"CDP QUESTIONNAIRE INTAKE ({intake.program.upper()})",
                    "=" * 50,
                    f"Coverage: {intake.coverage_pct}% ({intake.responses_with_data}/{intake.responses_total} responses)",
                    f"IRIS+ metrics populated: {', '.join(intake.iris_metrics_populated) or 'none'}",
                ]
                for f in intake.findings:
                    lines.append(f"  - {f}")
                return ToolResult(output="\n".join(lines), metadata=payload)

            result = assess_tool_readiness(
                spec,
                company_description=f"{args.sector} {args.description}".strip(),
                document_text=args.document_text,
                reported_metrics=args.reported_metrics,
            )
            checklist = build_tool_checklist(spec)
            lines = [
                "CDP QUESTIONNAIRE READINESS SCREEN",
                "=" * 50,
                f"Readiness: {result.score_pct}% ({len(result.matched_requirement_ids)}/{len(spec.requirements)} evidence areas)",
                f"Confidence: {result.confidence}",
                "",
            ]
            matched = set(result.matched_requirement_ids)
            for question in checklist:
                icon = "[OK]" if question.requirement_id in matched else "[GAP]"
                lines.append(f"  {icon} {question.question}")
            if result.evidence_gaps:
                lines.append("\nEvidence gaps:")
                lines.extend(f"  - {gap}" for gap in result.evidence_gaps[:6])
            if args.reported_metrics:
                from impact_vision.impact.toolbox import crosswalk_reported_metrics

                mappings = crosswalk_reported_metrics(args.reported_metrics, category="carbon")
                cdp_refs = {
                    metric: [ref for ref in refs if ref.upper().startswith("CDP")]
                    for metric, refs in mappings.items()
                }
                cdp_refs = {metric: refs for metric, refs in cdp_refs.items() if refs}
                if cdp_refs:
                    lines.append("\nReported metrics usable as CDP evidence:")
                    for metric, refs in cdp_refs.items():
                        lines.append(f"  {metric} -> {', '.join(refs)}")
            return ToolResult(output="\n".join(lines), metadata=result.model_dump(mode="json"))

        return ToolResult(output=f"CDP does not support action: {args.action}", is_error=True)

    def _handle_hkex_esg(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.hkex_esg import ISSUERS, hkex_esg_gap, hkex_esg_provisions, to_text

        issuer = str(args.structured_inputs.get("issuer") or "main_board")
        lang = str(args.structured_inputs.get("lang") or "en")
        if issuer not in ISSUERS:
            return ToolResult(output=f"structured_inputs.issuer must be one of {', '.join(ISSUERS)}", is_error=True)
        if args.action == "list":
            rows = hkex_esg_provisions(lang=lang, issuer=issuer)
            lines = [f"HKEX ESG Reporting Code (Appendix C2): {len(rows)} provisions, issuer={issuer}\n"]
            lines += [f"  {r['ref']:<34} [{r['basis']}] {r['title']}" for r in rows]
            return ToolResult(output="\n".join(lines), metadata={"provisions": rows})
        if args.action == "assess":
            text = args.document_text or args.description
            if not text.strip():
                return ToolResult(output="hkex_esg assess needs document_text (the ESG report text)", is_error=True)
            result = hkex_esg_gap(text, lang=lang, issuer=issuer)
            return ToolResult(output=to_text(result), metadata=result)
        return ToolResult(output=f"hkex_esg does not support action: {args.action}", is_error=True)

    def _handle_hkfrs_s1(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.hkfrs_s1 import hkfrs_s1_gap, to_text

        lang = str(args.structured_inputs.get("lang") or "en")
        if args.action == "list":
            rows = hkfrs_s1_gap("", lang=lang)["requirements"]
            lines = [f"HKFRS S1 (= IFRS S1): {len(rows)} requirements\n"]
            lines += [f"  {r['ref']:<12} {r['title']}" for r in rows]
            return ToolResult(output="\n".join(lines))
        if args.action == "assess":
            text = args.document_text or args.description
            if not text.strip():
                return ToolResult(output="hkfrs_s1 assess needs document_text (the report text)", is_error=True)
            result = hkfrs_s1_gap(text, lang=lang)
            return ToolResult(output=to_text(result), metadata=result)
        return ToolResult(output=f"hkfrs_s1 does not support action: {args.action}", is_error=True)

    def _handle_hkfrs_s2(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.hkfrs_s2 import hkfrs_s2_gap, to_text

        lang = str(args.structured_inputs.get("lang") or "en")
        if args.action == "list":
            rows = hkfrs_s2_gap("", lang=lang)["requirements"]
            lines = [f"HKFRS S2 (= IFRS S2 Climate): {len(rows)} requirements\n"]
            lines += [f"  {r['ref']:<20} {r['title']}" for r in rows]
            return ToolResult(output="\n".join(lines), metadata={"requirements": rows})
        if args.action in ("assess", "match"):
            text = args.document_text or args.description
            if not text.strip():
                return ToolResult(output="hkfrs_s2 assess needs document_text (the climate/annual report text)", is_error=True)
            result = hkfrs_s2_gap(text, lang=lang)
            return ToolResult(output=to_text(result), metadata=result)
        return ToolResult(output=f"hkfrs_s2 does not support action: {args.action}", is_error=True)

    def _handle_hk_pack(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.hk_pack import assess_hk_pack, to_text

        lang = str(args.structured_inputs.get("lang") or "en")
        issuer = str(args.structured_inputs.get("issuer") or "main_board")
        if args.action == "list":
            lines = [
                "Hong Kong Unified Sustainability Pack:",
                "  1. HKEX Listing Rules Appendix C2 (Part B mandatory, Part C A1-A3/B1-B8 KPIs, Part D climate)",
                "  2. HKFRS S1 General Sustainability-related Disclosures (= IFRS S1)",
                "  3. HKFRS S2 Climate-related Disclosures (= IFRS S2)",
                "  4. HKMA Hong Kong Taxonomy for Sustainable Finance (Phase 1 & Phase 2A)",
                "  5. HKICPA HKSSA 5000 Sustainability Assurance routing (effective 2026-12-15)",
            ]
            return ToolResult(output="\n".join(lines))
        if args.action in ("assess", "match"):
            text = args.document_text or args.description
            if not text.strip():
                return ToolResult(output="hk_pack assess needs document_text or description", is_error=True)
            result = assess_hk_pack(
                text,
                company_name=str(args.structured_inputs.get("company_name") or "Issuer"),
                issuer=issuer,
                lang=lang,
                activities=list(args.structured_inputs.get("activities") or []) or None,
            )
            return ToolResult(output=to_text(result), metadata=result)
        return ToolResult(output=f"hk_pack does not support action: {args.action}", is_error=True)

    def _handle_iso_53001(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.iso_53001 import (
            assess_iso_53001_readiness,
            list_iso_53001_clauses,
            to_text,
        )

        if args.action == "list":
            clauses = list_iso_53001_clauses(args.category)
            lines = [f"ISO/UNDP 53001:2026 & UNDP SDG Impact Standards ({len(clauses)} clauses):\n"]
            for c in clauses:
                lines.append(f"  [{c['clause']} · {c['pdca']} · {c['undp_pillar']}] {c['title']}")
            return ToolResult(output="\n".join(lines), metadata={"clauses": clauses})
        if args.action in ("assess", "match"):
            result = assess_iso_53001_readiness(
                description=args.description,
                document_text=args.document_text,
                reported_metrics=args.reported_metrics,
                structured_inputs=args.structured_inputs,
            )
            return ToolResult(output=to_text(result), metadata=result)
        return ToolResult(output=f"iso_53001 does not support action: {args.action}", is_error=True)

    def _handle_b_corp_v2(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.b_corp_v2 import (
            assess_b_corp_v2,
            list_b_corp_v2_topics,
            to_text,
        )

        if args.action == "list":
            meta = list_b_corp_v2_topics()
            lines = [f"{meta['standard']} (v{meta['version']})\n", "Foundation Requirements:"]
            lines += [f"  - {f['id']}: {f['title']}" for f in meta["foundation_requirements"]]
            lines.append("\nMandatory Impact Topics (7):")
            lines += [f"  - [{t['code']}] {t['title']}: {t['summary']}" for t in meta["topics"]]
            return ToolResult(output="\n".join(lines), metadata=meta)
        if args.action in ("assess", "match"):
            tier = str(args.structured_inputs.get("size_tier") or args.category or "micro_small")
            result = assess_b_corp_v2(
                description=args.description,
                document_text=args.document_text,
                reported_metrics=args.reported_metrics,
                size_tier=tier,
                structured_inputs=args.structured_inputs,
            )
            return ToolResult(output=to_text(result), metadata=result)
        return ToolResult(output=f"b_corp_v2 does not support action: {args.action}", is_error=True)

    def _handle_impact_frontiers(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.impact_frontiers_norms import (
            assess_iprn_alignment,
            list_iprn_requirements,
            reference_outline,
            to_text,
        )

        if args.action == "list":
            meta = list_iprn_requirements()
            lines = [
                f"{meta['standard']} (V1, {meta['published_date']})",
                reference_outline(meta),
                meta["scope_note"],
                f"Source: {meta['source_url']}",
                f"V1 sections: {meta['sections_url']}",
                "\nLocal checklist:",
            ]
            for p in meta["pillars"]:
                lines.append(f"  {p['title']}")
                for r in p["requirements"]:
                    lines.append(f"    - {r['id']}: {r['title']}")
            return ToolResult(output="\n".join(lines), metadata=meta)
        if args.action in ("assess", "match"):
            result = assess_iprn_alignment(
                description=args.description,
                document_text=args.document_text,
                reported_metrics=args.reported_metrics,
                structured_inputs=args.structured_inputs,
            )
            return ToolResult(output=to_text(result), metadata=result)
        return ToolResult(output=f"impact_frontiers does not support action: {args.action}", is_error=True)

    def _handle_uk_sdr_impact(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.uk_sdr_impact import (
            assess_uk_sdr_impact,
            list_uk_sdr_impact_criteria,
            to_text,
        )

        if args.action == "list":
            meta = list_uk_sdr_impact_criteria()
            lines = [
                f"{meta['standard']} (threshold >= {meta['qualifying_assets_threshold_pct']:.0f}%)\n",
                "FCA SDR 'Sustainability Impact' Requirements:",
            ]
            lines += [f"  - {r['id']}: {r['title']}" for r in meta["requirements"]]
            lines.append("\nBlueMark Fund ID Pillars:")
            lines += [f"  - {k}: {v['title']} ({v['max_points']} pts)" for k, v in meta["bluemark_pillars"].items()]
            return ToolResult(output="\n".join(lines), metadata=meta)
        if args.action in ("assess", "match"):
            result = assess_uk_sdr_impact(
                fund_name=str(args.structured_inputs.get("fund_name") or ""),
                description=args.description,
                document_text=args.document_text,
                reported_metrics=args.reported_metrics,
                structured_inputs=args.structured_inputs,
            )
            return ToolResult(output=to_text(result), metadata=result)
        return ToolResult(output=f"uk_sdr_impact does not support action: {args.action}", is_error=True)

    def _handle_issa_5000(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.assurance import assess_issa5000_readiness

        level = str(args.structured_inputs.get("level") or args.category or "limited").lower()
        if level not in {"limited", "reasonable"}:
            level = "limited"
        jurisdiction = str(args.structured_inputs.get("jurisdiction") or "")
        if args.action == "list":
            preview = assess_issa5000_readiness(level="reasonable", jurisdiction=jurisdiction)
            lines = [f"{preview['standard']} Assurance Readiness (effective {preview['effective_date']}):\n"]
            for d in preview["domains"]:
                lines.append(f"  [{d['ref']}] {d['title']}")
            return ToolResult(output="\n".join(lines), metadata=preview)
        if args.action in ("assess", "match"):
            result = assess_issa5000_readiness(
                description=args.description,
                document_text=args.document_text,
                report_data=args.structured_inputs.get("report_data"),
                level=level,  # type: ignore[arg-type]
                jurisdiction=jurisdiction,
                structured_inputs=args.structured_inputs,
            )
            lines = [
                f"{result['standard']} ASSURANCE READINESS ({result['assurance_level'].upper()})",
                "=" * 60,
                f"Readiness: {result['readiness_pct']}% ({result['domains_met']}/{result['domains_required']} domains) · "
                f"{'READY' if result['engagement_ready'] else 'GAPS REMAIN'}",
                "",
            ]
            for d in result["domains"]:
                if not d["required"]:
                    continue
                lines.append(f"  {'[OK] ' if d['met'] else '[GAP]'} {d['ref']}: {d['title']}")
            if result["gaps"]:
                lines.append("\nAssurance Gaps:")
                for g in result["gaps"][:6]:
                    lines.append(f"  - {g}")
            return ToolResult(output="\n".join(lines), metadata=result)
        return ToolResult(output=f"issa_5000 does not support action: {args.action}", is_error=True)

    def _handle_asean_taxonomy(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.asean_taxonomy import (
            assess_asean_taxonomy,
            list_asean_taxonomy_activities,
            to_text,
        )

        if args.action == "list":
            meta = list_asean_taxonomy_activities()
            lines = [f"{meta['standard']} (v{meta['version']})\n", "Activities:"]
            for a in meta["activities"]:
                lines.append(f"  [{a['default_tier'].upper():<5}] {a['activity_id']}: {a['title']} ({a['sector']})")
            lines.append("\nMAS TRACTION Transition Credits Pillars:")
            for p in meta["traction_pillars"]:
                lines.append(f"  - {p['id']}: {p['title']}")
            return ToolResult(output="\n".join(lines), metadata=meta)
        if args.action in ("assess", "match"):
            result = assess_asean_taxonomy(
                description=args.description,
                document_text=args.document_text,
                sector=args.sector,
                reported_metrics=args.reported_metrics,
                structured_inputs=args.structured_inputs,
            )
            return ToolResult(output=to_text(result), metadata=result)
        return ToolResult(output=f"asean_taxonomy does not support action: {args.action}", is_error=True)

    def _handle_tnfd_nature(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.tnfd import (
            TNFD_DISCLOSURES,
            TNFD_STATUS,
            assess_nature_disclosures,
            to_text,
        )

        if args.action == "list":
            lines = [
                "ISSB Nature-Related Disclosures Exposure Draft (Oct 2026) & TNFD v1.0 LEAP",
                f"Status: {TNFD_STATUS}\n",
            ]
            for d in TNFD_DISCLOSURES:
                lines.append(f"  [{d.code:<4} · {d.pillar}] {d.title}")
            return ToolResult(
                output="\n".join(lines),
                metadata={"disclosures": [d.model_dump(mode="json") for d in TNFD_DISCLOSURES]},
            )
        if args.action in ("assess", "match"):
            result = assess_nature_disclosures(
                company_name=str(args.structured_inputs.get("company_name") or "Company"),
                description=args.description,
                document_text=args.document_text,
                sector=args.sector,
                reported_metrics=args.reported_metrics,
                structured_inputs=args.structured_inputs,
            )
            return ToolResult(output=to_text(result), metadata=result)  # type: ignore[arg-type]
        return ToolResult(output=f"{args.framework} does not support action: {args.action}", is_error=True)

    def _handle_pcaf(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.pcaf import (
            PCAF_SCOPE,
            PCAF_VERSION,
            FinancedEmissionsInput,
            rollup_pcaf,
        )

        requirements = (
            "Supply structured_inputs.entries as a list, or one structured position with "
            "company_name, asset_class and outstanding_investment_eur. Provide the matching "
            "denominator and reported_emissions_tco2e. We never infer company totals from "
            "reported_metrics. An optional illustrative company revenue proxy requires "
            "allow_revenue_proxy=true, a supported sector and company_revenue_eur."
        )
        if args.action == "list":
            return ToolResult(
                output=f"PCAF financed-emissions estimates ({PCAF_VERSION})\n{PCAF_SCOPE}\n{requirements}",
                metadata={"version": PCAF_VERSION, "scope_note": PCAF_SCOPE},
            )
        if args.action not in ("assess", "match"):
            return ToolResult(output=f"pcaf does not support action: {args.action}", is_error=True)

        inputs = args.structured_inputs
        raw = inputs.get("entries")
        if "entries" in inputs:
            if not isinstance(raw, list) or len(inputs) != 1:
                return ToolResult(output=f"Invalid PCAF entries. {requirements}", is_error=True)
        elif {"company_name", "asset_class", "outstanding_investment_eur"} <= inputs.keys():
            raw = [{"sector": args.sector, **inputs}]
        else:
            raw = []
        try:
            entries = [FinancedEmissionsInput.model_validate(row) for row in raw]
        except ValueError as exc:
            return ToolResult(output=f"Invalid PCAF position: {exc}\n{requirements}", is_error=True)
        rollup = rollup_pcaf(entries)
        data = rollup.model_dump(mode="json")
        if not entries:
            return ToolResult(
                output=f"PCAF: not calculated. No complete position supplied.\n{requirements}\n{PCAF_SCOPE}",
                metadata=data,
            )

        assert rollup.portfolio_size_eur is not None  # non-empty validated positions
        dqs = rollup.weighted_data_quality_score
        total = rollup.total_financed_emissions_tco2e
        lines = [
            f"PCAF FINANCED EMISSIONS ESTIMATE ({rollup.method_version})",
            PCAF_SCOPE,
            f"Drawn portfolio: EUR {rollup.portfolio_size_eur:,.2f} across {rollup.company_count} position(s)",
            f"Financed emissions: {total:,g} tCO2e" if total is not None else "Portfolio total withheld: incomplete data.",
            f"Calculated: {rollup.calculated_count}/{rollup.company_count} · "
            f"Reported emissions supplied (% of positions): {rollup.coverage_pct:.1f}%",
            f"Weighted input quality score (1–5): {dqs:.2f}" if dqs is not None else "Weighted quality score: unavailable",
        ]
        if total is None and rollup.calculated_subtotal_tco2e is not None:
            lines.append(f"Calculated positions only, not a portfolio total: {rollup.calculated_subtotal_tco2e:,g} tCO2e")
        for e in rollup.entries:
            value = e.financed_emissions_tco2e
            amount = f"{value:,g} tCO2e" if value is not None else "not calculated"
            lines.append(f"  - {e.company_name} [{e.asset_class}]: {amount}; {e.methodology}. {e.notes}".rstrip())
        return ToolResult(output="\n".join(lines), metadata=data)

    def _handle_icma_impact(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.icma_impact import (
            assess_icma_impact,
            list_icma_criteria,
            to_text,
        )

        if args.action == "list":
            meta = list_icma_criteria()
            lines = [f"{meta['standard']} ({meta['version']})\n", "Use-of-Proceeds Pillars:"]
            lines += [f"  - {r['title']}" for r in meta["use_of_proceeds_pillars"]]
            lines.append("\nHarmonised Impact Reporting Rules:")
            lines += [f"  - {r['title']}" for r in meta["harmonised_impact_rules"]]
            lines.append("\nSustainability-Linked Bond/Loan Components:")
            lines += [f"  - {r['title']}" for r in meta["sustainability_linked_components"]]
            return ToolResult(output="\n".join(lines), metadata=meta)
        if args.action in ("assess", "match"):
            result = assess_icma_impact(
                description=args.description,
                document_text=args.document_text,
                reported_metrics=args.reported_metrics,
                instrument_mode=str(args.structured_inputs.get("instrument_mode") or args.category or "auto"),
                structured_inputs=args.structured_inputs,
            )
            return ToolResult(output=to_text(result), metadata=result)
        return ToolResult(output=f"icma_impact does not support action: {args.action}", is_error=True)

    def _handle_sbti_finz(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.sbti import (
            FINZ_SCOPE,
            FINZ_VERSION,
            FINZ_WINDOW,
            assess_sbti_finz,
            finz_to_text,
        )

        if args.action == "list":
            lines = [
                f"SBTi Financial Institutions Net-Zero Standard ({FINZ_VERSION}) — PE & Impact Funds",
                FINZ_WINDOW,
                FINZ_SCOPE,
                "1. Fossil expansion and deforestation policies; identify adverse holdings",
                "2. PE holdings (local subset: >=25% equity and board seat); review each onboarding exclusion",
                "3. Separate stated 2030 target from observed portfolio coverage",
                "4. Evidence of long-term target and explicit 2040 portfolio coverage",
                "5. Separate PCAF Category 15 inventory and GP operational evidence",
            ]
            return ToolResult(output="\n".join(lines), metadata={"version": FINZ_VERSION, "scope_note": FINZ_SCOPE})
        if args.action in ("assess", "match"):
            try:
                res = assess_sbti_finz(
                    description=args.description,
                    document_text=args.document_text,
                    reported_metrics=args.reported_metrics,
                    structured_inputs=args.structured_inputs,
                )
            except Exception as exc:  # noqa: BLE001
                return ToolResult(output=f"Invalid sbti_finz inputs: {exc}", is_error=True)
            return ToolResult(output=finz_to_text(res), metadata=res.model_dump(mode="json"))
        return ToolResult(output=f"sbti_finz does not support action: {args.action}", is_error=True)

    def _handle_giin_compass(self, args: FrameworkInput) -> ToolResult:
        from impact_vision.impact.frameworks.giin_compass import (
            assess_giin_compass,
            list_giin_compass_dimensions,
            to_text,
        )

        if args.action == "list":
            meta = list_giin_compass_dimensions()
            lines = [
                f"{meta['standard']} ({meta['published_date']})",
                meta["scope_note"],
                meta["reference_note"],
                f"Source: {meta['source_url']}",
                f"Provider guide: {meta['guide_url']}",
                "\nLocal checklist:",
            ]
            for d in meta["dimensions"]:
                lines.append(f"  - {d['title']}: {d['summary']}")
            return ToolResult(output="\n".join(lines), metadata=meta)
        if args.action in ("assess", "match"):
            try:
                result = assess_giin_compass(
                    description=args.description,
                    document_text=args.document_text,
                    reported_metrics=args.reported_metrics,
                    structured_inputs=args.structured_inputs,
                )
            except Exception as exc:  # noqa: BLE001
                return ToolResult(output=f"Invalid giin_compass inputs: {exc}", is_error=True)
            return ToolResult(output=to_text(result), metadata=result)
        return ToolResult(output=f"giin_compass does not support action: {args.action}", is_error=True)

    def _handle_all_list(self, args: FrameworkInput) -> ToolResult:
        lines = [
            "Available Sustainability & ESG Frameworks:",
            "=" * 50,
            "",
            *[f"  {key:<15} - {name} ({detail})" for key, name, detail in FRAMEWORK_CATALOG],
            "",
            "Use framework='<name>' with action='list' to browse, 'match' to find relevant topics,",
            "or 'assess' to check coverage. Use framework='all' with action='assess' to scan all.",
        ]
        return ToolResult(output="\n".join(lines))

    def _assess_all(self, args: FrameworkInput) -> ToolResult:
        """Run a quick scan across all frameworks."""
        from impact_vision.impact.frameworks.edci import assess_edci_coverage
        from impact_vision.impact.frameworks.esrs import assess_double_materiality
        from impact_vision.impact.frameworks.ifc_opim import assess_opim_alignment
        from impact_vision.impact.frameworks.issb_ifrs_s1 import assess_ifrs_s1_readiness
        from impact_vision.impact.frameworks.issb_ifrs_s2 import assess_ifrs_s2_readiness
        from impact_vision.impact.frameworks.sasb import match_sasb_industry
        from impact_vision.impact.frameworks.sfdr_pai import assess_sfdr_compliance
        from impact_vision.impact.frameworks.tcfd import assess_tcfd_alignment
        from impact_vision.impact.frameworks.theory_of_change import assess_toc_alignment
        from impact_vision.impact.frameworks.unpri import assess_unpri_alignment

        lines = [
            "MULTI-FRAMEWORK ESG SCAN",
            "=" * 50,
            "",
        ]

        # SASB
        sasb_matches = match_sasb_industry(args.sector, args.description, args.themes)
        if sasb_matches:
            top = sasb_matches[0]
            lines.append(
                f"SASB: Best match = {top[0].industry} ({top[0].sector}), {len(top[0].topics)} material topics"
            )
        else:
            lines.append("SASB: No industry match (provide more sector detail)")

        # TCFD
        tcfd = assess_tcfd_alignment(args.description, args.reported_metrics, args.document_text)
        lines.append(
            f"TCFD/IFRS S2: {tcfd['overall_coverage']}% coverage ({tcfd['addressed_disclosures']}/{tcfd['total_disclosures']} disclosures)"
        )

        # SFDR
        sfdr = assess_sfdr_compliance(args.reported_metrics, args.description, args.document_text)
        lines.append(
            f"SFDR PAI: {sfdr['coverage_pct']}% coverage ({sfdr['addressed']}/{sfdr['total']} indicators)"
        )

        # EDCI
        edci = assess_edci_coverage(args.reported_metrics, args.description, args.document_text)
        lines.append(
            f"EDCI: {edci['coverage_pct']}% coverage ({edci['addressed']}/{edci['total']} metrics)"
        )

        # UNPRI
        unpri = assess_unpri_alignment(args.description, args.themes, args.document_text)
        lines.append(
            f"UNPRI: {unpri['overall_coverage']}% alignment ({unpri['addressed_actions']}/{unpri['total_actions']} actions)"
        )

        # Theory of Change
        toc = assess_toc_alignment(args.description, args.document_text)
        lines.append(
            f"ToC (RS Group): {toc['coverage_pct']}% alignment ({toc['addressed']}/{toc['total_principles']} principles)"
        )

        full_text = " ".join([args.description or "", args.document_text or ""]).strip()
        full_lower = full_text.lower()

        issb = assess_ifrs_s1_readiness(
            description=full_text,
            reported_metrics=args.reported_metrics,
            targets_set=any(
                w in full_lower for w in ("target", "targets", "goal", "baseline")
            ),
        )
        lines.append(
            f"ISSB IFRS S1: {issb['overall_readiness']}% readiness ({issb['total_disclosures']} disclosures)"
        )

        issb_s2 = assess_ifrs_s2_readiness(
            description=full_text,
            reported_metrics=args.reported_metrics,
            has_scenario_analysis="scenario" in full_lower,
            has_transition_plan="transition plan" in full_lower,
            targets_set=any(
                w in full_lower
                for w in ("target", "targets", "science-based", "science based")
            ),
        )
        lines.append(
            f"ISSB IFRS S2 (Climate): {issb_s2['overall_readiness']}% readiness (subsumes TCFD)"
        )

        esrs = assess_double_materiality(
            args.description, args.document_text, args.sector, args.reported_metrics
        )
        lines.append(
            f"ESRS (CSRD): {esrs['material_topics']}/{esrs['total_topics']} standards with potential materiality signals, "
            f"{esrs['overall_coverage_pct']}% disclosure coverage"
        )

        import re as _re

        opim = assess_opim_alignment(
            has_impact_thesis=any(
                kw in full_lower for kw in ("impact thesis", "theory of change", "impact strategy")
            ),
            has_theory_of_change="theory of change" in full_lower or bool(_re.search(r"\btoc\b", full_lower)),
            has_impact_policy=any(
                kw in full_lower
                for kw in ("impact policy", "esg policy", "responsible investment policy")
            ),
            has_external_audit=any(
                kw in full_lower
                for kw in (
                    "external audit",
                    "third-party verification",
                    "bluemark",
                    "independent verification",
                )
            ),
            metrics_count=len(args.reported_metrics or {}),
            sdg_count=max(
                sum(1 for k in (args.themes or []) if "sdg" in str(k).lower()),
                1 if "sdg" in full_lower or "sustainable development" in full_lower else 0,
            ),
            has_exclusion_screening=any(
                kw in full_lower
                for kw in ("exclusion list", "exclusion criteria", "negative screen", "sin stocks")
            ),
            has_exit_plan=any(kw in full_lower for kw in ("exit plan", "post-exit", "exit impact")),
        )
        lines.append(
            f"OPIM: {opim.get('alignment_pct', 0)}% alignment "
            f"({opim.get('aligned_count', 0)}/{opim.get('total_principles', 9)} principles)"
        )

        from impact_vision.impact.assurance import assess_issa5000_readiness
        from impact_vision.impact.frameworks.b_corp_v2 import assess_b_corp_v2
        from impact_vision.impact.frameworks.impact_frontiers_norms import assess_iprn_alignment
        from impact_vision.impact.frameworks.iso_53001 import assess_iso_53001_readiness

        iso = assess_iso_53001_readiness(
            description=args.description, document_text=args.document_text, reported_metrics=args.reported_metrics
        )
        lines.append(
            f"ISO/UNDP 53001:2026: {iso['overall_readiness_pct']}% readiness ({iso['readiness_tier']})"
        )
        bcorp = assess_b_corp_v2(
            description=args.description, document_text=args.document_text, reported_metrics=args.reported_metrics
        )
        lines.append(
            f"B Lab Standards V2: {bcorp['topics_passed']}/{bcorp['topics_total']} mandatory topics passed ({bcorp['readiness_pct']}%)"
        )
        iprn = assess_iprn_alignment(
            description=args.description, document_text=args.document_text, reported_metrics=args.reported_metrics
        )
        lines.append(
            f"Impact Frontiers IPRN: {iprn['coverage_pct']}% local checklist coverage "
            f"({iprn['addressed_requirements']}/{iprn['total_requirements']} checks, not conformance or assurance)"
        )
        issa = assess_issa5000_readiness(description=args.description, document_text=args.document_text)
        lines.append(
            f"ISSA 5000 Assurance: {issa['readiness_pct']}% limited-assurance readiness ({issa['domains_met']}/{issa['domains_required']} domains)"
        )
        from impact_vision.impact.frameworks.asean_taxonomy import assess_asean_taxonomy
        from impact_vision.impact.frameworks.icma_impact import assess_icma_impact
        from impact_vision.impact.frameworks.tnfd import assess_nature_disclosures

        nature = assess_nature_disclosures(
            description=args.description,
            document_text=args.document_text,
            sector=args.sector,
            reported_metrics=args.reported_metrics,
        )
        lines.append(
            f"ISSB Nature / TNFD LEAP: {nature['coverage_pct']}% coverage ({nature['disclosure_count_addressed']}/{nature['disclosure_count_total']} disclosures)"
        )
        asean = assess_asean_taxonomy(
            description=args.description,
            document_text=args.document_text,
            sector=args.sector,
            reported_metrics=args.reported_metrics,
        )
        lines.append(
            f"ASEAN Taxonomy v3 / MAS SAT: {asean['traffic_light']} ({asean['essential_criteria_met']}/{asean['essential_criteria_total']} essential criteria)"
        )
        icma = assess_icma_impact(
            description=args.description,
            document_text=args.document_text,
            reported_metrics=args.reported_metrics,
        )
        lines.append(
            f"ICMA Harmonised Impact / SLBP: {icma['overall_readiness_pct']}% readiness ({icma['instrument_mode']})"
        )
        from impact_vision.impact.frameworks.giin_compass import assess_giin_compass
        compass = assess_giin_compass(
            description=args.description,
            document_text=args.document_text,
            reported_metrics=args.reported_metrics,
        )
        lines.append(
            f"GIIN COMPASS: {compass['readiness_pct']}% local checklist coverage "
            f"({compass['addressed_dimensions']}/{compass['total_dimensions']} checks, not official calculations)"
        )
        lines.append(
            "SBTi FINZ: structured FI inputs required. Text-only summary cannot determine alignment."
        )

        lines.append("")
        lines.append("Use framework='<name>' with action='assess' for detailed analysis.")

        return ToolResult(output="\n".join(lines))


def _bar(pct: float, width: int = 15) -> str:
    # Defensive clamp so a malformed engine output (or a typo upstream) never
    # produces a negative-width or wrap-around bar.
    try:
        pct_v = float(pct)
    except (TypeError, ValueError):
        pct_v = 0.0
    pct_v = max(0.0, min(100.0, pct_v))
    filled = int(pct_v / 100 * width)
    return "[" + "#" * filled + "-" * (width - filled) + "]"
