"""Heuristic source verifier — rule-based, no external API.

This is the deterministic fall-back verifier. It applies straightforward
rules:

  * Quantified outcomes with explicit year + unit + verifying organisation
    cited nearby in the source corpus → verified=True
  * Commitments (forward-looking) → verified=False but flagged as
    ``promissory`` rather than fabricated.
  * Vague / ambiguous wording → verified=False with a "weak language" reason.

A real production deployment would replace this with an adapter that calls
out to (e.g.) audit firm databases, regulator filings, scientific
publications, etc.
"""
from __future__ import annotations

import re

from impact_vision.impact.extractors.base import (
    ExtractedClaim,
    SourceVerifier,  # noqa: F401 — re-exported protocol for documentation / subclassing
    VerificationResult,
)


_AUTHORITATIVE_SOURCE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("audited", re.compile(r"\baudited\b", re.IGNORECASE)),
    ("third-party", re.compile(r"\bthird[- ]party\b", re.IGNORECASE)),
    ("verified by", re.compile(r"\bverified by\b", re.IGNORECASE)),
    ("certified by", re.compile(r"\bcertified by\b", re.IGNORECASE)),
    ("validated by", re.compile(r"\bvalidated by\b", re.IGNORECASE)),
    ("assured by", re.compile(r"\bassured by\b", re.IGNORECASE)),
    ("attested by", re.compile(r"\battested by\b", re.IGNORECASE)),
    ("iso", re.compile(r"\biso[\s:-]*\d{4,5}\b", re.IGNORECASE)),
    ("sgs", re.compile(r"\bsgs\b", re.IGNORECASE)),
    ("bureau veritas", re.compile(r"\bbureau veritas\b", re.IGNORECASE)),
    ("deloitte", re.compile(r"\bdeloitte\b", re.IGNORECASE)),
    ("kpmg", re.compile(r"\bkpmg\b", re.IGNORECASE)),
    ("ernst & young", re.compile(r"\bernst\s*&\s*young\b", re.IGNORECASE)),
    ("ey", re.compile(r"\bEY\b")),
    ("pwc", re.compile(r"\bpwc\b|\bpricewaterhousecoopers\b", re.IGNORECASE)),
    ("moody's", re.compile(r"\bmoody'?s\b", re.IGNORECASE)),
    ("msci", re.compile(r"\bmsci\b", re.IGNORECASE)),
    ("sustainalytics", re.compile(r"\bsustainalytics\b", re.IGNORECASE)),
    ("verra", re.compile(r"\bverra\b", re.IGNORECASE)),
    ("gold standard", re.compile(r"\bgold standard\b", re.IGNORECASE)),
    ("sbti", re.compile(r"\bsbti\b", re.IGNORECASE)),
    ("cdp", re.compile(r"\bcdp\b", re.IGNORECASE)),
)


def _asserted_hit(pattern: re.Pattern[str], raw: str) -> bool:
    from impact_vision.impact.negation import asserted

    return any(asserted(raw, m.start(), m.end()) for m in pattern.finditer(raw or ""))
_WEAK_LANGUAGE = (
    "could", "may", "might", "potentially", "approximately", "around", "roughly",
    "estimated", "estimate", "projected", "expected", "anticipated",
)


class HeuristicVerifier:
    """Concrete `SourceVerifier` — deterministic, no external calls."""
    id = "heuristic"

    def verify(
        self, claim: ExtractedClaim, *, context: dict | None = None
    ) -> VerificationResult:
        raw_claim = claim.text or ""
        raw_corpus = (context or {}).get("source_corpus") or ""
        text = raw_claim.lower()

        sources_hit = [
            label
            for label, pat in _AUTHORITATIVE_SOURCE_PATTERNS
            if _asserted_hit(pat, raw_claim) or _asserted_hit(pat, raw_corpus)
        ]
        weak_hit = [w for w in _WEAK_LANGUAGE if re.search(rf"\b{re.escape(w)}\b", text)]

        if claim.category == "commitment":
            return VerificationResult(
                claim_text=claim.text,
                verified=False,
                confidence=0.3,
                reason="Forward-looking commitment — not verifiable until target year.",
                supporting_sources=sources_hit,
                verifier_id=self.id,
            )

        if claim.category in {"certification"} and sources_hit:
            return VerificationResult(
                claim_text=claim.text,
                verified=True,
                confidence=0.7,
                reason="Certification mentioned alongside accredited body.",
                supporting_sources=sources_hit,
                verifier_id=self.id,
            )

        if claim.category in {"outcome", "output"}:
            has_year = claim.metric_year is not None
            has_value = claim.metric_value is not None
            if has_year and has_value and sources_hit:
                return VerificationResult(
                    claim_text=claim.text,
                    verified=True,
                    confidence=0.65,
                    reason="Quantified outcome with year, unit, and authoritative source.",
                    supporting_sources=sources_hit,
                    verifier_id=self.id,
                )
            if has_year and has_value:
                return VerificationResult(
                    claim_text=claim.text,
                    verified=False,
                    confidence=0.4,
                    reason="Quantified, but no third-party assurance found in the surrounding text.",
                    verifier_id=self.id,
                )

        if weak_hit:
            return VerificationResult(
                claim_text=claim.text,
                verified=False,
                confidence=0.2,
                reason=f"Weak / hedging language detected: {', '.join(weak_hit)}.",
                verifier_id=self.id,
            )

        return VerificationResult(
            claim_text=claim.text,
            verified=False,
            confidence=0.25,
            reason="Insufficient evidence to verify.",
            verifier_id=self.id,
        )
