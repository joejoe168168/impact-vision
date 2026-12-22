"""Internal, offline technical report. Render the saved assessment, never rescore it."""
from __future__ import annotations

import math
import re
from pathlib import PureWindowsPath
from typing import Any

from impact_vision.impact.ai_provenance import ai_provenance_for_report, machine_marking, mark_html
from impact_vision.impact.i18n_phrasebook import localize
from impact_vision.impact.report_templates.decision_report import _env, _outcome_label, _who
from impact_vision.impact.report_templates.design.strings import normalize_lang, translator

_LABELS = {
    "title": ("Technical impact report", "影響力技術報告", "影响力技术报告"),
    "private": ("Internal review only", "只供內部審閱", "仅供内部审阅"),
    "method": ("Impact model", "影響力模型", "影响力模型"),
    "coverage": ("Core metrics reported", "已報告核心指標", "已报告核心指标"),
    "review": ("Review status", "審閱狀態", "审阅状态"),
    "ranges": ("Modeled outcomes", "模型估算的成果", "模型估算的成果"),
    "none": ("No quantified outcome was supplied. Missing data is not zero.",
             "未提供量化成果。缺失資料不等於零。", "未提供量化成果。缺失数据不等于零。"),
    "read": ("P50 is the median. P10 and P90 bound the middle 80% of modeled values, not a confidence interval for observed impact. Never add unlike units.",
             "P50 為中位數。P10 至 P90 涵蓋模型中間 80% 的估值，並非實際影響的置信區間。不同單位不可相加。",
             "P50 为中位数。P10 至 P90 涵盖模型中间 80% 的估值，并非实际影响的置信区间。不同单位不可相加。"),
    "tasks": ("What to validate", "待核實事項", "待核实事项"),
    "conflict": ("Reconcile conflicting figures", "核對不一致的數字", "核对不一致的数字"),
    "risks": ("Potential adverse impacts", "潛在負面影響", "潜在负面影响"),
    "controls": ("Control mentioned; test effectiveness", "提及控制措施，須核實成效", "提及控制措施，须核实成效"),
    "missing": ("Control not identified", "未識別控制措施", "未识别控制措施"),
    "unknown": ("Not recorded", "未有記錄", "未记录"),
    "scope": ("Scope and limits", "範圍與限制", "范围与限制"),
    "limits": ("Document evidence scores do not verify individual claims. Check cohort, period, units and underlying study before relying on any estimate. Screening is not independent assurance or approval.",
               "文件的證據評分不代表個別聲明已獲核實。採用估值前，請核對群組、期間、單位和原始研究。篩查不等於獨立鑒證或批准。",
               "文件的证据评分不代表个别声明已获核实。采用估值前，请核对群体、期间、单位和原始研究。筛查不等于独立鉴证或批准。"),
    "illustrative": ("Illustrative parameters, not calibrated.", "參數只供示例，尚未校準。", "参数仅供示例，尚未校准。"),
    "provisional": ("Provisional: verify the change for this cohort.", "暫作估算：請核對此群組的實測改變。", "暂作估算：请核对此群体的实测改变。"),
    "actual": ("Monitoring inputs; modeled results are not direct observations.", "採用監測資料，模型估值並非直接觀察結果。", "采用监测数据，模型估值并非直接观察结果。"),
    "link": ("Check that the separate change estimate applies to the full population reached.",
             "請核對另一項改變估值是否適用於整個受惠群組。", "请核对另一项改变估值是否适用于整个受益群体。"),
    "basis": ("Inputs and uncertainty", "輸入及不確定性", "输入及不确定性"),
    "input": ("Factor", "因素", "因素"),
    "value": ("Median input", "輸入中位數", "输入中位数"),
    "share": ("Variance share", "變異佔比", "方差占比"),
    "guide": ("σ is the model’s log-scale spread. Shares describe variation in log output, not shares of impact. A dash means no value was supplied.",
              "σ 為模型在對數尺度上的離散程度。佔比指對數結果的變異，並非影響力份額。破折號表示未有資料。",
              "σ 为模型在对数尺度上的离散程度。占比指对数结果的变异，并非影响力份额。破折号表示未提供数据。"),
    "sources": ("Source excerpts", "來源摘錄", "来源摘录"),
    "page": ("p.", "頁", "页"),
    "unit": ("Outcome / unit", "成果／單位", "成果／单位"),
    "assumption": ("Model assumption", "模型假設", "模型假设"),
    "reported": ("Reported input", "申報數字", "申报数字"),
    "net": ("Check the model’s assumed comparison", "須核對模型假設的對照依據", "须核对模型假设的对照依据"),
    "applied": ("Model input", "模型輸入", "模型输入"),
    "config": ("Configuration", "設定識別碼", "配置标识码"),
    "source": ("Source", "資料來源", "数据来源"),
    "imports": ("Spreadsheet checks", "試算表匯入檢查", "电子表格导入检查"),
    "rows": ("Data rows read", "已讀取的資料行", "已读取的数据行"),
    "selected_count": ("Metrics selected", "已選用指標", "已选用指标"),
    "excluded_count": ("Rows excluded from scoring", "未納入評分的資料行", "未纳入评分的数据行"),
    "warning_count": ("Warnings", "警示", "警示"),
    "import_guide": (
        "Selection does not verify a value. Warnings can also apply to selected inputs. "
        "A row is not rejected just because it is older or duplicated.",
        "選用數值並不表示已核實。已選用的資料也可能附有警示。資料不會僅因屬於較早期間或重複出現而被剔除。",
        "选用数值并不表示已核实。已选用的数据也可能带有警示。数据不会仅因属于较早期间或重复出现而被排除。"),
    "checks": ("Rows to review", "待核對的資料行", "待核对的数据行"),
    "excluded": ("Excluded from scoring", "未納入評分", "未纳入评分"),
    "row": ("Row", "行號", "行号"),
    "samples": ("Selected inputs", "已選用的輸入資料", "已选用的输入数据"),
    "metric": ("Metric / source", "指標／來源", "指标／来源"),
    "period": ("Reporting period", "報告期間", "报告期间"),
    "import_value": ("Value", "數值", "数值"),
    "import_unit": ("Unit", "單位", "单位"),
    "extra_warnings": ("Additional warnings not shown", "未列出的其他警示", "未列出的其他警示"),
    "extra_selected": ("Additional selected metrics not shown", "未列出的其他已選用指標", "未列出的其他已选用指标"),
    "check_source": ("Check this row against the source spreadsheet.", "請對照原始試算表核對此行。", "请对照原始电子表格核对此行。"),
    "unknown_metric": ("Use an unambiguous metric name or IRIS+ ID.", "請填寫明確的指標名稱或 IRIS+ 編號。", "请填写明确的指标名称或 IRIS+ 编号。"),
    "text_input": ("Text withheld", "已隱去文字", "已隐去文字"),
    "invalid_value": ("Check the value and required format.", "請核對數值及所需格式。", "请核对数值及所需格式。"),
    "not_actual": ("Supply a reported actual, not a target or forecast.", "請提供已申報的實際數字，而非目標或預測。", "请提供已申报的实际数字，而非目标或预测。"),
    "missing_period": ("Confirm the missing reporting period.", "請確認缺漏的報告期間。", "请确认缺失的报告期间。"),
    "invalid_period": ("Use an unambiguous date or period.", "請填寫明確的日期或期間。", "请填写明确的日期或期间。"),
    "mixed_periods": ("Align reporting intervals before comparing values.", "比較數值前，請統一報告週期。", "比较数值前，请统一报告周期。"),
    "unit_conflict": ("Reconcile units and percentage scales.", "請核對單位及百分比的表示方式。", "请核对单位及百分比的表示方式。"),
    "value_conflict": ("Reconcile different values for the same period.", "請核對同一期間不一致的數值。", "请核对同一期间不一致的数值。"),
    "caller_override": ("Check the manually supplied value against this row.", "請對照此行核對手動提供的數值。", "请对照此行核对手动提供的数值。"),
}


