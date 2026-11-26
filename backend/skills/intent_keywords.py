from __future__ import annotations

import re
from typing import Pattern

from backend.graph.state import OutputType


TABLE_STRONG_KEYWORDS = (
    "table",
    "tabular",
    "matrix",
    "spreadsheet",
    "comparison table",
    "side by side",
    "feature matrix",
    "grid",
    "tabulate",
)
TABLE_WEAK_KEYWORDS = (
    "compare",
    "compared",
    "comparing",
    "comparison",
    "versus",
    "vs",
    "differ",
    "differs",
    "difference",
    "differences",
    "different",
    "contrast",
    "rank",
    "ranked",
    "ranking",
    "best",
    "worst",
    "better",
    "which is better",
    "pros",
    "cons",
    "pros and cons",
    "advantages",
    "disadvantages",
    "tradeoff",
    "tradeoffs",
    "benchmark",
    "alternatives",
    "options",
    "features",
    "specs",
    "pricing",
    "plans",
    "cheaper",
    "similarities",
)
TABLE_WEAK_PATTERNS = (re.compile(r"\btop\s+(?:3|5|10)\b", re.IGNORECASE),)

CHART_STRONG_KEYWORDS = (
    "chart",
    "graph",
    "plot",
    "visualize",
    "visualise",
    "visualization",
    "visualisation",
    "line chart",
    "bar chart",
    "pie chart",
    "histogram",
    "scatter",
    "trendline",
    "price history",
)
CHART_WEAK_KEYWORDS = (
    "trend",
    "trends",
    "trending",
    "over time",
    "growth",
    "grew",
    "rise",
    "rose",
    "fall",
    "fell",
    "decline",
    "declined",
    "change in",
    "year over year",
    "yoy",
    "month over month",
    "cagr",
    "distribution",
    "share of",
    "stock",
    "stocks",
    "shares",
    "stock price",
    "share price",
    "revenue",
    "sales by year",
    "performance over",
)
CHART_WEAK_PATTERNS = (
    re.compile(r"\b(?:since|from)\s+\d{4}\b", re.IGNORECASE),
    re.compile(r"\b(?:19|20)\d{2}\s+to\s+(?:19|20)\d{2}\b", re.IGNORECASE),
)

DOCX_STRONG_KEYWORDS = (
    "docx",
    ".docx",
    "word doc",
    "word document",
    "ms word",
    "microsoft word",
)
DOCX_WEAK_KEYWORDS = (
    "editable",
    "track changes",
    "template i can edit",
    "to edit",
)
PDF_STRONG_KEYWORDS = ("pdf", ".pdf", "printable")
PDF_WEAK_KEYWORDS = ("to print", "to share", "to send", "to submit", "for my boss", "for my manager", "for the client", "for the team", "handout")

COMPARATIVE_QUERY_KEYWORDS = TABLE_WEAK_KEYWORDS
STRUCTURE_COMPARATIVE_KEYWORDS = (
    "compare",
    "compared",
    "comparing",
    "comparison",
    "comparative",
    "versus",
    "vs",
    "differ",
    "differs",
    "different",
    "difference",
    "differences",
    "contrast",
    "rank",
    "ranked",
    "ranking",
    "best",
    "worst",
    "better",
    "which is better",
    "higher",
    "lower",
    "more than",
    "less than",
    "increase",
    "decrease",
    "growth",
    "decline",
    "pros",
    "cons",
    "advantages",
    "disadvantages",
    "tradeoff",
    "tradeoffs",
    "benchmark",
    "metric",
    "score",
)
ANALYTICAL_KEYWORDS = ("why", "impact", "trend", "tradeoff", "tradeoffs", "analysis", "cause")
EXPLORATORY_KEYWORDS = ("explore", "landscape", "opportunities", "map")
TEXT_KEYWORDS = (
    "who",
    "what is",
    "when",
    "where",
    "define",
    "explain",
    "summarize",
    "tell me about",
    "how does",
    "why",
    "quick",
    "short",
    "tldr",
    "eli5",
    "yes or no",
    "brief overview",
)

NUMERIC_RE = re.compile(
    r"(?<![\w.])(?:\$?\d[\d,]*(?:\.\d+)?%?|\d+(?:\.\d+)?\s*(?:x|bps|million|billion|trillion))",
    flags=re.IGNORECASE,
)

