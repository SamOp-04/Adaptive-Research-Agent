from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, cast

from backend.graph.state import OutputType, ResearchState
from backend.llm.ollama_client import OllamaClient
from backend.nodes.intent_classifier import _extract_json_object, _validate_output_type
from backend.skills.chart_extraction import (
    ChartPoint,
    chart_points_have_consistent_units,
    coerce_chart_value,
    extract_chart_points_fast,
    normalize_chart_unit,
)
from backend.skills.intent_keywords import NUMERIC_RE, has_comparative_keyword
from backend.skills.market_data import (
    Event,
    STOCK_RE,
    build_market_chart,
    build_trend_chart,
    build_year_chart,
    fetch_daily_closes,
    find_ticker,
    is_event_stock_query,
    is_stock_trend_query,
    parse_period_days,
    parse_year_range,
    trim_events,
    window_for_events,
    window_for_period,
    window_for_years,
)
from backend.skills.trade_data import (
    build_trade_table,
    extract_trade_entities,
    fetch_trade_series,
    is_trade_comparison_query,
)
from backend.skills.text_cleanup import sanitize_finding_text


OUTPUT_ROUTER_SYSTEM = (
    "You are the final output router for an adaptive research agent. "
    "Return only valid JSON and no prose."
)

OUTPUT_ROUTER_PROMPT = """The early output_type guess was "text". Decide whether the final answer should stay text or become a structured artifact.

Apply the shared output rules: explicit PDF/DOCX and report/document generation requests take priority;
explicit chart/table nouns beat weak keywords; compare-heavy named-item evaluations use tables;
one numeric metric across years, periods, or categories uses charts. Report/document generation
defaults to PDF, and DOCX requires Word or editability terms. Only refine text when the existing
evidence thresholds are met.

User request:
{query}

Signals:
- source_count: {source_count}
- numeric_finding_count: {numeric_finding_count}
- comparative_finding_count: {comparative_finding_count}
- answer_has_numeric_signal: {answer_has_numeric}
- answer_has_comparative_signal: {answer_has_comparative}

Findings:
{findings}

Answer:
{answer}

Return exactly this JSON object:
{{
  "output_type": "text" | "chart" | "table" | "docx" | "pdf"
}}

Use "chart" only for numeric trends, time series, distributions, or one metric compared over time/periods with extractable values.
Use "table" for comparisons, rankings, feature matrices, structured pros/cons, or named-item evaluations on shared criteria.
For a document request, keep the document output type; include a Markdown comparison table in the body for comparison-heavy or numeric-heavy requests, not a chart image.
Do not use the late refinement to override explicit output choices already selected earlier in the workflow.
Use "text" when the answer is better as prose or the evidence is ambiguous.
"""

CHART_EXTRACTOR_SYSTEM = (
    "You extract chart-ready numeric data from research findings. "
    "Return only valid JSON and no prose."
)

CHART_EXTRACTOR_PROMPT = """Extract up to 8 chart points from this answer and its findings.

Return exactly this JSON object:
{{
  "points": [
    {{"label": "2001", "value": 50671017, "unit": "people"}}
  ]
}}

Rules:
- First identify one metric and one comparison dimension supported by the findings.
- Every point must measure that same metric across comparable years or categories.
- Do not combine different metrics just because they share a unit.
- Use only values and labels directly supported by the findings; do not infer missing values.
- label must be what is measured: a year, category, or short metric name.
- label must not be a source title, publication name, URL, or long sentence.
- value must be a plain number, not a string and not a formatted phrase.
- all points must share one consistent axis/unit.
- use units such as "people", "percent", "currency", "ratio", "bps", or "number".
- if one clear metric and comparison dimension with at least {minimum_points} comparable points are not supported, return {{"points": []}}.

User request:
{query}

Answer:
{answer}

Findings:
{findings}
"""

TABLE_EXTRACTOR_SYSTEM = (
    "You extract evidence-grounded comparison tables from research findings. "
    "Return only valid JSON and no prose."
)

TABLE_EXTRACTOR_PROMPT = """Extract a comparison table supported by these findings.

Return exactly this JSON object:
{{
  "columns": ["Item", "Criterion 1", "Criterion 2"],
  "rows": [
    {{"Item": "Option A", "Criterion 1": "Supported value", "Criterion 2": "-"}}
  ]
}}

Rules:
- Include 2 to 8 distinct items and 2 to 6 useful shared criteria; the first column must be "Item".
- Use only values directly supported by the findings. Include units and year with numeric values; use "-" for missing values.
- Do not use URLs as item names, and do not invent facts or fill gaps from general knowledge.
- Return every row with exactly the same columns.

User request:
{query}

Answer:
{answer}

Findings:
{findings}
"""

