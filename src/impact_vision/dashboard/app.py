"""Impact Vision Streamlit Dashboard.

Launch with: streamlit run src/impact_vision/dashboard/app.py
"""

from __future__ import annotations


import streamlit as st
import plotly.graph_objects as go
import plotly.express as px
import pandas as pd

st.set_page_config(page_title="Impact Vision", page_icon="🌍", layout="wide")


def _check_auth() -> bool:
    """Optional basic auth via environment variables or Streamlit secrets.

    Set both IMPACT_VISION_USERNAME and IMPACT_VISION_PASSWORD env vars, or
    add them under ``[dashboard]`` in ``.streamlit/secrets.toml``:

        [dashboard]
        username = "admin"
        password = "your-secure-password"

    If *neither* is set, the dashboard runs without authentication. If only
    one of them is set, the dashboard refuses to start to avoid the previous
    "set password but no username" footgun, which silently disabled auth.
    """
    import os
    import secrets

    username = os.environ.get("IMPACT_VISION_USERNAME", "")
    password = os.environ.get("IMPACT_VISION_PASSWORD", "")

    if not username and not password:
        try:
            username = st.secrets.get("dashboard", {}).get("username", "")
            password = st.secrets.get("dashboard", {}).get("password", "")
        except Exception:
            pass

    if not username and not password:
        return True

    if not username or not password:
        st.title("Impact Vision - Configuration error")
        st.error(
            "Dashboard auth is partially configured. Set BOTH "
            "IMPACT_VISION_USERNAME and IMPACT_VISION_PASSWORD (or remove both) "
            "before starting the dashboard."
        )
        return False

    if "authenticated" not in st.session_state:
        st.session_state.authenticated = False

    if st.session_state.authenticated:
        return True

    st.title("Impact Vision - Login")
    with st.form("login_form"):
        user_input = st.text_input("Username")
        pass_input = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Login")
        if submitted:
            # Constant-time comparisons defeat the timing-attack class of
            # exploits that the older direct ``==`` form was vulnerable to.
            user_ok = secrets.compare_digest(user_input.encode("utf-8"), username.encode("utf-8"))
            pass_ok = secrets.compare_digest(pass_input.encode("utf-8"), password.encode("utf-8"))
            if user_ok and pass_ok:
                st.session_state.authenticated = True
                st.rerun()
            else:
                st.error("Invalid credentials")
    return False


# Lazy imports to avoid circular issues
@st.cache_resource
def _load_store():
    from impact_vision.impact.database import get_metric_store

    return get_metric_store()


@st.cache_resource
def _load_dd_checklist():
    from impact_vision.impact.dd_checklist import load_checklist

    return load_checklist()


def main():
    if not _check_auth():
        return

    st.title("Impact Vision Dashboard")
    st.caption("Screen decks, score companies and review a portfolio — no AI model or API key needed. "
               "For the conversational agent, run `impact-vision serve-web`.")

    tabs = st.tabs(
        [
            "Company Assessment",
            "IRIS+ Catalog",
            "DD Checklist",
            "Framework Scan",
            "ESG Toolbox",
            "Portfolio",
        ]
    )

    with tabs[0]:
        _company_assessment_tab()

    with tabs[1]:
        _iris_catalog_tab()

    with tabs[2]:
        _dd_checklist_tab()

    with tabs[3]:
        _framework_scan_tab()

    with tabs[4]:
        _esg_toolbox_tab()

    with tabs[5]:
        _portfolio_tab()


