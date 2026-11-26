from __future__ import annotations

import calendar
import json
from datetime import date, timedelta

import pytest

from backend.nodes.intent_classifier import classify_intent
from backend.nodes.output_router import (
    _classify_output_with_llm,
    _extract_chart_points_with_llm,
    _validate_comparison_table,
    output_router_node,
)


def _patch_table_extractor(monkeypatch, response: str | None = None):
    class FakeClient:
        async def chat(self, messages, **kwargs):
            if response is None:
                raise RuntimeError("no table response configured")
            return response

    monkeypatch.setattr("backend.nodes.output_router.OllamaClient", lambda: FakeClient())


def test_comparison_table_validator_requires_two_criteria_with_real_values():
    result = _validate_comparison_table(
        {
            "columns": ["Item", "Price", "Exports"],
            "rows": [
                {"Item": "Option A", "Price": "$10", "Exports": "-"},
                {"Item": "Option B", "Price": "$12", "Exports": "-"},
            ],
        }
    )

    assert result is None


@pytest.mark.asyncio
async def test_intent_classifier_uses_llm_output_type(monkeypatch):
    async def fake_classify_with_llm(query: str, conversation_context: str = ""):
        return {
            "needs_research": "true",
            "query_type": "comparative",
            "depth": "standard",
            "output_type": "table",
        }

    monkeypatch.setattr("backend.nodes.intent_classifier._classify_with_llm", fake_classify_with_llm)

    state = await classify_intent({"query": "Which vendor is best for our workflow?"})

    assert state["output_type"] == "table"
    assert state["query_type"] == "comparative"


@pytest.mark.asyncio
async def test_explicit_chart_request_overrides_text_classification(monkeypatch):
    async def fake_classify_with_llm(query: str, conversation_context: str = ""):
        return {
            "needs_research": "false",
            "query_type": "factual",
            "depth": "standard",
            "output_type": "text",
        }

    monkeypatch.setattr("backend.nodes.intent_classifier._classify_with_llm", fake_classify_with_llm)

    state = await classify_intent({"query": "Create a chart of NVIDIA stock before and after the CEO change"})

    assert state["output_type"] == "chart"
    assert state["needs_research"] is True


@pytest.mark.asyncio
async def test_intent_classifier_marks_greeting_as_not_research(monkeypatch):
    async def fail_if_called(*args, **kwargs):
        raise AssertionError("casual requests should not call the intent LLM")

    monkeypatch.setattr("backend.nodes.intent_classifier._classify_with_llm", fail_if_called)

    state = await classify_intent({"query": "hello how are you"})

    assert state["needs_research"] is False


@pytest.mark.asyncio
async def test_intent_classifier_falls_back_to_keywords(monkeypatch):
    async def fake_classify_with_llm(query: str, conversation_context: str = ""):
        return None

    monkeypatch.setattr("backend.nodes.intent_classifier._classify_with_llm", fake_classify_with_llm)

    state = await classify_intent({"query": "compare these options in a table"})

    assert state["output_type"] == "table"


@pytest.mark.asyncio
async def test_output_router_builds_chart_artifact(monkeypatch):
    async def fail_if_called(*args, **kwargs):
        raise AssertionError("late router LLM should not run for non-text output types")

    monkeypatch.setattr("backend.nodes.output_router._classify_output_with_llm", fail_if_called)

    state = await output_router_node(
        {
            "query": "show a chart",
            "output_type": "chart",
            "answer": "Gujarat population rose from 5.07 crore in 2001 to 6.04 crore in 2011 and 7.18 crore in 2026.",
            "findings": [
                {
                    "title": "Gujarat population 2001",
                    "url": "https://example.com",
                    "snippet": "In 2001, Gujarat population was 5.07 crore. |||||||||||||| --- --- ===",
                    "credibility": {"score": 0.81},
                },
                {
                    "title": "Gujarat population 2011",
                    "url": "https://example.com/b",
                    "snippet": "In 2011, Gujarat population was 6.04 crore.",
                    "credibility": {"score": 0.72},
                },
                {
                    "title": "Gujarat population 2026",
                    "url": "https://example.com/c",
                    "snippet": "In 2026, Gujarat population is projected at 7.18 crore.",
                    "credibility": {"score": 0.63},
                },
            ],
        }
    )

    assert state["artifact"]["type"] == "chart"
    assert state["artifact"]["data"][0]["label"] == "2001"
    assert state["artifact"]["data"][0]["value"] == 50700000
    assert state["artifact"]["data"][0]["credibility"] == 0.81
    assert "Gujarat population" in state["artifact"]["data"][0]["findingText"]
    assert "|" not in state["artifact"]["data"][0]["findingText"]
    assert "---" not in state["artifact"]["data"][0]["findingText"]


