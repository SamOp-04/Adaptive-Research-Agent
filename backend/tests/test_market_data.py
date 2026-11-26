from __future__ import annotations

import calendar
from datetime import date, timedelta

import pytest

from backend.skills.market_data import (
    build_trend_chart,
    build_year_chart,
    is_stock_trend_query,
    parse_period_days,
    parse_year_range,
    window_for_period,
    window_for_years,
)


@pytest.mark.parametrize(
    "query",
    [
        "trend in nvidia shares recently chart",
        "NVDA stock last 3 months",
        "apple share price this year",
    ],
)
def test_is_stock_trend_query_for_named_stocks(query):
    assert is_stock_trend_query(query) is True


def test_is_stock_trend_query_excludes_event_comparison():
    assert is_stock_trend_query("NVDA stock before and after the CEO change") is False


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("2024 vs 2025", (2024, 2025)),
        ("in 2024", (2024, 2024)),
        ("2024 and 2025", (2024, 2025)),
        ("2023 to 2025", (2023, 2025)),
        ("last 3 months", None),
    ],
)
def test_parse_year_range(query, expected):
    assert parse_year_range(query) == expected


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("NVDA stock today", 7),
        ("NVDA stock this week", 7),
        ("NVDA stock past week", 7),
        ("NVDA shares recently", 30),
        ("NVDA shares lately", 30),
        ("NVDA shares this month", 30),
        ("NVDA shares past month", 30),
        ("NVDA stock last 3 days", 3),
        ("NVDA stock last 2 weeks", 14),
        ("NVDA stock last 3 months", 90),
        ("NVDA stock last 2 years", 730),
        ("NVDA stock last 3 years", 730),
        ("NVDA stock this quarter", 90),
        ("NVDA stock year", 365),
        ("NVDA stock 1y", 365),
        ("NVDA stock without a period", 30),
    ],
)
def test_parse_period_days_for_named_periods(query, expected):
    assert parse_period_days(query) == expected


@pytest.mark.parametrize("query", ["NVDA stock ytd", "NVDA stock this year"])
def test_parse_period_days_for_year_to_date(query):
    today = date.today()
    expected = (today - date(today.year, 1, 1)).days

    assert parse_period_days(query) == expected


def test_window_for_period_uses_today_and_caps_at_two_years():
    today = date(2025, 3, 10)

    assert window_for_period(30, today=today) == (date(2025, 2, 8), today)
    assert window_for_period(900, today=today) == (today - timedelta(days=730), today)


def test_window_for_years_starts_at_january_and_caps_at_today():
    today = date(2025, 3, 10)

    assert window_for_years(2024, 2025, today) == (date(2024, 1, 1), today)
    assert window_for_years(2023, 2024, today) == (date(2023, 1, 1), date(2024, 12, 31))


def test_build_trend_chart_returns_daily_closes_and_period_summary():
    closes = [
        (date(2025, 1, 1) + timedelta(days=index), price)
        for index, price in enumerate([100.0, 110.0, 90.0, 120.0, 115.0])
    ]

    result = build_trend_chart("NVDA", closes)

    assert result is not None
    artifact, summary = result
    assert artifact["type"] == "chart"
    assert len(artifact["data"]) == 5
    assert artifact["data"][0]["value"] == 100.0
    assert artifact["data"][0]["title"] == "NVDA daily close"
    assert "Yahoo Finance daily closes" in summary
    assert "window: 2025-01-01 to 2025-01-05" in summary
    assert "Period high: $120.00 on 2025-01-04" in summary
    assert "Period low: $90.00 on 2025-01-03" in summary


def test_build_trend_chart_requires_five_closes():
    closes = [
        (date(2025, 1, 1) + timedelta(days=index), 100.0 + index)
        for index in range(4)
    ]

    assert build_trend_chart("NVDA", closes) is None


def test_build_year_chart_downsamples_to_last_close_of_each_month():
    closes = []
    for year in (2024, 2025):
        for month in range(1, 13):
            last_day = calendar.monthrange(year, month)[1]
            start_price = float(year + month)
            end_price = start_price + 1
            closes.append((date(year, month, 1), start_price))
            closes.append((date(year, month, last_day), end_price))

    result = build_year_chart("NVDA", closes, 2024, 2025)

    assert result is not None
    artifact, summary = result
    assert len(artifact["data"]) == 24
    assert artifact["data"][0]["label"] == "Jan 2024"
    assert artifact["data"][0]["value"] == 2026.0
    assert artifact["data"][12]["label"] == "Jan 2025"
    assert artifact["data"][12]["value"] == 2027.0
    assert "2024: first close" in summary
    assert "2025: first close" in summary
    assert "Yahoo Finance daily closes" in summary
    assert "Period high:" in summary
    assert "Period low:" in summary


def test_build_year_chart_returns_none_with_fewer_than_three_months():
    closes = [
        (date(2024, 1, 1), 100.0),
        (date(2024, 1, 31), 101.0),
        (date(2024, 2, 29), 102.0),
    ]

    assert build_year_chart("NVDA", closes, 2024, 2025) is None
