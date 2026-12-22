"""Tables: targets and future years are not results, and Office tables reach the extractors intact."""
from __future__ import annotations

from datetime import date

import pytest

from impact_vision.impact.doc_structure import document_as_of, read_label, tables_to_sentences
from impact_vision.impact.pipeline import assess_document, assess_file, read_document
from impact_vision.impact.quantity_roles import is_forward_looking

TODAY = date(2026, 12, 22)


def _table(header: str, *rows: str, as_of: date = TODAY) -> list[str]:
    lines = [header, "|" + "---|" * (header.count("|") - 1), *rows]
    return tables_to_sentences("\n".join(lines), as_of=as_of).splitlines()


def _reach(bundle) -> float:
    people = next(o for o in bundle.report_data["expected_impact"]["outcomes"] if o["kind"] == "people")
    return next(f["median"] for f in people["factors"] if f["name"] == "Reach")


@pytest.mark.parametrize(("header", "row", "reach"), [
    ("| Metric | 2024 | 2028 target |", "| Students enrolled | 4,000 | 60,000 |", 4_000),
    ("| Metric | 2023 | 2024 | 2099 |", "| Students enrolled | 1,000 | 2,000 | 90,000 |", 2_000),
    ("| Metric | 2025 | 2024 |", "| Students enrolled | 9,000 | 4,000 |", 9_000),
    ("| Metric | FY24 | FY25 |", "| Students enrolled | 4,000 | 9,000 |", 9_000),
    ("| Metric | FY2024 | FY2023 |", "| Students enrolled | 4,000 | 3,000 |", 4_000),
    ("| Metric | 2023/24 | 2024/25 |", "| Students enrolled | 4,000 | 9,000 |", 9_000),
    ("| Metric | Actual | Target |", "| Students enrolled | 4,000 | 9,000 |", 4_000),
    ("| Metric | Target 2024 | Actual 2024 |", "| Students enrolled | 9,000 | 4,000 |", 4_000),
    ("| Metric | 2024A | 2025F |", "| Students enrolled | 4,000 | 9,000 |", 4_000),
    ("| Metric | 2024 | Budget 2025 |", "| Students enrolled | 4,000 | 9,000 |", 4_000),
])
def test_reach_is_the_latest_completed_result(header, row, reach):
    separator = "|" + "---|" * (header.count("|") - 1)
    text = f"# EduCo\nWe run schools in Kenya.\n\n# Results\n\n{header}\n{separator}\n{row}\n"
    assert _reach(assess_document(text, name="EduCo", sector="education")) == reach


def test_targets_stay_visible_and_read_as_forward_looking():
    out = _table("| Metric | 2024 | 2028 target | 2031 |", "| Students enrolled | 4,000 | 60,000 | 80,000 |",
                 "| Clinics | 7 | 12 | 15 |")
    assert out[0] == "- 4,000 students enrolled in 2024."
    assert out[1] == "- Projected figure or target for 2028: 60,000 students enrolled."
    assert "80,000" in out[2] and out[3] == "- Clinics: 7 in 2024."
    assert [is_forward_looking(line) for line in out] == [False, True, True, False, True, True]


def test_a_column_of_targets_or_a_target_row_is_no_result():
    for out in (_table("| Metric | Target |", "| Students enrolled | 9,000 |"),
                _table("| Metric | Value |", "| Students enrolled (target) | 9,000 |"),
                _table("| Metric | Basis | 2024 |", "| Students enrolled | Target | 9,000 |"),
                _table("| Metric | 2024 |", "| Students enrolled | 9,000 (target) |")):
        assert len(out) == 1 and "9,000 students enrolled" in out[0] and is_forward_looking(out[0])
    result, target = _table("| Metric | 2024 |", "| Students enrolled | 4,000 (target 5,000) |")
    assert result == "- 4,000 students enrolled in 2024." and "5,000" in target and is_forward_looking(target)


def test_the_year_still_running_never_leads_over_a_completed_one():
    assert _table("| Metric | 2025 | 2026 |", "| Students enrolled | 9,000 | 4,000 |") == [
        "- 9,000 students enrolled in 2025 (4,000 in 2026, year not complete)."]
    assert _table("| Metric | 2026 |", "| Students enrolled | 4,000 |") == [
        "- 4,000 students enrolled in 2026 (year not complete)."]
    assert _table("| Metric | 2025 | 2026 actual |", "| Students enrolled | 9,000 | 4,000 |")[0].startswith(
        "- 4,000 students enrolled in 2026")


def test_future_is_judged_from_the_documents_own_date():
    table = "\n| Metric | 2023 | 2024 |\n|---|---|---|\n| Students enrolled | 4,000 | 60,000 |\n"
    for title in ("# EduCo\nDate: 15 March 2023\n", "# EduCo deck, March 2023\n", "# EduCo\nMarch 2023\n"):
        assert "- Projected figure or target for 2024: 60,000 students enrolled." in tables_to_sentences(title + table)
    # A date inside a sentence is not the document's date.
    prose = "# EduCo\nWe opened our first school in March 2019. As of June 2022 we had 10 schools.\n"
    assert "- 60,000 students enrolled in 2024 (4,000 in 2023)." in tables_to_sentences(prose + table)
    for history in ("Serving rural Kenya since March 2019", "Launch date: March 2019", "Founded in March 2019"):
        assert document_as_of(f"# EduCo\n{history}\n", TODAY) == TODAY, history
    assert document_as_of("# EduCo\nImpact Report 2023/24\n", TODAY) == date(2024, 12, 31)
    assert document_as_of("# EduCo\nDate: 1 May 2099\n", TODAY) == TODAY


