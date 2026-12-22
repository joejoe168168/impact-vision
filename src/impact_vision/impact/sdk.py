"""Impact Vision Python SDK — single import for end users.

The SDK is a thin façade over the rest of the package; its purpose is to
give downstream code (Streamlit dashboards, GP plug-ins, notebooks, the
FastAPI gateway) one obvious place to import everything and to keep the
underlying module layout free to evolve.

Typical use::

    from impact_vision.impact.sdk import ImpactVision

    iv = ImpactVision()
    deal = iv.assess_company_text("Example Co", text=long_report_text)
    iv.evaluate_deal_against_thesis(deal, thesis_path="data/fund_thesis.yaml")
    print(iv.render_ic_memo(deal))

Everything the SDK does is also available via the lower-level modules
directly — the SDK simply removes the orchestration boilerplate.
"""
from __future__ import annotations

from impact_vision.impact.text_sections import scoring_text

from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from impact_vision.impact.catalog import load_catalog_json
from impact_vision.impact.database import MetricStore, get_metric_store
from impact_vision.impact.dd_checklist import (
    analyze_document_coverage,
    load_checklist,
)
from impact_vision.impact.deal_gate import DealScorecard, evaluate_deal
from impact_vision.impact.decision_workflow import (
    assess_lp_readiness,
    build_ic_workflow_summary,
    compare_deals,
    quick_screen,
    render_evidence_chains,
)
from impact_vision.impact.extractors import (
    ExtractedClaim,
    VerificationResult,
    get_extractor,
    get_verifier,
)
from impact_vision.impact.claim_metric_mapper import map_claim_metrics
from impact_vision.impact.extractors.base import to_impact_claims
from impact_vision.impact.extractors.regex_extractor import evidence_signals
from impact_vision.impact.five_dimensions import assess_five_dimensions
from impact_vision.impact.fund_thesis import FundThesis, load_fund_thesis
from impact_vision.impact.greenwashing import assess_greenwashing
from impact_vision.impact.ic_memo import render_ic_memo
from impact_vision.impact.lp_calendar import LPCalendar, build_calendar
from impact_vision.impact.models import Assessment, Company
from impact_vision.impact.plugins import discover_plugins
from impact_vision.impact.portfolio_rollup import (
    PortfolioRollup,
    rollup_portfolio,
)
from impact_vision.impact.regulatory_calendar import build_regulatory_calendar
from impact_vision.impact.sdg_mapper import map_sdg_alignment

if TYPE_CHECKING:
    from impact_vision.impact.metric_import import ImportResult


