from __future__ import annotations

import re


KNOWN_ENTITY_ACRONYMS = {"us", "eu", "uk", "un", "uae", "usa", "prc"}

_US_VARIANT_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:u\.?\s*s\.?\s*a\.?|u\.?\s*s\.?)(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_UNITED_STATES_RE = re.compile(r"\bunited\s+states(?:\s+of\s+america)?\b", re.IGNORECASE)
_EU_VARIANT_RE = re.compile(r"(?<![A-Za-z0-9])e\.?\s*u\.?(?![A-Za-z0-9])", re.IGNORECASE)
_EUROPEAN_UNION_RE = re.compile(r"\beuropean\s+union\b", re.IGNORECASE)
_LEADING_IMPERATIVE_RE = re.compile(
    r"^\s*(?:(?:give\s+me|create|make|show|generate|build|draw|plot|write|prepare)\b"
    r"(?:\s+(?:a|an|the|me)\b)*)\s*",
    re.IGNORECASE,
)
_FORMAT_WORDS_RE = re.compile(
    r"\b(?:table|chart|graph|plot|pdf|docx|report|document|spreadsheet|matrix|"
    r"visualization|visualisation|comparing|compare|comparison)\b",
    re.IGNORECASE,
)


def normalize_entities(text: str) -> str:
    normalized = _UNITED_STATES_RE.sub("us", text)
    normalized = _US_VARIANT_RE.sub("us", normalized)
    normalized = _EUROPEAN_UNION_RE.sub("eu", normalized)
    return _EU_VARIANT_RE.sub("eu", normalized)


def extract_topic(query: str) -> str:
    original = query.strip()
    topic = _LEADING_IMPERATIVE_RE.sub("", normalize_entities(query), count=1)
    topic = _FORMAT_WORDS_RE.sub(" ", topic)
    topic = " ".join(topic.split())
    return topic or original or "research topic"
