"""F3: IC one-pager. One printed A4 page for the committee pack.

Built from :func:`decision_report.build_view`, so every number is the one in
the impact report. Fixed A4 layout; text is clamped so it cannot overflow.
"""

from __future__ import annotations

from html import escape as e
from typing import Any

# Labels come from the shared string table (design/strings.py, keys ``op_*``,
# ``cond_*``, ``eq_title``, ``impact_*``) so en, zh-HK and zh-CN match the other deliverables.
_KEYS = {"title": "op_title", "impact": "op_impact", "reasons": "op_reasons", "conditions": "op_conditions",
         "negative": "op_negative", "control": "op_control", "no_control": "op_no_control",
         "evidence": "eq_title", "none": "op_none", "business": "op_business", "ask": "op_ask", "how": "op_how",
         "assumed": "op_assumed", "risks": "op_risks", "five_d": "op_five_d", "top_sdg": "op_top_sdg", "gw": "op_gw",
         "decision": "op_decision", "dec_yes": "op_dec_yes", "dec_cond": "op_dec_cond", "dec_no": "op_dec_no",
         "sign": "op_sign", "no_estimate": "op_no_estimate"}


def _headings(lang: str) -> dict[str, str]:
    from impact_vision.impact.report_templates.design.strings import translator

    t = translator(lang)
    return {**{name: t(key) for name, key in _KEYS.items()}, "range": "P10–P90",
            "kind_people": t("impact_people"), "kind_climate": t("impact_climate")}


_TONES = {"good": "#1a7f4b", "warning": "#a15c00", "serious": "#a15c00", "critical": "#b3261e", "neutral": "#444c56"}

