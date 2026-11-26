from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx


YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
REQUEST_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; AdaptiveResearchAgent/1.0)"}
REQUEST_TIMEOUT_SECONDS = 10.0

DAYS_BEFORE_FIRST_EVENT = 10
DAYS_AFTER_LAST_EVENT = 10
MAX_EVENT_SPAN_DAYS = 45

COMPANY_TICKERS: dict[str, str] = {
    "nvidia": "NVDA",
    "apple": "AAPL",
    "microsoft": "MSFT",
    "tesla": "TSLA",
    "amazon": "AMZN",
    "alphabet": "GOOGL",
    "google": "GOOGL",
    "facebook": "META",
    "meta platforms": "META",
    "intel": "INTC",
    "amd": "AMD",
    "netflix": "NFLX",
    "oracle": "ORCL",
    "ibm": "IBM",
    "boeing": "BA",
    "disney": "DIS",
    "starbucks": "SBUX",
    "nike": "NKE",
    "walmart": "WMT",
    "salesforce": "CRM",
    "adobe": "ADBE",
    "qualcomm": "QCOM",
    "broadcom": "AVGO",
    "uber": "UBER",
}
KNOWN_TICKERS = set(COMPANY_TICKERS.values())

STOCK_RE = re.compile(r"\b(stock|stocks|share price|shares|stock price|ticker)\b", flags=re.IGNORECASE)
BEFORE_RE = re.compile(r"\bbefore\b", flags=re.IGNORECASE)
AFTER_RE = re.compile(r"\bafter\b", flags=re.IGNORECASE)
DOLLAR_TICKER_RE = re.compile(r"\$([A-Za-z]{1,5})\b")
UPPER_TOKEN_RE = re.compile(r"\b[A-Z]{2,5}\b")

# (event date, short label)
Event = tuple[date, str]
# (trading day, closing price)
Close = tuple[date, float]


def is_event_stock_query(query: str) -> bool:
    """True for requests like "chart X stock before and after <event>"."""

    return bool(STOCK_RE.search(query) and BEFORE_RE.search(query) and AFTER_RE.search(query))


def find_ticker(text: str) -> str | None:
    lowered = text.lower()
    for name, ticker in COMPANY_TICKERS.items():
        if re.search(rf"\b{re.escape(name)}\b", lowered):
            return ticker

    dollar_match = DOLLAR_TICKER_RE.search(text)
    if dollar_match:
        return dollar_match.group(1).upper()

    for token in UPPER_TOKEN_RE.findall(text):
        if token in KNOWN_TICKERS:
            return token
    return None


def trim_events(events: list[Event]) -> list[Event]:
    """Keep events close enough together to share one readable chart window."""

    ordered = sorted(events)
    if not ordered:
        return []
    first_date = ordered[0][0]
    return [event for event in ordered if (event[0] - first_date).days <= MAX_EVENT_SPAN_DAYS]


def window_for_events(events: list[Event], *, today: date | None = None) -> tuple[date, date]:
    today = today or date.today()
    first = min(event[0] for event in events)
    last = max(event[0] for event in events)
    start = first - timedelta(days=DAYS_BEFORE_FIRST_EVENT)
    end = min(last + timedelta(days=DAYS_AFTER_LAST_EVENT), today)
    return start, end


async def fetch_daily_closes(ticker: str, start: date, end: date) -> list[Close]:
    """Fetch daily closing prices from Yahoo Finance's public chart endpoint."""

    params = {
        "period1": _to_epoch(start),
        "period2": _to_epoch(end + timedelta(days=1)),
        "interval": "1d",
        "events": "history",
    }
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS, headers=REQUEST_HEADERS) as client:
        response = await client.get(YAHOO_CHART_URL.format(ticker=ticker), params=params)
        response.raise_for_status()
        return parse_yahoo_chart(response.json())


def parse_yahoo_chart(payload: dict[str, Any]) -> list[Close]:
    results = (payload.get("chart") or {}).get("result") or []
    if not results:
        return []

    block = results[0]
    timestamps = block.get("timestamp") or []
    quotes = (block.get("indicators") or {}).get("quote") or [{}]
    closes = quotes[0].get("close") or []
    gmt_offset = int((block.get("meta") or {}).get("gmtoffset") or 0)

    rows: list[Close] = []
    for timestamp, close in zip(timestamps, closes):
        if close is None:
            continue
        day = datetime.fromtimestamp(int(timestamp) + gmt_offset, tz=timezone.utc).date()
        rows.append((day, round(float(close), 2)))
    return rows


def build_market_chart(
    ticker: str,
    closes: list[Close],
    events: list[Event],
) -> tuple[dict[str, Any], str] | None:
    """Return (chart artifact, plain-text price summary) or None if the data is too thin."""

    if not closes or not events:
        return None

    first_event = min(event[0] for event in events)
    before = [item for item in closes if item[0] < first_event]
    after = [item for item in closes if item[0] >= first_event]
    if len(before) < 2 or not after:
        return None

    marks = _event_marks(closes, events)
    data: list[dict[str, Any]] = []
    for day, price in closes:
        label = day.strftime("%b %d")
        note = " / ".join(marks.get(day, []))
        text = f"{ticker} closed at ${price:,.2f} on {day.isoformat()}"
        if note:
            text = f"{note} - {text}"
        datum: dict[str, Any] = {
            "label": label,
            "name": label,
            "date": label,
            "value": price,
            "title": f"{ticker} daily close",
            "findingText": f"{text}.",
        }
        if note:
            datum["event"] = note
        data.append(datum)

    return {"type": "chart", "data": data}, _summarize(ticker, closes, events)


def _event_marks(closes: list[Close], events: list[Event]) -> dict[date, list[str]]:
    days = [day for day, _ in closes]
    marks: dict[date, list[str]] = {}
    for event_date, label in events:
        trading_day = next((day for day in days if day >= event_date), None)
        if trading_day is not None:
            marks.setdefault(trading_day, []).append(label)
    return marks


def _summarize(ticker: str, closes: list[Close], events: list[Event]) -> str:
    lines = [f"Price check ({ticker}, daily closing prices from Yahoo Finance):"]
    for event_date, label in sorted(events):
        before = [item for item in closes if item[0] < event_date]
        after = [item for item in closes if item[0] >= event_date]
        if not before or not after:
            continue
        before_day, before_price = before[-1]
        after_day, after_price = after[0]
        change = (after_price - before_price) / before_price * 100 if before_price else 0.0
        lines.append(
            f"- {label} ({event_date.strftime('%b %d, %Y')}): closed at ${before_price:,.2f} on "
            f"{before_day.strftime('%b %d')} and ${after_price:,.2f} on {after_day.strftime('%b %d')} "
            f"({change:+.1f}%)."
        )

    first_day, first_price = closes[0]
    last_day, last_price = closes[-1]
    if first_price:
        total_change = (last_price - first_price) / first_price * 100
        lines.append(
            f"- Whole window: ${first_price:,.2f} on {first_day.strftime('%b %d')} to "
            f"${last_price:,.2f} on {last_day.strftime('%b %d')} ({total_change:+.1f}%)."
        )
    lines.append("Event dates come from the research findings; announcements made after market close show up in the next day's price.")
    return "\n".join(lines)


def _to_epoch(day: date) -> int:
    return int(datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp())
