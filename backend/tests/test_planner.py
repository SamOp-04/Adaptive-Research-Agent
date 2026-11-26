from __future__ import annotations

import pytest

from backend.nodes.planner import planner_node


@pytest.mark.parametrize(
    ("output_type", "expected_count", "expected"),
    [
        ("chart", 2, "comparison dimension"),
        ("table", 3, "shared decision criteria"),
    ],
)
def test_planner_adds_output_specific_research_question(output_type, expected_count, expected):
    state = planner_node(
        {
            "query": "Compare renewable energy adoption",
            "depth": "quick",
            "output_type": output_type,
        }
    )

    assert len(state["sub_questions"]) == expected_count
    assert any(expected in question for question in state["sub_questions"])


def test_planner_checks_event_dates_for_before_after_chart_requests():
    state = planner_node(
        {
            "query": "Chart NVIDIA stock before and after CEO changes",
            "depth": "quick",
            "output_type": "chart",
        }
    )

    assert "verify whether the named events occurred" in state["sub_questions"][-1]
    assert "Report when no such event or data exists" in state["sub_questions"][-1]


def test_planner_uses_shared_output_type_when_state_is_still_text():
    state = planner_node(
        {
            "query": "Plot EV sales by year",
            "depth": "quick",
            "output_type": "text",
        }
    )

    assert "comparison dimension" in state["sub_questions"][-1]


def test_planner_uses_clean_topic_for_table_search_questions():
    state = planner_node(
        {
            "query": "create a table comparing us and eu imports and exports",
            "query_type": "comparative",
            "depth": "quick",
            "output_type": "table",
        }
    )

    assert all("create a table" not in question.lower() for question in state["sub_questions"])
    assert state["sub_questions"][0] == "us and eu imports and exports"
    assert "us and eu imports and exports official statistics latest data" in state["sub_questions"]