def _company_assessment_tab():
    st.header("Company Impact Assessment")
    mode = st.radio("Start from", ["A pitch deck or memo", "Data I enter"], horizontal=True,
                    key="assess_mode")
    if mode.startswith("A pitch"):
        _deck_assessment()
        return

    from impact_vision.dashboard.forms import (
        metric_id,
        metric_options,
        metrics_from_rows,
        sdg_numbers,
        sdg_options,
        sector_options,
    )

    store = _load_store()
    sectors = sector_options()
    sdgs = sdg_options()
    col1, col2 = st.columns(2)
    with col1:
        name = st.text_input("Company name", "BrightPath Finance")
        sector = st.selectbox("Sector", sectors, index=sectors.index("Financial Services")
                              if "Financial Services" in sectors else 0)
        description = st.text_area(
            "Description",
            "Digital microfinance platform for smallholder farmers and women-led micro-enterprises in Sub-Saharan Africa.",
        )
    with col2:
        themes = st.text_input("Impact themes (comma-separated)", "Financial Inclusion")
        sdg_labels = st.multiselect("SDGs the company claims", sdgs,
                                    default=[o for o in sdgs if sdg_numbers([o])[0] in (1, 5, 8, 10)])

    st.markdown("**Reported metrics** — pick IRIS+ metrics by name, then type each value with its unit.")
    defaults = {"PI4060": "45,000 clients", "OI8869": "180", "OI6213": "85", "OI1571": "12",
                "OI1479": "120"}
    options = metric_options(store, ids=defaults)
    chosen = st.multiselect("Metrics", options, default=[o for o in options if metric_id(o) in defaults],
                            placeholder="Type to search 787 IRIS+ metrics by name")
    table = st.data_editor(
        pd.DataFrame({"Metric": chosen, "Value": [defaults.get(metric_id(c), "") for c in chosen]}),
        disabled=["Metric"], hide_index=True, use_container_width=True, key="metric_values",
    )

    if st.button("Run Assessment", type="primary"):
        from impact_vision.impact.models import Company
        from impact_vision.impact.five_dimensions import assess_five_dimensions
        from impact_vision.impact.sdg_mapper import map_sdg_alignment
        from impact_vision.impact.gap_analysis import analyze_gaps
        from impact_vision.impact.benchmarks import compare_to_benchmark

        theme_list = [t.strip() for t in themes.split(",") if t.strip()]
        sdg_list = sdg_numbers(sdg_labels)
        reported = metrics_from_rows(table)

        company = Company(
            name=name,
            sector=sector,
            description=description,
            impact_themes=theme_list,
            sdg_claims=sdg_list,
            reported_metrics=reported,
        )

        col_a, col_b = st.columns(2)

        with col_a:
            st.subheader("5 Dimensions of Impact")
            fd = assess_five_dimensions(company, store)

            dims = ["What", "Who", "How Much", "Contribution", "Risk"]
            scores = [
                fd.what.score,
                fd.who.score,
                fd.how_much.score,
                fd.contribution.score,
                fd.risk.score,
            ]

            fig = go.Figure(
                data=go.Scatterpolar(
                    r=scores + [scores[0]],
                    theta=dims + [dims[0]],
                    fill="toself",
                    fillcolor="rgba(25,118,210,0.12)",
                    line=dict(color="#1976d2", width=2.5),
                    marker=dict(size=7, color="#1976d2"),
                    name="Score",
                )
            )
            fig.update_layout(
                polar=dict(radialaxis=dict(visible=True, range=[0, 5])),
                showlegend=False,
                height=380,
                margin=dict(l=60, r=60, t=30, b=30),
            )
            st.plotly_chart(fig, use_container_width=True)

            st.metric("Overall Score", f"{fd.overall_score:.1f}/5", fd.overall_grade)

        with col_b:
            st.subheader("SDG Alignment")
            alignments = map_sdg_alignment(company, store)
            top = [a for a in alignments if a.score > 0]

            sdg_colors_map = {
                1: "#E5243B",
                2: "#DDA63A",
                3: "#4C9F38",
                4: "#C5192D",
                5: "#FF3A21",
                6: "#26BDE2",
                7: "#FCC30B",
                8: "#A21942",
                9: "#FD6925",
                10: "#DD1367",
                11: "#FD9D24",
                12: "#BF8B2E",
                13: "#3F7E44",
                14: "#0A97D9",
                15: "#56C02B",
                16: "#00689D",
                17: "#19486A",
            }

            if top:
                sdg_df = pd.DataFrame(
                    [
                        {
                            "SDG": f"SDG {a.goal}",
                            "Score": a.score,
                            "Confidence": a.confidence,
                            "Color": sdg_colors_map.get(a.goal, "#1976d2"),
                        }
                        for a in top
                    ]
                )
                fig2 = px.bar(
                    sdg_df,
                    x="SDG",
                    y="Score",
                    color_discrete_sequence=[sdg_colors_map.get(a.goal, "#1976d2") for a in top],
                    range_y=[0, 100],
                )
                fig2.update_traces(
                    marker_color=[sdg_colors_map.get(a.goal, "#1976d2") for a in top]
                )
                fig2.update_layout(
                    height=380, margin=dict(l=50, r=20, t=20, b=50), showlegend=False
                )
                st.plotly_chart(fig2, use_container_width=True)
            else:
                st.info("No SDG alignments detected. Report more IRIS+ metrics.")

        st.subheader("Gap Analysis")
        gaps = analyze_gaps(company, store)
        progress_val = gaps["coverage_percentage"] / 100
        st.progress(progress_val, text=f"Core Metric Set Coverage: {gaps['coverage_percentage']}%")

        col_m, col_g = st.columns(2)
        with col_m:
            st.write("**Reported Metrics**")
            for m in gaps.get("reported", []):
                st.write(f"- **{m['id']}**: {m['name']} = `{m.get('value', 'N/A')}`")
        with col_g:
            st.write("**Missing Metrics**")
            for m in gaps.get("missing", []):
                st.write(f"- **{m['id']}**: {m['name']}")

        if sector:
            from impact_vision.tools.impact.common import normalize_sector

            five_d_scores = {
                "what": fd.what.score,
                "who": fd.who.score,
                "how_much": fd.how_much.score,
                "contribution": fd.contribution.score,
                "risk": fd.risk.score,
            }
            # Normalise sector here too — the sector variable may carry
            # user-friendly labels like "Financial Services" that the
            # benchmark store keys via canonical short keys ("fintech").
            bm = compare_to_benchmark(
                normalize_sector(sector),
                five_d_scores,
                fd.overall_score,
                gaps["coverage_percentage"],
            )
            if bm.get("benchmark_available"):
                st.subheader("Sector Benchmark Comparison")
                st.caption(f"{bm['sector']} ({bm.get('sample_note', '')})")

                bm_dims = list(bm["dimensions"].keys())
                bm_actual = [bm["dimensions"][d]["actual"] for d in bm_dims]
                bm_bench = [bm["dimensions"][d]["benchmark"] for d in bm_dims]
                bm_labels = [d.replace("_", " ").title() for d in bm_dims]

                fig3 = go.Figure(
                    data=[
                        go.Bar(name="Your Score", x=bm_labels, y=bm_actual, marker_color="#1976d2"),
                        go.Bar(name="Benchmark", x=bm_labels, y=bm_bench, marker_color="#b0bec5"),
                    ]
                )
                fig3.update_layout(
                    barmode="group",
                    yaxis_range=[0, 5.5],
                    height=320,
                    margin=dict(l=40, r=20, t=20, b=40),
                    legend=dict(orientation="h", y=1.08),
                )
                st.plotly_chart(fig3, use_container_width=True)

                ov = bm["overall"]
                delta = ov["delta"]
                delta_str = f"+{delta:.1f}" if delta > 0 else f"{delta:.1f}"
                st.metric(
                    "Overall vs Benchmark",
                    f"{ov['actual']:.1f} vs {ov['benchmark']:.1f}",
                    delta_str,
                )

    with st.expander("Double-materiality matrix (v6)"):
        from impact_vision.impact.engagements.materiality import (
            ImpactMaterialityScore,
            MaterialityConfig,
            assess_materiality,
            materiality_matrix_payload,
        )

        topic = st.text_input("Materiality topic ID", "climate")
        m1, m2, m3, m4 = st.columns(4)
        scale = m1.slider("Scale", 0, 5, 4)
        scope = m2.slider("Scope", 0, 5, 4)
        irremediability = m3.slider("Irremediability", 0, 5, 4)
        likelihood = m4.slider("Likelihood", 0, 5, 5)
        scored = ImpactMaterialityScore(
            topic_id=topic,
            scale=scale,
            scope=scope,
            irremediability=irremediability,
            likelihood=likelihood,
        )
        materiality = assess_materiality([topic], [scored], [], MaterialityConfig())
        matrix = materiality_matrix_payload(materiality)
        st.plotly_chart(go.Figure(matrix), use_container_width=True)
        st.caption(
            f"Quadrant: {materiality[0].quadrant}; consequence: {materiality[0].disclosure_consequence}"
        )