def test_ordinary_tables_read_as_before():
    assert _table("| Metric | 2023 | 2024 |", "| Patients treated | 18,000 | 31,000 |", "| Clinics | 4 | 7 |") == [
        "- 31,000 patients treated in 2024 (18,000 in 2023).", "- Clinics: 7 in 2024 (4 in 2023)."]
    assert _table("| Indicator | Value |", "| Farmers reached | 4,200 |") == ["- 4,200 farmers reached."]
    # "Budget", "Plan" and "Target group" are ordinary columns here.
    assert _table("| Programme | Students reached | Budget |", "| Literacy | 4,000 | $50,000 |") == [
        "- Literacy: Students reached: 4,000; Budget: $50,000."]
    assert _table("| Region | Health plan members | Target group size |", "| North | 400 | 900 |") == [
        "- North: Health plan members: 400; Target group size: 900."]
    assert _table("| Year | Deliveries |", "| 2023 | 310 |", "| 2024 | 740 |") == [
        "- 2023: Deliveries: 310.", "- 2024: Deliveries: 740."]
    assert _table("| Metric | 2024 |", "| Progress against target | 95% |") == ["- Progress against target: 95% in 2024."]


def test_words_and_units_in_a_row_are_not_lost():
    out = _table("| Metric | Unit | 2024 | Notes |", "| Farmers reached | thousand | 45 | Audited by KPMG |",
                 "| Emissions avoided | tCO2e | 8,400 | |", "| Region | | Kenya | |")
    assert out == ["- 45 thousand farmers reached in 2024.", "- Notes: Audited by KPMG.",
                   "- Emissions avoided: 8,400 tCO2e in 2024.", "| Region | | Kenya | |"]


@pytest.mark.parametrize("heading", ["Q1 2024", "Target group", "Target year", "2023-2025", "2,024", "Actual vs target",
                                     "Total", "Value", "Health plan members", "2024 % change"])
def test_headings_that_name_something_else_are_not_periods(heading):
    assert read_label(heading) is None


# --------------------------------------------------------------------------- Word and PowerPoint

def _fill(table, rows):
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            if value is not None:
                table.cell(r, c).text = value


def test_docx_tables_keep_order_equal_values_and_merged_headings(tmp_path):
    docx = pytest.importorskip("docx")
    document = docx.Document()
    document.add_heading("Results", 1)
    _fill(document.add_table(2, 3), [["Metric", "2023", "2024"], ["Patients treated", "500", "500"]])
    document.add_paragraph("We run clinics in Ghana.")
    merged = document.add_table(3, 4)
    merged.cell(0, 1).merge(merged.cell(0, 2))
    merged.cell(0, 0).merge(merged.cell(1, 0))
    _fill(merged, [["Metric", "2024", None, "2028"], [None, "Target", "Actual", "Target"],
                   ["Nurses trained", "90", "40", "600"]])
    path = tmp_path / "report.docx"
    document.save(path)
    text = read_document(path)
    assert "| Patients treated | 500 | 500 |" in text
    assert text.index("Patients treated") < text.index("We run clinics") < text.index("Nurses trained")
    assert "| Metric | 2024 Target | 2024 Actual | 2028 Target |" in text
    assert "- Nurses trained: 40 in 2024." in tables_to_sentences(text)
    assert _reach(assess_file(path, name="ClinicCo", sector="healthcare")) == 500


def test_docx_merged_figure_is_stated_once_and_frames_are_not_tables(tmp_path):
    docx = pytest.importorskip("docx")
    document = docx.Document()
    table = document.add_table(3, 3)
    table.cell(0, 0).merge(table.cell(0, 2))
    table.cell(2, 1).merge(table.cell(2, 2))
    _fill(table, [["Key results"], ["Metric", "2023", "2024"], ["Patients treated", "700"]])
    document.add_table(1, 1).cell(0, 0).text = "We trained 77 nurses in 2024."
    _fill(document.add_table(2, 2), [["Students served", "4,000"], ["Region", "Kenya"]])
    path = tmp_path / "report.docx"
    document.save(path)
    lines = read_document(path).splitlines()
    assert "Key results" in lines and "| Patients treated | 700 |  |" in lines
    assert "We trained 77 nurses in 2024." in lines
    # No heading row: the first row is data, not a heading.
    assert "- 4,000 students served." in tables_to_sentences("\n".join(lines))


def test_pptx_tables_and_nested_groups_are_read_with_slide_citations(tmp_path):
    pptx = pytest.importorskip("pptx")
    from pptx.util import Inches

    deck = pptx.Presentation()
    first = deck.slides.add_slide(deck.slide_layouts[5])
    first.shapes.title.text = "Reach"
    inner = first.shapes.add_group_shape().shapes.add_group_shape()
    inner.shapes.add_textbox(0, 0, Inches(3), Inches(1)).text_frame.text = "We run clinics in rural Ghana."
    second = deck.slides.add_slide(deck.slide_layouts[5])
    second.shapes.title.text = "Results"
    table = second.shapes.add_table(3, 4, Inches(1), Inches(2), Inches(6), Inches(2)).table
    table.cell(0, 1).merge(table.cell(0, 2))
    table.cell(0, 0).merge(table.cell(1, 0))
    _fill(table, [["Metric", "2024", None, "2028"], [None, "Target", "Actual", "Target"],
                  ["Patients treated", "31,000", "31,000", "90,000"]])
    path = tmp_path / "deck.pptx"
    deck.save(path)
    text = read_document(path)
    assert "We run clinics in rural Ghana." in text
    assert "| Patients treated | 31,000 | 31,000 | 90,000 |" in text
    bundle = assess_file(path, name="ClinicCo", sector="healthcare")
    assert _reach(bundle) == 31_000
    claim = next(c for c in bundle.assessment.impact_claims if "31,000 patients treated in 2024" in c.text)
    assert claim.source_page == 2
