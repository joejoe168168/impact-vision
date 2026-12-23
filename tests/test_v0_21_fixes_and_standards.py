"""Comprehensive verification suite for v0.21 bug fixes, UI/UX upgrades, and 2025-2026 standards."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from typer.testing import CliRunner


def test_tisfd_disclosure_and_trade_union_cues() -> None:
    from impact_vision.impact.frameworks.tisfd import assess_tisfd_readiness, build_tisfd_disclosure
    from impact_vision.impact.models import Company

    res = assess_tisfd_readiness(
        description="Workers are represented by an independent trade union with collective bargaining and living wage benchmarks.",
        document_text="Board committee oversees human rights, pay gap audits, and community grievance mechanisms.",
    )
    assert res.overall_readiness_pct > 0
    company = Company(name="FairCo", sector="manufacturing", description="Trade union and living wage policy.")
    built = build_tisfd_disclosure(company, [])
    assert built["template_id"] == "tisfd_beta" and len(built["sections"]) == 4


def test_engagement_workspace_rehydration_and_transition_audit() -> None:
    from impact_vision.impact.audit_trail import AuditTrail
    from impact_vision.impact.engagements.toc_builder import KPIFramework, ToCCanvas
    from impact_vision.impact.engagements.workspace import EngagementWorkspace

    trail = AuditTrail(fund_id="test")
    ws = EngagementWorkspace(audit_trail=trail)
    eng = ws.create_engagement(name="ToC Sprint", client_name="SolarCo")
    transitioned = ws.transition_engagement(eng.engagement_id, "active", actor="analyst")
    assert transitioned.status == "active"
    assert any(
        entry.payload.get("previous") == "proposal" or entry.payload.get("from_status") == "proposal" or entry.payload.get("prev_status") == "proposal"
        for entry in trail.feed.reports
    )

    ws.attach_toc_canvas(eng.engagement_id, ToCCanvas(engagement_id=eng.engagement_id, name="Off-grid solar"))
    eng.kpi_framework = KPIFramework(engagement_id=eng.engagement_id)

    exported = ws.export_state()
    ws2 = EngagementWorkspace()
    ws2.import_state(exported)
    rehydrated = ws2.get_engagement(eng.engagement_id)
    assert isinstance(rehydrated.toc_canvas, ToCCanvas)
    assert isinstance(rehydrated.kpi_framework, KPIFramework)
    assert rehydrated.toc_canvas.name == "Off-grid solar"


def test_climate_mass_balance_gas_stoichiometry() -> None:
    from impact_vision.impact.climate_accounting import scope1_mass_balance
    from impact_vision.impact.emission_factors import AR6_GWP

    co2 = scope1_mass_balance([{"mass": 100.0, "carbon_content": 0.75, "gas": "CO2"}], [])
    ch4 = scope1_mass_balance([{"mass": 100.0, "carbon_content": 0.75, "gas": "CH4"}], [])
    # 75 t C -> 275 t CO2; 75 t C -> 100 t CH4 -> 100 * GWP(CH4) tCO2e
    assert co2["emissions_tco2e"] == pytest.approx(75.0 * (44.0 / 12.0), rel=1e-3)
    assert ch4["emissions_tco2e"] == pytest.approx(75.0 * (16.0 / 12.0) * AR6_GWP["CH4"], rel=1e-3)
    with pytest.raises(ValueError):
        scope1_mass_balance([{"mass": 10.0, "carbon_content": 0.5, "gas": "N2O"}], [])


def test_heuristic_verifier_word_boundaries_and_negation() -> None:
    from impact_vision.impact.extractors.base import ExtractedClaim
    from impact_vision.impact.extractors.heuristic_verifier import HeuristicVerifier

    v = HeuristicVerifier()
    # "they", "advisory", "comparison" used to false-match "ey" / "iso"
    plain = v.verify(
        ExtractedClaim(
            text="In 2025 they ran an internal advisory comparison of 500 customer signups.",
            category="outcome",
            metric_value=500.0,
            metric_year=2025,
        )
    )
    assert not plain.verified and plain.supporting_sources == []

    negated = v.verify(
        ExtractedClaim(
            text="In 2025 we served 500 farmers with no World Bank or KPMG verification.",
            category="outcome",
            metric_value=500.0,
            metric_year=2025,
        )
    )
    assert not negated.verified and negated.supporting_sources == []

    real = v.verify(
        ExtractedClaim(
            text="In 2025 outcomes for 500 farmers were audited by EY and certified to ISO 14064.",
            category="outcome",
            metric_value=500.0,
            metric_year=2025,
        )
    )
    assert real.verified and len(real.supporting_sources) >= 1


def test_chinese_numerals_metres_guard_actual_impact_and_diff() -> None:
    from impact_vision.impact.company_record import diff_assessments
    from impact_vision.impact.expected_impact import assess_actual_impact, read_outcomes
    from impact_vision.impact.pipeline import assess_document

    outcomes = read_outcomes([], "本年度服務一萬二千名農民，農戶收入提升25%。", sector="agriculture")
    assert outcomes.reach is not None and outcomes.reach.value == 12000

    # "500 m of households" is 500 metres, not 500 million households!
    dist = read_outcomes([], "Air sensors placed within 500 m of households serving 2,400 residents.", sector="energy")
    assert dist.reach is not None and dist.reach.value == 2400

    actual = assess_actual_impact([], "Connected 10,000 households and cut energy spend by 25%.", sector="energy")
    assert actual["basis"] == "actual" and actual["outcomes"]
    p_factor = next(f for f in actual["outcomes"][0]["factors"] if f["name"] == "Probability of success")
    assert p_factor["median"] == 1.0 and p_factor["sigma"] == 0.0

    b1 = assess_document("SunCo sells solar kits. Connected 10,000 households.", name="SunCo", sector="energy")
    b2 = assess_document(
        "SunCo sells solar kits. Connected 25,000 households; energy spend fell 30% vs a matched comparison group.",
        name="SunCo",
        sector="energy",
    )
    diff = diff_assessments(
        {"summary": b1.summary(), **b1.report_data},
        {"summary": b2.summary(), **b2.report_data},
    )
    assert diff["expected_impact_p50"]["delta"] > 0
    assert diff["evidence_quality"]["delta"] >= 0


def test_exclusion_screening_tool_guarded_mentions_vs_involvement(tmp_path: Path) -> None:
    from impact_vision.tools.base import ToolExecutionContext
    from impact_vision.tools.impact.exclusion_screening_tool import (
        ExclusionScreeningInput,
        ExclusionScreeningTool,
    )

    tool = ExclusionScreeningTool()
    ctx = ToolExecutionContext(cwd=tmp_path)

    guarded = asyncio.run(
        tool.execute(
            ExclusionScreeningInput(
                company_name="CleanPoly",
                company_description="Forced labour risk in the polysilicon supply chain: we audit suppliers yearly and maintain a strict no-tobacco policy.",
                sector="energy",
                output_format="json",
            ),
            ctx,
        )
    )
    assert guarded.metadata["result"] == "PASS"
    assert guarded.metadata["mandatory_fails"] == 0
    assert len(guarded.metadata["questions"]) >= 1

    dirty = asyncio.run(
        tool.execute(
            ExclusionScreeningInput(
                company_name="CoalSub",
                company_description="We also operate a coal mining subsidiary in Mpumalanga.",
                sector="energy",
                output_format="json",
            ),
            ctx,
        )
    )
    assert dirty.metadata["result"] == "FAIL"
    assert dirty.metadata["mandatory_fails"] >= 1


def test_mcp_file_scope_and_merged_ddq_responder(tmp_path: Path) -> None:
    from impact_vision.impact.mcp_auth import required_scope
    from impact_vision.tools.base import ToolExecutionContext
    from impact_vision.tools.impact.merged_tools import DDQResponderTool

    assert required_scope("ddq_responder", {"company_name": "Acme"}) == "assess"
    assert required_scope("ddq_responder", {"company_name": "Acme", "output_path": "out.xlsx"}) == "files"
    assert required_scope("assess_deal", {"text": "hi", "file_path": "deck.pdf"}) == "files"
    assert required_scope("pitch_deck_analyze", {"deck_text": "hi", "save_company_yaml": "c.yaml"}) == "files"

    tool = DDQResponderTool()
    res = asyncio.run(
        tool.execute(
            tool.input_model(action="template_generate", company_name="Acme Solar", sector="energy"),
            ToolExecutionContext(cwd=tmp_path),
        )
    )
    assert not res.is_error and "Acme Solar" in res.output


def test_rest_api_fixes_and_oidc_signoff_rbac(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from impact_vision.api_gateway.oidc import required_permission
    from impact_vision.impact import storage
    from impact_vision.impact.tenancy import BUILTIN_ROLES, PERM_DEAL_WRITE

    assert required_permission("POST", "/api/v1/chat/reports/0123456789abcdef/sign-off") == PERM_DEAL_WRITE
    assert PERM_DEAL_WRITE in BUILTIN_ROLES["analyst"]
    assert PERM_DEAL_WRITE in BUILTIN_ROLES["ic_member"]

    monkeypatch.setenv("IMPACT_VISION_WEB_HOME", str(tmp_path / "web"))
    monkeypatch.setattr(storage, "_global_store", storage.AssessmentStore(tmp_path / "iv.db"))
    from impact_vision.web.app import app

    client = TestClient(app)

    fw = client.post(
        "/api/v1/framework",
        json={"framework": "sfdr", "company_name": "Acme", "company_description": "Scope 1 and Scope 2 emissions tracked."},
    )
    assert fw.status_code == 200

    iso = client.post(
        "/api/v1/framework",
        json={
            "framework": "iso_53001",
            "action": "assess",
            "company_name": "Acme",
            "document_text": "Board SDG policy, double materiality assessment, and annual expected vs actual monitoring.",
        },
    )
    assert iso.status_code == 200 and iso.json()["metadata"]["overall_readiness_pct"] > 0

    ddq = client.post("/api/v1/ddq-export", json={"company_name": "Acme Solar", "sector": "energy"})
    assert ddq.status_code == 200

    batch = client.post(
        "/api/v1/batch",
        json={
            "analyses": ["gap_analysis", "risk_opportunity"],
            "companies": [{"company_name": "Acme Solar", "sector": "energy", "company_description": "Off-grid solar"}],
        },
    )
    assert batch.status_code == 200 and batch.json()["job_id"]
    job_status = client.get(f"/api/v1/batch/{batch.json()['job_id']}")
    assert job_status.status_code == 200
    job_body = job_status.json()
    assert job_body["status"] == "complete" and job_body["completed"] == 1
    assert "error" not in job_body["results"][0]
    assert "gap_analysis" in job_body["results"][0]
    assert "risk_opportunity" in job_body["results"][0]

    pd_reject = client.post(
        "/api/v1/pitch-deck",
        json={"deck_text": "Acme Solar connects 10,000 homes.", "save_company_yaml": str(tmp_path / "x.yaml")},
    )
    assert pd_reject.status_code == 400


def test_reports_ux_executive_summary_pptx_signoff_and_export(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from impact_vision.impact import storage
    from impact_vision.impact.ic_memo import render_ic_memo_pptx
    from impact_vision.impact.pipeline import assess_file, sample_deck_path
    from impact_vision.impact.portfolio_home import build_portfolio_home, render_portfolio_home
    from impact_vision.impact.report_templates.decision_report import design_css, render_decision_report
    from impact_vision.web import reports_api
    from impact_vision.web.app import app
    from impact_vision.web.chat_ui import render_chat_html

    bundle = assess_file(sample_deck_path("solar"))
    for aud, title in (("lp", "Executive summary"), ("regulator", "Executive summary"), ("public", "Executive summary")):
        html = render_decision_report(bundle.report_data, audience=aud)
        assert 'id="sec-summary"' in html and title in html
        assert 'id="sec-verdict"' not in html
    zh_lp = render_decision_report(bundle.report_data, audience="lp", lang="zh-HK")
    assert "執行摘要" in zh_lp

    css = design_css()
    assert "details.twin > summary { display: none; }" in css
    assert "\n  details > summary { display: none; }" not in css

    pptx = pytest.importorskip("pptx")
    out_pptx = render_ic_memo_pptx(
        bundle.assessment,
        bundle.scorecard,
        bundle.thesis,
        path=tmp_path / "memo.pptx",
        expected_impact=bundle.report_data.get("expected_impact"),
    )
    prs = pptx.Presentation(str(out_pptx))
    assert round(prs.slide_width.inches, 2) == 13.33
    assert round(prs.slide_height.inches, 2) == 7.50
    assert "digitalsourcetype=" in (prs.core_properties.keywords or "")

    ai_rec = {
        "company": "AICo",
        "summary": bundle.summary(),
        "report_data": {**bundle.report_data, "ai_usage": {"extraction": "llm", "model": "claude-sonnet"}},
        "link": "/api/v1/chat/reports/0123456789abcdef/view",
    }
    ph_html = render_portfolio_home(build_portfolio_home([ai_rec]))
    assert "AI-assisted portfolio rollup" in ph_html
    assert "compositeWithTrainedAlgorithmicMedia" in ph_html
    assert 'id="heatFilter"' in ph_html

    monkeypatch.setenv("IMPACT_VISION_WEB_HOME", str(tmp_path / "webhome"))
    monkeypatch.setattr(storage, "_global_store", storage.AssessmentStore(tmp_path / "iv2.db"))
    rep = reports_api.create_report(sample_deck_path("solar").with_suffix(".md"))
    reports_api.sign_off_report(rep["id"], "Jane Chan", note="Verified utility meter logs")
    report_file = next((reports_api.reports_dir() / rep["id"]).glob("*_impact_report.html"))
    assert "Jane Chan" in report_file.read_text(encoding="utf-8")

    client = TestClient(app)
    exported = client.get(f"/api/v1/chat/reports/{rep['id']}/export", params={"format": "html", "audience": "lp", "lang": "zh-HK"})
    assert exported.status_code == 200
    assert "attachment;" in exported.headers.get("content-disposition", "")
    assert "執行摘要" in exported.text

    chat_html = render_chat_html()
    assert 'id="signOffOverlay"' in chat_html
    assert 'id="vDownload"' in chat_html and 'id="vPrint"' in chat_html
    assert "allow-modals" in chat_html and "allow-same-origin" not in chat_html


def test_new_2025_2026_standards_and_verdict_moving_dd(tmp_path: Path) -> None:
    from impact_vision.cli import app
    from impact_vision.impact.assurance import assess_issa5000_readiness
    from impact_vision.impact.dd_checklist import select_questions_for_document
    from impact_vision.impact.frameworks.b_corp_v2 import assess_b_corp_v2
    from impact_vision.impact.frameworks.hk_pack import assess_hk_pack
    from impact_vision.impact.frameworks.hkfrs_s2 import hkfrs_s2_gap
    from impact_vision.impact.frameworks.impact_frontiers_norms import assess_iprn_alignment
    from impact_vision.impact.frameworks.iso_53001 import assess_iso_53001_readiness
    from impact_vision.impact.frameworks.uk_sdr_impact import assess_uk_sdr_impact
    from impact_vision.impact.knowledge import freshness_report
    from impact_vision.impact.standards_registry import default_standards_registry
    from impact_vision.tools.base import ToolExecutionContext
    from impact_vision.tools.impact.framework_tool import FrameworkInput, FrameworkTool

    fresh = freshness_report()
    assert fresh.ok, fresh.summary()

    reg = default_standards_registry()
    for std_id in ("ISO_53001", "B_CORP_V2", "IMPACT_FRONTIERS_IPRN", "HKFRS_S2", "FCA_SDR", "ISSA_5000"):
        assert reg.get(std_id) is not None

    iso = assess_iso_53001_readiness(
        document_text=(
            "Our board oversees the SDG 7 and SDG 13 policy across the value chain and stakeholder consultation. "
            "Double materiality and Theory of Change set a 2024 baseline and 2030 targets, including DNSH negative impacts. "
            "Staff receive impact measurement training with a documented audit trail and grievance channel. "
            "Investment due diligence, exclusion screening, shareholder covenants, and UNGP human rights checks apply. "
            "Annual monitoring compares expected vs actual results with BlueMark independent verification and management review. "
            "Corrective action and remediation drive continual improvement and exit impact durability."
        ),
        reported_metrics={"OI1075": "1", "PI4060": "50000", "OI4112": "120"},
    )
    assert iso["overall_readiness_pct"] >= 80
    assert iso["readiness_tier"] == "audit_ready"

    bcorp_doc = (
        "Founded in 2019 as a public benefit corporation with stakeholder governance in our articles and UNGP risk assessment. "
        "Board reviews our social mission and stakeholder consultation annually. "
        "All staff earn a living wage with written contracts, OHS tracking, and annual employee engagement surveys. "
        "Our JEDI programme tracks women in leadership and pay gap equity for underrepresented groups. "
        "Human rights policy prohibits forced labour with supplier code audits and a grievance hotline. "
        "We report Scope 1 and Scope 2 emissions with a 1.5C SBTi climate transition plan. "
        "Circular recycling, water stewardship, and renewable energy protect biodiversity. "
        "We join open-source industry collective action, responsible lobbying, and anti-corruption tax governance."
    )
    small_res = assess_b_corp_v2(document_text=bcorp_doc, size_tier="micro_small")
    large_res = assess_b_corp_v2(document_text=bcorp_doc, size_tier="large")
    assert small_res["certification_ready"] is True
    assert large_res["certification_ready"] is False

    iprn = assess_iprn_alignment(
        document_text=(
            "FY2026 annual impact report covering all 12 portfolio holdings. "
            "Our impact thesis and Theory of Change target underserved smallholders aligned with SDG 2 and IRIS+. "
            "Pre-investment IC gate due diligence, NESTA evidence quality provenance, and OPIM 8 responsible exit apply. "
            "Expected vs actual baseline comparison across Five Dimensions in natural units by stakeholder explains underperforming variances. "
            "Investor contribution via active engagement, flexible capital, and ESG action plan covenants is separated from enterprise contribution. "
            "Adverse impact incidents and remediation are disclosed, signed off by Jane Chan under EU AI Act rules, with ISSA 5000 external assurance."
        )
    )
    assert iprn["coverage_pct"] == 100.0

    hk_doc = (
        "The Sustainability Committee and Board oversee climate risks and management's role in climate resilience. "
        "Physical risks and transition risks across short, medium and long-term horizons in our supply chain and green steel transition plan. "
        "Scenario analysis under 1.5C NGFS informs financial effects on cash flows and green CapEx, integrated in ERM. "
        "Scope 1 is 1,200 tCO2e, Scope 2 is 800 tCO2e, Scope 3 Category 15 financed emissions via PCAF. "
        "This report complies with HKFRS S2."
    )
    s2 = hkfrs_s2_gap(hk_doc, lang="en")
    assert s2["coverage_pct"] >= 65
    assert s2["warnings"]
    s2_zh = hkfrs_s2_gap("董事會及可持續發展委員會監察氣候實體風險、轉型風險及範圍一、範圍二二氧化碳當量排放。", lang="zh-HK")
    assert any("管治" in p["label"] for p in s2_zh["pillars"].values())

    pack = assess_hk_pack(hk_doc + " Flood defence and green data centre PUE 1.18.", company_name="HK Green Holdings", issuer="largecap")
    cand_ids = {c["activity_id"] for c in pack["hk_taxonomy"]["candidates"]}
    assert {"HK-MF-1", "HK-AD-1", "HK-IC-1"} <= cand_ids
    assert pack["assurance_standard"] == "HKSSA5000"

    report_path = tmp_path / "hk_report.md"
    report_path.write_text(hk_doc, encoding="utf-8")
    runner = CliRunner()
    assert runner.invoke(app, ["framework", "hkfrs-s2", str(report_path)]).exit_code == 0
    assert runner.invoke(app, ["framework", "hk-pack", str(report_path), "--issuer", "largecap"]).exit_code == 0

    sdr_fail = assess_uk_sdr_impact(
        fund_name="Albion Impact Growth Fund",
        document_text="Impact thesis and Theory of Change targeting underserved patients.",
        structured_inputs={"pct_qualifying_assets": 55.0},
    )
    assert not sdr_fail["label_eligible"]
    assert sdr_fail["naming_rule_violation"] is True

    sdr_pass = assess_uk_sdr_impact(
        fund_name="Albion Impact Growth Fund",
        document_text=(
            "Pre-defined positive measurable impact objective and Theory of Change for underserved households aligned with SDG 7. "
            "82% qualifying sustainable assets; remaining liquidity assets pass exclusion minimum safeguards with no conflict. "
            "Investor contribution through active engagement, IC gate governance, carry linked to impact, covenants, annual monitoring, "
            "Five Dimensions expected vs actual baseline reporting, negative impact disclosure, OPIM, BlueMark independent verification, "
            "exit impact durability, and a formal escalation plan."
        ),
        reported_metrics={"PI4060": "42000"},
        structured_inputs={"pct_qualifying_assets": 82.0},
    )
    assert sdr_pass["label_eligible"] is True
    assert sdr_pass["naming_rule_violation"] is False
    assert sdr_pass["bluemark_fund_id"]["tier"] in {"Gold", "Platinum"}

    issa_hk = assess_issa5000_readiness(
        document_text=(
            "Prepared under HKFRS S2 and IRIS+ criteria with reporting boundary, double materiality stakeholder consultation, "
            "internal control hash-chain audit trail, Scope 3 value chain P10/P50/P90 uncertainty estimation, "
            "2024 base year transition plan assumptions, negative impact substantiation, and automated analysis signed off by Jane Chan."
        ),
        jurisdiction="HK",
        level="limited",
    )
    assert issa_hk["standard"] == "HKSSA5000"
    assert issa_hk["engagement_ready"] is True

    ft = FrameworkTool()
    ctx = ToolExecutionContext(cwd=tmp_path)
    for fw_key in ("hkfrs_s2", "hk_pack", "iso_53001", "b_corp_v2", "impact_frontiers", "uk_sdr_impact", "issa_5000"):
        listed = asyncio.run(ft.execute(FrameworkInput(framework=fw_key, action="list"), ctx))  # type: ignore[arg-type]
        assert not listed.is_error, fw_key
        assessed = asyncio.run(
            ft.execute(FrameworkInput(framework=fw_key, action="assess", document_text=hk_doc), ctx)  # type: ignore[arg-type]
        )
        assert not assessed.is_error, fw_key

    base_qs = select_questions_for_document("Solar kits for rural homes.", max_questions=5)
    plan_qs = select_questions_for_document(
        "Solar kits for rural homes.",
        max_questions=5,
        plan=[{"kind": "comparison", "action": "Add comparison group"}],
    )
    assert plan_qs[0].category in {"contribution", "theory_of_change"}
    assert [q.id for q in base_qs] != [q.id for q in plan_qs] or base_qs[0].category in {"contribution", "theory_of_change"}


def test_sfdr2_provisional_agreement_asean_tnfd_pcaf_icma_and_catalytic_stack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from typer.testing import CliRunner

    from impact_vision.cli import app
    from impact_vision.impact import storage
    from impact_vision.impact.blended_finance import design_catalytic_stack
    from impact_vision.impact.frameworks.asean_taxonomy import assess_asean_taxonomy
    from impact_vision.impact.frameworks.edci import assess_edci_2027_readiness, get_edci_metrics
    from impact_vision.impact.frameworks.icma_impact import assess_icma_impact
    from impact_vision.impact.frameworks.sfdr_pai import SFDR2Input, classify_sfdr2_category
    from impact_vision.impact.frameworks.sfdr_recast import (
        PortfolioHolding,
        SFDRv2Category,
        classify_sfdr_v2,
    )
    from impact_vision.impact.frameworks.tnfd import assess_nature_disclosures
    from impact_vision.impact.pipeline import sample_deck_path
    from impact_vision.tools.base import ToolExecutionContext
    from impact_vision.tools.impact.framework_tool import FrameworkInput, FrameworkTool
    from impact_vision.tools.impact.impact_linked_finance_tool import (
        ImpactLinkedFinanceInput,
        ImpactLinkedFinanceTool,
    )

    # 1. SFDR 2.0 Nov 2026 provisional agreement: >=20% Taxonomy CapEx floor + naming gate + AIF opt-out
    bad_transition = classify_sfdr_v2(
        [
            PortfolioHolding(
                name="GasGridTransitionCo",
                weight=0.80,
                follows_esg_strategy=True,
                sector_flags=["gas_50pct"],
                taxonomy_capex_share=0.12,
                has_paris_phaseout_plan=True,
            ),
            PortfolioHolding(name="Cash", weight=0.20, follows_esg_strategy=False),
        ],
        SFDRv2Category.TRANSITION,
        position="provisional_agreement",
        fund_name="Euro Climate Transition Fund",
    )
    assert not bad_transition.eligible
    assert any(b.exclusion_id == "fossil_taxonomy_capex_below_20pct" for b in bad_transition.exclusion_breaches)
    assert not bad_transition.naming_gate_compliant

    good_transition = classify_sfdr_v2(
        [
            PortfolioHolding(
                name="GasGridTransitionCo",
                weight=0.80,
                follows_esg_strategy=True,
                sector_flags=["gas_50pct"],
                taxonomy_capex_share=0.28,
                taxonomy_capex_increasing=True,
                has_paris_phaseout_plan=True,
            )
        ],
        SFDRv2Category.TRANSITION,
        position="provisional_agreement",
        fund_name="Euro Climate Transition Fund",
    )
    assert good_transition.eligible is True
    assert good_transition.naming_gate_compliant is True
    assert good_transition.mandatory_pai_focus == ["ghg_emissions", "fossil_fuel_exposure"]

    sig_prev = classify_sfdr2_category(
        SFDR2Input(
            has_transition_plan=True,
            pct_strategy_aligned=78,
            position="provisional_agreement",
            fossil_taxonomy_capex_pct_min=10.0,
            professional_aif_opt_out=True,
        )
    )
    assert any("20% floor" in f for f in sig_prev.exclusion_flags)
    assert any("professional-only AIF" in c for c in sig_prev.caveats)

    # 2. ASEAN Taxonomy v3 & MAS TRACTION Transition Credits
    asean_green = assess_asean_taxonomy(
        sector="Energy",
        document_text=(
            "Utility-scale solar photovoltaic and battery storage microgrid with full DNSH environmental impact assessment, "
            "remedial measure contingency plan, and ILO human rights and worker safety safeguards."
        ),
    )
    assert asean_green["traffic_light"] == "GREEN"

    asean_coal = assess_asean_taxonomy(
        sector="Energy",
        document_text=(
            "Managed coal phase-out and early retirement of a CFPP by 2035 via PPA amendment, "
            "with 100% clean energy replacement on the same grid, entity-level transition plan and facility just transition worker retraining, "
            "permanent shutdown with ICVCM no-leakage verification, and blended finance viability gap additionality under DNSH."
        ),
    )
    assert asean_coal["traffic_light"] == "AMBER"
    assert asean_coal["transition_credits_applicable"] is True
    assert asean_coal["transition_credits_integrity_pct"] == 100.0

    asean_red = assess_asean_taxonomy(document_text="Financing greenfield coal plant and coal mine expansion.")
    assert asean_red["traffic_light"] == "RED"

    # 3. ISSB Nature Exposure Draft (Oct 2026) & TNFD v1.0 LEAP
    nature = assess_nature_disclosures(
        company_name="BioAgri",
        document_text=(
            "Board sustainability committee and Chief Sustainability Officer oversee nature-related dependencies and ecosystem services. "
            "Free, prior and informed consent (FPIC) with Indigenous Peoples and local communities at priority locations near Key Biodiversity Areas. "
            "LEAP locate and ENCORE water withdrawal and pollination evaluation inform regenerative supply chain financial planning and WWF Risk Filter scenarios. "
            "Site-level EIA, EUDR upstream deforestation traceability, avoid, minimise, restore mitigation hierarchy, integrated risk management, "
            "12,000 hectares restored, and Kunming-Montreal GBF Target 15 nature-positive target."
        ),
        reported_metrics={"PI6887": "12000", "PD6424": "3"},
    )
    assert nature["coverage_pct"] >= 85.0
    assert nature["fpic_iplc_addressed"] is True
    assert nature["gbf_target_15_ready"] is True

    # 4. ICMA Harmonised Impact Reporting & SLBP
    icma_uop = assess_icma_impact(
        document_text=(
            "Green bond framework with eligible green project use of proceeds, Sustainable Finance Committee project evaluation and exclusion criteria, "
            "ring-fenced proceeds register, Second Party Opinion and annual impact report disclosing pro-rata financed share, "
            "ex-ante expected vs ex-post actual MWh generated and tCO2e avoided, plus green enabling no carbon lock-in safeguards."
        ),
        reported_metrics={"OI4112": "8500"},
    )
    assert icma_uop["instrument_mode"] == "use_of_proceeds"
    assert icma_uop["overall_readiness_pct"] == 100.0

    icma_slb = assess_icma_impact(
        document_text=(
            "Sustainability-linked loan with core and material KPIs from the ICMA KPI registry, ambitious SPTs beyond business-as-usual, "
            "25 bps margin ratchet coupon step-up, annual SPT progress report, and mandatory ISSA 5000 independent verification."
        ),
        instrument_mode="sustainability_linked",
    )
    assert icma_slb["sustainability_linked_pct"] == 100.0

    # 5. Catalytic Capital Stack (Convergence 4Cs & IFC DFI Principle 2) + EDCI 2027 preview
    stack = design_catalytic_stack(
        deal_name="ASEAN Clean Grid Facility",
        senior_commercial_usd=60_000_000,
        mezzanine_dfi_usd=25_000_000,
        catalytic_first_loss_usd=10_000_000,
        technical_assistance_grant_usd=2_000_000,
        guarantee_coverage_usd=5_000_000,
        expected_portfolio_loss_pct=8.0,
        fragile_or_ldc_market=True,
        risks_addressed=["country", "currency", "credit", "climate"],
    )
    assert stack.private_mobilization_ratio == 5.0
    assert stack.minimum_concessionality_status == "optimal"
    assert all(stack.four_cs_coverage.values())

    ilf_tool = ImpactLinkedFinanceTool()
    ctx = ToolExecutionContext(cwd=tmp_path)
    ilf_res = asyncio.run(
        ilf_tool.execute(
            ImpactLinkedFinanceInput(
                action="design_catalytic_stack",
                payload={
                    "deal_name": "OverSubsidizedTest",
                    "senior_commercial_usd": 10_000_000,
                    "catalytic_first_loss_usd": 10_000_000,
                    "expected_portfolio_loss_pct": 2.0,
                },
            ),
            ctx,
        )
    )
    assert not ilf_res.is_error
    assert ilf_res.metadata["minimum_concessionality_status"] == "potential_over_subsidy"

    assert len(get_edci_metrics()) == 19
    # 19 + AI use + PCAF prompt + emissions trajectory + voluntary + involuntary turnover
    assert len(get_edci_metrics(include_2027_preview=True)) == 24
    edci_2027 = assess_edci_2027_readiness(
        document_text="Board responsible AI governance policy with human-in-the-loop controls and EVIC PCAF attribution."
    )
    assert edci_2027["ai_policy_response_status"] == "unverified_mention"
    assert edci_2027["ai_governance_ready"] is False and edci_2027["pcaf_attribution_ready"] is False

    # 6. FrameworkTool, CLI `framework assess` + `diff`, and REST `/api/v1/assessments/diff`
    ft = FrameworkTool()
    for fw_key in ("asean_taxonomy", "tnfd", "issb_nature", "pcaf", "icma_impact"):
        listed = asyncio.run(ft.execute(FrameworkInput(framework=fw_key, action="list"), ctx))  # type: ignore[arg-type]
        assert not listed.is_error, fw_key
        assessed = asyncio.run(
            ft.execute(
                FrameworkInput(framework=fw_key, action="assess", sector="energy", document_text="Solar microgrid Scope 1 120 tCO2e."),  # type: ignore[arg-type]
                ctx,
            )
        )
        assert not assessed.is_error, fw_key

    runner = CliRunner()
    cli_fw = runner.invoke(app, ["framework", "assess", "asean_taxonomy", str(sample_deck_path("solar"))])
    assert cli_fw.exit_code == 0 and "Traffic-Light Classification" in cli_fw.output
    cli_diff = runner.invoke(app, ["diff", str(sample_deck_path("solar")), str(sample_deck_path("microfinance")), "--json"])
    assert cli_diff.exit_code == 0 and "expected_impact_p50" in cli_diff.output
    cli_diff_txt = runner.invoke(app, ["diff", str(sample_deck_path("solar")), str(sample_deck_path("solar"))])
    assert cli_diff_txt.exit_code == 0 and "Assessment Longitudinal Diff" in cli_diff_txt.output

    monkeypatch.setenv("IMPACT_VISION_WEB_HOME", str(tmp_path / "web2"))
    monkeypatch.setattr(storage, "_global_store", storage.AssessmentStore(tmp_path / "iv2.db"))
    from impact_vision.web.app import app as web_app

    client = TestClient(web_app)
    eu_alias = client.post(
        "/api/v1/framework",
        json={"framework": "eu_tax", "action": "list"},
    )
    assert eu_alias.status_code == 200
    diff_resp = client.post(
        "/api/v1/assessments/diff",
        json={
            "older": {"summary": {"verdict": "evidence_plan", "expected_impact_p50": 100.0, "evidence_quality": 2.0}},
            "newer": {"summary": {"verdict": "advance", "expected_impact_p50": 240.0, "evidence_quality": 3.5}},
        },
    )
    assert diff_resp.status_code == 200 and diff_resp.json()["expected_impact_p50"]["delta"] == 140.0


def test_sbti_finz_pacm_article_64_and_giin_compass(tmp_path: Path) -> None:
    from datetime import date

    from impact_vision.impact.carbon_credit_integrity import CarbonCredit, normalize_program, screen_credits
    from impact_vision.impact.frameworks.giin_compass import (
        CompassIndicatorInput,
        assess_giin_compass,
        compute_compass_indicator,
    )
    from impact_vision.impact.frameworks.sbti import (
        PEHoldingClimateInput,
        SBTiFINZInput,
        assess_sbti_finz,
    )
    from impact_vision.tools.base import ToolExecutionContext
    from impact_vision.tools.impact.framework_tool import FRAMEWORK_CATALOG, FrameworkInput, FrameworkTool

    # 1. SBTi FINZ V1.0 for PE / Impact Funds (>=25% + board seat boundary, 24m grace window, fossil halt)
    finz_aligned = assess_sbti_finz(
        SBTiFINZInput(
            fund_name="Asia Climate Growth Fund II",
            near_term_portfolio_coverage_2030_pct=65.0,
            portfolio_coverage_2040_pct=100.0,
            net_zero_target_year=2045,
            fossil_expansion_halt_policy=True,
            deforestation_flag_policy=True,
            pe_24m_onboarding_policy=True,
            pcaf_cat15_inventory_disclosed=True,
            gp_scope1_2_15c_aligned=True,
            holdings=[
                PEHoldingClimateInput(
                    name="SolarGridCo",
                    ownership_pct=35.0,
                    board_seat=True,
                    months_since_acquisition=36,
                    invested_value_usd=15_000_000,
                    has_sbti_validated_target=True,
                ),
                PEHoldingClimateInput(
                    name="NewBatteryDeal",
                    ownership_pct=30.0,
                    board_seat=True,
                    months_since_acquisition=12,
                    invested_value_usd=10_000_000,
                    has_sbti_validated_target=False,
                    onboarding_exclusion_eligible=True,
                ),
                PEHoldingClimateInput(
                    name="MinoritySeedCo",
                    ownership_pct=8.0,
                    board_seat=False,
                    months_since_acquisition=40,
                    invested_value_usd=2_000_000,
                ),
            ],
        ),
        today=date(2026, 12, 5),
    )
    assert finz_aligned.overall_alignment == "screen_met"
    assert finz_aligned.pillars_passed == 5
    assert finz_aligned.in_scope_pe_holdings == 2
    assert finz_aligned.grace_period_holdings == 1
    assert finz_aligned.active_pe_alignment_pct == 100.0
    assert "without a specified end date" in finz_aligned.transition_window_note

    finz_breach = assess_sbti_finz(
        SBTiFINZInput(
            fund_name="LegacyEnergyFund",
            holdings=[
                PEHoldingClimateInput(
                    name="CoalExpansionHoldCo",
                    ownership_pct=40.0,
                    board_seat=True,
                    months_since_acquisition=30,
                    fossil_fuel_expansion=True,
                )
            ],
        ),
        today=date(2027, 2, 1),
    )
    assert finz_breach.overall_alignment == "screen_failed"
    assert not finz_breach.fossil_policy_pass
    assert "without a specified end date" in finz_breach.transition_window_note

    # 2. Paris Agreement Article 6.4 (PACM / 6.4ERs) & ICVCM CCP methodology screening
    assert normalize_program("Article 6.4") == "unfccc_pacm"
    pacm_high = screen_credits(
        [
            CarbonCredit(
                program="PACM",
                methodology_id="PACM-METH-001",
                vintage=2025,
                volume_tco2e=5000,
                article_6_authorized=True,
                corresponding_adjustment=True,
                omge_2pct_cancelled=True,
                sop_5pct_adaptation_levy=True,
                host_country_loa=True,
                project_type="methane_capture",
            )
        ]
    )
    assert pacm_high.credit_score >= 85
    assert pacm_high.vcmi_claim_tier == "compliant"
    assert "UNFCCC Paris Agreement Article 6.4 (PACM)" in pacm_high.citations

    pacm_mcu = screen_credits(
        [
            CarbonCredit(
                program="6.4ERs",
                methodology_id="PACM-METH-002",
                vintage=2025,
                volume_tco2e=1000,
                corresponding_adjustment=False,
                omge_2pct_cancelled=False,
                sop_5pct_adaptation_levy=False,
            )
        ]
    )
    assert any("OMGE" in f for f in pacm_mcu.flags)
    assert any("Share of Proceeds" in f for f in pacm_mcu.flags)
    assert any("mitigation contribution unit" in f for f in pacm_mcu.flags)

    rejected_cdm = screen_credits(
        [
            CarbonCredit(
                program="verra",
                methodology_id="ACM-0002",
                vintage=2022,
                volume_tco2e=2000,
                project_type="grid_solar",
            )
        ]
    )
    assert rejected_cdm.ccp_status == "not_eligible"
    assert rejected_cdm.vcmi_claim_tier == "non_compliant"
    assert any("CCP-rejected methodology" in f for f in rejected_cdm.flags)

    # 3. GIIN COMPASS (Scale · Pace · Efficiency)
    ind = compute_compass_indicator(
        CompassIndicatorInput(
            metric_id="PI4060",
            metric_name="Underserved Smallholder Clients",
            unit="farmers",
            baseline_value=10_000,
            actual_value=22_000,
            elapsed_years=2.0,
            target_value=30_000,
            target_horizon_years=5.0,
            capital_deployed_usd=4_000_000,
            investor_attribution_share=0.5,
        )
    )
    assert ind.scale_net_change == 12_000.0
    assert ind.pace_annualized_change == 6_000.0
    assert ind.pace_required_annual_change == 4_000.0
    assert ind.pace_ratio == 1.5
    assert ind.pace_status == "on_or_ahead"
    assert ind.efficiency_per_1m_usd == 1_500.0

    compass_res = assess_giin_compass(
        document_text="Verified IRIS+ metrics with pre-investment baseline, 2030 SDG target trajectory, and pro-rata capital deployed.",
        structured_inputs={
            "indicators": [
                {
                    "metric_id": "PI4060",
                    "unit": "farmers",
                    "baseline_value": 10000,
                    "actual_value": 22000,
                    "elapsed_years": 2.0,
                    "target_value": 30000,
                    "target_horizon_years": 5.0,
                    "capital_deployed_usd": 4_000_000,
                },
                {
                    "metric_id": "OI4112",
                    "unit": "tCO2e",
                    "direction": "lower_is_better",
                    "baseline_value": 5000,
                    "actual_value": 3000,
                    "elapsed_years": 2.0,
                    "target_value": 1000,
                    "target_horizon_years": 5.0,
                    "capital_deployed_usd": 4_000_000,
                },
            ]
        },
    )
    assert compass_res["readiness_pct"] == 100.0
    assert compass_res["cross_outcome_aggregation_blocked"] is True

    # 4. FrameworkTool catalog & execution for sbti_finz and giin_compass
    assert len(FRAMEWORK_CATALOG) == 38
    ctx = ToolExecutionContext(cwd=tmp_path)
    ft = FrameworkTool()
    for fw_key in ("sbti_finz", "giin_compass"):
        listed = asyncio.run(ft.execute(FrameworkInput(framework=fw_key, action="list"), ctx))  # type: ignore[arg-type]
        assert not listed.is_error, fw_key
        assessed = asyncio.run(
            ft.execute(
                FrameworkInput(
                    framework=fw_key,
                    action="assess",
                    document_text="No new coal, zero deforestation, 25% ownership board seat, 2030 portfolio coverage, net-zero by 2050, PCAF EVIC, IRIS+ baseline and per $1M invested.",
                ),
                ctx,
            )
        )
        assert not assessed.is_error, fw_key