def _number(value: Any, *, percent: bool = False) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return "—"
    if percent:
        return f"{value:.1%}".replace(".0%", "%")
    if 0 < abs(value) < 0.01:
        return f"{value:.3g}"
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def _rows(value: Any) -> list[dict[str, Any]]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _import_panel(raw: Any, labels: dict[str, str]) -> dict[str, Any] | None:
    """Project saved import metadata, never raw sheet cells, warning messages or client paths."""
    if not isinstance(raw, dict) or not raw:
        return None

    def count(value: Any) -> int | None:
        return value if type(value) is int and value >= 0 else None

    def field(value: Any) -> str:
        return value.strip() if isinstance(value, str) and re.fullmatch(r"[\w ./%$€£¥°+()²³·–—,-]{1,64}", value) else ""

    def location(item: dict[str, Any]) -> dict[str, str]:
        metric = str(item.get("metric_id") or "")
        row = count(item.get("row"))
        source = PureWindowsPath(str(item.get("source") or "")).name
        if not re.fullmatch(r"[\w .,&()（）+–—-]{1,96}\.(?:csv|xlsx)", source, flags=re.I):
            source = ""
        parts = (source, field(item.get("sheet")), f"{labels['row']} {row}" if row else "")
        return {"metric": metric if re.fullmatch(r"[A-Z]{2,5}\d{4}", metric) else "—",
                "location": " · ".join(s for s in parts if s)}

    counts = {key: count(raw.get(key)) for key in ("rows", "selected_count", "excluded_count", "warning_count")}
    codes = {"unknown_metric", "invalid_value", "not_actual", "missing_period", "invalid_period", "mixed_periods",
             "unit_conflict", "value_conflict", "caller_override"}
    warnings = []
    selected = []
    # Keep a useful sample in print while explicitly accounting for the producer's own cap.
    for item in _rows(raw.get("warnings"))[:5]:
        code = str(item.get("code") or "")
        warnings.append({**location(item), "excluded": item.get("excluded") is True,
                         "action": labels[code if code in codes else "check_source"]})
    for item in _rows(raw.get("selected"))[:5]:
        amount = item.get("value")
        numeric = type(amount) is int or (type(amount) is float and math.isfinite(amount))
        fallback = labels["text_input"] if isinstance(amount, str) and amount.strip() else "—"
        selected.append({**location(item), "period": field(item.get("period")) or "—",
                         "unit": field(item.get("unit")) or "—",
                         "amount": f"{amount:,}".removesuffix(".0") if numeric else fallback})
    if not warnings and not selected and all(n is None for n in counts.values()):
        return None
    return {"counts": [(labels[key], _number(n)) for key, n in counts.items()],
            "warnings": warnings, "selected": selected,
            "extra_warnings": max(0, (counts["warning_count"] or 0) - len(warnings)),
            "extra_selected": max(0, (counts["selected_count"] or 0) - len(selected))}


