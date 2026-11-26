from __future__ import annotations

from backend.skills.chart_extraction import _parse_number, extract_chart_points_fast


def test_parse_number_converts_crore_to_count():
    parsed = _parse_number("5.07 crore", "Gujarat population was 5.07 crore.", "population")

    assert parsed == (50_700_000, "count")


def test_extract_chart_points_fast_keeps_year_labels_and_consistent_units():
    points = extract_chart_points_fast(
        "Gujarat population trend",
        "Population rose from 5.07 crore in 2001 to 6.04 crore in 2011 and 7.18 crore in 2026.",
        [
            {"title": "2001 census", "snippet": "In 2001, Gujarat population was 5.07 crore."},
            {"title": "2011 census", "snippet": "In 2011, Gujarat population was 6.04 crore."},
            {"title": "2026 estimate", "snippet": "In 2026, Gujarat population was 7.18 crore."},
        ],
    )

    assert points == [
        {"label": "2001", "value": 50_700_000, "unit": "count", "source_index": 0},
        {"label": "2011", "value": 60_400_000, "unit": "count", "source_index": 1},
        {"label": "2026", "value": 71_800_000, "unit": "count", "source_index": 2},
    ]


def test_extract_chart_points_fast_keeps_sentence_leading_metric_terms():
    points = extract_chart_points_fast(
        "population trend",
        "",
        [
            {"title": "Census 2001", "snippet": "Population was 5 million in 2001."},
            {"title": "Census 2011", "snippet": "Population was 6 million in 2011."},
            {"title": "Census 2021", "snippet": "Population was 7 million in 2021."},
        ],
    )

    assert points is not None
    assert [point["label"] for point in points] == ["2001", "2011", "2021"]


def test_extract_chart_points_fast_rejects_mixed_units():
    points = extract_chart_points_fast(
        "market performance",
        "Revenue was $3 million while margin was 14%.",
        [
            {"title": "Revenue", "snippet": "Revenue was $3 million in 2026."},
            {"title": "Margin", "snippet": "Margin was 14% in 2026."},
        ],
    )

    assert points is None


def test_extract_chart_points_fast_rejects_different_metrics_with_the_same_unit():
    points = extract_chart_points_fast(
        "compare financial metrics",
        "Acme revenue was 15%. Acme profit was 12%. Acme margin was 10%.",
        [
            {"title": "Acme financials", "snippet": "Acme revenue was 15%."},
            {"title": "Acme financials", "snippet": "Acme profit was 12%."},
            {"title": "Acme financials", "snippet": "Acme margin was 10%."},
        ],
    )

    assert points is None


def test_extract_chart_points_fast_does_not_use_comparison_phrase_as_label():
    points = extract_chart_points_fast(
        "renewable electricity share trend",
        "More Than 90% of electricity came from renewables in 2023.",
        [{"title": "Renewables", "snippet": "More Than 90% of electricity came from renewables in 2023."}],
    )

    assert points == [{"label": "2023", "value": 90.0, "unit": "percent", "source_index": 0}]
