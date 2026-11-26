from backend.skills.query_cleanup import extract_topic, normalize_entities


def test_extract_topic_removes_format_and_instruction_words():
    assert extract_topic("create a table comparing us and eu imports and exports") == (
        "us and eu imports and exports"
    )


def test_normalize_entities_handles_country_name_variants():
    assert normalize_entities("U.S. and U.S.A. trade with the European Union and E.U.") == (
        "us and us trade with the eu and eu"
    )


def test_extract_topic_never_returns_an_empty_string():
    assert extract_topic("create a table") == "create a table"
    assert extract_topic("") == "research topic"