def _source(text: str, claims: list[dict[str, Any]], fallback: str) -> dict[str, str]:
    """Attach a page only on a unique exact match; never guess across files."""
    matches = [c for c in claims if str(c.get("text") or "").strip(" -•*\t") == text]
    match = matches[0] if len(matches) == 1 else {}
    page = str(match.get("source_page") or "")
    return {"text": text, "file": str(match.get("source_file") or fallback),
            "page": page if page.isdecimal() and len(page) < 8 and int(page) > 0 else ""}


def render_technical_report(report_data: dict[str, Any], *, lang: str = "en") -> str:
    """Refuse external or unrecognized audiences before touching sensitive fields."""
    audience = str(report_data.get("audience", "full")).strip().casefold()
    report_type = str(report_data.get("report_type", "")).strip().casefold()
    if audience not in {"full", "ic"} or "public" in report_type or report_type in {"lp", "lp_ready", "regulator"}:
        raise ValueError("Technical reports are restricted to internal full/ic assessments")

    lang = normalize_lang(lang)
    t = translator(lang)
    loc = ("en", "zh-HK", "zh-CN").index(lang)
    labels = {key: names[loc] for key, names in _LABELS.items()}
    block = report_data.get("expected_impact") or {}
    method = block.get("methodology") or {}
    version = method.get("methodology_version") or (report_data.get("methodology") or {}).get("expected_impact_version")
    claims = _rows(report_data.get("impact_claims"))
    source = str(report_data.get("source_label") or "")
    gate = block.get("gate") or {}
    state = gate.get("state")
    gate_label = t("verdict2_" + state) if state in ("ready", "evidence_plan", "fails_thesis") else "—"
    outcomes = []
    for item in _rows(block.get("outcomes")):
        kind = str(item.get("kind") or "")
        who = str(item.get("stakeholder") or "")
        name = _outcome_label(item, lang) if kind in ("people", "climate") else kind or "—"
        if who and kind == "people":
            name += " · " + _who(who, lang)
        unit = localize(str(item.get("unit") or "—"), lang)
        shares = {d.get("factor"): d.get("share") for d in _rows(item.get("all_drivers") or item.get("drivers"))}
        factors = []
        for f in _rows(item.get("factors")):
            key = str(f.get("name") or "—")
            label = t("factor_" + key)
            value = f.get("median")
            basis = labels["applied"]
            if key in ("Reach", "Tonnes per year"):
                basis = labels["reported"]
            elif key == "Depth of change" and item.get("depth_measured") is False:
                basis = labels["assumption"]
            elif key == "Without deadweight" and value == 1:
                basis = labels["net"]
            elif key in ("Duration (years)", "Probability of success", "Attribution", "Without deadweight"):
                basis = labels["assumption"]
            ratio = key in ("Depth of change", "Probability of success", "Attribution", "Without deadweight")
            factors.append({"name": key if label == "factor_" + key else label, "basis": basis,
                            "value": _number(value, percent=ratio), "sigma": _number(f.get("sigma")),
                            "share": _number(shares.get(key), percent=True)})
        sources = dict.fromkeys(str(item.get(k) or "").strip(" -•*\t") for k in ("source", "depth_source"))
        outcomes.append({"name": name, "unit": unit, "factors": factors,
                         "range": [_number(item.get(q)) for q in ("p10", "p50", "p90")],
                         "provisional": item.get("provisional") or item.get("depth_measured") is False,
                         "check_link": item.get("depth_basis") in ("adjacent_cohort", "cohort_study"),
                         "sources": [_source(s, claims, source) for s in sources if s]})
    tasks = [(localize(str(row.get("action") or ""), lang), localize(str(row.get("why") or ""), lang))
             for row in _rows(block.get("evidence_plan") or gate.get("plan")) if row.get("action")]
    conflicts = [(str(row.get("name") or row.get("metric_id") or ""), " / ".join(map(str, row.get("values") or [])))
                 for row in _rows(report_data.get("figure_conflicts"))]
    risks = [(localize(str(r["impact"]), lang), labels["controls"] if r.get("controlled") is True else
              labels["missing"] if r.get("controlled") is False else labels["unknown"])
             for r in _rows((report_data.get("negative_impacts") or {}).get("items")) if r.get("impact")]
    score = _number((block.get("evidence_quality") or {}).get("score"))
    coverage = _number(block.get("data_completeness_pct"))
    html = _env().get_template("technical_report.html.j2").render(
        l=labels, lang=lang, company=str((report_data.get("company") or {}).get("name") or "—"),
        generated=str(report_data.get("generated_at") or ""), source=source, version=str(version or "—"),
        config=str(method.get("config_hash") or ""), illustrative=method.get("status") == "illustrative",
        evidence=t("eq_title"), score=score if score == "—" else score + "/100",
        coverage=coverage if coverage == "—" else coverage + "%", gate=gate_label,
        actual=block.get("basis") == "actual", outcomes=outcomes, tasks=tasks, risks=risks, conflicts=conflicts,
        imports=_import_panel(report_data.get("metric_import_quality"), labels),
    )
    return mark_html(html, machine_marking(ai_provenance_for_report(report_data)))