_CSS = """
@page { size: A4; margin: 0; }
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body { font: 9.8pt/1.33 system-ui, -apple-system, "Segoe UI", "Noto Sans CJK TC", "PingFang HK", sans-serif;
       color: #1c2128; background: #fff; }
.page { width: 210mm; max-width: 100%; min-height: 297mm; margin: 0 auto; padding: 11mm 14mm 9mm;
        display: flex; flex-direction: column; gap: 3mm; overflow-wrap: anywhere; }
@media print {
  .page { width: 210mm; height: 297mm; min-height: 0; margin: 0; overflow: hidden;
          page-break-after: avoid; break-after: avoid; }
}
header { display: flex; justify-content: space-between; align-items: baseline; gap: 6mm; border-bottom: 1.5pt solid #1c2128;
         padding-bottom: 2mm; }
h1 { font-size: 17pt; margin: 0; } h2 { font-size: 8.5pt; letter-spacing: .04em;
     margin: 0 0 1.2mm; color: #57606a; }
p { margin: 0; }
.meta { font-size: 9pt; color: #57606a; }
.verdict { border-left: 4pt solid var(--tone); padding: 2mm 4mm; background: #f6f8fa; }
.verdict strong { font-size: 14pt; color: var(--tone); display: block; }
.clamp1, .clamp2, .clamp3, .clamp4 { display: -webkit-box; -webkit-box-orient: vertical; overflow: hidden; }
.clamp1 { -webkit-line-clamp: 1; } .clamp2 { -webkit-line-clamp: 2; } .clamp3 { -webkit-line-clamp: 3; }
.clamp4 { -webkit-line-clamp: 4; }
.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 6mm; }
.col { display: flex; flex-direction: column; gap: 3mm; min-width: 0; }
.tiles { display: grid; grid-template-columns: repeat(3, 1fr); gap: 3mm; }
.tile { border: .5pt solid #d0d7de; border-radius: 1.5mm; padding: 1.8mm 2.6mm; }
.tile b { font-size: 13pt; display: block; line-height: 1.25; }
ol, ul { margin: 0; padding-left: 5mm; } li { margin-bottom: 1.1mm; }
.cond { list-style: none; padding: 0; } .cond li { border-left: 2pt solid #8fb8de; padding-left: 2.4mm; margin-bottom: 1.7mm; }
.outcome { margin-bottom: 2mm; } .outcome b { font-size: 15pt; }
.bar { position: relative; height: 3mm; background: #eaeef2; border-radius: 1.5mm; margin: 1mm 0; }
.bar i { position: absolute; top: 0; height: 100%; background: #8fb8de; border-radius: 1.5mm; }
.bar u { position: absolute; top: -0.7mm; width: 0.8mm; height: 4.4mm; background: #1c2128; }
.chain { display: grid; grid-template-columns: repeat(var(--n), 1fr); gap: 1.2mm; margin-top: 1.5mm; }
.chain div { background: #f6f8fa; border-radius: 1mm; padding: 1.2mm 1.6mm; font-size: 8pt; line-height: 1.25; }
.chain b { display: block; font-size: 10pt; }
.dims { display: grid; grid-template-columns: max-content 1fr max-content; gap: 1mm 2.5mm; align-items: center; font-size: 9pt; }
.dims span { height: 2.2mm; background: #eaeef2; border-radius: 1mm; overflow: hidden; }
.dims span i { display: block; height: 100%; background: #2f6fb0; }
.sign { display: grid; grid-template-columns: max-content max-content max-content 1fr; gap: 5mm; font-size: 9pt; align-items: end; }
.sign s { text-decoration: none; display: inline-block; width: 3mm; height: 3mm; border: .8pt solid #57606a; margin-right: 1.5mm;
          vertical-align: -0.4mm; }
.sign em { font-style: normal; color: #57606a; border-bottom: .6pt solid #57606a; padding-bottom: .5mm; }
small { color: #57606a; font-size: 8.5pt; }
footer { margin-top: auto; border-top: .5pt solid #d0d7de; padding-top: 1.6mm; font-size: 7.5pt; color: #57606a; }
/* Last, so that it wins over the desktop grids above. */
@media screen and (max-width: 210mm) {
  .page { width: auto; min-height: 0; padding: 6mm 5mm; } .grid, .tiles, .chain, .sign { grid-template-columns: 1fr; }
  header { flex-wrap: wrap; gap: 2mm; }
  .clamp1, .clamp2, .clamp3, .clamp4 { display: block; overflow: visible; }  /* A phone scrolls: show every word. */
}
"""


def _items(rows: list[str], empty: str, tag: str = "ol", clamp: int = 2) -> str:
    if not rows:
        return f"<p>{e(empty)}</p>"
    return f"<{tag}>" + "".join(f"<li><span class='clamp{clamp}'>{e(r)}</span></li>" for r in rows) + f"</{tag}>"


def _condition(c: dict[str, Any], lang: str) -> dict[str, str]:
    """Type and deadline as a label, the request in full (the company's own quotes stay verbatim)."""
    from impact_vision.impact.i18n_phrasebook import localize
    from impact_vision.impact.report_templates.design.strings import translator

    kind = str(c.get("type") or "")
    label = translator(lang)(f"cond_{kind}")
    label = kind.replace("_", " ") if label == f"cond_{kind}" else label
    timing = localize(str(c.get("timing") or ""), lang)
    return {"text": localize(str(c.get("text") or ""), lang), "label": " · ".join(x for x in (label, timing) if x)}


