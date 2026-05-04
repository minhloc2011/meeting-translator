from asr.dedupe import (
    DedupeState,
    levenshtein_normalized,
    longest_suffix_prefix_exact,
    longest_suffix_prefix_fuzzy,
    merge_overlap_decode,
    normalize_text,
    promote_stable_prefix,
    strip_trailing_punct,
)
from tests.fixtures.decode_sequences import CLEAN_OVERLAP, SUBSET_SHRINK


def test_normalize_applies_nfkc_and_trims():
    assert normalize_text("  ﾘﾘｰｽ前に  ") == "リリース前に"


def test_normalize_collapses_repeated_punctuation():
    assert normalize_text("そうですね。。。") == "そうですね。"


def test_normalize_keeps_japanese_case_unchanged():
    assert normalize_text("API仕様") == "API仕様"


def test_strip_trailing_punct_removes_jp_and_ascii():
    assert strip_trailing_punct("認証部分は変更しません。") == "認証部分は変更しません"
    assert strip_trailing_punct("hello, ") == "hello"
    assert strip_trailing_punct("変更します、、") == "変更します"


def test_strip_trailing_punct_keeps_inner_punct():
    assert strip_trailing_punct("A。B。") == "A。B"


def test_levenshtein_identical_is_zero():
    assert levenshtein_normalized("abc", "abc") == 0.0


def test_levenshtein_one_swap_short_string():
    assert abs(levenshtein_normalized("ビルドは安定して", "ビルドわ安定して") - 0.125) < 1e-9


def test_levenshtein_empty_strings_zero():
    assert levenshtein_normalized("", "") == 0.0


def test_levenshtein_one_empty_is_one():
    assert levenshtein_normalized("abc", "") == 1.0


def test_lsp_exact_finds_overlap():
    a = "リリース前にAPI仕様を"
    b = "API仕様をもう一度確認"
    assert longest_suffix_prefix_exact(a, b) == len("API仕様を")


def test_lsp_exact_no_overlap_returns_zero():
    assert longest_suffix_prefix_exact("abc", "xyz") == 0


def test_lsp_exact_picks_longest_when_multiple():
    a = "abxyzabc"
    b = "abcdef"
    assert longest_suffix_prefix_exact(a, b) == 3


def test_lsp_fuzzy_handles_one_char_flip():
    a = "今日のビルドは安定して"
    b = "ビルドわ安定していれば"
    overlap = longest_suffix_prefix_fuzzy(a, b, max_norm_lev=0.15, window=20)
    assert overlap >= 7


def test_lsp_fuzzy_rejects_above_threshold():
    a = "abcdefgh"
    b = "xyzqwert"
    assert longest_suffix_prefix_fuzzy(a, b, max_norm_lev=0.15, window=8) == 0


def test_initial_decode_becomes_mutable_tail():
    state = DedupeState()
    result = merge_overlap_decode(state, CLEAN_OVERLAP[0], stride_ms=1500)
    assert result.merged_text == CLEAN_OVERLAP[0]
    assert state.confirmed_prefix == ""
    assert state.mutable_tail == CLEAN_OVERLAP[0]


def test_case_a_subset_keeps_current_text():
    state = DedupeState()
    merge_overlap_decode(state, SUBSET_SHRINK[0], stride_ms=1500)
    result = merge_overlap_decode(state, SUBSET_SHRINK[2], stride_ms=1500)
    assert result.merged_text == SUBSET_SHRINK[0]
    assert result.case == "subset"


def test_case_b_exact_overlap_appends_tail():
    state = DedupeState()
    merge_overlap_decode(state, CLEAN_OVERLAP[0], stride_ms=1500)
    result = merge_overlap_decode(state, CLEAN_OVERLAP[1], stride_ms=1500)
    assert result.merged_text == CLEAN_OVERLAP[1]
    assert result.case == "exact_overlap"


