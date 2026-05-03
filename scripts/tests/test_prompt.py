from translate.prompt import Context, build_messages


def test_includes_glossary_and_recent():
    ctx = Context(
        project_name="LLM Gateway",
        translation_terms=[{"source": "ゲートウェイ", "target": "gateway"}],
        recent_segments=[{"original": "確認", "translation": "xác nhận"}],
    )

    messages = build_messages("API仕様", ctx)
    user = messages[1]["content"]

    assert "Project: LLM Gateway" in user
    assert "ゲートウェイ→gateway" in user
    assert "JA: 確認" in user
    assert "JA: API仕様" in user


def test_minimal_context_omits_blanks():
    messages = build_messages("こんにちは", Context())

    assert "Project:" not in messages[1]["content"]
    assert "Domain terms:" not in messages[1]["content"]
    assert messages[1]["content"].endswith("JA: こんにちは\nVI:")


def test_recent_context_is_limited_to_latest_five():
    ctx = Context(
        recent_segments=[
            {"original": f"古い{i}", "translation": f"cũ {i}"} for i in range(6)
        ]
    )

    user = build_messages("最新", ctx)[1]["content"]

    assert "JA: 古い0" not in user
    assert "JA: 古い1" in user
    assert "JA: 最新" in user
