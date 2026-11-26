from __future__ import annotations

import pytest

from backend.nodes.intent_classifier import classify_intent, _extract_json_object, _validate_classification


def test_extract_json_object_accepts_model_prose_wrapper():
    parsed = _extract_json_object('Here is the classification: {"query_type": "factual", "depth": "quick", "output_type": "text"}')

    assert parsed == {"query_type": "factual", "depth": "quick", "output_type": "text"}


def test_validate_classification_rejects_invalid_output_type():
    result = _validate_classification(
        {
            "needs_research": True,
            "query_type": "factual",
            "depth": "quick",
            "output_type": "slides",
        }
    )

    assert result is None


def test_validate_classification_normalizes_valid_values():
    result = _validate_classification(
        {
            "needs_research": True,
            "query_type": " Comparative ",
            "depth": " Deep ",
            "output_type": " TABLE ",
        }
    )

    assert result == {
        "needs_research": "true",
        "query_type": "comparative",
        "depth": "deep",
        "output_type": "table",
    }


@pytest.mark.asyncio
async def test_shared_keyword_result_overrides_llm_output_type(monkeypatch):
    async def fake_classify_with_llm(query: str, conversation_context: str = ""):
        return {
            "needs_research": "true",
            "query_type": "factual",
            "depth": "standard",
            "output_type": "chart",
        }

    monkeypatch.setattr("backend.nodes.intent_classifier._classify_with_llm", fake_classify_with_llm)

    state = await classify_intent({"query": "compare iPhone 16 vs Pixel 9"})

    assert state["output_type"] == "table"
    assert state["query_type"] == "comparative"