@pytest.mark.asyncio
async def test_output_router_skips_chart_artifact_for_fewer_than_three_points(monkeypatch):
    async def fail_if_called(*args, **kwargs):
        raise AssertionError("late router LLM should not run for non-text output types")

    monkeypatch.setattr("backend.nodes.output_router._classify_output_with_llm", fail_if_called)

    async def fake_extract_chart_points_with_llm(*args, **kwargs):
        return None

    monkeypatch.setattr(
        "backend.nodes.output_router._extract_chart_points_with_llm",
        fake_extract_chart_points_with_llm,
    )

    state = await output_router_node(
        {
            "query": "show a chart",
            "output_type": "chart",
            "findings": [
                {
                    "title": "Source A",
                    "url": "https://example.com",
                    "credibility": {"score": 0.81},
                }
            ],
            "answer": "A one-point chart should stay a text summary.",
        }
    )

    assert state["output_type"] == "chart"
    assert state["artifact"] is None
    assert "couldn't create a reliable chart" in state["answer"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("query", "labels"),
    [
        ("Create a chart of stock prices before and after the event", ["Before", "After"]),
        ("Create a chart of NVIDIA stock 2024 vs 2025", ["2024", "2025"]),
    ],
)
async def test_output_router_allows_two_supported_points_for_explicit_comparison(monkeypatch, query, labels):
    async def fake_extract_chart_points_with_llm(query, answer, findings):
        return [
            {"label": labels[0], "value": 100, "unit": "currency"},
            {"label": labels[1], "value": 150, "unit": "currency"},
        ]

    async def fake_fetch_daily_closes(ticker, start, end):
        return []

    monkeypatch.setattr("backend.nodes.output_router.fetch_daily_closes", fake_fetch_daily_closes)
    monkeypatch.setattr(
        "backend.nodes.output_router._extract_chart_points_with_llm",
        fake_extract_chart_points_with_llm,
    )

    state = await output_router_node(
        {
            "query": query,
            "output_type": "chart",
            "answer": "Stock price comparison.",
            "findings": [
                {"title": "Price before", "snippet": "The closing price was $100."},
                {"title": "Price after", "snippet": "The closing price was $150."},
            ],
        }
    )

    assert state["artifact"]["type"] == "chart"
    assert [point["label"] for point in state["artifact"]["data"]] == labels


@pytest.mark.asyncio
async def test_output_router_builds_recent_stock_trend_chart(monkeypatch):
    today = date.today()
    closes = [
        (today - timedelta(days=5 - index), 100.0 + index * 2)
        for index in range(6)
    ]
    fetch_arguments = {}

    async def fake_fetch_daily_closes(ticker, start, end):
        fetch_arguments.update(ticker=ticker, start=start, end=end)
        return closes

    async def fail_if_called(*args, **kwargs):
        raise AssertionError("event extraction must not run for a recent trend query")

    monkeypatch.setattr("backend.nodes.output_router.fetch_daily_closes", fake_fetch_daily_closes)
    monkeypatch.setattr("backend.nodes.output_router._extract_event_dates_with_llm", fail_if_called)

    state = await output_router_node(
        {
            "query": "trend in nvidia shares recently chart",
            "output_type": "chart",
            "answer": "NVIDIA recent share trend.",
            "findings": [],
        }
    )

    assert state["artifact"]["type"] == "chart"
    assert len(state["artifact"]["data"]) == 6
    assert "Price trend (NVDA; Yahoo Finance daily closes" in state["answer"]
    assert "Period high:" in state["answer"]
    assert fetch_arguments == {
        "ticker": "NVDA",
        "start": today - timedelta(days=30),
        "end": today,
    }