_DOCUMENT_VERBS = (
    "create",
    "make",
    "write",
    "generate",
    "prepare",
    "draft",
    "produce",
    "compile",
    "export",
    "give me",
)
_DOCUMENT_NOUN_PATTERN = (
    r"(?:documents?|reports?|whitepapers?|white\s+papers?"
    r"|briefs?(?!\s+(?:overview|explanation|summary|description|answer|introduction|intro"
    r"|history|look|idea|comparison|note|rundown|walkthrough))"
    r"|memos?|proposals?|case\s+(?:study|studies)|research\s+papers?|study\s+guides?"
    r"|handbooks?|deliverables?|write\s+ups?|executive\s+summary\s+documents?)"
)
_DOCUMENT_GENERATION_RE = re.compile(
    rf"\b(?:{'|'.join(map(re.escape, _DOCUMENT_VERBS))})\b[^.?!\n]{{0,80}}?\b{_DOCUMENT_NOUN_PATTERN}\b",
    flags=re.IGNORECASE,
)
_LONG_FORM_RE = re.compile(
    r"\b(?:detailed|comprehensive|full|in[\s-]+depth)\s+(?:report|whitepaper|white\s+paper)\b",
    flags=re.IGNORECASE,
)
_EDITABLE_REQUEST_RE = re.compile(r"\b(?:editable|track changes|template i can edit|to edit)\b", re.IGNORECASE)
_EDITABLE_DELIVERABLE_RE = re.compile(
    r"\b(?:summary|document|report|brief|template|version|copy|handbook|proposal)\b",
    re.IGNORECASE,
)
_WORD_FORMAT_RE = re.compile(r"\b(?:word doc|word document|ms word|microsoft word|word)\b", re.IGNORECASE)
_STOCK_YEAR_PAIR_RE = re.compile(
    r"(?=.*\b(?:stocks?|shares?|stock price|share price)\b)"
    r"(?=.*\b(?:19|20)\d{2}\s*(?:vs|versus|and|to)\s*(?:19|20)\d{2}\b).+",
    re.IGNORECASE,
)
_METRIC_SINCE_YEAR_RE = re.compile(
    r"\b(?:gdp|growth|revenue|sales|price|rate|share|stock|employment|"
    r"unemployment|inflation|output|population|income|cost|market cap)\b"
    r".{0,100}\b(?:since|from)\s+\d{4}\b",
    re.IGNORECASE,
)
_TABLE_PAIR_PATTERNS = (
    re.compile(r"\b(?:compare|compared|comparing)\b.{0,100}\b(?:vs|versus)\b", re.IGNORECASE),
    re.compile(r"\bdifference between\b.{0,100}\band\b", re.IGNORECASE),
    re.compile(r"\bhow\b.{0,60}\bdiffer\b.{0,60}\bfrom\b", re.IGNORECASE),
)
_CHART_SERIES_PATTERNS = (_STOCK_YEAR_PAIR_RE, _METRIC_SINCE_YEAR_RE)


def normalize_query(query: str) -> str:
    normalized = (query or "").lower().replace("-", " ")
    normalized = re.sub(r"\bv\s*/\s*s\b", "vs", normalized)
    normalized = re.sub(r"\bvs\.(?=\s|$)", "vs", normalized)
    return re.sub(r"\s+", " ", normalized).strip()


def score_output_modes(query: str) -> dict[OutputType, int]:
    normalized = normalize_query(query)
    return {
        "text": 0,
        "table": (
            3 * _count_keywords(normalized, TABLE_STRONG_KEYWORDS)
            + _count_keywords(normalized, TABLE_WEAK_KEYWORDS)
            + _count_patterns(normalized, TABLE_WEAK_PATTERNS)
            + 3 * _count_patterns(normalized, _TABLE_PAIR_PATTERNS)
        ),
        "chart": (
            3 * _count_keywords(normalized, CHART_STRONG_KEYWORDS)
            + _count_keywords(normalized, CHART_WEAK_KEYWORDS)
            + _count_patterns(normalized, CHART_WEAK_PATTERNS)
            + 3 * _count_patterns(normalized, _CHART_SERIES_PATTERNS)
        ),
        "docx": (
            3 * _count_keywords(normalized, DOCX_STRONG_KEYWORDS)
            + _count_keywords(normalized, DOCX_WEAK_KEYWORDS)
        ),
        "pdf": 3 * _count_keywords(normalized, PDF_STRONG_KEYWORDS) + _count_keywords(normalized, PDF_WEAK_KEYWORDS),
    }