EVENT_EXTRACTOR_SYSTEM = (
    "You extract dated real-world events from research findings. "
    "Return only valid JSON and no prose."
)

EVENT_EXTRACTOR_PROMPT = """Identify the dated events that the user's request refers to.

Return exactly this JSON object:
{{
  "events": [
    {{"label": "CEO resigned", "date": "2026-11-12"}}
  ]
}}

Rules:
- Use only events and exact calendar dates that are stated in the answer or findings below.
- date must be YYYY-MM-DD. Never guess or infer a date that is not stated.
- label must be 1-4 words describing the event.
- Return at most 3 events, in chronological order.
- If the events or their exact dates are not stated, return {{"events": []}}.

User request:
{query}

Answer:
{answer}

Findings:
{findings}
"""

async def output_router_node(state: ResearchState) -> ResearchState:
    """Build the artifact for the selected output type, with a late text-only refinement."""
    output_type: OutputType = state.get("output_type", "text")
    findings = cast(list[dict[str, Any]], state.get("findings", []))

    output_type = await _resolve_final_output_type(state, output_type)

    if output_type in ("docx", "pdf"):
        return _build_document_result(state, output_type, findings)

    if output_type == "chart":
        market = await _build_market_chart(state, findings)
        if market is not None:
            market_artifact, price_summary = market
            existing_answer = str(state.get("answer", "")).strip()
            return cast(
                ResearchState,
                {
                    "output_type": "chart",
                    "artifact": market_artifact,
                    "answer": f"{existing_answer}\n\n{price_summary}".strip(),
                },
            )

    if output_type == "table":
        trade = await _build_trade_artifact(state)
        if trade is not None:
            trade_artifact, trade_summary = trade
            existing_answer = str(state.get("answer", "")).strip()
            result = cast(
                ResearchState,
                {
                    "output_type": "table",
                    "artifact": trade_artifact,
                    "answer": f"{existing_answer}\n\n{trade_summary}".strip(),
                },
            )
            if state.get("errors"):
                result["errors"] = state["errors"]
            return result

    artifact = await _build_artifact(state, output_type, findings)
    result: ResearchState = {"output_type": output_type, "artifact": artifact}
    if (
        output_type == "table"
        and artifact is not None
        and artifact.get("columns") == ["title", "url", "credibility"]
    ):
        existing_answer = str(state.get("answer", "")).strip()
        notice = (
            "I could not build a comparison table from the research, so this table lists the "
            "sources instead."
        )
        result["answer"] = f"{notice}\n\n{existing_answer}".strip()
    if output_type == "chart" and artifact is None:
        query = state.get("query", "")
        ticker = find_ticker(query) if STOCK_RE.search(query) else None
        notice = (
            f"Price data for {ticker} could not be fetched. Try a period such as 'last 3 months'."
            if ticker
            else (
                "I couldn't create a reliable chart because the research did not find enough "
                "comparable values for the same metric. I didn't plot unrelated figures. Try "
                "specifying the metric, event dates, or comparison period."
            )
        )
        existing_answer = str(state.get("answer", "")).strip()
        # Keep what the research did find instead of throwing the synthesized answer away.
        result["answer"] = (
            f"{notice}\n\nHere is what the research did find:\n\n{existing_answer}"
            if existing_answer
            else notice
        )
    if state.get("errors"):
        result["errors"] = state["errors"]
    return result


def _build_document_result(
    state: ResearchState,
    requested: OutputType,
    findings: list[dict[str, Any]],
) -> ResearchState:
    """Build the PDF/DOCX file and replace the chat answer with a short notice.

    The full text stays in ``document_body`` (and inside the file); chat only gets a short message.
    """
    full_answer = state.get("answer", "")
    artifact, final_type, fallback_reason = _build_document_artifact(state, requested, findings)

    result: dict[str, Any] = {
        "output_type": final_type,
        "artifact": artifact,
        "document_body": full_answer,
        "answer": _file_chat_message(
            final_type,
            state.get("key_findings", []),
            requested=requested,
            fallback_reason=fallback_reason,
        ),
    }
    if fallback_reason:
        result["errors"] = [
            *state.get("errors", []),
            f"PDF generation failed: {fallback_reason}; delivered DOCX instead",
        ]
    return cast(ResearchState, result)


