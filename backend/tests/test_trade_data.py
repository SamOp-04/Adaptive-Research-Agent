from __future__ import annotations

import pytest

from backend.skills.trade_data import (
    build_trade_table,
    extract_trade_entities,
    fetch_trade_series,
    is_trade_comparison_query,
)


def _record(country_code: str, year: int, value: float | None) -> dict[str, object]:
    return {"countryiso3code": country_code, "date": str(year), "value": value}


class _FakeResponse:
    def __init__(self, observations: list[dict[str, object]]):
        self.payload = [{"page": 1, "pages": 1, "total": len(observations)}, observations]

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self.payload


@pytest.mark.asyncio
async def test_fetch_and_build_trade_table_uses_latest_non_null_year_per_entity(monkeypatch):
    responses = [
        _FakeResponse(
            [
                _record("EUU", 2025, 110_000_000_000),
                _record("USA", 2025, None),
                _record("USA", 2024, 90_000_000_000),
                _record("EUU", 2024, 100_000_000_000),
            ]
        ),
        _FakeResponse(
            [
                _record("EUU", 2025, 80_000_000_000),
                _record("USA", 2025, None),
                _record("USA", 2024, 50_000_000_000),
                _record("EUU", 2024, 75_000_000_000),
            ]
        ),
    ]
    calls = []

    class _FakeAsyncClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc_value, traceback):
            return None

        async def get(self, url: str, *, params):
            calls.append((url, params))
            return responses.pop(0)

    monkeypatch.setattr("backend.skills.trade_data.httpx.AsyncClient", _FakeAsyncClient)

    entities = ["us", "eu"]
    series = await fetch_trade_series(entities)
    artifact, summary = build_trade_table(entities, series)

    assert len(calls) == 2
    assert all("country/USA;EUU/indicator/" in url for url, _ in calls)
    assert all(params == {"format": "json", "mrv": 5} for _, params in calls)
    assert artifact["columns"] == [
        "Entity",
        "Exports (US$, 2024/2025)",
        "Imports (US$, 2024/2025)",
        "Trade balance (US$)",
    ]
    assert artifact["rows"] == [
        {
            "Entity": "United States",
            "Exports (US$, 2024/2025)": "2024: $90.0B",
            "Imports (US$, 2024/2025)": "2024: $50.0B",
            "Trade balance (US$)": "2024: $40.0B",
        },
        {
            "Entity": "European Union",
            "Exports (US$, 2024/2025)": "2025: $110.0B",
            "Imports (US$, 2024/2025)": "2025: $80.0B",
            "Trade balance (US$)": "2025: $30.0B",
        },
    ]
    assert "World Bank goods and services" in summary
    assert "current US$" in summary
    assert "includes trade between EU member states" in summary
    assert "not directly comparable to the US" in summary
    assert len(artifact["sources"]) == 2


def test_trade_comparison_query_requires_two_supported_entities():
    query = "compare U.S. and European Union imports and exports"

    assert is_trade_comparison_query(query)
    assert extract_trade_entities(query) == ["us", "eu"]
    assert not is_trade_comparison_query("US imports and exports")
