"""Check the editable review copies against the same synthetic assessment."""
from __future__ import annotations

from zipfile import ZipFile

import pytest

from impact_vision.impact.pipeline import assess_document, write_deliverables


def test_editable_reports_preserve_screening_results_and_review_boundaries(tmp_path):
    docx = pytest.importorskip("docx")
    bundle = assess_document("We delivered 3,200 solar lamps in 2025.", name="Lamp Co")
    files = write_deliverables(bundle, tmp_path, include_data=False)
    paths = {p.name.removeprefix("lamp_co_"): p for p in files}
    memo = docx.Document(paths["ic_memo.docx"])
    questionnaire = docx.Document(paths["dd_questionnaire.docx"])
    html = paths["ic_memo.html"].read_text(encoding="utf-8")
    text = "\n".join(p.text for p in memo.paragraphs)
    coverage = f"{bundle.dd.coverage_pct:.1f}%"
    risk = f"{bundle.greenwashing.overall_score:.1f}/100"
    assert coverage in html and f"Coverage: {coverage}" in text
    assert risk in html and f"Composite risk: {risk}" in text
    assert "not run" not in text
    assert memo.tables and all(t.rows[0]._tr.xpath("./w:trPr/w:tblHeader") for t in memo.tables)

    dd = "\n".join(p.text for p in questionnaire.paragraphs)
    assert "Assigned reviewer: Not assigned" in dd
    assert "not a verified answer" in dd
    assert dd.count("Founder response:") == len(bundle.dd.unanswered)
    for name, document in (("ic_memo.docx", memo), ("dd_questionnaire.docx", questionnaire)):
        assert document.core_properties.keywords.startswith("digitalsourcetype=")
        assert "IMPACT VISION" in document.sections[0].header.paragraphs[0].text
        with ZipFile(paths[name]) as archive:
            footer = archive.read("word/footer1.xml")
        assert b"Working document for review" in footer
        assert b'w:instr="PAGE"' in footer and b'w:instr="NUMPAGES"' in footer