def _build_document_artifact(
    state: ResearchState,
    output_type: OutputType,
    findings: list[dict[str, Any]],
) -> tuple[dict[str, Any], OutputType, str | None]:
    from backend.skills.document_generation import generate_document

    def generate(kind: OutputType):
        return generate_document(
            state.get("answer", ""),
            output_type=kind,
            title=state.get("query", "Adaptive Research Report"),
            key_findings=state.get("key_findings", []),
            sources=findings,
        )

    fallback_reason: str | None = None
    try:
        path = generate(output_type)
    except Exception as exc:
        if output_type != "pdf":
            raise
        # Both PDF engines failed: deliver DOCX, but report it instead of hiding it.
        fallback_reason = (str(exc) or exc.__class__.__name__).strip().replace("\n", " ")[:160]
        output_type = "docx"
        path = generate(output_type)

    artifact = {
        "type": output_type,
        "href": f"/files/{path.name}",
        "fileName": path.name,
    }
    return artifact, output_type, fallback_reason


_CHAT_MESSAGE_LIMIT = 600


def _file_chat_message(
    output_type: OutputType,
    key_findings: list[str] | None,
    *,
    requested: OutputType | None = None,
    fallback_reason: str | None = None,
) -> str:
    label = "PDF" if output_type == "pdf" else "DOCX"
    message = f"Your {label} report is ready, download it below."
    if fallback_reason and requested and requested != output_type:
        reason = fallback_reason[:100]
        message += (
            f" I could not create the {'PDF' if requested == 'pdf' else 'DOCX'} ({reason}), "
            f"so I delivered a {label} instead."
        )

    bullets = []
    for finding in (key_findings or [])[:3]:
        text = " ".join(str(finding).split())
        if text:
            bullets.append(f"- {text[:140].rstrip()}{'...' if len(text) > 140 else ''}")
    if bullets:
        message += "\n\nKey findings:\n" + "\n".join(bullets)

    if len(message) > _CHAT_MESSAGE_LIMIT:
        message = message[: _CHAT_MESSAGE_LIMIT - 3].rstrip() + "..."
    return message


async def _resolve_final_output_type(state: ResearchState, output_type: OutputType) -> OutputType:
    if output_type != "text":
        return output_type

    findings = cast(list[dict[str, Any]], state.get("findings", []))
    answer = state.get("answer", "")
    signals = _structure_signals(findings, answer)
    if not _should_refine_text_output(signals):
        return "text"

    refined = await _classify_output_with_llm(state.get("query", ""), findings, answer, signals)
    if refined in {"chart", "table"} and _has_clear_override_signal(refined, signals):
        return refined

    return "text"


async def _classify_output_with_llm(
    query: str,
    findings: list[dict[str, Any]],
    answer: str,
    signals: dict[str, Any],
) -> OutputType | None:
    messages = [
        {"role": "system", "content": OUTPUT_ROUTER_SYSTEM},
        {
            "role": "user",
            "content": OUTPUT_ROUTER_PROMPT.format(
                query=query,
                source_count=signals["source_count"],
                numeric_finding_count=signals["numeric_finding_count"],
                comparative_finding_count=signals["comparative_finding_count"],
                answer_has_numeric=signals["answer_has_numeric"],
                answer_has_comparative=signals["answer_has_comparative"],
                findings=_format_findings_for_prompt(findings),
                answer=answer[:2400],
            ),
        },
    ]
    try:
        raw = await OllamaClient().chat(messages, temperature=0.0)
        parsed = _extract_json_object(raw)
    except Exception:
        return None

    return _validate_output_type(parsed)


async def _extract_chart_points_with_llm(
    query: str,
    answer: str,
    findings: list[dict[str, Any]],
) -> list[ChartPoint] | None:
    messages = [
        {"role": "system", "content": CHART_EXTRACTOR_SYSTEM},
        {
            "role": "user",
            "content": CHART_EXTRACTOR_PROMPT.format(
                minimum_points=_minimum_chart_points(query),
                query=query,
                answer=answer[:2400],
                findings=_format_findings_for_prompt(findings),
            ),
        },
    ]
    try:
        raw = await OllamaClient().chat(messages, temperature=0.0)
        parsed = _extract_json_object(raw)
    except Exception:
        return None

    return _validate_chart_points(parsed, findings, minimum_points=_minimum_chart_points(query))


