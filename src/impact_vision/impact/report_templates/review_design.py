"""Shared presentation for the internal IC memo and diligence workpaper only."""

from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def review_head() -> str:
    """Inline the house style so the document works without network or adjacent files."""
    css = (Path(__file__).parent / "design" / "review.css").read_text(encoding="utf-8")
    return f"<style>{css}</style>"


# New chrome only. Existing headings and checklist items still pass through localize_document.
_LABELS = {
    "scope": ("Review scope", "審閱範圍", "审阅范围"),
    "follow_up": ("Priority follow-up", "優先跟進事項", "优先跟进事项"),
    "completeness": ("Data completeness", "數據完整度", "数据完整度"),
    "open": ("Open", "待跟進", "待跟进"),
    "response": ("Written response with a source reference", "書面回覆並註明資料來源", "书面回复并注明资料来源"),
    "request": ("Request supporting evidence", "索取佐證資料", "索取佐证材料"),
    "review": ("Review the matched answers", "核對已配對的答案", "核对已匹配的答案"),
    "missing": (
        "An unanswered question indicates a gap in the supplied material, not an adverse finding.",
        "問題未獲回應，表示所交資料有缺口，並不代表發現負面事項。",
        "问题未获回应，表示所交资料有缺口，并不代表发现负面事项。",
    ),
    "scope_note": (
        "Coverage counts automated matches, not verified answers. Share only the information request with the company.",
        "覆蓋率按自動配對計算，不代表答案已核實。請只向公司發送資料索取部分。",
        "覆盖率按自动匹配计算，不代表答案已核实。请只向公司发送资料索取部分。",
    ),
    "none": ("No open questions in this checklist.", "本清單沒有待跟進的問題。", "本清单没有待跟进的问题。"),
    "no_checklist": ("No applicable questions to assess.", "沒有適用問題可供評估。", "没有适用问题可供评估。"),
    "first": (
        "Start with one open question from each of the leading topics. Use the reference to find the full request.",
        "先就各主要範疇跟進一條問題。按編號可查閱完整要求。",
        "先就各主要领域跟进一个问题。按编号可查阅完整要求。",
    ),
    "priority3": ("Priority 3 · Additional context", "優先次序 3 · 補充資料", "优先次序 3 · 补充资料"),
    "tracking": (
        "Checkboxes are for this working copy only. Print to retain your marks.",
        "勾選只適用於本工作副本，請列印以保留記錄。",
        "勾选仅适用于本工作副本，请打印以保留记录。",
    ),
    "reply_note": (
        "Please reference each question ID in your response. For each attachment, include the document date and page or section.",
        "回覆時請註明問題編號，並列明各附件的文件日期及頁碼或章節。",
        "回复时请注明问题编号，并列明各附件的文件日期及页码或章节。",
    ),
    "forecast": (
        "These are model estimates, not measured results. P50 is the central estimate; P10 and P90 show the range.",
        "以下為模型估算，並非實測成果。P50 是中位估算，P10 及 P90 顯示估算範圍。",
        "以下为模型估算，并非实测成果。P50 是中位估算，P10 和 P90 显示估算范围。",
    ),
    "reasons": ("Decision drivers", "判定依據", "判定依据"),
    "gate_scope": (
        "The impact assessment informs committee review. It does not authorize an investment.",
        "影響力評估供投委會審議，並不構成投資批准。",
        "影响力评估供投委会审议，并不构成投资批准。",
    ),
    "check_note": (
        "The individual thesis checks below are separate from the overall impact recommendation.",
        "以下各項投資論點檢查，與整體影響力建議分開列示。",
        "以下各项投资论点检查，与整体影响力建议分开列示。",
    ),
}


def review_label(key: str, lang: str) -> str:
    return _LABELS[key][{"zh-HK": 1, "zh-CN": 2}.get(lang, 0)]
