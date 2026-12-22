"""A DD question counts as addressed only when a passage is about the question."""

from impact_vision.impact.dd_checklist import analyze_document_coverage
from impact_vision.impact.report_templates.dd_report_html import render_dd_questionnaire_html


def _ids(matches):
    return {m.question.id for m in matches}


def test_one_generic_word_is_a_mention_not_an_answer():
    result = analyze_document_coverage(
        "We employ 180 permanent staff in Nairobi. We provide affordable credit to smallholder farmers. "
        "Our agents are paid on sales performance every month.", sector="fintech")
    assert {"HM03", "SF04", "GE05"} <= _ids(result.mentioned)
    assert not {"HM03", "SF04", "GE05"} & _ids(result.addressed)
    assert {"HM03", "SF04", "GE05"} <= {q.id for q in result.unanswered}


def test_generic_words_together_or_a_specific_term_address_the_question():
    result = analyze_document_coverage(
        "Our effective interest rate is 24% a year, against 60% at local lenders. "
        "Survey results show lasting change: gains are sustained long-term after the loan is repaid. "
        "We contribute to SDGs 1 and 5 through lending.", sector="fintech")
    assert {"SF04", "HM03", "IT05"} <= _ids(result.addressed)


def test_generic_words_in_unrelated_sentences_do_not_add_up():
    result = analyze_document_coverage(
        "We employ 180 permanent staff in Nairobi. The packaging is made from sustainable card stock.")
    assert "HM03" in _ids(result.mentioned)


def test_mentions_stay_open_and_are_quoted_in_the_report():
    result = analyze_document_coverage("We employ 180 permanent staff in Nairobi and Kisumu today.")
    assert len(result.addressed) + len(result.unanswered) == result.total_questions
    html = render_dd_questionnaire_html(result, company_name="X")
    assert "Mentioned, not answered" in html
    assert "“We employ 180 permanent staff in Nairobi and Kisumu today”" in html