def _validate_chart_points(
    parsed: dict[str, Any],
    findings: list[dict[str, Any]],
    *,
    minimum_points: int = 3,
) -> list[ChartPoint] | None:
    raw_points = parsed.get("points")
    if not isinstance(raw_points, list):
        return None

    points: list[ChartPoint] = []
    source_titles = [
        str(item.get("title", "")).strip().lower()
        for item in findings
        if str(item.get("title", "")).strip()
    ]
    for raw_point in raw_points[:8]:
        if not isinstance(raw_point, dict):
            return None

        label = str(raw_point.get("label", "")).strip()
        value = coerce_chart_value(raw_point.get("value"))
        unit = normalize_chart_unit(str(raw_point.get("unit", "number")))
        if not label or value is None or unit is None:
            return None
        if _invalid_chart_label(label, source_titles):
            return None

        points.append({"label": label[:32], "value": value, "unit": unit})

    if len(points) < minimum_points:
        return None
    if not chart_points_have_consistent_units(points):
        return None
    return points


def _invalid_chart_label(label: str, source_titles: list[str]) -> bool:
    normalized = label.lower()
    if len(label) > 48:
        return True
    if re.search(r"https?://|www\.|\.com|\.org|\.net", label, flags=re.IGNORECASE):
        return True
    return any(normalized == title[: len(normalized)] and len(normalized) > 12 for title in source_titles)


def _minimum_chart_points(query: str) -> int:
    if (
        re.search(r"\bbefore\b", query, flags=re.IGNORECASE)
        and re.search(r"\bafter\b", query, flags=re.IGNORECASE)
    ) or re.search(r"\b(?:vs\.?|versus)\b|\bcompared (?:to|with)\b", query, flags=re.IGNORECASE):
        return 2
    return 3


def _structure_signals(findings: list[dict[str, Any]], answer: str) -> dict[str, Any]:
    finding_texts = [_finding_text(item) for item in findings]
    numeric_finding_count = sum(1 for text in finding_texts if NUMERIC_RE.search(text))
    comparative_finding_count = sum(1 for text in finding_texts if has_comparative_keyword(text))

    return {
        "source_count": len(findings),
        "numeric_finding_count": numeric_finding_count,
        "comparative_finding_count": comparative_finding_count,
        "answer_has_numeric": bool(NUMERIC_RE.search(answer)),
        "answer_has_comparative": has_comparative_keyword(answer),
    }


def _should_refine_text_output(signals: dict[str, Any]) -> bool:
    if signals["source_count"] < 5:
        return False

    numeric_signal = signals["numeric_finding_count"] >= 3 or (
        signals["numeric_finding_count"] >= 2 and signals["answer_has_numeric"]
    )
    comparative_signal = signals["comparative_finding_count"] >= 3 or (
        signals["comparative_finding_count"] >= 2 and signals["answer_has_comparative"]
    )
    return numeric_signal or comparative_signal


def _has_clear_override_signal(output_type: OutputType, signals: dict[str, Any]) -> bool:
    if output_type == "chart":
        return signals["numeric_finding_count"] >= 3 or (
            signals["numeric_finding_count"] >= 2 and signals["answer_has_numeric"]
        )
    if output_type == "table":
        return signals["comparative_finding_count"] >= 3 or (
            signals["comparative_finding_count"] >= 2 and signals["answer_has_comparative"]
        )
    return False


def _format_findings_for_prompt(findings: list[dict[str, Any]]) -> str:
    lines = []
    for index, item in enumerate(findings[:8], start=1):
        lines.append(f"{index}. {_finding_text(item)[:500]}")
    return "\n".join(lines)


def _finding_text(item: dict[str, Any]) -> str:
    return sanitize_finding_text(
        " ".join(
            sanitize_finding_text(item.get(field, ""))
            for field in ("title", "snippet")
            if item.get(field)
        )
    )