@pytest.mark.asyncio
async def test_output_router_uses_explicit_year_range_for_stock_chart(monkeypatch):
    closes = [
        (date(year, month, calendar.monthrange(year, month)[1]), float(year + month))
        for year in (2024, 2025)
        for month in range(1, 13)
    ]
    fetch_arguments = {}

    async def fake_fetch_daily_closes(ticker, start, end):
        fetch_arguments.update(ticker=ticker, start=start, end=end)
        return closes

    async def fail_if_called(*args, **kwargs):
        raise AssertionError("event extraction must not run for explicit year-range trends")

    def fail_period_parser(*args, **kwargs):
        raise AssertionError("explicit year ranges must not use a recent-period window")

    monkeypatch.setattr("backend.nodes.output_router.fetch_daily_closes", fake_fetch_daily_closes)
    monkeypatch.setattr("backend.nodes.output_router._extract_event_dates_with_llm", fail_if_called)
    monkeypatch.setattr("backend.nodes.output_router.parse_period_days", fail_period_parser)

    state = await output_router_node(
        {
            "query": "create a chart on nvidia stocks 2024 vs 2025",
            "output_type": "chart",
            "answer": "NVIDIA share prices.",
            "findings": [],
        }
    )

    assert state["artifact"]["type"] == "chart"
    assert len(state["artifact"]["data"]) == 24
    assert state["artifact"]["data"][0]["label"] == "Jan 2024"
    assert state["artifact"]["data"][-1]["label"] == "Dec 2025"
    assert "window: 2024-01-31 to 2025-12-31" in state["answer"]
    assert fetch_arguments == {
        "ticker": "NVDA",
        "start": date(2024, 1, 1),
        "end": date(2025, 12, 31),
    }


@pytest.mark.asyncio
async def test_output_router_does_not_fall_back_to_recent_window_on_year_fetch_error(monkeypatch):
    fetch_arguments = []

    async def fail_fetch_daily_closes(ticker, start, end):
        fetch_arguments.append((ticker, start, end))
        raise RuntimeError("Yahoo Finance unavailable")

    async def no_snippet_chart(*args, **kwargs):
        return None

    def fail_period_parser(*args, **kwargs):
        raise AssertionError("year fetch failures must not retry with a recent-period window")

    monkeypatch.setattr("backend.nodes.output_router.fetch_daily_closes", fail_fetch_daily_closes)
    monkeypatch.setattr("backend.nodes.output_router._extract_chart_points_with_llm", no_snippet_chart)
    monkeypatch.setattr("backend.nodes.output_router.parse_period_days", fail_period_parser)

    state = await output_router_node(
        {
            "query": "create a chart on nvidia stocks 2024 vs 2025",
            "output_type": "chart",
            "answer": "",
            "findings": [],
            "errors": [],
        }
    )

    assert fetch_arguments == [("NVDA", date(2024, 1, 1), date(2025, 12, 31))]
    assert state["artifact"] is None
    assert "Price data for NVDA could not be fetched" in state["answer"]
    assert state["errors"] == ["Price fetch failed for NVDA: Yahoo Finance unavailable"]


@pytest.mark.asyncio
async def test_output_router_reports_stock_specific_notice_on_price_fetch_error(monkeypatch):
    async def fail_fetch_daily_closes(ticker, start, end):
        raise RuntimeError("Yahoo Finance unavailable")

    async def no_snippet_chart(*args, **kwargs):
        return None

    monkeypatch.setattr("backend.nodes.output_router.fetch_daily_closes", fail_fetch_daily_closes)
    monkeypatch.setattr("backend.nodes.output_router._extract_chart_points_with_llm", no_snippet_chart)

    state = await output_router_node(
        {
            "query": "trend in nvidia shares recently chart",
            "output_type": "chart",
            "answer": "",
            "findings": [],
            "errors": [],
        }
    )

    assert state["artifact"] is None
    assert "Price data for NVDA could not be fetched" in state["answer"]
    assert "last 3 months" in state["answer"]
    assert state["errors"] == ["Price fetch failed for NVDA: Yahoo Finance unavailable"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("query", "labels"),
    [
        ("Create a chart of stock prices before and after the event", ["Before", "After"]),
        ("Create a chart of NVIDIA stock 2024 vs 2025", ["2024", "2025"]),
    ],
)
async def test_chart_extractor_validates_two_points_for_explicit_comparison(monkeypatch, query, labels):
    class FakeClient:
        async def chat(self, messages, **kwargs):
            assert "at least 2 comparable points" in messages[1]["content"]
            return json.dumps(
                {
                    "points": [
                        {"label": labels[0], "value": 100, "unit": "currency"},
                        {"label": labels[1], "value": 150, "unit": "currency"},
                    ]
                }
            )

    monkeypatch.setattr("backend.nodes.output_router.OllamaClient", lambda: FakeClient())

    points = await _extract_chart_points_with_llm(
        query,
        "Stock prices before and after the event.",
        [
            {"title": "Price before", "snippet": "The closing price was $100."},
            {"title": "Price after", "snippet": "The closing price was $150."},
        ],
    )

    assert points is not None
    assert [point["label"] for point in points] == labels


