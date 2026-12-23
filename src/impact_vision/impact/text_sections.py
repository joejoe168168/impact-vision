"""Split a pitch deck / memo into role sections (v8 W0.5).

Scoring used to read only the first 1,000 characters of a document. That hid
the evidence and risk sections, and it read the *problem statement* ("kerosene
causes indoor air pollution") as the company's own adverse impact. Scorers now
read :func:`scoring_text`: the whole document minus the sections that describe
the world rather than the company (problem, market, competition, team, ask).

Sections are found from headings: markdown ``#`` lines, short title-case or
upper-case lines, and "Label:" lines. A document with no recognisable headings
is used whole.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# Section role by heading keyword (first match wins, checked in order).
_ROLES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("risk", ("risk", "what could go wrong", "mitigation", "safeguard", "negative impact", "do no harm")),
    ("evidence", ("evidence", "results", "impact to date", "traction", "evaluation", "outcomes",
                  "verification", "proof", "track record", "data")),
    ("problem", ("problem", "challenge", "the need", "context", "why now", "status quo", "pain")),
    ("market", ("market", "opportunity size", "tam", "competition", "competitor", "landscape")),
    ("governance", ("governance", "policy", "policies", "oversight")),
    ("team", ("team", "founder", "leadership", "advisor", "board")),
    ("ask", ("the ask", "funding", "use of funds", "investment ask", "raise", "financials", "terms")),
    ("solution", ("solution", "product", "what we do", "business model", "how it works", "approach",
                  "model", "theory of change", "targets", "plan")),
)
# Roles that describe the world, not the company: excluded from scoring text.
CONTEXT_ROLES = frozenset({"problem", "market", "team", "ask"})

_MD_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$")
_LABEL_LINE = re.compile(r"^\s*([A-Z][A-Za-z &/'’-]{2,40}):\s*$")


@dataclass
class Section:
    heading: str
    role: str
    text: str


def _role_for(heading: str) -> str:
    lowered = heading.lower()
    for role, keywords in _ROLES:
        if any(re.search(r"\b" + re.escape(k), lowered) for k in keywords):
            return role
    return "other"


def _heading(line: str, *, after_blank: bool) -> str | None:
    stripped = line.strip()
    if not stripped or len(stripped) > 60:
        return None
    match = _MD_HEADING.match(line)
    if match:
        return match.group(1).strip()
    match = _LABEL_LINE.match(line)
    if match:
        return match.group(1).strip()
    words = stripped.split()
    if (
        after_blank
        and 1 <= len(words) <= 6
        and stripped[0].isupper()
        and not stripped.endswith((".", ",", ";", ":", "!", "?"))
        and not any(c.isdigit() for c in stripped)
    ):
        return stripped
    return None


def split_sections(text: str) -> list[Section]:
    sections: list[Section] = []
    heading: str = ""
    buffer: list[str] = []
    previous_blank = True
    for line in (text or "").splitlines():
        found = _heading(line, after_blank=previous_blank)
        previous_blank = not line.strip()
        if found is not None:
            if buffer or heading:
                sections.append(Section(heading, _role_for(heading) if heading else "intro", "\n".join(buffer)))
            heading, buffer = found, []
        else:
            buffer.append(line)
    sections.append(Section(heading, _role_for(heading) if heading else "intro", "\n".join(buffer)))
    return [s for s in sections if s.text.strip() or s.heading]


def scoring_text(text: str) -> str:
    """The document minus problem / market / team / ask sections.

    Falls back to the whole text when headings can't be found or when the
    filter would remove almost everything.
    """
    sections = split_sections(text)
    if len(sections) <= 1:
        return text or ""
    kept = [f"{s.heading}\n{s.text}" if s.heading else s.text for s in sections if s.role not in CONTEXT_ROLES]
    result = "\n".join(kept).strip()
    return result if len(result) >= 0.25 * len((text or "").strip()) else (text or "")


# Headings that say the section is someone else's evidence (an industry study,
# a comparable programme, a benchmark), not this company's results. Its figures
# are context: not the company's reach and not the company's own targets.
COMPARABLE_HEADING = re.compile(
    r"comparabl|benchmark|peer\s+(?:programmes?|programs?|companies|projects)|"
    r"not\s+(?:the\s+)?results?\s+of\s+(?:this|the|our)\s+(?:programme|program|company|business|project|fund)|"
    r"industry\s+evidence|external\s+evidence|literature|evidence\s+from\s+(?:others|elsewhere)|"
    r"third[\s-]party\s+(?:evidence|programmes?|programs?)|other\s+(?:programmes?|programs?|organisations?|organizations?)",
    re.IGNORECASE,
)
# Headings whose sentences are the company's own forward targets.
TARGET_HEADING = re.compile(r"\b(?:targets?|goals?|objectives?|kpis?|commitments?)\b|目標|目标", re.IGNORECASE)

_MD_ANY = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")


class SectionLocator:
    """Which headings a sentence sits under.

    Markdown headings are read at any length and keep their nesting (a ``###``
    under a ``#`` keeps both); other detected headings (short title lines,
    "Label:" lines) sit below the last markdown heading.
    """

    def __init__(self, text: str) -> None:
        self._text = text or ""
        self._lower = self._text.lower()
        self._marks: list[tuple[int, tuple[str, ...]]] = []
        stack: list[tuple[int, str]] = []
        offset = 0
        previous_blank = True
        for line in self._text.splitlines(keepends=True):
            md = _MD_ANY.match(line.rstrip("\n"))
            plain = None if md else _heading(line.rstrip("\n"), after_blank=previous_blank)
            if md or plain:
                level = len(md.group(1)) if md else 7
                title = (md.group(2) if md else plain or "").strip()
                stack = [(lvl, h) for lvl, h in stack if lvl < level] + [(level, title)]
                self._marks.append((offset, tuple(h for _, h in stack)))
            previous_blank = not line.strip()
            offset += len(line)

    def trail(self, sentence: str) -> tuple[str, ...]:
        """Headings above *sentence* (outermost first); () when not found."""
        key = re.sub(r"\s+", " ", (sentence or "").strip(" -•*|\t").lower())[:50]
        if not key:
            return ()
        idx = self._lower.find(key)
        if idx < 0:
            idx = self._lower.find(key[:30])  # reflowed or table-converted text
            if idx < 0:
                return ()
        current: tuple[str, ...] = ()
        for pos, trail in self._marks:
            if pos > idx:
                break
            current = trail
        return current

    def is_comparable(self, sentence: str, pattern: re.Pattern[str] | None = None) -> bool:
        """True when a heading above *sentence* marks it as others' evidence."""
        pat = pattern or COMPARABLE_HEADING
        return any(pat.search(h) for h in self.trail(sentence))

    def in_context_role(self, sentence: str) -> bool:
        """True when any heading above *sentence* is a problem / market / team / ask heading.

        Unlike :func:`scoring_text` (flat sections), this follows nesting: a
        "### 2.2 Scale" under "## 2. The problem" is problem context too.
        """
        return any(_role_for(h) in CONTEXT_ROLES for h in self.trail(sentence))

    def in_targets(self, sentence: str) -> bool:
        trail = self.trail(sentence)
        return bool(trail) and bool(TARGET_HEADING.search(trail[-1]))


def company_text(company: object) -> str:
    """What the scorers read: the sectioned document when known, else the description."""
    return getattr(company, "assessment_text", "") or getattr(company, "description", "") or ""


__all__ = ["COMPARABLE_HEADING", "CONTEXT_ROLES", "TARGET_HEADING", "Section", "SectionLocator", "company_text",
           "scoring_text", "split_sections"]
