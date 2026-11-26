from __future__ import annotations

import re

from backend.graph.state import ResearchState
from backend.skills.intent_keywords import pick_output_type
from backend.skills.query_cleanup import extract_topic


def planner_node(state: ResearchState) -> ResearchState:
    query = state.get("query", "").strip()
    topic = extract_topic(query)
    search_query = _query_with_context(topic, state.get("conversation_context", ""))
    depth = state.get("depth", "standard")
    query_type = state.get("query_type", "exploratory")

    if depth == "quick":
        sub_questions = [search_query]
    elif depth == "deep":
        sub_questions = [
            search_query,
            f"What is the recent evidence about {search_query}?",
            f"What are the strongest counterpoints or limitations around {search_query}?",
            f"What reputable sources provide data about {search_query}?",
            f"What practical implications or next steps follow from {search_query}?",
        ]
    elif query_type == "comparative":
        sub_questions = [
            topic,
            f"What criteria are most useful for comparing {topic}?",
            f"What reputable data sources compare {topic}?",
        ]
    else:
        sub_questions = [
            search_query,
            f"What are the latest reputable findings about {search_query}?",
            f"What context or tradeoffs matter for {search_query}?",
        ]

    output_type = state.get("output_type", "text")
    if output_type == "text":
        output_type = pick_output_type(query) or output_type
    if output_type == "chart":
        if re.search(r"\bbefore\b", search_query, flags=re.IGNORECASE) and re.search(
            r"\bafter\b", search_query, flags=re.IGNORECASE
        ):
            sub_questions.append(
                f"For {search_query}, verify whether the named events occurred and find their "
                "dates, then search for the same metric at comparable points before and after "
                "each event. Report when no such event or data exists."
            )
        else:
            sub_questions.append(
                f"For {search_query}, find reliable values for one measurable outcome across "
                "comparable years or groups, and identify the measure and comparison dimension."
            )
    elif output_type == "table":
        sub_questions.append(
            f"For {topic}, identify options that can be compared on shared decision "
            "criteria and find reliable evidence for those criteria."
        )
        sub_questions.append(f"{topic} official statistics latest data")

    return {"sub_questions": [item for item in sub_questions if item]}


def _query_with_context(query: str, conversation_context: str) -> str:
    context = " ".join(conversation_context.split())
    if not context:
        return query
    return f"{query} Previous conversation context: {context[:700]}"