@pytest.mark.asyncio
async def test_output_router_chart_uses_llm_extraction_when_regex_has_too_few_points(monkeypatch):
    async def fail_if_called(*args, **kwargs):
        raise AssertionError("late router LLM should not run for non-text output types")

    async def fake_extract_chart_points_with_llm(query, answer, findings):
        return [
            {"label": "Q1", "value": 10, "unit": "number"},
            {"label": "Q2", "value": 14, "unit": "number"},
            {"label": "Q3", "value": 18, "unit": "number"},
        ]

    monkeypatch.setattr("backend.nodes.output_router._classify_output_with_llm", fail_if_called)
    monkeypatch.setattr(
        "backend.nodes.output_router._extract_chart_points_with_llm",
        fake_extract_chart_points_with_llm,
    )

    state = await output_router_node(
        {
            "query": "show quarterly adoption as a chart",
            "output_type": "chart",
            "findings": [
                {"title": "Adoption source A", "snippet": "The report discusses adoption.", "credibility": {"score": 0.8}},
                {"title": "Adoption source B", "snippet": "The report compares adoption.", "credibility": {"score": 0.7}},
                {"title": "Adoption source C", "snippet": "The report summarizes adoption.", "credibility": {"score": 0.6}},
            ],
            "answer": "Quarterly adoption was 10 in Q1, 14 in Q2, and 18 in Q3.",
        }
    )

    assert state["artifact"]["type"] == "chart"
    assert [point["label"] for point in state["artifact"]["data"]] == ["Q1", "Q2", "Q3"]
    assert [point["value"] for point in state["artifact"]["data"]] == [10, 14, 18]


@pytest.mark.asyncio
async def test_output_router_refines_ambiguous_text_to_table(monkeypatch):
    async def fake_classify_output_with_llm(query, findings, answer, signals):
        assert signals["source_count"] == 5
        assert signals["comparative_finding_count"] >= 5
        return "table"

    monkeypatch.setattr(
        "backend.nodes.output_router._classify_output_with_llm",
        fake_classify_output_with_llm,
    )
    _patch_table_extractor(monkeypatch)

    findings = [
        {
            "title": f"Vendor {index} comparison",
            "url": f"https://example.com/{index}",
            "snippet": "Comparison of features, price, and support tradeoffs across options.",
            "credibility": {"score": 0.7 + index / 100},
        }
        for index in range(5)
    ]

    state = await output_router_node(
        {
            "query": "Which vendor is best for our workflow?",
            "output_type": "text",
            "findings": findings,
            "answer": "The answer compares vendors by features, support, and price.",
        }
    )

    assert state["output_type"] == "table"
    assert state["artifact"]["type"] == "table"
    assert len(state["artifact"]["rows"]) == 5


@pytest.mark.asyncio
async def test_output_router_keeps_text_without_clear_structured_findings(monkeypatch):
    async def fail_if_called(*args, **kwargs):
        raise AssertionError("late router LLM should not run without enough structure")

    monkeypatch.setattr("backend.nodes.output_router._classify_output_with_llm", fail_if_called)

    state = await output_router_node(
        {
            "query": "What happened?",
            "output_type": "text",
            "findings": [
                {"title": "Source A", "snippet": "A plain narrative update."},
                {"title": "Source B", "snippet": "Another plain narrative update."},
            ],
            "answer": "A short prose explanation is sufficient.",
        }
    )

    assert state["output_type"] == "text"
    assert state["artifact"] is None


@pytest.mark.asyncio
async def test_output_router_ignores_weak_comparative_words(monkeypatch):
    async def fail_if_called(*args, **kwargs):
        raise AssertionError("late router LLM should not run for weak narrative triggers")

    monkeypatch.setattr("backend.nodes.output_router._classify_output_with_llm", fail_if_called)

    findings = [
        {
            "title": f"Narrative source {letter}",
            "snippet": "This explains price pressure, product features, and vendor choices without contrasting alternatives.",
        }
        for letter in ["A", "B", "C", "D", "E"]
    ]

    state = await output_router_node(
        {
            "query": "Why did the price change?",
            "output_type": "text",
            "findings": findings,
            "answer": "The answer is a narrative explanation of causes and context.",
        }
    )

    assert state["output_type"] == "text"
    assert state["artifact"] is None


