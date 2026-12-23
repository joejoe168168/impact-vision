"""One document in, a full set of deliverables out (v7 Wave 1).

``assess_document`` runs the whole deal-screening chain on a pitch deck /
memo — claim extraction, IRIS+ mapping, 5D, SDG, gap analysis, DD coverage,
greenwashing, IC gate — without an LLM or API key. ``write_deliverables``
renders the impact report, IC memo and DD report next to each other.

This is the engine behind ``impact-vision assess`` / ``impact-vision demo``
and the ``assess_deal`` agent tool; examples and demos reuse it instead of
re-assembling the pipeline by hand.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from impact_vision.impact.models import Assessment, Company

if TYPE_CHECKING:
    from impact_vision.impact.metric_import import ImportResult

SUPPORTED_SUFFIXES = (".pdf", ".txt", ".md", ".markdown", ".docx", ".pptx")
AUDIENCES = ("full", "ic", "lp", "regulator", "public")


@dataclass
class AssessmentBundle:
    """Everything one assessment produced, ready to render or serialise."""

    company: Company
    assessment: Assessment
    dd: Any
    greenwashing: Any
    thesis: Any
    scorecard: Any
    report_data: dict[str, Any]
    source_label: str = "Source document"
    files: list[Path] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        """Compact, JSON-safe headline numbers."""
        from impact_vision.impact.ai_provenance import ai_provenance_for_report, machine_marking

        fd = self.assessment.five_dimensions
        top = [
            {"goal": a.goal, "name": a.goal_name, "score": a.score, "confidence": a.confidence}
            for a in self.assessment.sdg_alignments
            if a.material
        ][:3]
        from impact_vision.impact.expected_impact import headline, methodology_mode, suggest_conditions

        v2 = self.report_data.get("expected_impact") or {}
        gate2 = v2.get("gate") or {}
        use_v2 = bool(gate2) and methodology_mode() == "2"
        plan = gate2.get("plan") or []
        return {
            "company": self.company.name,
            "sector": self.company.sector,
            "geography": self.company.geography,
            "gate": gate2["label"].upper() if use_v2 else self.scorecard.display_status,
            "recommendation": ((plan[0]["action"] if plan else "; ".join(gate2.get("reasons", [])))
                               if use_v2 else self.scorecard.recommendation),
            "thesis_gate": self.scorecard.display_status,
            "fund_thesis": {"name": getattr(self.thesis, "name", ""),
                            "example": bool(getattr(self.thesis, "is_example", False)),
                            # The file name only: this summary is written to disk and may be shared.
                            "path": Path(getattr(self.thesis, "source_path", "") or "").name,
                            "found_via": getattr(self.thesis, "found_via", "")},
            "suggested_conditions": suggest_conditions(v2) if use_v2 else [],
            "exclusions": {"passed": (self.report_data.get("exclusions") or {}).get("passed", True),
                           "failures": [h["label"] for h in (self.report_data.get("exclusions") or {}).get(
                               "failures", [])]},
            "expected_impact": headline(v2),
            # Opt-in separate track (never part of expected_impact above).
            "animal_impact": _animal_headline(v2.get("animals")),
            "evidence_quality": (v2.get("evidence_quality") or {}).get("score"),
            "five_d_score": round(fd.overall_score, 2) if fd else None,
            "five_d_grade": fd.overall_grade if fd else None,
            "five_d_evidence": fd.overall_provenance if fd else None,
            "top_sdgs": top,
            "greenwashing_risk": self.greenwashing.overall_score,
            "greenwashing_class": self.greenwashing.classification,
            "dd_coverage_pct": self.dd.coverage_pct,
            "claims": len(self.assessment.impact_claims),
            "reported_metrics": dict(self.company.reported_metrics),
            "files": [Path(p).name for p in self.files],
            "ai_disclosure": ai_provenance_for_report(self.report_data).disclosure,
            "ai_marking": machine_marking(ai_provenance_for_report(self.report_data)),
            "methodology": self.assessment.methodology,
            # Things the run did that change how the numbers read (unknown
            # sector, scoring scope, ...). Shown in the CLI summary and report.
            "warnings": [w["message"] for w in self.report_data.get("warnings") or []],
        }


def _animal_headline(block: dict[str, Any] | None) -> dict[str, Any] | None:
    if not block:
        return None
    return {"unit": block.get("unit"), "results": [
        {k: r[k] for k in ("animal", "count", "p10", "p50", "p90")} for r in block.get("results") or []],
        "commitments": [{k: r[k] for k in ("animal", "count")} for r in block.get("commitments") or []],
        "context": [{k: r[k] for k in ("animal", "count")} for r in block.get("context") or []]}


def reflow_pdf_text(text: str) -> str:
    """Undo PDF line wrapping inside sentences, keep headings on their own line.

    PDF extraction ends every visual line with a newline, which splits phrases
    such as "142\nstaff" or "(OI8869:\n180)". A line break is joined into a
    space when the line is a wrapped body line (long, not ending a sentence) or
    the next line plainly continues it (starts lowercase / with a digit or
    punctuation). Short unpunctuated lines are headings and keep their break,
    so "People & smallholders" doesn't bleed into "We employ 142 staff".
    """
    lines = text.split("\n")
    out: list[str] = []
    for line in lines:
        if out:
            prev = out[-1].rstrip()
            stripped = line.lstrip()
            continues = bool(stripped) and (stripped[0].islower() or stripped[0].isdigit()
                                            or stripped[0] in "(%,;&-[")
            wrapped = len(prev) >= 60 and not prev.endswith((".", "!", "?", ":"))
            if prev and stripped and (wrapped or (continues and not prev.endswith((".", "!", "?")))):
                out[-1] = f"{prev} {stripped}"
                continue
        out.append(line)
    return "\n".join(out)


def _office_missing(kind: str) -> ValueError:
    return ValueError(f"Reading {kind} files needs the office extra: pip install 'impact-vision[office]'")


def _docx_table(table: Any) -> list[str]:
    """One Word table as pipe-table lines; a one-column table is only a frame around its content."""
    from impact_vision.impact.doc_structure import TableCell, merged_table

    if len(table.columns) == 1:
        seen_frames: list[Any] = []
        lines: list[str] = []
        for row in table.rows:
            for cell in row.cells:
                if cell._tc not in seen_frames:
                    seen_frames.append(cell._tc)
                    lines += _docx_lines(cell)
        return lines
    seen: list[Any] = []  # python-docx returns the same cell for every position a merge covers
    grid: list[list[TableCell]] = []
    nested: list[str] = []
    for row in table.rows:
        cells: list[TableCell] = []
        for cell in row.cells:
            origin = not any(cell._tc is tc for tc in seen)
            if origin:
                seen.append(cell._tc)
                for inner in cell.tables:
                    nested += ["", *_docx_table(inner)]
            cells.append(TableCell(cell.text.strip(), origin))
        grid.append(cells)
    return ["", *merged_table(grid), *nested, ""]


def _docx_lines(container: Any) -> list[str]:
    """Paragraphs and tables of a document or table cell, in the order they are printed."""
    lines: list[str] = []
    for block in container.iter_inner_content():
        if hasattr(block, "rows"):
            lines += _docx_table(block)
            continue
        text = block.text.strip()
        if not text:
            lines.append("")
            continue
        style = (block.style.name or "").lower() if block.style is not None else ""
        if style.startswith("heading") or style == "title":
            lines += ["", f"# {text}"]
        elif style.startswith("list"):
            lines.append(f"- {text}")
        else:
            lines.append(text)
    return lines


def _read_docx(path: Path) -> str:
    """Paragraphs (headings as markdown ``#`` lines, so sections are found) and pipe tables, in document order."""
    try:
        import docx  # type: ignore[import-not-found]
    except ImportError as exc:  # pragma: no cover - optional extra
        raise _office_missing("Word") from exc
    return "\n".join(_docx_lines(docx.Document(str(path)))).strip()


def _pptx_table(table: Any) -> list[str]:
    from impact_vision.impact.doc_structure import TableCell, merged_table

    rows = [list(row.cells) for row in table.rows]
    grid = [[TableCell(cell.text_frame.text.strip()) for cell in row] for row in rows]
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            if cell.is_merge_origin:
                for y in range(r, min(r + cell.span_height, len(rows))):
                    for x in range(c, min(c + cell.span_width, len(row))):
                        if (y, x) != (r, c):
                            grid[y][x] = TableCell(grid[r][c].text, origin=False)
    return ["", *merged_table(grid), ""]


def _pptx_shape_lines(shapes: Any, title: Any = None) -> list[str]:
    """Text frames and tables, including those inside (nested) groups."""
    lines: list[str] = []
    for shape in shapes:
        if title is not None and shape == title:
            continue
        if hasattr(shape, "shapes"):  # a group
            lines += _pptx_shape_lines(shape.shapes)
        elif getattr(shape, "has_table", False):
            lines += _pptx_table(shape.table)
        elif getattr(shape, "has_text_frame", False):
            for para in shape.text_frame.paragraphs:
                text = "".join(run.text for run in para.runs).strip()
                if text:
                    lines.append(text)
    return lines


def _pptx_slides(path: Path) -> list[str]:
    """The text of each slide: the title as a heading, then text, tables and notes."""
    from pptx import Presentation  # type: ignore[import-not-found]

    slides: list[str] = []
    for slide in Presentation(str(path)).slides:
        lines: list[str] = []
        title = slide.shapes.title
        heading = title.text.strip() if title is not None and title.has_text_frame else ""
        if heading:
            lines += ["", f"# {heading}"]
        lines += _pptx_shape_lines(slide.shapes, title)
        if getattr(slide, "has_notes_slide", False) and slide.notes_slide.notes_text_frame is not None:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                lines.append(notes)
        slides.append("\n".join(lines))
    return slides


def _read_pptx(path: Path) -> str:
    """One section per slide: the title as a heading, then the text frames and tables."""
    try:
        return "\n".join(_pptx_slides(path)).strip()
    except ImportError as exc:  # pragma: no cover - optional extra
        raise _office_missing("PowerPoint") from exc


def read_document_pages(path: str | Path) -> list[tuple[int, str]]:
    """``[(page, text)]`` for PDFs (pages) and PowerPoint (slides); [] otherwise."""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".pdf":
        from impact_vision.tools.impact.pitch_deck_analyze_tool import _extract_pdf_text

        _text, pages = _extract_pdf_text(p)
        return [(int(pg["page"]), str(pg.get("text", ""))) for pg in pages if int(pg.get("page", 0)) > 0]
    if suffix == ".pptx":
        from impact_vision.impact.doc_structure import document_as_of, tables_to_sentences

        try:
            slides = _pptx_slides(p)
        except ImportError:
            return []
        # Claims quote the sentences made from table rows, so the slide text must hold them too.
        as_of = document_as_of("\n".join(slides))
        return [(i, tables_to_sentences(text, as_of=as_of)) for i, text in enumerate(slides, 1)]
    return []


def _norm(text: str) -> str:
    import re

    text = re.sub(r"-\s*\n\s*", "", text or "")  # hyphenation across lines
    return re.sub(r"\s+", " ", text).strip().lower()


def attach_citations(bundle: "AssessmentBundle", pages: list[tuple[int, str]], source_file: str = "") -> int:
    """Give each claim the page (or slide) it was read from (v8 W2.2).

    Returns how many claims were located. Matching uses the first 60 normalised
    characters of the claim, then a shorter prefix, so line wrapping and
    hyphenation in the PDF don't break it.
    """
    if not pages:
        return 0
    normed = [(page, _norm(text)) for page, text in pages]
    found = 0
    for claim, row in zip(bundle.assessment.impact_claims, bundle.report_data.get("impact_claims") or []):
        if claim.source_page:
            continue
        needle = _norm(claim.text)
        for size in (60, 35):
            probe = needle[:size]
            hit = next((page for page, text in normed if probe and probe in text), None)
            if hit is not None:
                claim.source_page = hit
                row["source_page"] = hit
                if source_file:
                    claim.source_file = source_file
                    row["source_file"] = source_file
                found += 1
                break
    # Conflicting figures quote claim sentences: give them the same pages.
    by_text = {c.text.strip(" -•*\t"): c.source_page for c in bundle.assessment.impact_claims if c.source_page}
    for conflict in bundle.report_data.get("figure_conflicts") or []:
        for source in conflict["sources"]:
            source["page"] = source.get("page") or by_text.get(source["sentence"])
    return found


def read_document(path: str | Path) -> str:
    """Return the text of a PDF / Word / PowerPoint / TXT / Markdown document."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"No such file: {p}")
    suffix = p.suffix.lower()
    if suffix == ".pdf":
        from impact_vision.tools.impact.pitch_deck_analyze_tool import _extract_pdf_text

        text, _pages = _extract_pdf_text(p)
        return reflow_pdf_text(text)
    if suffix == ".docx":
        return _read_docx(p)
    if suffix == ".pptx":
        return _read_pptx(p)
    if suffix in SUPPORTED_SUFFIXES:
        return p.read_text(encoding="utf-8", errors="replace")
    raise ValueError(
        f"Unsupported file type {suffix!r}. Use one of: {', '.join(SUPPORTED_SUFFIXES)}"
    )


def run_warning(code: str, message: str) -> dict[str, str]:
    """One entry of ``report_data['warnings']``: printed in the summary and shown in the report."""
    return {"code": code, "message": message}


def assess_document(
    text: str,
    *,
    name: str = "",
    sector: str = "",
    geography: str = "",
    description: str = "",
    impact_themes: list[str] | None = None,
    sdg_claims: list[int] | None = None,
    reported_metrics: dict[str, Any] | None = None,
    source_label: str = "Source document",
    audience: str = "full",
    theme: str = "",
    stage: str = "",
    thesis_path: str | Path | None = None,
    extractor_id: str = "regex",
    _metric_import: ImportResult | None = None,
    animal_track: bool | None = None,
) -> AssessmentBundle:
    """Run a local assessment unless this call explicitly opts into LLM extraction.

    Unlike the lower-level SDK, this pipeline does not auto-select an extractor
    from the environment. Only ``extractor_id="llm"`` permits sending scoring
    text to the configured LLM extractor. The CLI and web use the local default.

    ``animal_track=True`` (or ``IMPACT_VISION_ANIMAL_TRACK=1``) adds a separate
    animal track to expected impact: unweighted animal counts, results apart
    from commitments, never added to the people number or used by the gate.

    ``description`` is the company summary shown in reports; scores always read
    the document itself (minus problem / market / team / ask sections).

    ``thesis_path`` is the fund thesis YAML to gate against; without it the
    usual search applies (``IMPACT_VISION_FUND_THESIS``, ``data/fund_thesis.yaml``,
    then the bundled example, which the memo labels as such).

    Anything not passed explicitly (name, sector, geography, themes, SDG
    claims) is inferred from the text with the same rules as the
    ``pitch_deck_analyze`` tool.
    """
    from impact_vision.impact.benchmarks import compare_to_benchmark
    from impact_vision.impact.database import get_metric_store
    from impact_vision.impact.gap_analysis import analyze_gaps
    from impact_vision.impact.sdg_mapper import generate_sdg_gap_recommendations
    from impact_vision.impact.sdk import ImpactVision
    from impact_vision.impact.text_sections import scoring_text
    from impact_vision.tools.impact.impact_report_tool import _infer_opportunities_and_risks
    from impact_vision.tools.impact.pitch_deck_analyze_tool import (
        _detect_sdg_goals,
        _detect_themes,
        _extract_company_model,
    )

    if audience not in AUDIENCES:
        raise ValueError(f"audience must be one of {', '.join(AUDIENCES)}")
    if extractor_id not in ("regex", "llm"):
        raise ValueError("extractor_id must be 'regex' (local) or 'llm' (explicit opt-in)")
    if not text or not text.strip():
        raise ValueError("The document has no extractable text.")
    from impact_vision.impact.doc_structure import prepare_text

    text = prepare_text(text)  # v8 W2.1: table rows become sentences

    themes_guess = _detect_themes(text)
    inferred = _extract_company_model(
        text, name or "Company", themes_guess, _detect_sdg_goals(text, []), [], None
    )
    from impact_vision.tools.impact.common import is_known_sector

    warnings: list[dict[str, str]] = []
    scoring_sector = sector or inferred.sector
    if sector and not is_known_sector(sector):
        # An unknown sector used to fall back to the keyword baselines of every
        # sector the text mentions (max of all), which inflated 5D and SDG.
        fallback = inferred.sector if is_known_sector(inferred.sector) else ""
        warnings.append(run_warning(
            "unknown_sector",
            f"Unknown sector '{sector}': the engine has no baseline, SDG relevance, DD set or negative-impact "
            f"list for it. Scored as '{fallback or 'no sector'}' (inferred from the text) instead. Pass a "
            "known sector (e.g. agriculture, aquaculture, livestock, energy, fintech) to choose explicitly."))
        scoring_sector = fallback

    iv = ImpactVision(extractor_id=extractor_id)
    assessment = iv.assess_company_text(
        name or inferred.name,
        text=text,
        sector=scoring_sector,
        geography=geography or inferred.geography,
        impact_themes=impact_themes if impact_themes is not None else inferred.impact_themes,
    )
    company = assessment.company
    if stage:
        stage_key = stage.strip().lower().replace(" ", "-")
        if stage_key in {"pre-seed", "seed", "series-a", "series-b", "growth", "mature"}:
            company.stage = stage_key  # type: ignore[assignment]
    company.description = description or text[:1000]
    # Scorers read the whole document minus problem/market/team/ask sections.
    # A caller's description used to *replace* that text for 5D / SDG /
    # greenwashing / risks, so a short summary could hide the risk section.
    # It is now the display summary only.
    company.assessment_text = scoring_text(text)
    if description:
        warnings.append(run_warning(
            "description_display_only",
            "A description was passed: it is shown as the company summary, but every score reads the full "
            "document (a description no longer narrows the scored text)."))
    company.sdg_claims = list(sdg_claims) if sdg_claims is not None else list(inferred.sdg_claims)
    # IDs the document cites explicitly ("PI4060: 45,000") beat mapped values.
    explicit = dict(inferred.reported_metrics)
    for metric_id, value in explicit.items():
        company.reported_metrics.setdefault(metric_id, value)
    for metric_id, value in (reported_metrics or {}).items():
        company.reported_metrics[metric_id] = value  # caller-supplied values win
    if explicit or reported_metrics or sdg_claims is not None or description:
        assessment = iv.assess_company(company).model_copy(
            update={"impact_claims": assessment.impact_claims}
        )
        company = assessment.company

    dd = iv.run_dd_coverage(text, sector=company.sector or "auto")
    gw = iv.screen_greenwashing(assessment)
    if thesis_path is not None and not Path(thesis_path).is_file():
        raise FileNotFoundError(f"Fund thesis not found: {thesis_path}")
    thesis = iv.load_thesis(thesis_path)
    if getattr(thesis, "found_via", "") == "cwd":
        warnings.append(run_warning(
            "thesis_from_cwd",
            f"Fund thesis read from data/fund_thesis.yaml in the working directory ({thesis.source_path}). "
            "A stray file there changes the thesis gate: pass thesis_path / --thesis to choose explicitly."))
    # Exclusions are screened on the company's own statements (not the problem
    # or market sections): involvement in a mandatory category fails the gate.
    from impact_vision.impact.exclusions import screen_exclusions

    exclusions = screen_exclusions(company.assessment_text or text)
    scorecard = iv.evaluate_deal_against_thesis(
        assessment,
        thesis=thesis,
        dd_coverage_pct=dd.coverage_pct,
        greenwashing_score=gw.overall_score,
        exclusion_pass=exclusions["passed"],
        exclusion_detail="; ".join(f"Exclusion: {h['label']} — “{h['sentence']}”" for h in exclusions["failures"]),
        metric_import=_metric_import,
    )

    store = get_metric_store()
    sdg_recs = generate_sdg_gap_recommendations(assessment.sdg_alignments, company, store)
    sdg_dicts = []
    for a in assessment.sdg_alignments:
        d = a.model_dump()
        d["recommendations"] = sdg_recs.get(a.goal, [])
        sdg_dicts.append(d)

    gap_result = analyze_gaps(company, store)
    gw_dump = gw.model_dump()
    from impact_vision.impact.greenwashing_reviewer import review_claims_v2

    gw_dump["claims_review"] = review_claims_v2(  # v8 W1.9
        assessment.impact_claims, text=company.assessment_text or text)
    gw_dump["sub_scores"] = {
        "claim_metric_gap": gw.claim_metric_gap,
        "adverse_omission": gw.adverse_omission,
        "specificity": gw.specificity,
        "selectivity": gw.selectivity,
        "verification": gw.verification,
    }
    report_data: dict[str, Any] = {
        "company": company.model_dump(),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "catalog_version": "IRIS+ 5.3c",
        "five_dimensions": (
            assessment.five_dimensions.model_dump() if assessment.five_dimensions else None
        ),
        "sdg_alignments": sdg_dicts,
        "sdg_alignment": sdg_dicts,  # executive summary reads the singular key
        "gap_analysis": gap_result,
        "greenwashing": gw_dump,
        # Problem / market sections describe the world, not the company's risks (v8).
        "impact_analysis": _infer_opportunities_and_risks(company, company.assessment_text or text),
        "impact_claims": [c.model_dump() for c in assessment.impact_claims],
        "audience": audience,
        "theme": theme,
        "source_label": source_label,
        # Extraction/tagging provenance comes from each claim's extracted_by
        # (regex, explicit llm, or a fallback); no narrative is AI-drafted.
        "ai_usage": {"drafting": "none"},
        "methodology": assessment.methodology,
        "warnings": warnings,
    }
    from impact_vision.impact.report_templates.decision_report import decision_from_scorecard

    report_data["decision"] = decision_from_scorecard(scorecard, dd=dd)
    # Methodology 2.0 (v8 Wave 1): expected impact with ranges, evidence
    # quality as its own axis, gate 2.0 and a quantitative evidence plan.
    from impact_vision.impact.expected_impact import assess_expected_impact
    from impact_vision.impact.negative_impacts import assess_negative_impacts

    report_data["exclusions"] = exclusions
    report_data["negative_impacts"] = assess_negative_impacts(company.sector, company.assessment_text or text)
    from impact_vision.impact import consistency

    conflicts = consistency.find_conflicts(assessment.impact_claims, _metric_import)
    metric_names = {m.id: m.name for m in store.all_metrics()}
    for conflict in conflicts:
        conflict["name"] = metric_names.get(conflict["metric_id"], "")
    report_data["figure_conflicts"] = conflicts
    report_data["expected_impact"] = assess_expected_impact(
        assessment.impact_claims,
        company.assessment_text or text,
        sector=company.sector,
        company_name=company.name,
        data_completeness_pct=gap_result.get("coverage_percentage"),
        greenwashing=gw,
        v1_checks=report_data["decision"].get("checks", []),
        missing_metrics=[m["name"] for m in gap_result.get("missing", [])[:5]],
        negative=report_data["negative_impacts"],
        claims_review=gw_dump.get("claims_review"),
        full_text=text,
        conflicts=consistency.plan_items(conflicts, metric_names),
        geography=company.geography,
        animal_track=animal_track,
    )
    ei = report_data["expected_impact"]
    if ei.get("context_reach") and not ei.get("reach_from_context"):
        n = len(ei["context_reach"])
        warnings.append(run_warning(
            "comparable_reach_excluded",
            f"{n} reach figure{'s' if n != 1 else ''} under a 'comparable / benchmark evidence' heading "
            f"{'were' if n != 1 else 'was'} treated as context, not as this company's reach (e.g. "
            f"“{ei['context_reach'][0]['text'][:120]}”)."))
    if ei.get("reach_from_context"):
        warnings.append(run_warning(
            "reach_from_comparable",
            "The headline reach comes from a section headed as comparable or benchmark evidence: it is "
            "another organisation's result, not this company's."))
    # v8 W1.4: enterprise vs investor contribution, on evidence only. The
    # investor half reads the whole text (terms usually sit in "The ask").
    from impact_vision.impact.contribution_split import contribution_split

    report_data["contribution_split"] = contribution_split(
        company.assessment_text or text, report_data["expected_impact"], investor_text=text)
    from impact_vision.impact.dd_checklist import select_questions_for_document

    ranked_dd = select_questions_for_document(
        text,
        max_questions=10,
        plan=report_data["expected_impact"].get("evidence_plan") or None,
        sector=company.sector or "auto",
    )
    report_data["dd_priority_questions"] = [q.model_dump() for q in ranked_dd]
    if ranked_dd:
        report_data["decision"]["dd_high_priority"] = [q.question for q in ranked_dd[:5]]
    fd = report_data["five_dimensions"]
    if fd and company.sector:
        scores = {k: fd[k]["score"] for k in ("what", "who", "how_much", "contribution", "risk")}
        bm = compare_to_benchmark(
            company.sector, scores, fd["overall_score"], gap_result["coverage_percentage"]
        )
        if bm.get("benchmark_available"):
            report_data["benchmark_comparison"] = bm

    return AssessmentBundle(
        company=company,
        assessment=assessment,
        dd=dd,
        greenwashing=gw,
        thesis=thesis,
        scorecard=scorecard,
        report_data=report_data,
        source_label=source_label,
    )


def assess_file(path: str | Path, **kwargs: Any) -> AssessmentBundle:
    """Read *path* and run :func:`assess_document` on it; claims get page citations."""
    p = Path(path)
    kwargs.setdefault("source_label", p.name)
    bundle = assess_document(read_document(p), **kwargs)
    attach_citations(bundle, read_document_pages(p))
    return bundle


def assess_files(paths: list[str | Path], **kwargs: Any) -> AssessmentBundle:
    """Assess several documents about one company (deck + impact report + …) together.

    Each file becomes a ``# <file name>`` section of one combined text, so the
    evidence in any of them counts. Spreadsheets are resolved together by
    reporting period. The internal metric_import_quality summary shows which
    spreadsheet rows were selected or excluded; it is not verification.
    """
    from impact_vision.impact.metric_import import SPREADSHEET_SUFFIXES, import_metrics, merge_imports

    all_files = [Path(p) for p in paths]
    sheets = [f for f in all_files if f.suffix.lower() in SPREADSHEET_SUFFIXES]
    files = [f for f in all_files if f not in sheets]
    if not files:
        raise ValueError("Add a pitch deck or impact report next to the spreadsheet: the metrics need a company to "
                         "belong to.")
    imports = [import_metrics(f) for f in sheets]
    if imports:
        supplied = kwargs.get("reported_metrics") or {}
        merged = merge_imports(imports, overrides={str(k).strip().upper() for k in supplied})
        kwargs["_metric_import"] = merged
        kwargs["reported_metrics"] = {**merged.metrics, **supplied}
    kwargs.setdefault("source_label", " + ".join(f.name for f in all_files))
    if len(files) == 1:
        bundle = assess_file(files[0], **kwargs)
    else:
        from impact_vision.impact.doc_structure import prepare_text

        # Tables are read per file: each document's own date decides which years are still to come.
        parts = [f"# {f.name}\n\n{prepare_text(read_document(f))}" for f in files]
        bundle = assess_document("\n\n".join(parts), **kwargs)
        for f in files:
            attach_citations(bundle, read_document_pages(f), source_file=f.name)
    if imports:
        bundle.report_data["metric_import_quality"] = merged.quality()
        bundle.report_data["warnings"].extend(run_warning("spreadsheet_figures", note) for note in merged.notices())
        bundle.report_data["metric_import"] = [
            {"source": imp.source, "rows": imp.rows, "matched": sorted(imp.metrics), "unmatched": imp.unmatched[:20],
             "observations": [o.details() for o in imp.observations],
             "series": {k: v for k, v in imp.series.items() if len(v) > 1}} for imp in imports]
    return bundle


def slugify(name: str) -> str:
    import hashlib
    import re

    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if slug:
        return slug[:60]
    cleaned = re.sub(r"[^\w]+", "_", name.strip(), flags=re.UNICODE).strip("_")
    if cleaned:
        return cleaned[:40]
    return "company_" + hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]


def write_deliverables(
    bundle: AssessmentBundle,
    out_dir: str | Path,
    *,
    basename: str | None = None,
    include_docx: bool = True,
    pdf: bool = False,
    lang: str = "en",
    include_data: bool = True,
    include_manifest: bool = True,
) -> list[Path]:
    """Write the requested edition and return exactly this run's files.

    Full/IC bundles include the memo, one-pager, DD and technical reports,
    optional office/data files, a summary and an unsigned checksum manifest.
    Use include_manifest=False for mutable web records. Other editions
    produce only the selected HTML and optional PDF. Use a fresh directory
    when sharing: older files are neither removed nor made safe to publish.
    ``pdf=True`` prints each generated HTML (raises PdfUnavailable if needed).
    """
    from impact_vision.impact.bundle_manifest import check_destinations, write_bundle_manifest
    from impact_vision.impact.report_templates.decision_report import _public_projection, render_decision_report

    bundle.files = []  # Never carry over another edition's manifest if a render fails.
    data = bundle.report_data
    audience = str(data.get("audience", "full")).strip().casefold()
    report_type = str(data.get("report_type") or "").strip().casefold()
    if "public" in report_type:
        audience = "public"
    elif audience in {"full", "ic"} and report_type in {"lp_ready", "lp", "regulator"}:
        audience = "regulator" if report_type == "regulator" else "lp"
    if audience not in AUDIENCES:
        raise ValueError(f"audience must be one of {', '.join(AUDIENCES)}")

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    # Do not disclose an uploaded filename in a public report's filename.
    title = _public_projection(data)["company"]["name"] if audience == "public" else bundle.company.name
    stem = basename or slugify(title)
    files: list[Path] = []
    internal = audience in {"full", "ic"}
    planned = ["impact_report.html"]
    if internal:
        planned += ["ic_memo.html", "ic_onepager.html", "dd_report.html", "technical_report.html"]
    if pdf:
        planned += [name.removesuffix(".html") + ".pdf" for name in planned]
    if internal:
        planned.append("summary.json")
        if include_docx:
            planned += ["ic_memo.docx", "dd_questionnaire.docx"]
        if include_data:
            planned += ["data.xlsx", "data.csv", "evidence_requests.csv"]
        if include_manifest:
            planned.append("manifest.json")
    check_destinations(out, stem, planned)

    def print_reports() -> None:
        from impact_vision.impact.report_templates.pdf import html_to_pdf

        for html_file in tuple(files):
            pdf_path, _engine = html_to_pdf(
                html_file.read_text(encoding="utf-8"), html_file.with_suffix(".pdf")
            )
            files.append(pdf_path)

    report = out / f"{stem}_impact_report.html"
    report.write_text(render_decision_report(data, audience=audience, lang=lang), encoding="utf-8")
    files.append(report)
    if not internal:
        if pdf:
            print_reports()
        bundle.files = files
        if any(p not in files for p in out.iterdir()):
            import logging

            logging.getLogger(__name__).warning(
                "This directory contains other files that may be private. "
                "Use a fresh output directory before sharing, or share only the files listed for this run."
            )
        return files

    from impact_vision.impact.ai_provenance import ai_provenance_for_report, machine_marking, mark_html
    from impact_vision.impact.ic_memo import render_ic_memo_html
    from impact_vision.impact.report_templates import render_dd_questionnaire_docx, render_dd_report_html
    from impact_vision.impact.report_templates.technical_report import render_technical_report

    marking = machine_marking(ai_provenance_for_report(bundle.report_data))
    memo_inputs: dict[str, Any] = {
        "dd_coverage_pct": bundle.dd.coverage_pct,
        "greenwashing_score": bundle.greenwashing.overall_score,
        "greenwashing_classification": bundle.greenwashing.classification,
        "expected_impact": data.get("expected_impact"),
    }
    memo = out / f"{stem}_ic_memo.html"
    memo.write_text(
        mark_html(render_ic_memo_html(
            bundle.assessment,
            bundle.scorecard,
            bundle.thesis,
            lang=lang,
            **memo_inputs,
        ), marking),
        encoding="utf-8",
    )
    files.append(memo)

    from impact_vision.impact.report_templates.onepager import render_ic_onepager

    onepager = out / f"{stem}_ic_onepager.html"
    onepager.write_text(render_ic_onepager(bundle.report_data, lang=lang), encoding="utf-8")
    files.append(onepager)

    dd_path = out / f"{stem}_dd_report.html"
    dd_path.write_text(
        mark_html(render_dd_report_html(
            bundle.dd,
            company_name=bundle.company.name,
            document_label=bundle.source_label,
            lang=lang,
        ), marking),
        encoding="utf-8",
    )
    files.append(dd_path)

    technical = out / f"{stem}_technical_report.html"
    technical.write_text(render_technical_report(data, lang=lang), encoding="utf-8")
    files.append(technical)

    if pdf:
        print_reports()

    if include_docx:
        from impact_vision.impact.ic_memo import render_ic_memo

        try:
            files.append(Path(render_ic_memo(
                bundle.assessment, bundle.scorecard, bundle.thesis,
                output_format="docx", path=out / f"{stem}_ic_memo.docx",
                **memo_inputs,
            )))
        except ImportError:
            pass  # python-docx is optional ([office] extra)
        docx = out / f"{stem}_dd_questionnaire.docx"
        try:
            render_dd_questionnaire_docx(
                bundle.dd, docx, company_name=bundle.company.name,
                document_label=bundle.source_label,
            )
            files.append(docx)
        except ImportError:
            pass  # python-docx is optional

    if include_data:
        from impact_vision.impact.evidence_request_register import write_evidence_request_register
        from impact_vision.impact.exports import CSV_ENCODING, to_csv, write_xlsx

        try:
            files.append(write_xlsx(bundle.report_data, out / f"{stem}_data.xlsx"))
        except ImportError:
            pass  # openpyxl missing
        data_csv = out / f"{stem}_data.csv"
        data_csv.write_text(to_csv(bundle.report_data), encoding=CSV_ENCODING)
        files.append(data_csv)
        # Keep the figures export as the first CSV for existing callers.
        files.append(write_evidence_request_register(bundle, out / f"{stem}_evidence_requests.csv", lang=lang))

    summary = out / f"{stem}_summary.json"
    files.append(summary)
    manifest = out / f"{stem}_manifest.json"
    payload = bundle.summary()
    payload["files"] = [p.name for p in files] + ([manifest.name] if include_manifest else [])
    summary.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    if include_manifest:
        write_bundle_manifest(manifest, files, audience=audience)
        files.append(manifest)
    bundle.files = files
    return files


def save_bundle(
    bundle: AssessmentBundle, *, source_label: str = "", period: str = "", stage: str = ""
) -> str:
    """Persist *bundle*, optionally setting a pipeline (not fundraising) stage."""
    from impact_vision.impact.company_record import record_assessment, validate_pipeline_stage
    from impact_vision.impact.storage import get_assessment_store

    if stage:
        validate_pipeline_stage(stage)  # Reject bad input before creating an assessment.
    a = bundle.assessment
    row_id = get_assessment_store().save_assessment(
        bundle.company.name,
        bundle.company.model_dump(mode="json"),
        five_dimensions=a.five_dimensions.model_dump(mode="json") if a.five_dimensions else None,
        sdg_alignments=[s.model_dump(mode="json") for s in a.sdg_alignments],
        gap_analysis=bundle.report_data.get("gap_analysis"),
        greenwashing=bundle.greenwashing.model_dump(mode="json"),
        metadata={
            "source": source_label or bundle.source_label,
            "summary": bundle.summary(),
            "impact_claims": [c.model_dump(mode="json") for c in a.impact_claims],
            "dd_coverage_pct": bundle.dd.coverage_pct,
            "gate": bundle.scorecard.model_dump(mode="json"),
            "expected_impact": bundle.report_data.get("expected_impact"),
            "negative_impacts": bundle.report_data.get("negative_impacts"),
        },
        new_version=True,
    )
    try:
        record_assessment(bundle, str(row_id), period=period, stage=stage, source_label=source_label)
    except Exception as exc:
        # The assessment store has already committed this ID. Do not report
        # success (or leave the caller guessing whether the snapshot exists).
        raise RuntimeError(f"Assessment {row_id} saved, but the company record update failed: {exc}") from exc
    return str(row_id)


# Fictional sample decks bundled for ``impact-vision demo`` (data/sample_decks).
SAMPLE_DECKS: dict[str, tuple[str, str]] = {
    "pig-farm": ("kampung_makmur_pig_farm.pdf", "Integrated pig farm + biogas, Malaysia"),
    "solar": ("sunpath_solar.pdf", "Pay-as-you-go solar home systems, Kenya"),
    "microfinance": ("brightpath_microfinance.pdf", "Digital microfinance, Sub-Saharan Africa"),
}


def sample_deck_path(key: str) -> Path:
    from impact_vision.impact._paths import data_path

    if key not in SAMPLE_DECKS:
        raise KeyError(f"Unknown sample deck {key!r}. Choose from: {', '.join(SAMPLE_DECKS)}")
    return data_path("sample_decks", SAMPLE_DECKS[key][0])


def _impact_line(h: dict[str, Any]) -> str:
    return (f"{h['p50']:,.0f} {h['unit']} (P10 {h['p10']:,.0f} – P90 {h['p90']:,.0f}, "
            f"{h['uncertainty']} uncertainty)")


def _animal_lines(a: dict[str, Any] | None) -> list[str]:
    if not a:
        return []
    head = "  Animals (separate track, unweighted; not in the gate):"
    lines = [head]
    for r in a.get("results") or []:
        lines.append(f"    result      {r['count']:,.0f} {r['animal']} → {r['p50']:,.0f} attributable/yr "
                     f"(P10 {r['p10']:,.0f} – P90 {r['p90']:,.0f})")
    for r in a.get("commitments") or []:
        lines.append(f"    commitment  {r['count']:,.0f} {r['animal']} (target, not a result)")
    for r in a.get("context") or []:
        lines.append(f"    context     {r['count']:,.0f} {r['animal']} (comparable, industry or modelled; not a result)")
    return lines if len(lines) > 1 else [head + " none quantified"]


def format_summary(bundle: AssessmentBundle) -> str:
    """Plain-text headline for terminals."""
    s = bundle.summary()
    sdgs = ", ".join(f"SDG {t['goal']} ({t['score']:.0f})" for t in s["top_sdgs"]) or "none material"
    lines = [
        f"{s['company']}  ·  {s['sector'] or 'sector unknown'}  ·  {s['geography'] or 'geography unknown'}",
        f"  IC gate:          {s['gate']}",
        f"                    {s['recommendation']}",
        *([f"  Expected impact:  {_impact_line(s['expected_impact'])}"] if s.get("expected_impact") else []),
        *([f"  Evidence quality: {s['evidence_quality']}/100"] if s.get("evidence_quality") is not None else []),
        *_animal_lines(s.get("animal_impact")),
        f"  5D score:         {s['five_d_score']}/5 (grade {s['five_d_grade']}, {s['five_d_evidence']})",
        f"  Top SDGs:         {sdgs}",
        f"  Greenwashing:     {s['greenwashing_risk']:.0f}/100 ({s['greenwashing_class']})",
        f"  DD coverage:      {s['dd_coverage_pct']:.0f}%",
        f"  Evidence:         {s['claims']} claims, {len(s['reported_metrics'])} IRIS+ metrics",
    ]
    thesis = s.get("fund_thesis") or {}
    via = {"explicit": "--thesis", "env": "IMPACT_VISION_FUND_THESIS", "cwd": "./data/fund_thesis.yaml in the "
           "working directory", "repo": "the repository's data/fund_thesis.yaml", "example": "bundled example"}
    if getattr(bundle.thesis, "is_example", False):
        lines.append(f"  Fund thesis:      bundled example ({bundle.thesis.name}). Use --thesis <file> or "
                     "data/fund_thesis.yaml for your own.")
    elif thesis.get("path"):
        lines.append(f"  Fund thesis:      {thesis.get('name')} — {bundle.thesis.source_path} "
                     f"(via {via.get(thesis.get('found_via', ''), thesis.get('found_via', ''))})")
    else:
        lines.append("  Fund thesis:      none found (equal-weight default)")
    for message in s.get("warnings") or []:
        lines.append(f"  WARNING:          {message}")
    return "\n".join(lines)


def write_gallery(
    bundles: list[AssessmentBundle],
    out_dir: str | Path,
    *,
    extras: dict[str, list[tuple[str, str]]] | None = None,
    title: str = "Impact Vision results",
    intro: str = "",
    home_href: str = "",
) -> Path:
    """Write an index.html linking every company's deliverables.

    *extras* maps a company name to extra ``(label, relative path)`` links
    (e.g. audience or language variants), shown as their own group.
    """
    from impact_vision.impact.report_templates.decision_report import (
        _env,
        design_css,
        monogram,
    )
    from impact_vision.impact.report_templates.report_v2 import SDG_COLORS, sdg_text_colour

    out = Path(out_dir)
    cards = []
    for b in bundles:
        s = b.summary()
        gate = s["gate"]
        tone = ("warning" if "INSUFFICIENT" in gate else
                {"PASS": "good", "WARN": "warning", "FAIL": "critical"}.get(gate, ""))
        deliverables = []
        for f in b.files:
            p = Path(f)
            if p.suffix in {".html", ".pdf", ".docx", ".xlsx", ".csv", ".json"}:
                try:
                    href = p.resolve().relative_to(out.resolve()).as_posix()
                except ValueError:
                    href = p.name
                deliverables.append({"href": href, "label": _label(p).split(" (")[0],
                                     "kind": p.suffix.lstrip(".").upper()})
        groups = [{"label": "Deliverables", "links": deliverables}]
        if extras and b.company.name in extras:
            groups.append({"label": "Variants", "links": [
                {"href": href, "label": label, "kind": Path(href).suffix.lstrip(".").upper()}
                for label, href in extras[b.company.name]
            ]})
        gw = s["greenwashing_risk"] or 0
        cards.append({
            "company": s["company"],
            "monogram": monogram(s["company"]),
            "meta": " · ".join(x for x in (s["sector"], s["geography"]) if x),
            "gate": gate.title() if gate.isupper() else gate,
            "tone": tone,
            "five_d": f"{s['five_d_score'] or 0:.1f}",
            "five_d_pct": (s["five_d_score"] or 0) / 5 * 100,
            "gw": f"{gw:.0f}",
            "gw_tone": "good" if gw < 40 else "warning" if gw < 60 else "critical",
            "sdgs": [{"goal": g["goal"], "color": SDG_COLORS.get(g["goal"], "#888"),
                      "ink": sdg_text_colour(g["goal"])} for g in s["top_sdgs"]],
            "sdg_text": ", ".join(str(g["goal"]) for g in s["top_sdgs"]) or "—",
            "claims": s["claims"],
            "metrics": len(s["reported_metrics"]),
            "groups": groups,
        })
    page = _env().get_template("gallery.html.j2").render(
        css=design_css(),
        title=title,
        subtitle=f"{len(bundles)} assessment{'s' if len(bundles) != 1 else ''} generated offline",
        intro=intro,
        home_href=home_href,
        cards=cards,
        footer="Generated by Impact Vision — open-source impact measurement. Sample companies are fictional.",
    )
    path = out / "index.html"
    path.write_text(page, encoding="utf-8")
    return path


def _label(path: Path) -> str:
    name = path.stem
    labels = (
        ("_impact_report", "Impact report"),
        ("_ic_memo", "IC memo"),
        ("_ic_onepager", "IC one-pager"),
        ("_dd_report", "DD report"),
        ("_technical_report", "Technical report"),
        ("_dd_questionnaire", "DD questionnaire"),
        ("_evidence_requests", "Evidence requests · internal"),
        ("_summary", "Summary"),
        ("_manifest", "Bundle checksums"),
        ("_data", "Data"),
    )
    base = next((label for suffix, label in labels if name.endswith(suffix)), path.name)
    return base if path.suffix == ".html" else f"{base} ({path.suffix})"


__all__ = [
    "AUDIENCES",
    "AssessmentBundle",
    "SAMPLE_DECKS",
    "SUPPORTED_SUFFIXES",
    "assess_document",
    "assess_file",
    "format_summary",
    "read_document",
    "sample_deck_path",
    "save_bundle",
    "slugify",
    "write_deliverables",
    "write_gallery",
]