def test_case_c_tail_extension_when_new_starts_with_tail_prefix():
    # "X" (1 char) < MIN_OVERLAP_CHARS=3, so exact_overlap won't fire; tail_extension should.
    state = DedupeState()
    state.confirmed_prefix = "リリース前に"
    state.mutable_tail = "X"
    state.previous_merged_text = "リリース前にX"
    result = merge_overlap_decode(state, "X仕様をもう一度", stride_ms=1500)
    assert result.case == "tail_extension"
    assert result.merged_text == "リリース前にX仕様をもう一度"


def test_case_c_short_overlap_promoted_to_exact_overlap():
    # "API" (3 chars) == MIN_OVERLAP_CHARS, so it becomes exact_overlap, not tail_extension.
    state = DedupeState()
    state.confirmed_prefix = "リリース前に"
    state.mutable_tail = "API"
    state.previous_merged_text = "リリース前にAPI"
    result = merge_overlap_decode(state, "API仕様をもう一度", stride_ms=1500)
    assert result.case == "exact_overlap"
    assert result.merged_text == "リリース前にAPI仕様をもう一度"


def test_case_d_no_overlap_with_acoustic_boundary_signals_new():
    state = DedupeState()
    merge_overlap_decode(state, "リリース前にAPI仕様を確認したいです。", stride_ms=1500)
    result = merge_overlap_decode(
        state,
        "ありがとうございました。",
        stride_ms=1500,
        acoustic_boundary=True,
    )
    assert result.case == "no_overlap_boundary"


def test_case_d_no_overlap_appends_genuinely_new_content():
    # Content with no overlap and genuinely different text should be appended.
    state = DedupeState()
    merge_overlap_decode(state, "リリース前にAPI仕様を確認したいです。", stride_ms=1500)
    result = merge_overlap_decode(
        state,
        "ありがとうございました。",
        stride_ms=1500,
        acoustic_boundary=False,
    )
    assert result.case == "no_overlap_appended"


def test_case_d_no_overlap_kept_when_asr_variant_already_captured():
    # An ASR variant already approximately in the tail should be suppressed.
    state = DedupeState()
    merge_overlap_decode(state, "バイトサイズジャパニーズのレイラです", stride_ms=1500)
    result = merge_overlap_decode(
        state,
        "バイトサイズジャムのレイラです",  # "ジャム" ≈ "ジャパニーズ" variant
        stride_ms=1500,
        acoustic_boundary=False,
    )
    assert result.case == "no_overlap_kept"


def test_promote_lcp_to_confirmed_prefix():
    state = DedupeState()
    state.mutable_tail = "リリース前にAPI仕様を"
    state.previous_merged_text = "リリース前にAPI仕様を"
    promote_stable_prefix(state, current_merged="リリース前にAPI仕様をもう一度確認")
    assert state.confirmed_prefix == "リリース前にAPI仕様を"
    assert state.mutable_tail == "もう一度確認"


def test_promote_never_shrinks_confirmed_prefix():
    state = DedupeState()
    state.confirmed_prefix = "リリース前にAPI仕様をもう一度確認"
    state.mutable_tail = ""
    state.previous_merged_text = "リリース前にAPI仕様をもう一度確認"
    promote_stable_prefix(state, current_merged="リリース前にAPI")
    assert state.confirmed_prefix == "リリース前にAPI仕様をもう一度確認"


def test_trailing_punctuation_does_not_block_endgrowth():
    state = DedupeState()
    state.mutable_tail = "認証部分は変更しません"
    state.previous_merged_text = "認証部分は変更しません"
    promote_stable_prefix(state, current_merged="認証部分は変更しません。")
    assert state.confirmed_prefix == "認証部分は変更しません"


def test_clean_overlap_sequence_yields_single_growing_transcript():
    state = DedupeState()
    last_merged = ""
    for decode in CLEAN_OVERLAP:
        result = merge_overlap_decode(state, decode, stride_ms=1500)
        promote_stable_prefix(state, current_merged=result.merged_text)
        last_merged = result.merged_text
    expected = CLEAN_OVERLAP[-1]
    assert strip_trailing_punct(last_merged) == strip_trailing_punct(expected)
    assert len(state.confirmed_prefix) >= len(CLEAN_OVERLAP[1])