@pytest.mark.asyncio
async def test_output_router_ignores_numeric_query_terms_without_structured_findings(monkeypatch):
    async def fail_if_called(*args, **kwargs):
        raise AssertionError("late router LLM should not run for numeric query terms alone")

    monkeypatch.setattr("backend.nodes.output_router._classify_output_with_llm", fail_if_called)

    findings = [
        {
            "title": f"CRM source {letter}",
            "snippet": "This source describes CRM plan packaging and buying context.",
            "query": "How do the top 3 CRM platforms differ in pricing?",
        }
        for letter in ["A", "B", "C", "D", "E"]
    ]

    state = await output_router_node(
        {
            "query": "How do the top 3 CRM platforms differ in pricing?",
            "output_type": "text",
            "findings": findings,
            "answer": "The answer describes CRM pricing plan context.",
        }
    )

    assert state["output_type"] == "text"
    assert state["artifact"] is None


@pytest.mark.asyncio
async def test_output_router_refines_differ_query_when_findings_corroborate(monkeypatch):
    async def fake_classify_output_with_llm(query, findings, answer, signals):
        assert signals["comparative_finding_count"] == 2
        assert signals["answer_has_comparative"] is True
        return "table"

    monkeypatch.setattr(
        "backend.nodes.output_router._classify_output_with_llm",
        fake_classify_output_with_llm,
    )
    _patch_table_extractor(monkeypatch)

    findings = [
        {
            "title": "CRM source A",
            "snippet": "This comparison weighs CRM pricing, support, and automation limits.",
            "credibility": {"score": 0.8},
        },
        {
            "title": "CRM source B",
            "snippet": "The platforms have different plan bundles and upgrade paths.",
            "credibility": {"score": 0.8},
        },
        {
            "title": "CRM source C",
            "snippet": "Plan pages describe seats, contact limits, and included tools.",
            "credibility": {"score": 0.8},
        },
        {
            "title": "CRM source D",
            "snippet": "Small teams consider integrations, billing model, and implementation work.",
            "credibility": {"score": 0.8},
        },
        {
            "title": "CRM source E",
            "snippet": "Pricing pages describe free, starter, professional, and enterprise plans.",
            "credibility": {"score": 0.8},
        },
    ]

    state = await output_router_node(
        {
            "query": "How do the top 3 CRM platforms differ in pricing?",
            "output_type": "text",
            "findings": findings,
            "answer": "The answer compares how CRM platforms differ by pricing tiers and included capabilities.",
        }
    )

    assert state["output_type"] == "table"
    assert state["artifact"]["type"] == "table"


@pytest.mark.asyncio
async def test_output_router_extracts_comparison_table_and_preserves_sources(monkeypatch):
    _patch_table_extractor(
        monkeypatch,
        '{"columns":["Item","Price","Battery life"],"rows":['
        '{"Item":"Phone A","Price":"$799","Battery life":"12 hours"},'
        '{"Item":"Phone B","Price":"$699","Battery life":"-"}]}',
    )
    findings = [
        {
            "title": "Phone A review",
            "url": "https://example.com/a",
            "snippet": "Phone A costs $799 and lasts 12 hours.",
            "credibility": {"score": 0.9, "tier": "high"},
        },
        {
            "title": "Phone B review",
            "url": "https://example.com/b",
            "snippet": "Phone B costs $699.",
            "credibility": {"score": 0.8, "tier": "high"},
        },
    ]

    state = await output_router_node(
        {
            "query": "compare Phone A vs Phone B",
            "output_type": "table",
            "findings": findings,
            "answer": "Phone A costs more and has a reported 12-hour battery life.",
        }
    )

    assert state["artifact"]["columns"] == ["Item", "Price", "Battery life"]
    assert state["artifact"]["rows"] == [
        {"Item": "Phone A", "Price": "$799", "Battery life": "12 hours"},
        {"Item": "Phone B", "Price": "$699", "Battery life": "-"},
    ]
    assert state["artifact"]["sources"][0]["credibility"]["score"] == 0.9


@pytest.mark.asyncio
async def test_output_router_rejects_invalid_comparison_table_and_uses_sources_fallback(monkeypatch):
    _patch_table_extractor(
        monkeypatch,
        '{"columns":["Item","Price","Features"],"rows":['
        '{"Item":"Phone A","Price":"$799","Features":"OLED"},'
        '{"Item":"Phone A","Price":"$699","Features":"LCD"}]}',
    )
    state = await output_router_node(
        {
            "query": "compare Phone A vs Phone B",
            "output_type": "table",
            "findings": [
                {
                    "title": "Phone A review",
                    "url": "https://example.com/a",
                    "snippet": "Phone A costs $799.",
                    "credibility": {"score": 0.9},
                }
            ],
            "answer": "Phone A costs $799.",
        }
    )

    assert state["artifact"]["columns"] == ["title", "url", "credibility"]
    assert state["artifact"]["rows"][0]["credibility"] == 0.9
    assert state["artifact"]["sources"][0]["url"] == "https://example.com/a"