async def _build_artifact(
    state: ResearchState,
    output_type: OutputType,
    findings: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if output_type == "chart":
        return await _build_chart_artifact(state, findings)
    if output_type == "table":
        return await _build_table_artifact(state, findings)
    return None


async def _build_table_artifact(
    state: ResearchState,
    findings: list[dict[str, Any]],
) -> dict[str, Any]:
    sources = _table_sources(findings)
    extracted = await _extract_comparison_table_with_llm(
        state.get("query", ""),
        state.get("answer", ""),
        findings,
    )
    if extracted is not None:
        columns, rows = extracted
        return {"type": "table", "columns": columns, "rows": rows, "sources": sources}

    return {
        "type": "table",
        "columns": ["title", "url", "credibility"],
        "rows": [
            {
                "title": item.get("title", ""),
                "url": item.get("url", ""),
                "credibility": round(item.get("credibility", {}).get("score", 0), 2),
            }
            for item in findings[:12]
        ],
        "sources": sources,
    }


async def _build_trade_artifact(
    state: ResearchState,
) -> tuple[dict[str, Any], str] | None:
    query = state.get("query", "")
    if not is_trade_comparison_query(query):
        return None

    entities = extract_trade_entities(query)
    try:
        series = await fetch_trade_series(entities)
        return build_trade_table(entities, series)
    except Exception as exc:
        reason = str(exc) or exc.__class__.__name__
        state.setdefault("errors", []).append(
            f"World Bank trade data failed for {', '.join(entities)}: {reason}"
        )
        return None


async def _extract_comparison_table_with_llm(
    query: str,
    answer: str,
    findings: list[dict[str, Any]],
) -> tuple[list[str], list[dict[str, str]]] | None:
    if not findings:
        return None

    messages = [
        {"role": "system", "content": TABLE_EXTRACTOR_SYSTEM},
        {
            "role": "user",
            "content": TABLE_EXTRACTOR_PROMPT.format(
                query=query,
                answer=answer[:2400],
                findings=_format_findings_for_prompt(findings),
            ),
        },
    ]
    try:
        raw = await OllamaClient().chat(messages, temperature=0.0)
        parsed = _extract_json_object(raw)
    except Exception:
        return None
    return _validate_comparison_table(parsed)


def _validate_comparison_table(
    parsed: dict[str, Any],
) -> tuple[list[str], list[dict[str, str]]] | None:
    raw_columns = parsed.get("columns")
    raw_rows = parsed.get("rows")
    if not isinstance(raw_columns, list) or not isinstance(raw_rows, list):
        return None

    columns = [str(column).strip() for column in raw_columns]
    if not 3 <= len(columns) <= 7 or columns[0] != "Item":
        return None
    if any(not column for column in columns):
        return None
    if len({column.casefold() for column in columns}) != len(columns):
        return None
    if not 2 <= len(raw_rows) <= 8:
        return None

    expected_columns = set(columns)
    seen_items: set[str] = set()
    seen_rows: set[tuple[str, ...]] = set()
    rows: list[dict[str, str]] = []
    for raw_row in raw_rows:
        if not isinstance(raw_row, dict) or set(raw_row) != expected_columns:
            return None

        item = _table_cell_text(raw_row["Item"])
        if not item or re.search(r"https?://|www\.|\.com|\.org|\.net", item, flags=re.IGNORECASE):
            return None
        item_key = item.casefold()
        if item_key in seen_items:
            return None
        seen_items.add(item_key)

        row = {"Item": item}
        for column in columns[1:]:
            value = _table_cell_text(raw_row[column])
            row[column] = value or "-"
        row_signature = tuple(row[column].casefold() for column in columns)
        if row_signature in seen_rows:
            return None
        seen_rows.add(row_signature)
        rows.append(row)

    criteria_with_values = {
        column
        for column in columns[1:]
        if any(row[column] != "-" for row in rows)
    }
    if len(criteria_with_values) < 2:
        return None
    return columns, rows


def _table_cell_text(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, (str, int, float)):
        return ""
    return str(value).strip()


def _table_sources(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "title": item.get("title", ""),
            "url": item.get("url", ""),
            "snippet": item.get("snippet", ""),
            "published_at": item.get("published_at"),
            "credibility": item.get("credibility", {}),
        }
        for item in findings[:12]
    ]


async def _build_market_chart(
    state: ResearchState,
    findings: list[dict[str, Any]],
) -> tuple[dict[str, Any], str] | None:
    """Build market charts from live daily closes for supported stock queries.

    Web-search snippets rarely hold a consistent price series, so the snippet extractor cannot
    chart these. Event snippets only supply event dates; prices come from a market-data source.
    """

    query = state.get("query", "")
    if is_event_stock_query(query):
        ticker = find_ticker(query)
        if not ticker:
            return None

        events = await _extract_event_dates_with_llm(query, state.get("answer", ""), findings)
        events = trim_events(events)
        if not events:
            return None

        try:
            start, end = window_for_events(events)
            closes = await fetch_daily_closes(ticker, start, end)
        except Exception:
            return None
        return build_market_chart(ticker, closes, events)

    if not is_stock_trend_query(query):
        return None
    ticker = find_ticker(query)
    if not ticker:
        return None

    year_range = parse_year_range(query)
    try:
        if year_range is not None:
            start, end = window_for_years(*year_range)
            closes = await fetch_daily_closes(ticker, start, end)
            return build_year_chart(ticker, closes, *year_range)

        days = parse_period_days(query)
        start, end = window_for_period(days)
        closes = await fetch_daily_closes(ticker, start, end)
        return build_trend_chart(ticker, closes)
    except Exception as exc:
        reason = str(exc) or exc.__class__.__name__
        state.setdefault("errors", []).append(f"Price fetch failed for {ticker}: {reason}")
        return None