def _deck_assessment():
    """Upload a deck → verdict, decision report and data downloads (no LLM needed)."""
    import tempfile
    from pathlib import Path

    import streamlit.components.v1 as components

    from impact_vision.dashboard.forms import sector_options
    from impact_vision.impact import exports
    from impact_vision.impact.pipeline import assess_file
    from impact_vision.impact.report_templates.decision_report import render_decision_report

    upload = st.file_uploader(
        "Pitch deck, memo or KPI sheet",
        type=["pdf", "docx", "pptx", "xlsx", "csv", "md", "txt"],
        help="Read locally; nothing is sent to a model.",
    )
    c1, c2, c3 = st.columns(3)
    name = c1.text_input("Company name (optional)", "", help="Detected from the document if empty")
    sector = c2.selectbox("Sector", ["Detect from the document", *sector_options()])
    geography = c3.text_input("Geography (optional)", "")

    if upload is not None and st.button("Assess deck", type="primary"):
        suffix = Path(upload.name).suffix.lower()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / f"upload{suffix}"
            path.write_bytes(upload.getvalue())
            with st.spinner("Reading and scoring the document…"):
                try:
                    bundle = assess_file(path, name=name, geography=geography, source_label=upload.name,
                                         sector="" if sector.startswith("Detect") else sector)
                except ValueError as exc:
                    st.error(f"Could not read {upload.name}: {exc}")
                    return
        st.session_state["deck_result"] = {"summary": bundle.summary(), "data": bundle.report_data}

    result = st.session_state.get("deck_result")
    if not result:
        st.info("Upload a PDF, Word, Markdown or text file. Try one of the sample decks in "
                "data/sample_decks.")
        return

    s, data = result["summary"], result["data"]
    st.subheader(s["company"])
    st.caption(" · ".join(x for x in (s.get("sector"), s.get("geography")) if x))
    k1, k2, k3, k4 = st.columns(4)
    gate_raw = str(s.get("gate") or "")
    gate_labels = {
        "READY FOR IC": "Ready for IC",
        "EVIDENCE PLAN REQUIRED": "Evidence plan",
        "FAILS THESIS": "Fails thesis",
        "INSUFFICIENT EVIDENCE": "Not ready",
        "PASS": "Pass",
        "WARN": "Conditional",
        "FAIL": "Fail",
    }
    gate = gate_labels.get(gate_raw, gate_raw.title() or "—")
    k1.metric("IC gate", gate, help=gate_raw.capitalize() if gate_raw else "")
    k2.metric(f"5 Dimensions · grade {s.get('five_d_grade') or '—'}", f"{s['five_d_score'] or 0:.1f} / 5")
    k3.metric(f"Greenwashing · {(s.get('greenwashing_class') or '').lower() or '—'}",
              f"{s['greenwashing_risk'] or 0:.0f} / 100")
    k4.metric("Top SDGs", ", ".join(str(g["goal"]) for g in s["top_sdgs"]) or "—")
    gate_callout = (
        st.success if gate_raw in {"PASS", "READY FOR IC"}
        else st.error if gate_raw in {"FAIL", "FAILS THESIS"}
        else st.warning
    )
    gate_callout(s["recommendation"])

    v1, v2 = st.columns(2)
    audience = v1.selectbox("Report edition", ["full", "ic", "lp", "regulator", "public"],
                            format_func=lambda a: {"full": "Full", "ic": "Investment committee",
                                                   "lp": "LP", "regulator": "Regulator",
                                                   "public": "Public"}[a])
    lang = v2.selectbox("Language", ["en", "zh-HK", "zh-CN"],
                        format_func=lambda x: {"en": "English", "zh-HK": "繁體中文",
                                               "zh-CN": "简体中文"}[x])
    html = render_decision_report(data, audience=audience, lang=lang)

    stem = "".join(c if c.isalnum() else "_" for c in s["company"].lower()).strip("_") or "company"
    d1, d2, d3, d4 = st.columns(4)
    d1.download_button("Report (HTML)", html, f"{stem}_impact_report.html", "text/html")
    try:
        import io

        buf = io.BytesIO()
        exports.build_workbook(data).save(buf)
        d2.download_button("Data (Excel)", buf.getvalue(), f"{stem}_data.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    except ImportError:
        d2.caption("Excel export needs openpyxl")
    d3.download_button("Data (CSV)", exports.to_csv(data).encode(exports.CSV_ENCODING), f"{stem}_data.csv",
                       "text/csv")
    d4.download_button("Data (JSON)", exports.to_json(data, slim=True), f"{stem}_data.json",
                       "application/json")
    components.html(html, height=1500, scrolling=True)


def _iris_catalog_tab():
    st.header("IRIS+ 5.3c Catalog")
    store = _load_store()

    search_col, filter_col = st.columns([2, 1])
    with search_col:
        query = st.text_input("Search metrics", "financial inclusion")
    with filter_col:
        sdg_filter = st.selectbox(
            "Filter by SDG",
            [None] + list(range(1, 18)),
            format_func=lambda x: f"SDG {x}" if x else "All",
        )

    if query:
        results = store.search(query, limit=20)
    elif sdg_filter:
        results = store.filter_by_sdg(sdg_filter)[:20]
    else:
        results = list(store.all_metrics())[:20]

    st.write(f"Showing {len(results)} metrics (of {store.count} total)")

    for m in results:
        with st.expander(f"{m.id}: {m.name}"):
            st.write(f"**Definition:** {m.definition}" if m.definition else "No definition")
            st.write(f"**Category:** {m.primary_impact_category}")
            st.write(f"**Section:** {m.section}")
            if m.sdg_goals:
                st.write(f"**SDGs:** {', '.join(f'SDG {g}' for g in m.sdg_goals)}")
            if m.dimensions.active_dimensions:
                st.write(f"**Dimensions:** {', '.join(m.dimensions.active_dimensions)}")


def _dd_checklist_tab():
    st.header("Impact Due Diligence Checklist")
    questions = _load_dd_checklist()

    cats = sorted(set(q.category for q in questions))
    selected_cats = st.multiselect("Filter by category", cats, default=[])
    priority_filter = st.selectbox("Priority", ["all", "high", "medium", "low"])

    filtered = questions
    if selected_cats:
        filtered = [q for q in filtered if q.category in selected_cats]
    if priority_filter != "all":
        filtered = [q for q in filtered if q.priority == priority_filter]

    st.write(f"Showing {len(filtered)} of {len(questions)} questions")

    doc_text = st.text_area("Paste document text to check coverage (optional)", height=100)

    if doc_text:
        from impact_vision.impact.dd_checklist import analyze_document_coverage

        cats_filter = selected_cats if selected_cats else None
        result = analyze_document_coverage(doc_text, categories=cats_filter)
        st.progress(result.coverage_pct / 100, text=f"Coverage: {result.coverage_pct}%")
        col_met1, col_met2, col_met3 = st.columns(3)
        with col_met1:
            st.metric("Addressed", len(result.addressed))
        with col_met2:
            st.metric("High-Priority Gaps", len(result.high_priority_gaps))
        with col_met3:
            st.metric("Avg Evidence Level", f"{result.avg_evidence_level:.1f}/5")

        if result.addressed:
            with st.expander(f"Addressed Questions ({len(result.addressed)})", expanded=False):
                for match in sorted(result.addressed, key=lambda m: -m.confidence):
                    ev_icon = {
                        1: "1\ufe0f\u20e3",
                        2: "2\ufe0f\u20e3",
                        3: "3\ufe0f\u20e3",
                        4: "4\ufe0f\u20e3",
                        5: "5\ufe0f\u20e3",
                    }.get(match.evidence_level, "")
                    st.write(f"**{match.question.id}**: {match.question.question}")
                    st.write(
                        f"Confidence: {match.confidence:.0%} | Evidence Level: {ev_icon} {match.evidence_label}"
                    )
                    if match.relevant_text_snippets:
                        st.caption(f'"{match.relevant_text_snippets[0][:150]}..."')
                    st.divider()

        if result.high_priority_gaps:
            with st.expander(
                f"High-Priority Gaps ({len(result.high_priority_gaps)})", expanded=True
            ):
                for q in result.high_priority_gaps:
                    st.write(f"**{q.id}**: {q.question}")
                    if q.follow_up:
                        st.caption(f"Follow-up: {q.follow_up}")

    for q in filtered:
        color = {"high": "🔴", "medium": "🟡", "low": "🟢"}.get(q.priority, "⚪")
        dim_tag = f" [{q.dimension}]" if q.dimension else ""
        with st.expander(f"{color} {q.id}: {q.question}{dim_tag}"):
            st.write(
                f"**Category:** {q.category} | **Phase:** {q.phase} | **Priority:** {q.priority}"
            )
            if q.follow_up:
                st.write(f"**Follow-up:** {q.follow_up}")
            if q.keywords:
                st.write(f"**Keywords:** {', '.join(q.keywords)}")


def _framework_scan_tab():
    st.header("Multi-Framework ESG Scan")

    description = st.text_area(
        "Company description for framework assessment",
        "We track Scope 1 and Scope 2 emissions and have renewable energy targets. "
        "We report employee diversity metrics and have board ESG oversight.",
    )
    sector = st.text_input("Sector (for SASB matching)", "Technology", key="fw_sector")

    if st.button("Run Framework Scan", type="primary"):
        from impact_vision.impact.assurance import assess_issa5000_readiness
        from impact_vision.impact.frameworks.b_corp_v2 import assess_b_corp_v2
        from impact_vision.impact.frameworks.edci import assess_edci_coverage
        from impact_vision.impact.frameworks.icma_impact import assess_icma_impact
        from impact_vision.impact.frameworks.impact_frontiers_norms import assess_iprn_alignment
        from impact_vision.impact.frameworks.iso_53001 import assess_iso_53001_readiness
        from impact_vision.impact.frameworks.sasb import match_sasb_industry
        from impact_vision.impact.frameworks.sfdr_pai import assess_sfdr_compliance
        from impact_vision.impact.frameworks.tcfd import assess_tcfd_alignment
        from impact_vision.impact.frameworks.theory_of_change import assess_toc_alignment
        from impact_vision.impact.frameworks.tnfd import assess_nature_disclosures
        from impact_vision.impact.frameworks.unpri import assess_unpri_alignment

        tcfd = assess_tcfd_alignment(description)
        sfdr = assess_sfdr_compliance(company_description=description)
        edci = assess_edci_coverage(company_description=description)
        unpri = assess_unpri_alignment(fund_description=description)
        toc = assess_toc_alignment(description=description)
        iso = assess_iso_53001_readiness(document_text=description)
        bcorp = assess_b_corp_v2(document_text=description)
        iprn = assess_iprn_alignment(document_text=description)
        issa = assess_issa5000_readiness(document_text=description)
        nature = assess_nature_disclosures(document_text=description, sector=sector)
        icma = assess_icma_impact(document_text=description)

        fw_names = [
            "TCFD/IFRS S2",
            "SFDR PAI",
            "EDCI",
            "UNPRI",
            "ToC",
            "ISO 53001",
            "B Corp V2",
            "Impact Frontiers",
            "ISSA 5000",
            "ISSB Nature/TNFD",
            "ICMA Impact",
        ]
        fw_pcts = [
            tcfd["overall_coverage"],
            sfdr["coverage_pct"],
            edci["coverage_pct"],
            unpri["overall_coverage"],
            toc["coverage_pct"],
            iso["overall_readiness_pct"],
            bcorp["readiness_pct"],
            iprn["coverage_pct"],
            issa["readiness_pct"],
            nature["coverage_pct"],
            icma["overall_readiness_pct"],
        ]
        fw_colors = [
            "#1976d2", "#7b1fa2", "#2e7d32", "#f57c00", "#00838f",
            "#1b5e20", "#4527a0", "#0277bd", "#ad1457", "#2e7d32", "#ef6c00",
        ]

        fig_overview = go.Figure(
            data=[
                go.Bar(
                    x=fw_names,
                    y=fw_pcts,
                    marker_color=fw_colors,
                    text=[f"{p}%" for p in fw_pcts],
                    textposition="outside",
                )
            ]
        )
        fig_overview.update_layout(
            yaxis=dict(range=[0, 110], title="Coverage %"),
            height=320,
            margin=dict(l=50, r=20, t=20, b=50),
            showlegend=False,
        )
        st.plotly_chart(fig_overview, use_container_width=True)

        col1, col2 = st.columns(2)

        with col1:
            st.subheader("TCFD / IFRS S2")
            st.progress(
                tcfd["overall_coverage"] / 100, text=f"{tcfd['overall_coverage']}% coverage"
            )
            for p in tcfd["pillars"]:
                st.write(
                    f"**{p['name']}**: {p['coverage_pct']}% ({len(p['addressed'])}/{p['total_disclosures']})"
                )

            st.subheader("SFDR PAI")
            st.progress(
                sfdr["coverage_pct"] / 100, text=f"{sfdr['coverage_pct']}% ({sfdr['addressed']}/14)"
            )

            st.subheader("UNPRI")
            st.progress(
                unpri["overall_coverage"] / 100,
                text=f"{unpri['overall_coverage']}% ({unpri['addressed_actions']}/{unpri['total_actions']})",
            )

        with col2:
            st.subheader("EDCI")
            st.progress(
                edci["coverage_pct"] / 100,
                text=f"{edci['coverage_pct']}% ({edci['addressed']}/{edci['total']})",
            )
            for cat, data in edci["by_category"].items():
                st.write(f"  {cat}: {data['coverage_pct']}%")

            st.subheader("SASB")
            matches = match_sasb_industry(sector, description)
            if matches:
                best = matches[0]
                st.write(f"Best match: **{best[0].industry}** ({best[0].sector})")
                st.write(f"Material topics: {len(best[0].topics)}")
                for t in best[0].topics[:5]:
                    st.write(f"  - {t.name} [{t.dimension}]")
            else:
                st.info("No SASB match found")

            st.subheader("Theory of Change")
            st.progress(
                toc["coverage_pct"] / 100,
                text=f"{toc['coverage_pct']}% ({toc['addressed']}/{toc['total_principles']})",
            )

    st.divider()
    st.subheader("Single-Framework Deep Dive (All 2025–2027 Standards)")
    from impact_vision.tools.impact.framework_tool import FRAMEWORK_CATALOG

    fw_options = {key: f"{name} ({key})" for key, name, _ in FRAMEWORK_CATALOG if key != "all"}
    chosen_fw = st.selectbox(
        "Choose a standard",
        list(fw_options.keys()),
        index=list(fw_options.keys()).index("iso_53001") if "iso_53001" in fw_options else 0,
        format_func=lambda k: fw_options[k],
        key="fw_deep_dive_key",
    )
    if st.button("Assess Selected Standard", key="fw_deep_dive_btn"):
        import asyncio
        from pathlib import Path
        from impact_vision.tools.base import ToolExecutionContext
        from impact_vision.tools.impact.framework_tool import FrameworkInput, FrameworkTool

        res = asyncio.run(
            FrameworkTool().execute(
                FrameworkInput(
                    framework=chosen_fw,  # type: ignore[arg-type]
                    action="assess",
                    sector=sector,
                    description=description[:600],
                    document_text=description,
                ),
                ToolExecutionContext(cwd=Path.cwd()),
            )
        )
        if res.is_error:
            st.warning(res.output)
        else:
            st.code(res.output, language="text")


def _esg_toolbox_tab():
    st.header("ESG Toolbox")

    from impact_vision.impact.toolbox import (
        TOOLBOX_CATEGORIES,
        assess_tool_readiness,
        build_toolbox_workflow_plan,
        get_toolbox_tool,
        list_toolbox_tools,
        search_toolbox_tools,
    )

    category_labels = {"all": "All", **{key: key.title() for key in TOOLBOX_CATEGORIES}}
    filter_col, search_col = st.columns([1, 2])
    with filter_col:
        category = st.selectbox(
            "Category", list(category_labels.keys()), format_func=lambda key: category_labels[key]
        )
    with search_col:
        query = st.text_input("Search modules", "carbon disclosure")

    category_arg = None if category == "all" else category
    modules = (
        search_toolbox_tools(query, category_arg) if query else list_toolbox_tools(category_arg)
    )
    if not modules:
        st.info("No matching modules.")
        return

    selected_id = st.selectbox(
        "Module",
        [tool.tool_id for tool in modules],
        format_func=lambda tool_id: get_toolbox_tool(tool_id).title,
    )
    selected_tool = get_toolbox_tool(selected_id)

    st.write(selected_tool.description)
    tag_cols = st.columns(3)
    tag_cols[0].metric("Requirements", len(selected_tool.requirements))
    tag_cols[1].metric("Methods", len(selected_tool.methods))
    tag_cols[2].metric("Indexed Records", len(selected_tool.source_index))

    col_context, col_evidence = st.columns(2)
    with col_context:
        company_description = st.text_area(
            "Company or product context",
            "Manufacturing exporter with Scope 1 and Scope 2 inventory, EU customers, supplier code of conduct, and audited utility data.",
            height=120,
        )
        sector = st.text_input("Sector", "Manufacturing")
        jurisdiction = st.text_input("Jurisdiction or market", "EU")
    with col_evidence:
        metrics_str = st.text_area(
            "Impact metrics (ID=value, one per line)",
            "OI4112=1200 tCO2e\nOI6697=2600 MWh",
            height=90,
        )
        product_code = st.text_input("Product/CN/HS code", "")
        supplier_profile = st.text_area("Supplier or site profile", "", height=70)

    reported_metrics = _parse_metric_lines(metrics_str)
    workflow = build_toolbox_workflow_plan(
        selected_tool,
        company_description=company_description,
        sector=sector,
        jurisdiction=jurisdiction,
        document_text=company_description,
        reported_metrics=reported_metrics,
        product_code=product_code,
        country=jurisdiction,
        supplier_profile=supplier_profile,
    )
    readiness = assess_tool_readiness(
        selected_tool,
        company_description=f"{company_description} {sector} {jurisdiction}",
        document_text=company_description,
        reported_metrics=reported_metrics,
        product_code=product_code,
        country=jurisdiction,
        supplier_profile=supplier_profile,
    )

    score_cols = st.columns(4)
    score_cols[0].metric("Readiness", f"{readiness.score_pct}%")
    score_cols[1].metric("Input Completion", f"{workflow.input_plan.completion_pct}%")
    score_cols[2].metric("Matched", len(readiness.matched_requirement_ids))
    score_cols[3].metric("Gaps", len(readiness.gap_requirement_ids))

    fig = go.Figure(
        data=[
            go.Bar(
                x=["Matched", "Missing"],
                y=[len(readiness.matched_requirement_ids), len(readiness.gap_requirement_ids)],
                marker_color=["#2e7d32", "#c62828"],
                text=[len(readiness.matched_requirement_ids), len(readiness.gap_requirement_ids)],
                textposition="outside",
            )
        ]
    )
    fig.update_layout(
        height=260,
        margin=dict(l=40, r=20, t=20, b=40),
        showlegend=False,
        yaxis_title="Requirements",
    )
    st.plotly_chart(fig, use_container_width=True)

    workflow_tab, input_tab, output_tab, gaps_tab = st.tabs(
        ["Impact Workflow", "AI Input Plan", "Output Design", "Evidence Gaps"]
    )

    with workflow_tab:
        rec_df = pd.DataFrame(
            [rec.model_dump(mode="json") for rec in workflow.improves_impact_tools]
        )
        st.dataframe(rec_df, use_container_width=True, hide_index=True)
        st.write("**Suggested sequence**")
        for step in workflow.suggested_sequence:
            st.write(f"- {step}")

    with input_tab:
        input_df = pd.DataFrame(
            [field.model_dump(mode="json") for field in workflow.input_plan.minimum_fields]
        )
        st.dataframe(input_df, use_container_width=True, hide_index=True)
        if workflow.input_plan.next_questions:
            st.write("**Next questions**")
            for question in workflow.input_plan.next_questions:
                st.write(f"- {question}")
        st.write("**AI assist steps**")
        for step in workflow.input_plan.ai_assist_steps:
            st.write(f"- {step}")

    with output_tab:
        st.write(f"**Primary view:** {workflow.output_blueprint.primary_view}")
        out_col1, out_col2 = st.columns(2)
        with out_col1:
            st.write("**Widgets**")
            for widget in workflow.output_blueprint.widgets:
                st.write(f"- {widget}")
            st.write("**Evidence sections**")
            for section in workflow.output_blueprint.evidence_sections:
                st.write(f"- {section}")
        with out_col2:
            st.write("**Comparisons**")
            for comparison in workflow.output_blueprint.comparison_views:
                st.write(f"- {comparison}")
            st.write("**Exports**")
            for export_format in workflow.output_blueprint.export_formats:
                st.write(f"- {export_format}")

    with gaps_tab:
        if readiness.evidence_gaps:
            for gap in readiness.evidence_gaps:
                st.write(f"- {gap}")
        else:
            st.success("No readiness gaps detected from the provided context.")


def _parse_metric_lines(metrics_str: str) -> dict[str, str]:
    reported: dict[str, str] = {}
    for line in metrics_str.strip().split("\n"):
        if "=" in line:
            key, value = line.split("=", 1)
            key = key.strip().upper()
            if key:
                reported[key] = value.strip()
    return reported


def _portfolio_tab():
    st.header("Portfolio Batch Analysis")
    st.info(
        "Upload a CSV file with columns: name, sector, geography, description, impact_themes, sdg_claims, and any IRIS+ metric IDs as columns."
    )

    uploaded = st.file_uploader("Upload portfolio CSV", type=["csv"])
    if uploaded:
        import csv
        import io
        from impact_vision.impact.models import Company

        content = uploaded.getvalue().decode("utf-8-sig")  # Excel's "CSV UTF-8" starts with a BOM
        reader = csv.DictReader(io.StringIO(content))

        companies = []
        for row in reader:
            metrics = {}
            for key, val in row.items():
                if key.startswith(("PI", "OI", "OD", "FP", "PD")) and val:
                    metrics[key] = val
            companies.append(
                Company(
                    name=row.get("name", row.get("company_name", row.get("company", ""))),
                    sector=row.get("sector", ""),
                    geography=row.get("geography", ""),
                    description=row.get("description", ""),
                    impact_themes=[
                        t.strip() for t in row.get("impact_themes", "").split(",") if t.strip()
                    ],
                    reported_metrics=metrics,
                    sdg_claims=[
                        int(x.strip())
                        for x in row.get("sdg_claims", "").split(",")
                        if x.strip().isdigit()
                    ],
                )
            )

        st.write(f"Loaded {len(companies)} companies")
        if not companies:
            st.warning("No company rows found in the uploaded CSV.")
            return

        if st.button("Analyze Portfolio", type="primary"):
            from impact_vision.impact.five_dimensions import assess_five_dimensions
            from impact_vision.impact.sdg_mapper import map_sdg_alignment
            from impact_vision.impact.gap_analysis import analyze_gaps
            from impact_vision.impact.benchmarks import compare_to_giin_survey

            store = _load_store()
            results = []
            company_details = {}
            for c in companies:
                fd = assess_five_dimensions(c, store)
                gaps = analyze_gaps(c, store)
                sdg = map_sdg_alignment(c, store)
                top_sdgs = [a for a in sdg if a.score > 0]
                result = {
                    "Company": c.name,
                    "Sector": c.sector,
                    "Geography": c.geography,
                    "5D Score": round(fd.overall_score, 2),
                    "Grade": fd.overall_grade,
                    "What": round(fd.what.score, 1),
                    "Who": round(fd.who.score, 1),
                    "How Much": round(fd.how_much.score, 1),
                    "Contribution": round(fd.contribution.score, 1),
                    "Risk": round(fd.risk.score, 1),
                    "Gap Coverage %": gaps["coverage_percentage"],
                    "SDGs": len(top_sdgs),
                    "Metrics": len(c.reported_metrics),
                }
                results.append(result)
                company_details[c.name] = {
                    "fd": fd,
                    "gaps": gaps,
                    "sdg": sdg,
                    "company": c,
                }

            df = pd.DataFrame(results)

            st.subheader("Portfolio Overview KPIs")
            kpi_cols = st.columns(5)
            avg_5d = df["5D Score"].mean()
            avg_coverage = df["Gap Coverage %"].mean()
            total_sdgs = df["SDGs"].sum()
            total_metrics = df["Metrics"].sum()
            kpi_cols[0].metric("Avg 5D Score", f"{avg_5d:.2f}/5")
            kpi_cols[1].metric("Avg Coverage", f"{avg_coverage:.0f}%")
            kpi_cols[2].metric("Companies", len(companies))
            kpi_cols[3].metric("Total Metrics", total_metrics)
            kpi_cols[4].metric("SDG Coverage", f"{total_sdgs} alignments")

            giin_comparison = compare_to_giin_survey(
                avg_5d, avg_coverage, len(set().union(*[set(c.sdg_claims) for c in companies]))
            )
            if giin_comparison:
                st.subheader("GIIN Survey Benchmark Comparison")
                giin_cols = st.columns(3)
                for i, (key, label) in enumerate(
                    [
                        ("five_d_score", "5D Score"),
                        ("core_metric_coverage", "Metric Coverage"),
                        ("sdg_count", "SDG Count"),
                    ]
                ):
                    comp = giin_comparison["comparisons"].get(key, {})
                    if comp:
                        delta = comp.get("delta", 0)
                        giin_cols[i].metric(
                            label,
                            f"{comp.get('fund', 0)}",
                            delta=f"{delta:+.1f} vs GIIN",
                            delta_color="normal" if delta >= 0 else "inverse",
                        )

            st.subheader("Company Comparison")
            st.dataframe(df, use_container_width=True)

            from impact_vision.impact.portfolio_home import build_portfolio_home, render_portfolio_home
            from impact_vision.impact.portfolio_rollup import build_portfolio_report
            from impact_vision.impact.report_templates.portfolio_report import render_portfolio_report

            home_records = [
                {
                    "company": c.name,
                    "summary": {
                        "company": c.name,
                        "sector": c.sector,
                        "geography": c.geography,
                        "gate": "PASS" if company_details[c.name]["fd"].overall_score >= 3.0 else "WARN",
                        "five_d_score": company_details[c.name]["fd"].overall_score,
                        "top_sdgs": [
                            {"goal": a.goal, "name": a.goal_name, "score": a.score}
                            for a in company_details[c.name]["sdg"]
                            if a.score > 0
                        ][:5],
                    },
                    "report_data": {
                        "company": c.model_dump(mode="json"),
                        "five_dimensions": company_details[c.name]["fd"].model_dump(mode="json"),
                        "sdg_alignments": [a.model_dump(mode="json") for a in company_details[c.name]["sdg"]],
                    },
                }
                for c in companies
            ]
            dl_col1, dl_col2 = st.columns(2)
            dl_col1.download_button(
                "Download Portfolio Home (HTML)",
                render_portfolio_home(build_portfolio_home(home_records)),
                file_name="portfolio-home.html",
                mime="text/html",
            )
            portfolio_html = render_portfolio_report(
                build_portfolio_report(companies, {c.name: [] for c in companies})
            )
            dl_col2.download_button(
                "Download v6 portfolio report",
                portfolio_html,
                file_name="portfolio-impact-report.html",
                mime="text/html",
            )

            col_chart1, col_chart2 = st.columns(2)
            with col_chart1:
                fig = px.bar(
                    df,
                    x="Company",
                    y="5D Score",
                    color="Grade",
                    title="5-Dimension Scores by Company",
                )
                st.plotly_chart(fig, use_container_width=True)

            with col_chart2:
                if "Sector" in df.columns:
                    sector_df = (
                        df.groupby("Sector")
                        .agg({"5D Score": "mean", "Company": "count"})
                        .reset_index()
                    )
                    sector_df.columns = ["Sector", "Avg 5D Score", "Count"]
                    fig2 = px.bar(
                        sector_df,
                        x="Sector",
                        y="Avg 5D Score",
                        text="Count",
                        title="Average Score by Sector",
                    )
                    st.plotly_chart(fig2, use_container_width=True)

            st.subheader("Company Drill-Down")
            selected = st.selectbox("Select a company", [c.name for c in companies])
            if selected and selected in company_details:
                detail = company_details[selected]
                fd = detail["fd"]
                gaps = detail["gaps"]
                sdg_list = detail["sdg"]
                c = detail["company"]

                dc1, dc2 = st.columns(2)
                with dc1:
                    st.write(f"**{c.name}** ({c.sector})")
                    if c.geography:
                        st.write(f"Geography: {c.geography}")
                    st.write(f"Description: {c.description[:300]}")
                    st.write(f"5D Score: **{fd.overall_score:.1f}/5** (Grade: {fd.overall_grade})")
                    st.write(f"Core Metric Coverage: {gaps['coverage_percentage']}%")

                with dc2:
                    dims = ["What", "Who", "How Much", "Contribution", "Risk"]
                    scores = [
                        fd.what.score,
                        fd.who.score,
                        fd.how_much.score,
                        fd.contribution.score,
                        fd.risk.score,
                    ]
                    fig_radar = go.Figure(
                        data=go.Scatterpolar(
                            r=scores + [scores[0]],
                            theta=dims + [dims[0]],
                            fill="toself",
                            fillcolor="rgba(25,118,210,0.12)",
                            line=dict(color="#1976d2", width=2.5),
                        )
                    )
                    fig_radar.update_layout(
                        polar=dict(radialaxis=dict(visible=True, range=[0, 5])),
                        height=300,
                        margin=dict(l=60, r=60, t=30, b=30),
                        showlegend=False,
                    )
                    st.plotly_chart(fig_radar, use_container_width=True)

                top_sdgs = sorted(
                    [a for a in sdg_list if a.score > 0], key=lambda a: a.score, reverse=True
                )[:5]
                if top_sdgs:
                    st.write("**Top SDG Alignments:**")
                    for a in top_sdgs:
                        st.write(
                            f"  SDG {a.goal} ({a.goal_name}): {a.score:.0f}/100 [{a.confidence}]"
                        )


if __name__ == "__main__":
    main()
