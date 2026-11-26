from __future__ import annotations

import pytest

from backend.nodes.planner import planner_node


@pytest.mark.parametrize(
    ("output_type", "expected"),
    [
        ("chart", "comparison dimension"),
        ("table", "shared decision criteria"),
    ],
)
def test_planner_adds_output_specific_research_question(output_type, expected):
    state = planner_node(
        {
            "query": "Compare renewable energy adoption",
            "depth": "quick",
            "output_type": output_type,
        }
    )

    assert len(state["sub_questions"]) == 2
    assert expected in state["sub_questions"][-1]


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