def build_onepager(data: dict[str, Any], lang: str = "en", branding: dict[str, Any] | None = None) -> dict[str, Any]:
    """The one-pager's content, from the same view the impact report uses."""
    from impact_vision.impact.expected_impact import suggest_conditions
    from impact_vision.impact.i18n_phrasebook import localize
    from impact_vision.impact.report_templates.decision_report import build_view

    view = build_view(data, audience="ic", lang=lang, branding=branding)
    block = data.get("expected_impact") or {}
    verdict = view.get("verdict") or {}
    impact = view.get("impact") or {}
    negatives = sorted((data.get("negative_impacts") or {}).get("items") or [], key=lambda i: -(i.get("score") or 0))
    risks = [{"impact": localize(n.get("impact", ""), view["lang"]), "band": n.get("band", ""),
              "controlled": bool(n.get("controlled"))} for n in negatives[:3]]
    outcomes = []
    for raw, row in list(zip(block.get("outcomes") or [], impact.get("rows") or []))[:2]:
        factors = [{"name": f["name"], "value": f["value"],
                    "assumed": str(source.get("why_key", "")) not in _FROM_DOCUMENT}
                   for f, source in zip(row["factors"], raw.get("factors") or [])]
        outcomes.append({**{k: row[k] for k in ("kind", "unit", "p10", "p50", "p90", "bar", "spread", "stakeholder", "meaning")},
                         "factors": factors})
    sdgs = view["sdg"]["material"]
    greenwashing = view.get("greenwashing") or {}
    return {
        "lang": view["lang"],
        "company": view["company"],
        "generated": view["generated"],
        "business": ((view["pathway"][0]["items"] or [{}])[0]).get("text", ""),
        "ask": str((block.get("ask") or {}).get("text", "")).strip(),
        "verdict": {"label": verdict.get("label", ""), "tone": verdict.get("tone", "neutral"),
                    "note": verdict.get("note") or verdict.get("recommendation", "")},
        "outcomes": outcomes,
        "reasons": list(verdict.get("reasons") or [])[:3],
        "conditions": [_condition(c, view["lang"]) for c in suggest_conditions(block)[:3]],
        "negative": risks[0] if risks else None,
        "risks": risks,
        "five_d": view.get("five_d"),
        "top_sdg": sdgs[0] if sdgs else None,
        "greenwashing": {"score": round(greenwashing["score"]), "label": greenwashing["classification"]} if greenwashing else None,
        "evidence_quality": impact.get("eq"),
        "stamp": view.get("methodology_label", ""),
        "ai_disclosure": (view.get("ai") or {}).get("disclosure", ""),
    }


# Factor bases read from the documents; every other factor is a model assumption.
_FROM_DOCUMENT = {"why_reported", "why_reported_verified", "why_depth", "why_cumulative", "why_dw_netted"}