async def _extract_event_dates_with_llm(
    query: str,
    answer: str,
    findings: list[dict[str, Any]],
) -> list[Event]:
    messages = [
        {"role": "system", "content": EVENT_EXTRACTOR_SYSTEM},
        {
            "role": "user",
            "content": EVENT_EXTRACTOR_PROMPT.format(
                query=query,
                answer=answer[:2400],
                findings=_format_findings_for_prompt(findings),
            ),
        },
    ]
    try:
        raw = await OllamaClient().chat(messages, temperature=0.0)
        parsed = _extract_json_object(raw)
    except Exception:
        return []

    source_text = " ".join([answer, *(_finding_text(item) for item in findings)])
    return _validate_events(parsed, source_text)


def _validate_events(
    parsed: dict[str, Any],
    source_text: str,
    *,
    today: date | None = None,
) -> list[Event]:
    raw_events = parsed.get("events")
    if not isinstance(raw_events, list):
        return []

    today = today or date.today()
    events: set[Event] = set()
    for raw_event in raw_events[:5]:
        if not isinstance(raw_event, dict):
            continue
        label = " ".join(str(raw_event.get("label", "")).split())[:24]
        try:
            event_date = datetime.strptime(str(raw_event.get("date", "")).strip(), "%Y-%m-%d").date()
        except ValueError:
            continue
        if not label or event_date.year < 1990 or event_date > today:
            continue
        # Reject dates the model made up: the date must actually appear in the research text.
        if not _date_is_grounded(event_date, source_text):
            continue
        events.add((event_date, label))
    return sorted(events)[:3]


def _date_is_grounded(day: date, text: str) -> bool:
    if day.isoformat() in text:
        return True
    if str(day.year) not in text:
        return False
    months = "|".join(sorted({day.strftime("%B").lower(), day.strftime("%b").lower()}))
    pattern = rf"\b(?:{months})\.?\s+0?{day.day}\b|\b0?{day.day}\s+(?:{months})\b"
    return re.search(pattern, text.lower()) is not None


async def _build_chart_artifact(state: ResearchState, findings: list[dict[str, Any]]) -> dict[str, Any] | None:
    minimum_points = _minimum_chart_points(state.get("query", ""))
    chart_findings = findings[:8]
    regex_points = extract_chart_points_fast(
        state.get("query", ""),
        state.get("answer", ""),
        chart_findings,
    )
    points = regex_points or []

    if len(points) < minimum_points:
        llm_points = await _extract_chart_points_with_llm(
            state.get("query", ""),
            state.get("answer", ""),
            chart_findings,
        )
        if llm_points:
            points = llm_points

    if len(points) < minimum_points:
        return None

    return {
        "type": "chart",
        "data": [
            _chart_datum_from_point(point, chart_findings, index)
            for index, point in enumerate(points[:8])
        ],
    }


def _chart_datum_from_point(
    point: ChartPoint,
    findings: list[dict[str, Any]],
    fallback_index: int,
) -> dict[str, Any]:
    source_index = point.get("source_index", fallback_index)
    if not isinstance(source_index, int) or source_index < 0 or source_index >= len(findings):
        source_index = min(fallback_index, max(len(findings) - 1, 0))
    item = findings[source_index] if findings else {}
    label = str(point.get("label", f"Point {fallback_index + 1}")).strip()[:32]
    return {
        "label": label,
        "name": label,
        "value": _chart_value(point.get("value", 0)),
        "credibility": round(item.get("credibility", {}).get("score", 0), 2),
        "title": sanitize_finding_text(item.get("title", "")),
        "findingText": _finding_text(item),
    }


def _chart_value(value: object) -> float | int:
    numeric = coerce_chart_value(value)
    if numeric is None:
        return 0
    if numeric.is_integer():
        return int(numeric)
    return round(numeric, 4)