from __future__ import annotations

import re
from typing import Any

import httpx

from backend.skills.query_cleanup import normalize_entities
from backend.skills.source_evaluation import score_source


WORLD_BANK_INDICATOR_URL = "https://api.worldbank.org/v2/country/{countries}/indicator/{indicator}"
REQUEST_TIMEOUT_SECONDS = 10.0
REQUEST_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; AdaptiveResearchAgent/1.0)"}

TRADE_ENTITY_CODES = {
    "us": "USA",
    "eu": "EUU",
    "uk": "GBR",
    "china": "CHN",
    "india": "IND",
    "japan": "JPN",
    "germany": "DEU",
    "canada": "CAN",
    "mexico": "MEX",
    "brazil": "BRA",
}
TRADE_ENTITY_NAMES = {
    "us": "United States",
    "eu": "European Union",
    "uk": "United Kingdom",
    "china": "China",
    "india": "India",
    "japan": "Japan",
    "germany": "Germany",
    "canada": "Canada",
    "mexico": "Mexico",
    "brazil": "Brazil",
}
TRADE_INDICATORS = {
    "exports": "NE.EXP.GNFS.CD",
    "imports": "NE.IMP.GNFS.CD",
}
TRADE_QUERY_RE = re.compile(r"\b(?:imports?|exports?|trade)\b", re.IGNORECASE)

TradeSeries = dict[str, dict[str, dict[int, float]]]


def extract_trade_entities(query: str) -> list[str]:
    normalized_query = normalize_entities(query).lower()
    matches: list[tuple[int, str]] = []
    for entity in TRADE_ENTITY_CODES:
        match = re.search(rf"(?<!\w){re.escape(entity)}(?!\w)", normalized_query)
        if match:
            matches.append((match.start(), entity))
    return [entity for _, entity in sorted(matches)]


def is_trade_comparison_query(query: str) -> bool:
    return bool(TRADE_QUERY_RE.search(query) and len(extract_trade_entities(query)) >= 2)


async def fetch_trade_series(entities: list[str], years: int = 5) -> TradeSeries:
    """Fetch World Bank goods-and-services imports and exports for each entity."""

    canonical_entities = list(dict.fromkeys(entities))
    if len(canonical_entities) < 2:
        raise ValueError("At least two trade entities are required")
    if any(entity not in TRADE_ENTITY_CODES for entity in canonical_entities):
        raise ValueError("Unsupported trade entity")
    if years < 1:
        raise ValueError("The World Bank lookback must be at least one year")

    country_codes = ";".join(TRADE_ENTITY_CODES[entity] for entity in canonical_entities)
    code_to_entity = {TRADE_ENTITY_CODES[entity]: entity for entity in canonical_entities}
    series: TradeSeries = {
        entity: {"exports": {}, "imports": {}} for entity in canonical_entities
    }

    async with httpx.AsyncClient(
        timeout=REQUEST_TIMEOUT_SECONDS,
        headers=REQUEST_HEADERS,
    ) as client:
        for measure, indicator in TRADE_INDICATORS.items():
            url = WORLD_BANK_INDICATOR_URL.format(countries=country_codes, indicator=indicator)
            response = await client.get(url, params={"format": "json", "mrv": years})
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, list) or len(payload) < 2:
                raise ValueError(f"Unexpected World Bank response for {indicator}")
            observations = payload[1]
            if observations is None:
                continue
            if not isinstance(observations, list):
                raise ValueError(f"Unexpected World Bank observations for {indicator}")

            for observation in observations:
                if not isinstance(observation, dict):
                    raise ValueError(f"Invalid World Bank observation for {indicator}")
                entity = code_to_entity.get(str(observation.get("countryiso3code", "")).upper())
                value = observation.get("value")
                if entity is None or value is None:
                    continue
                try:
                    year = int(observation["date"])
                    numeric_value = float(value)
                except (KeyError, TypeError, ValueError) as exc:
                    raise ValueError(f"Invalid World Bank value for {indicator}") from exc
                series[entity][measure][year] = numeric_value

    return series


def build_trade_table(
    entities: list[str],
    series: TradeSeries,
) -> tuple[dict[str, Any], str]:
    """Build a latest-available-year comparison and its source-grounded summary."""

    canonical_entities = list(dict.fromkeys(entities))
    if len(canonical_entities) < 2:
        raise ValueError("At least two trade entities are required")

    observations: list[tuple[str, int, float, float]] = []
    for entity in canonical_entities:
        entity_series = series.get(entity, {})
        exports = entity_series.get("exports", {})
        imports = entity_series.get("imports", {})
        common_years = set(exports) & set(imports)
        if not common_years:
            raise ValueError(f"No comparable World Bank trade values for {entity}")
        year = max(common_years)
        observations.append((entity, year, exports[year], imports[year]))

    year_label = "/".join(str(year) for year in sorted({item[1] for item in observations}))
    export_column = f"Exports (US$, {year_label})"
    import_column = f"Imports (US$, {year_label})"
    columns = ["Entity", export_column, import_column, "Trade balance (US$)"]
    rows = []
    for entity, year, exports, imports in observations:
        rows.append(
            {
                "Entity": TRADE_ENTITY_NAMES[entity],
                export_column: f"{year}: {_format_billions(exports)}",
                import_column: f"{year}: {_format_billions(imports)}",
                "Trade balance (US$)": f"{year}: {_format_billions(exports - imports)}",
            }
        )

    country_codes = ";".join(TRADE_ENTITY_CODES[entity] for entity in canonical_entities)
    sources = [
        _world_bank_source(country_codes, indicator, title)
        for indicator, title in (
            (TRADE_INDICATORS["exports"], "World Bank exports of goods and services"),
            (TRADE_INDICATORS["imports"], "World Bank imports of goods and services"),
        )
    ]
    artifact = {"type": "table", "columns": columns, "rows": rows, "sources": sources}
    used_years = ", ".join(
        f"{TRADE_ENTITY_NAMES[entity]}: {year}" for entity, year, _, _ in observations
    )
    summary = (
        "Figures are World Bank goods and services trade in current US$. "
        f"Latest non-null comparable year by entity: {used_years}. "
        "The EU figure includes trade between EU member states, so it is not directly "
        "comparable to the US. Trade balance is exports minus imports."
    )
    return artifact, summary


def _format_billions(value: float) -> str:
    magnitude = f"${abs(value) / 1_000_000_000:,.1f}B"
    return f"-{magnitude}" if value < 0 else magnitude


def _world_bank_source(country_codes: str, indicator: str, title: str) -> dict[str, Any]:
    url = WORLD_BANK_INDICATOR_URL.format(countries=country_codes, indicator=indicator)
    return {
        "title": title,
        "url": f"{url}?format=json",
        "snippet": "World Bank annual goods and services trade values in current US$.",
        "credibility": score_source(url),
    }