def render_ic_onepager(data: dict[str, Any], lang: str = "en", branding: dict[str, Any] | None = None) -> str:
    """One A4 page: verdict, expected impact, reasons, conditions with deadlines, main risks and sign-off."""
    from impact_vision.impact.ai_provenance import (
        ai_provenance_for_report,
        machine_marking,
        mark_html,
    )

    p = build_onepager(data, lang, branding)
    h = _headings(p["lang"])
    tone = _TONES.get(p["verdict"]["tone"], _TONES["neutral"])
    outcomes = ""
    for o in p["outcomes"]:
        chain = "".join(
            f"<div><b>{'× ' if n else ''}{e(str(f['value']))}</b>{e(f['name'])}"
            f"{' <small>(' + e(h['assumed']) + ')</small>' if f['assumed'] else ''}</div>"
            for n, f in enumerate(o["factors"]))
        outcomes += (
            f"<div class='outcome'><b>{e(str(o['p50']))}</b> {e(str(o['unit']))} <small>· {e(str(o['kind']))}</small>"
            f"<div class='bar'><i style='left:{o['bar']['left']}%;width:{o['bar']['width']}%'></i>"
            f"<u style='left:{o['bar']['mid']}%'></u></div>"
            f"<small class='clamp1'>{h['range']}: {e(str(o['p10']))}–{e(str(o['p90']))} · {e(str(o['spread']))}</small>"
            f"<small class='clamp2'>{e(o['meaning'])}</small>"
            + (f"<div class='chain' style='--n:{len(o['factors'])}' role='group' aria-label='{e(h['how'], quote=True)}'>{chain}</div>"
               if len(p["outcomes"]) == 1 else "") + "</div>")
    outcomes = outcomes or f"<p>{e(h['no_estimate'])}</p>"
    risks = "".join(f"<li><span class='clamp2'>{e(r['impact'])}</span>"
                    f"<small>{e(h['control'] if r['controlled'] else h['no_control'])}</small></li>" for r in p["risks"])
    risks = f"<ul>{risks}</ul>" if risks else f"<p>{e(h['none'])}</p>"
    conditions = "".join(f"<li><small class='clamp1'>{e(c['label'])}</small><span class='clamp4'>{e(c['text'])}</span></li>"
                         for c in p["conditions"])
    conditions = f"<ol class='cond'>{conditions}</ol>" if conditions else f"<p>{e(h['none'])}</p>"
    eq, sdg, gw = p["evidence_quality"], p["top_sdg"], p["greenwashing"]
    tiles = [
        (h["evidence"], f"{eq['score']}/100", str(eq.get("sub") or eq.get("label", ""))) if eq else (h["evidence"], "—", ""),
        (h["top_sdg"], f"SDG {sdg['goal']}", sdg["name"]) if sdg else (h["top_sdg"], "—", ""),
        (h["gw"], f"{gw['score']}/100", gw["label"]) if gw else (h["gw"], "—", ""),
    ]
    tile_html = "".join(f"<div class='tile'><h2>{e(a)}</h2><b>{e(b)}</b><small class='clamp2'>{e(d)}</small></div>"
                        for a, b, d in tiles)
    dims = "".join(f"<div>{e(r['label'])}</div><span><i style='width:{min(100, r['score'] * 20):.0f}%'></i></span>"
                   f"<b>{r['score']:.1f}</b>" for r in (p["five_d"] or {}).get("rows", []))
    c = p["company"]
    meta = " · ".join(x for x in (c.get("sector"), c.get("geography"),
                                  f"{h['ask']} {p['ask']}" if p["ask"] else "", p["generated"]) if x)
    business = (f"<section><h2>{e(h['business'])}</h2><p class='clamp2'>{e(p['business'])}</p></section>"
                if p["business"] else "")
    body = (
        f"<!doctype html><html lang='{e(p['lang'])}'><head><meta charset='utf-8'>"
        f"<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<title>{e(h['title'])} · {e(c['name'])}</title><style>{_CSS}</style></head><body>"
        f"<main class='page' style='--tone:{tone}'>"
        f"<header><h1 class='clamp1'>{e(c['name'])}</h1><span class='meta'>{e(h['title'])} · {e(meta)}</span></header>"
        f"<section class='verdict'><strong>{e(p['verdict']['label'])}</strong>"
        f"<span class='clamp2'>{e(p['verdict']['note'])}</span></section>"
        f"{business}"
        f"<section><h2>{e(h['impact'])}</h2>{outcomes}</section>"
        f"<div class='tiles'>{tile_html}</div>"
        f"<div class='grid'><div class='col'><section><h2>{e(h['reasons'])}</h2>{_items(p['reasons'], h['none'], 'ul', 2)}"
        f"</section><section><h2>{e(h['conditions'])}</h2>{conditions}</section></div>"
        f"<div class='col'><section><h2>{e(h['five_d'])}</h2><div class='dims'>{dims}</div></section>"
        f"<section><h2>{e(h['risks'])}</h2>{risks}</section></div></div>"
        f"<section><h2>{e(h['decision'])}</h2><div class='sign'><span><s></s>{e(h['dec_yes'])}</span>"
        f"<span><s></s>{e(h['dec_cond'])}</span><span><s></s>{e(h['dec_no'])}</span><em>{e(h['sign'])}</em></div></section>"
        f"<footer><div class='clamp1'>{e(p['stamp'])}</div><div class='clamp2'>{e(p['ai_disclosure'])}</div></footer>"
        f"</main></body></html>"
    )
    return str(mark_html(body, machine_marking(ai_provenance_for_report(data))))