class ImpactVision:
    """High-level façade that orchestrates the full impact workflow.

    Parameters
    ----------
    extractor_id, verifier_id:
        IDs of registered claim extractor / source verifier providers.
    enable_plugins:
        If True, scans installed Python entry-points for GP-supplied plug-ins.
    catalog_path:
        Optional override for the IRIS+ catalog JSON. Defaults to the bundled
        5.3c snapshot.
    """

    def __init__(
        self,
        *,
        extractor_id: str = "auto",
        verifier_id: str = "heuristic",
        enable_plugins: bool = False,
        catalog_path: str | Path | None = None,
    ) -> None:
        if enable_plugins:
            discover_plugins()
        self._extractor = get_extractor(extractor_id)
        self._verifier = get_verifier(verifier_id)
        if catalog_path:
            path = Path(catalog_path)
            self._store = MetricStore(load_catalog_json(path) if path.exists() else [])
        else:
            # Same resolution as every tool (processed JSON → Excel → bundled
            # catalog). Reading only the processed JSON left the SDK with an
            # empty store on fresh installs, so SDG/gap scoring silently ran
            # without the IRIS+ catalog.
            self._store = get_metric_store()

    # ------------------------------------------------------------------
    # Assessment
    # ------------------------------------------------------------------

    def assess_company(self, company: Company) -> Assessment:
        """Compute SDG + 5D for an already-populated `Company` object."""
        sdgs = map_sdg_alignment(company, self._store)
        fd = assess_five_dimensions(company, self._store)
        return Assessment(
            company=company,
            timestamp=datetime.now(timezone.utc).isoformat(),
            sdg_alignments=sdgs,
            five_dimensions=fd,
        )

    def assess_company_text(
        self,
        company_name: str,
        *,
        text: str,
        sector: str | None = None,
        country: str | None = None,
        geography: str | None = None,
        impact_themes: list[str] | None = None,
    ) -> Assessment:
        """Quick-start: extract claims from `text`, build a Company, assess.

        Useful for one-shot evaluations from a prospectus / impact report.
        Heavier workflows should construct a `Company` manually with
        explicit `reported_metrics` so the 5D engine has hard data.
        """
        from impact_vision.impact.doc_structure import prepare_text

        text = prepare_text(text)
        # v8 W2.1: problem / market / team / ask sections describe the world,
        # not the company, so their statistics are context, not claims.
        claims = self._extractor.extract(scoring_text(text))
        extracted_geography = next((c.geography for c in claims if c.geography), "")
        company = Company(
            name=company_name,
            sector=sector or "",
            geography=geography or country or extracted_geography or "",
            description=text[:1000],
            assessment_text=scoring_text(text),
            impact_themes=impact_themes or [],
        )
        # Surface extracted claims on the company for downstream tooling.
        # Quantities are mapped to IRIS+ IDs (W0.10) so evidence-rich pitches
        # that never cite an ID still give the 5D / SDG engines hard data.
        claim_metrics: list[list[str]] = []
        for c in claims:
            if c.suggested_iris_metric_id and c.metric_value is not None:
                company.reported_metrics.setdefault(
                    c.suggested_iris_metric_id, float(c.metric_value)
                )
            if not c.evidence_signals:
                c.evidence_signals = evidence_signals(c.text)
            mapped = map_claim_metrics(c.text, forward_looking=c.category == "commitment")
            for mapping in mapped:
                company.reported_metrics.setdefault(mapping.metric_id, mapping.display)
            claim_metrics.append([mapping.metric_id for mapping in mapped])
        assessment = self.assess_company(company)
        # Every extracted claim is evidence, with or without an IRIS+ ID.
        assessment.impact_claims = to_impact_claims(claims)
        for impact_claim, ids in zip(assessment.impact_claims, claim_metrics):
            for metric_id in ids:
                if metric_id not in impact_claim.mapped_metrics:
                    impact_claim.mapped_metrics.append(metric_id)
        return assessment

    def extract_claims(self, text: str) -> list[ExtractedClaim]:
        return self._extractor.extract(text)

    def verify_claim(
        self, claim: ExtractedClaim, *, source_corpus: str | None = None
    ) -> VerificationResult:
        return self._verifier.verify(claim, context={"source_corpus": source_corpus or ""})

    # ------------------------------------------------------------------
    # Fund workflow
    # ------------------------------------------------------------------

    def load_thesis(self, path: str | Path | None = None) -> FundThesis:
        return load_fund_thesis(str(path) if path else None)

    def evaluate_deal_against_thesis(
        self,
        assessment: Assessment,
        *,
        thesis: FundThesis | None = None,
        thesis_path: str | Path | None = None,
        dd_coverage_pct: float | None = None,
        greenwashing_score: float | None = None,
        exclusion_pass: bool | None = None,
        exclusion_detail: str = "",
        metric_import: ImportResult | None = None,
    ) -> DealScorecard:
        thesis = thesis or self.load_thesis(thesis_path)
        text = assessment.company.assessment_text or assessment.company.description or ""
        if exclusion_pass is None and text:
            from impact_vision.impact.exclusions import screen_exclusions

            ex = screen_exclusions(text)
            exclusion_pass = bool(ex["passed"])
            if not exclusion_pass and not exclusion_detail and ex.get("hits"):
                h = ex["hits"][0]
                exclusion_detail = f"Exclusion: {h['label']} — “{h['sentence']}”"
        if greenwashing_score is None and text:
            from impact_vision.impact.greenwashing import assess_greenwashing

            greenwashing_score = assess_greenwashing(assessment.company).overall_score
        return evaluate_deal(
            assessment,
            thesis,
            dd_coverage_pct=dd_coverage_pct,
            greenwashing_score=greenwashing_score,
            exclusion_pass=exclusion_pass,
            exclusion_detail=exclusion_detail,
            metric_import=metric_import,
        )

    def render_ic_memo(
        self,
        assessment: Assessment,
        *,
        thesis: FundThesis | None = None,
        thesis_path: str | Path | None = None,
        scorecard: DealScorecard | None = None,
        output_format: str = "markdown",
        path: str | Path | None = None,
        **kwargs: Any,
    ):
        thesis = thesis or self.load_thesis(thesis_path)
        scorecard = scorecard or self.evaluate_deal_against_thesis(assessment, thesis=thesis)
        if "expected_impact" not in kwargs:
            text = assessment.company.assessment_text or assessment.company.description or ""
            if text or assessment.impact_claims:
                from impact_vision.impact.expected_impact import assess_expected_impact
                from impact_vision.impact.greenwashing import assess_greenwashing

                gw = assess_greenwashing(assessment.company) if text else None
                kwargs["expected_impact"] = assess_expected_impact(
                    assessment.impact_claims,
                    text,
                    sector=assessment.company.sector or "",
                    company_name=assessment.company.name,
                    greenwashing=gw,
                    v1_checks=[c.model_dump(mode="json") for c in scorecard.checks],
                    full_text=text,
                    geography=assessment.company.geography or "",
                )
        return render_ic_memo(
            assessment, scorecard, thesis,
            output_format=output_format, path=path, **kwargs,
        )

    # ------------------------------------------------------------------
    # Portfolio + LP
    # ------------------------------------------------------------------

    def rollup(
        self,
        entries: list[tuple[Assessment, float, float]],
        *,
        thesis: FundThesis | None = None,
        thesis_path: str | Path | None = None,
    ) -> PortfolioRollup:
        """Roll up a portfolio.

        ``entries`` is a list of ``(assessment, capital_eur_m, ownership_pct)``.
        """
        thesis = thesis or self.load_thesis(thesis_path)
        return rollup_portfolio(entries, thesis)

    def build_lp_calendar(
        self,
        *,
        thesis: FundThesis | None = None,
        thesis_path: str | Path | None = None,
        horizon_months: int = 12,
    ) -> LPCalendar:
        thesis = thesis or self.load_thesis(thesis_path)
        return build_calendar(thesis, horizon_months=horizon_months)

    @staticmethod
    def build_regulatory_calendar(
        *,
        jurisdiction: str = "EU",
        fiscal_year_end=None,
        engagement_id: str = "",
        owner: str = "",
    ):
        """Build a regulatory deadline calendar for a jurisdiction."""
        return build_regulatory_calendar(
            jurisdiction=jurisdiction,  # type: ignore[arg-type]
            fiscal_year_end=fiscal_year_end,
            engagement_id=engagement_id,
            owner=owner,
        )

    # ------------------------------------------------------------------
    # Due diligence + greenwashing screen
    # ------------------------------------------------------------------

    def run_dd_coverage(
        self,
        text: str,
        *,
        checklist_path: str | Path | None = None,
        sector: str | None = "auto",
    ):
        """Run the DD checklist against ``text``.

        Sector-specific questions are limited to ``sector`` (``"auto"`` infers
        it from the text; ``None`` runs every sector's questions).
        """
        checklist = load_checklist(checklist_path) if checklist_path else load_checklist()
        return analyze_document_coverage(text, checklist, sector=sector)

    def render_dd_report_html(
        self,
        text: str,
        *,
        company_name: str = "Company",
        document_label: str = "Source document",
        reviewer: str | None = None,
        path: str | Path | None = None,
        checklist_path: str | Path | None = None,
        sector: str | None = "auto",
    ) -> str | Path:
        """Render a self-contained HTML DD coverage report.

        Runs :meth:`run_dd_coverage` then renders the resulting
        :class:`DDChecklistResult` using
        :mod:`impact_vision.impact.report_templates.dd_report_html`.
        If ``path`` is provided, writes the HTML to disk and returns the
        :class:`Path`; otherwise returns the HTML string.
        """
        from impact_vision.impact.report_templates import (
            render_dd_report_html,
            save_dd_report_html,
        )
        result = self.run_dd_coverage(text, checklist_path=checklist_path, sector=sector)
        if path:
            return save_dd_report_html(
                result,
                path,
                company_name=company_name,
                document_label=document_label,
                reviewer=reviewer,
            )
        return render_dd_report_html(
            result,
            company_name=company_name,
            document_label=document_label,
            reviewer=reviewer,
        )

    def render_dd_questionnaire_html(
        self,
        text: str,
        *,
        company_name: str = "Company",
        document_label: str = "Source document",
        reviewer: str | None = None,
        path: str | Path | None = None,
        checklist_path: str | Path | None = None,
        sector: str | None = "auto",
    ) -> str | Path:
        """Alias for :meth:`render_dd_report_html` — emphasises that the output
        is a DD Questionnaire Helper (risk-first, sequence-ordered)."""
        return self.render_dd_report_html(
            text,
            company_name=company_name,
            document_label=document_label,
            reviewer=reviewer,
            path=path,
            checklist_path=checklist_path,
            sector=sector,
        )

    def render_dd_questionnaire_docx(
        self,
        text: str,
        path: str | Path,
        *,
        company_name: str = "Company",
        document_label: str = "Source document",
        reviewer: str | None = None,
        checklist_path: str | Path | None = None,
        sector: str | None = "auto",
    ) -> Path:
        """Render an editable Word (.docx) version of the DD Questionnaire
        Helper. Requires the optional ``python-docx`` dependency.

        Runs :meth:`run_dd_coverage` on ``text`` and passes the resulting
        :class:`DDChecklistResult` to
        :func:`impact_vision.impact.report_templates.render_dd_questionnaire_docx`.
        Always writes the file and returns the :class:`Path`.
        """
        from impact_vision.impact.report_templates import render_dd_questionnaire_docx
        result = self.run_dd_coverage(text, checklist_path=checklist_path, sector=sector)
        return render_dd_questionnaire_docx(
            result,
            path,
            company_name=company_name,
            document_label=document_label,
            reviewer=reviewer,
        )

    def screen_greenwashing(
        self,
        company: Company | Assessment,
        *,
        claims: list[dict] | None = None,
    ):
        """Screen for greenwashing risk.

        Pass the ``Assessment`` from :meth:`assess_company_text` to have its
        extracted claims (and their verification signals) count as evidence.
        """
        if isinstance(company, Assessment):
            if claims is None and company.impact_claims:
                claims = [c.model_dump() for c in company.impact_claims]
            company = company.company
        return assess_greenwashing(company, claims=claims)

    def render_evidence_chains(
        self,
        assessment: Assessment,
        *,
        claims: list[dict] | None = None,
        metric_records: list[dict] | None = None,
    ):
        """Return score-to-evidence chains for each 5D dimension."""
        return render_evidence_chains(
            assessment,
            self._store,
            claims=claims,
            metric_records=metric_records,
        )

    def quick_screen(
        self,
        company: Company,
        *,
        thesis: FundThesis | None = None,
        thesis_path: str | Path | None = None,
        claims: list[dict] | None = None,
        dd_coverage_pct: float | None = None,
        exclusion_pass: bool | None = None,
    ):
        """Run the v5 60-second deal screen."""
        thesis = thesis or self.load_thesis(thesis_path)
        return quick_screen(
            company,
            self._store,
            thesis,
            claims=claims,
            dd_coverage_pct=dd_coverage_pct,
            exclusion_pass=exclusion_pass,
        )

    def build_ic_workflow_summary(
        self,
        company: Company,
        *,
        thesis: FundThesis | None = None,
        thesis_path: str | Path | None = None,
        claims: list[dict] | None = None,
        metric_records: list[dict] | None = None,
        dd_coverage_pct: float | None = None,
        exclusion_pass: bool | None = None,
        memo_format: str = "markdown",
    ):
        """Build the v5 IC summary: assessment, gate, verdict, proof appendix, memo."""
        thesis = thesis or self.load_thesis(thesis_path)
        return build_ic_workflow_summary(
            company,
            self._store,
            thesis,
            claims=claims,
            metric_records=metric_records,
            dd_coverage_pct=dd_coverage_pct,
            exclusion_pass=exclusion_pass,
            memo_format=memo_format,  # type: ignore[arg-type]
        )

    @staticmethod
    def compare_deals(summary_a, summary_b):
        """Compare two IC workflow summaries side-by-side."""
        return compare_deals(summary_a, summary_b)

    @staticmethod
    def assess_lp_readiness(summary):
        """Return LP-ready / needs-work / blocked status for an IC workflow summary."""
        return assess_lp_readiness(summary)

    # ------------------------------------------------------------------
    # Phase 15–20 additions. These are thin passthroughs that keep the
    # facade "one import" — downstream code can import each underlying
    # module directly if it prefers a narrower surface.
    # ------------------------------------------------------------------

    @staticmethod
    def compute_moi(cashflows, *, unit: str, label: str = ""):
        """Phase 15/16 — Multiple of Impact roll-up."""
        from impact_vision.impact.returns import compute_moi
        return compute_moi(cashflows, unit=unit, label=label)

    @staticmethod
    def compute_irr(cashflows, *, impact_price_usd_per_unit: float = 0.0, label: str = ""):
        """Phase 15/16 — Financial + impact-adjusted IRR."""
        from impact_vision.impact.returns import compute_irr
        return compute_irr(
            cashflows,
            impact_price_usd_per_unit=impact_price_usd_per_unit,
            label=label,
        )

    @staticmethod
    def rollup_credits(records):
        """Phase 15 — Portfolio roll-up of carbon / biodiversity credits."""
        from impact_vision.impact.registries import rollup_credits
        return rollup_credits(records)

    @staticmethod
    def benchmark_peer_context(sector: str, dimension: str, score: float, *, provider_id: str = "offline"):
        """Phase 16 — GIIN Compass-style peer percentile context."""
        from impact_vision.impact.external_benchmarks import contextualise
        return contextualise(sector, dimension, score, provider_id=provider_id)  # type: ignore[arg-type]

    @staticmethod
    def design_il_loan(**kwargs):
        """Phase 16 — Impact-linked loan term sheet."""
        from impact_vision.impact.blended_finance import design_il_loan
        return design_il_loan(**kwargs)

    @staticmethod
    def design_soc(**kwargs):
        """Phase 16 — Social Outcomes Contract / DIB term sheet."""
        from impact_vision.impact.blended_finance import design_soc
        return design_soc(**kwargs)

    @staticmethod
    def lp_portal(fund_name: str):
        """Phase 16 — Read-only ILPA-compatible LP portal facade."""
        from impact_vision.impact.lp_portal import LPPortal
        return LPPortal(fund_name=fund_name)

    @staticmethod
    def thesis_marketplace():
        """Phase 16 — In-memory marketplace of impact theses."""
        from impact_vision.impact.marketplace import ThesisMarketplace
        return ThesisMarketplace()

    @staticmethod
    def build_assurance_pack(**kwargs):
        """Phase 17 — ISSA 5000 / AA1000 assurance input pack (ISAE 3000 for pre-2026-12-15 periods)."""
        from impact_vision.impact.assurance import build_assurance_pack
        return build_assurance_pack(**kwargs)

    @staticmethod
    def double_materiality(**kwargs):
        """Phase 17 — CSRD / ESRS double-materiality matrix."""
        from impact_vision.impact.csrd_wizard import assess_double_materiality
        return assess_double_materiality(**kwargs)

    @staticmethod
    def audit_trail(*, tenant_id: str = "default", fund_id: str = "default"):
        """Phase 17 — Hash-chained append-only audit trail for scoring decisions."""
        from impact_vision.impact.audit_trail import AuditTrail
        from impact_vision.impact.state_store import get_state_store

        # Persisted (W5.3): the chain survives restarts.
        return AuditTrail(tenant_id=tenant_id, fund_id=fund_id, store=get_state_store())

    @staticmethod
    def soc2_readiness(entity: str):
        """Phase 17 — SOC 2 / ISO 27001 readiness checklist."""
        from impact_vision.impact.soc2_checklist import build_readiness_report
        return build_readiness_report(entity)

    @staticmethod
    def update_counterfactual_with_study(prior: float, study):
        """Phase 18 — Update the counterfactual prior with a causal study."""
        from impact_vision.impact.causal import update_counterfactual_prior
        return update_counterfactual_prior(prior, study)

    @staticmethod
    def bayesian_prior(*, optimism: float = 0.5, strength: float = 4.0):
        """Phase 18 — Beta-binomial prior over a claim's truth probability."""
        from impact_vision.impact.bayes import default_prior
        return default_prior(optimism=optimism, strength=strength)

    @staticmethod
    def meta_pool(studies):
        """Phase 18 — Fixed-effect meta-analysis pooled estimate."""
        from impact_vision.impact.meta_analysis import pool_effects
        return pool_effects(studies)

    @staticmethod
    def adjust_spillover(assumption):
        """Phase 18 — Apply leakage + spillover to an outcome."""
        from impact_vision.impact.spillover import adjust_node
        return adjust_node(assumption)

    @staticmethod
    def compute_sroi(**kwargs):
        """Phase 18 — SROI ratio + sensitivity."""
        from impact_vision.impact.sroi import compute_sroi
        return compute_sroi(**kwargs)

    @staticmethod
    def satellite_observation(asset, dataset, obs_date, *, provider_id: str = "deterministic"):
        """Phase 19 — Satellite-derived outcome observation."""
        from impact_vision.impact.geospatial import get_satellite_provider
        return get_satellite_provider(provider_id).observe(asset, dataset, obs_date)

    @staticmethod
    def load_survey_csv(csv_blob: str, *, form_id: str, platform: str = "surveycto"):
        """Phase 19 — Load a SurveyCTO/Kobo/ODK/60dB CSV export."""
        from impact_vision.impact.surveys import GenericCSVProvider
        return GenericCSVProvider(platform=platform).load_csv(csv_blob, form_id=form_id)  # type: ignore[arg-type]

    @staticmethod
    def worker_voice(dataset):
        """Phase 19 — Aggregate worker-voice signals into a Who-lift."""
        from impact_vision.impact.worker_voice import summarise
        return summarise(dataset)

    @staticmethod
    def ecosystem_value(asset, service, *, provider_id: str = "offline-unit-values"):
        """Phase 19 — Offline ecosystem-service valuation (hectare × service)."""
        from impact_vision.impact.ecosystem_services import get_ecosystem_provider
        return get_ecosystem_provider(provider_id).value(asset, service)

    @staticmethod
    def regulatory_pack(jurisdiction: str):
        """Phase 20 — Per-jurisdiction disclosure regime reference."""
        from impact_vision.impact.regulatory_packs import get_pack
        return get_pack(jurisdiction)

    @staticmethod
    def convert_currency(amount: float, *, from_ccy: str, to_ccy: str, at=None, provider_id: str = "static"):
        """Phase 20 — FX normalization."""
        from impact_vision.impact.fx import convert
        return convert(amount, from_ccy=from_ccy, to_ccy=to_ccy, at=at, provider_id=provider_id)

    @staticmethod
    def load_branding(thesis_path: str | None = None):
        """Phase 15.6 — Load fund-specific report branding."""
        from impact_vision.impact.branding import load_branding
        return load_branding(thesis_path)


__all__ = ["ImpactVision"]
