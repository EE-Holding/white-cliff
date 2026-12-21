"""Plain-English business description and risks grounded in the 10-K text."""

from __future__ import annotations

import html
import re

from white_cliff.advice import advice_reason
from white_cliff.prices import is_price_text
from white_cliff.redact import contains_personal
from white_cliff.wording import banned_term

_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


def filing_text(raw: str) -> str:
    text = html.unescape(_TAG.sub(" ", raw))
    return _SPACE.sub(" ", text).strip()


def _section(text: str, start_pat: str, end_pat: str) -> str:
    starts = list(re.finditer(start_pat, text, flags=re.I))
    if not starts:
        return ""
    chosen = None
    for match in starts:
        after = text[match.end() : match.end() + 24].lstrip()
        if after[:1].isdigit():
            continue
        if after.startswith("”") or after.startswith('"') or after.startswith(" of "):
            continue
        chosen = match
        break
    if chosen is None:
        chosen = starts[-1]
    rest = text[chosen.start() :]
    end_match = re.search(end_pat, rest[20:], flags=re.I)
    if end_match:
        rest = rest[: 20 + end_match.start()]
    return rest


def _sentences(text: str) -> list[str]:
    parts = [part.strip() for part in _SENTENCE.split(text) if part.strip()]
    cleaned = []
    for part in parts:
        words = part.split()
        if len(words) < 6:
            continue
        if len(words) > 50:
            part = " ".join(words[:50]).rstrip(",;:") + "."
        cleaned.append(part)
    return cleaned


def _usable(sentence: str) -> bool:
    if contains_personal(sentence):
        return False
    if advice_reason(sentence):
        return False
    if is_price_text(sentence):
        return False
    cleaned = (
        sentence.replace("risks", " ")
        .replace("risk", " ")
        .replace("Risks", " ")
        .replace("Risk", " ")
    )
    if banned_term(cleaned):
        return False
    lowered = sentence.casefold()
    for word in ("healthy", "safe", "attractive", "bargain", "buy", "sell"):
        if re.search(rf"(?<![a-z]){word}(?![a-z])", lowered):
            return False
    return True


def business_description(raw: str, company: str, form: str = "10-K") -> str:
    text = filing_text(raw)
    section = _section(text, r"Item\s+1\.\s*Business", r"Item\s+1A")
    sentences = [item for item in _sentences(section) if _usable(item)]
    picked = sentences[:3]
    if not picked:
        raw_sentences = _sentences(section)
        rewritten = []
        for sentence in raw_sentences:
            plain = (
                sentence.replace(" sells ", " offers ")
                .replace(" sell ", " offer ")
                .replace(" sold ", " offered ")
            )
            if _usable(plain):
                rewritten.append(plain)
            if len(rewritten) == 3:
                break
        picked = rewritten
    if not picked:
        name = company or "This company"
        if form == "10-Q":
            return (
                f"{name} describes its business in Item 1 of the latest Form 10-Q. "
                "The figures below come from that quarterly report and earlier reports on sec.gov."
            )
        return (
            f"{name} describes its business in Item 1 of the latest Form 10-K. "
            "The figures below come from that annual report and earlier annual reports on sec.gov."
        )
    lead = " ".join(picked[:2])
    extra = picked[2] if len(picked) > 2 else ""
    body = lead if not extra else f"{lead} {extra}"
    return body


def key_risks(raw: str) -> list[str]:
    text = filing_text(raw)
    section = _section(text, r"Item\s+1A\.\s*Risk Factors", r"Item\s+1B")
    sentences = [item for item in _sentences(section) if _usable(item)]
    risks: list[str] = []
    for sentence in sentences:
        if sentence in risks:
            continue
        risks.append(sentence)
        if len(risks) == 3:
            break
    if len(risks) < 3:
        risks.append(
            "The latest Form 10-K Item 1A lists factors that can affect sales, costs, cash, and operations."
        )
    return risks[:3]