def pick_output_type(query: str) -> OutputType | None:
    explicit_document = _first_explicit_document_format(query)
    if explicit_document:
        return explicit_document

    if _is_document_generation_request(query):
        return "docx" if _has_editable_or_word_request(query) else "pdf"

    if _is_editable_document_request(query):
        return "docx"

    explicit_structured = _first_explicit_structured_output(query)
    if explicit_structured:
        return explicit_structured

    normalized = normalize_query(query)
    if _matches_any_pattern(normalized, _CHART_SERIES_PATTERNS):
        return "chart"

    scores = score_output_modes(query)
    ranked = sorted(
        ((mode, score) for mode, score in scores.items() if mode != "text"),
        key=lambda item: item[1],
        reverse=True,
    )
    winner, winner_score = ranked[0]
    runner_up_score = ranked[1][1]
    if winner_score >= 3 and winner_score - runner_up_score >= 2:
        return winner
    return None


def detect_explicit_document_format(query: str) -> OutputType | None:
    explicit = _first_explicit_document_format(query)
    if explicit:
        return explicit
    if _is_document_generation_request(query):
        return "docx" if _has_editable_or_word_request(query) else "pdf"
    return None


def detect_explicit_structured_output(query: str) -> OutputType | None:
    return _first_explicit_structured_output(query)


def has_comparative_keyword(query: str) -> bool:
    normalized = normalize_query(query)
    return _matches_keywords(normalized, STRUCTURE_COMPARATIVE_KEYWORDS) or _matches_any_pattern(
        normalized, TABLE_WEAK_PATTERNS
    )


def infer_query_type(query: str) -> str:
    normalized = normalize_query(query)
    if _matches_keywords(normalized, COMPARATIVE_QUERY_KEYWORDS) or _matches_any_pattern(
        normalized, TABLE_WEAK_PATTERNS
    ):
        return "comparative"
    if _matches_keywords(normalized, ANALYTICAL_KEYWORDS):
        return "analytical"
    if _matches_keywords(normalized, EXPLORATORY_KEYWORDS):
        return "exploratory"
    return "factual"


def _is_document_generation_request(query: str) -> bool:
    return bool(_DOCUMENT_GENERATION_RE.search(query) or _LONG_FORM_RE.search(query))


def _is_editable_document_request(query: str) -> bool:
    return bool(_EDITABLE_REQUEST_RE.search(query) and _EDITABLE_DELIVERABLE_RE.search(query))


def _has_editable_or_word_request(query: str) -> bool:
    return bool(_EDITABLE_REQUEST_RE.search(query) or _WORD_FORMAT_RE.search(query))


def _first_explicit_document_format(query: str) -> OutputType | None:
    normalized = normalize_query(query)
    matches = [
        (match.start(), output_type)
        for output_type, keywords in (
            ("pdf", PDF_STRONG_KEYWORDS),
            ("docx", DOCX_STRONG_KEYWORDS),
        )
        for match in _keyword_matches(normalized, keywords)
    ]
    return min(matches, default=(0, None))[1]


def _first_explicit_structured_output(query: str) -> OutputType | None:
    normalized = normalize_query(query)
    matches = [
        (match.start(), output_type)
        for output_type, keywords in (
            ("table", TABLE_STRONG_KEYWORDS),
            ("chart", CHART_STRONG_KEYWORDS),
        )
        for match in _keyword_matches(normalized, keywords)
    ]
    return min(matches, default=(0, None))[1]


def _count_keywords(query: str, keywords: tuple[str, ...]) -> int:
    return sum(bool(_keyword_matches(query, (keyword,))) for keyword in keywords)


def _matches_keywords(query: str, keywords: tuple[str, ...]) -> bool:
    return any(_keyword_matches(query, (keyword,)) for keyword in keywords)


def _keyword_matches(query: str, keywords: tuple[str, ...]) -> list[re.Match[str]]:
    matches: list[re.Match[str]] = []
    for keyword in keywords:
        normalized_keyword = normalize_query(keyword)
        pattern = re.compile(rf"(?<!\w){re.escape(normalized_keyword)}(?!\w)", re.IGNORECASE)
        matches.extend(pattern.finditer(query))
    return matches


def _count_patterns(query: str, patterns: tuple[Pattern[str], ...]) -> int:
    return sum(bool(pattern.search(query)) for pattern in patterns)


def _matches_any_pattern(query: str, patterns: tuple[Pattern[str], ...]) -> bool:
    return any(pattern.search(query) for pattern in patterns)