@pytest.mark.asyncio
async def test_output_router_uses_world_bank_trade_table_without_llm(monkeypatch):
    async def fake_fetch_trade_series(entities, years=5):
        assert entities == ["us", "eu"]
        return {
            "us": {
                "exports": {2024: 90_000_000_000.0},
                "imports": {2024: 50_000_000_000.0},
            },
            "eu": {
                "exports": {2025: 110_000_000_000.0},
                "imports": {2025: 80_000_000_000.0},
            },
        }

    async def fail_if_called(*args, **kwargs):
        raise AssertionError("the structured trade-data path must not call the table LLM")

    monkeypatch.setattr("backend.nodes.output_router.fetch_trade_series", fake_fetch_trade_series)
    monkeypatch.setattr(
        "backend.nodes.output_router._extract_comparison_table_with_llm",
        fail_if_called,
    )

    state = await output_router_node(
        {
            "query": "create a table comparing us and eu imports and exports",
            "output_type": "table",
            "answer": "Here is the latest trade comparison.",
            "findings": [],
        }
    )

    assert state["artifact"]["type"] == "table"
    assert any("Exports" in column for column in state["artifact"]["columns"])
    assert any("Imports" in column for column in state["artifact"]["columns"])
    assert any("Trade balance" in column for column in state["artifact"]["columns"])
    assert len(state["artifact"]["rows"]) == 2
    assert "World Bank goods and services" in state["answer"]
    assert "not directly comparable to the US" in state["answer"]


@pytest.mark.asyncio
async def test_output_router_trade_failure_falls_back_with_notice_and_error(monkeypatch):
    async def fail_trade_fetch(entities, years=5):
        raise RuntimeError("World Bank unavailable")

    async def no_table(*args, **kwargs):
        return None

    monkeypatch.setattr("backend.nodes.output_router.fetch_trade_series", fail_trade_fetch)
    monkeypatch.setattr(
        "backend.nodes.output_router._extract_comparison_table_with_llm",
        no_table,
    )

    state = await output_router_node(
        {
            "query": "create a table comparing us and eu imports and exports",
            "output_type": "table",
            "answer": "Trade research answer.",
            "findings": [
                {
                    "title": "Census trade page",
                    "url": "https://census.gov/trade",
                    "snippet": "Trade data source.",
                    "credibility": {"score": 0.9},
                }
            ],
        }
    )

    assert state["artifact"]["columns"] == ["title", "url", "credibility"]
    assert state["answer"].startswith(
        "I could not build a comparison table from the research, so this table lists the sources instead."
    )
    assert any("World Bank trade data failed" in error for error in state["errors"])


@pytest.mark.asyncio
async def test_output_router_late_llm_uses_json_fallback_and_validation(monkeypatch):
    class FakeClient:
        async def chat(self, messages, **kwargs):
            return 'Sure: {"output_type": "chart"}'

    monkeypatch.setattr("backend.nodes.output_router.OllamaClient", lambda: FakeClient())

    output_type = await _classify_output_with_llm(
        query="Show the revenue trend",
        findings=[{"title": "Metric source", "snippet": "Revenue increased 12%."}],
        answer="Revenue increased 12%.",
        signals={
            "source_count": 5,
            "numeric_finding_count": 5,
            "comparative_finding_count": 0,
            "answer_has_numeric": True,
            "answer_has_comparative": False,
        },
    )

    assert output_type == "chart"


@pytest.mark.asyncio
async def test_output_router_late_llm_rejects_invalid_output_type(monkeypatch):
    class FakeClient:
        async def chat(self, messages, **kwargs):
            return '{"output_type": "slides"}'

    monkeypatch.setattr("backend.nodes.output_router.OllamaClient", lambda: FakeClient())

    output_type = await _classify_output_with_llm(
        query="Show the revenue trend",
        findings=[{"title": "Metric source", "snippet": "Revenue increased 12%."}],
        answer="Revenue increased 12%.",
        signals={
            "source_count": 5,
            "numeric_finding_count": 5,
            "comparative_finding_count": 0,
            "answer_has_numeric": True,
            "answer_has_comparative": False,
        },
    )

    assert output_type is None
