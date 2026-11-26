from backend.nodes.intent_classifier import _resolve_output_type, detect_explicit_document_format
from backend.skills.intent_keywords import pick_output_type, score_output_modes


def test_shared_output_keyword_examples():
    expected = {
        "compare iPhone 16 vs Pixel 9": "table",
        "difference between React and Vue": "table",
        "best CRM tools for startups, pros and cons": "table",
        "show me a feature matrix of vector databases": "table",
        "create a chart on nvidia stocks 2024 vs 2025": "chart",
        "how has India's GDP grown since 2015": "chart",
        "plot EV sales by year": "chart",
        "compare AWS vs Azure vs GCP in a pdf": "pdf",
        "write a report on the EV market": "pdf",
        "create a document about remote work": "pdf",
        "prepare a case study on remote work": "pdf",
        "give me a word document on remote work": "docx",
        "an editable summary I can send to my team": "docx",
        "what is RAG?": None,
        "who is the CEO of Nvidia": None,
    }

    for query, output_type in expected.items():
        assert pick_output_type(query) == output_type


def test_trend_without_a_numeric_or_time_cue_does_not_score_as_chart():
    assert pick_output_type("trend in AI hiring") is None
    assert pick_output_type("write a brief overview of RAG") is None


def test_output_modes_count_each_keyword_once_and_normalize_hyphens_and_vs():
    scores = score_output_modes("compare compare iPhone 16 v/s Pixel 9")

    assert scores["table"] == 5


def test_output_priority_rules():
    assert _resolve_output_type("pdf", "table", "write a report") == "table"
    assert _resolve_output_type("text", None, "write a report on AWS vs Azure") == "pdf"
    assert pick_output_type("compare AWS vs Azure vs GCP in a pdf") == "pdf"
    assert pick_output_type("create a chart comparing iPhone and Pixel") == "chart"
    assert pick_output_type("write a DOCX report as a PDF") == "docx"
    assert pick_output_type("write a PDF report as a DOCX") == "pdf"


def test_explicit_document_format_helper_keeps_its_signature_and_document_default():
    assert detect_explicit_document_format("write a report on the EV market") == "pdf"
    assert detect_explicit_document_format("give me a word document on remote work") == "docx"
    assert detect_explicit_document_format("document about the EV market") is None
