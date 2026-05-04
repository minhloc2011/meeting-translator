"""Overlap dedupe helpers for streaming ASR decodes."""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from typing import Literal


_REPEATED_PUNCT = re.compile(r"([。、・…！？,.!?])\1+")
_TRAILING_PUNCT = "。、，,.!?！？… 　\t\n"
MIN_OVERLAP_CHARS = 3
CHARS_PER_SEC_JA = 14


def normalize_text(text: str) -> str:
    nfkc = unicodedata.normalize("NFKC", text)
    collapsed = _REPEATED_PUNCT.sub(r"\1", nfkc)
    return collapsed.strip()


def strip_trailing_punct(text: str) -> str:
    return text.rstrip(_TRAILING_PUNCT)


def levenshtein_normalized(a: str, b: str) -> float:
    """Edit distance / max(len). 0.0 == identical, 1.0 == fully different."""
    if a == b:
        return 0.0
    if not a or not b:
        return 1.0

    len_a = len(a)
    len_b = len(b)
    prev = list(range(len_b + 1))

    for i in range(1, len_a + 1):
        curr = [i] + [0] * len_b
        for j in range(1, len_b + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            curr[j] = min(
                curr[j - 1] + 1,
                prev[j] + 1,
                prev[j - 1] + cost,
            )
        prev = curr

    return prev[len_b] / max(len_a, len_b)


def longest_suffix_prefix_exact(a: str, b: str) -> int:
    """Length of longest suffix of `a` that is also prefix of `b`."""
    max_len = min(len(a), len(b))
    for size in range(max_len, 0, -1):
        if a[-size:] == b[:size]:
            return size
    return 0


def longest_suffix_prefix_fuzzy(
    a: str,
    b: str,
    *,
    max_norm_lev: float,
    window: int,
) -> int:
    """Largest k <= window such that lev_normalized(a[-k:], b[:k]) <= max_norm_lev."""
    upper = min(window, len(a), len(b))
    for size in range(upper, 0, -1):
        if levenshtein_normalized(a[-size:], b[:size]) <= max_norm_lev:
            return size
    return 0


def _approx_in_tail(new_prefix: str, text: str, *, max_norm_lev: float = 0.25) -> bool:
    """Return True if new_prefix is approximately already captured in the tail of text.

    Uses exact substring check first; falls back to sliding fuzzy window so that
    ASR kanji/kana variants (e.g. 子ども vs 子供) that share most characters are
    recognised as already-captured content.

    When the two strings have different lengths (e.g. ジャム 3 chars vs ジャパニーズ
    7 chars inside otherwise identical text), equal-length window comparison gives a
    misleadingly high edit distance.  A full-tail Levenshtein comparison is added as a
    fallback so that insertions/deletions between ASR variants are handled correctly.
    """
    k = len(new_prefix)
    if k < 3:
        return new_prefix in text
    if new_prefix in text:
        return True
    # Slide a window of length k over the last (k + 10) chars of text.
    tail = text[-(k + 10):]
    for i in range(len(tail) - k + 1):
        if levenshtein_normalized(tail[i : i + k], new_prefix) <= max_norm_lev:
            return True
    # Full-tail comparison handles length-variant forms (e.g. "ジャム" vs "ジャパニーズ").
    if levenshtein_normalized(tail, new_prefix) <= max_norm_lev:
        return True
    return False


def dedup_adjacent_phrases(text: str, min_len: int = 2, max_gap: int = 10) -> str:
    """Remove exact phrases that appear twice within a short proximity window.

    Greedy left-to-right: for each position, tries the longest phrase first so
    that longer repeats are eliminated before shorter sub-phrases.  Loops until
    no more repeats are found.

    Examples:
        人柄人柄人柄っていうのは → 人柄っていうのは
        元気ですか?元気ですか  → 元気ですか?
    """
    if len(text) < min_len * 2:
        return text

    changed = True
    while changed:
        changed = False
        i = 0
        while i < len(text):
            removed = False
            max_phrase = min(40, (len(text) - i) // 2 + max_gap)
            for length in range(max_phrase, min_len - 1, -1):
                if i + length > len(text):
                    continue
                phrase = text[i : i + length]
                window_start = i + length
                effective_gap = min(max_gap, max(1, length // 2))
                window_end = min(len(text), window_start + length + effective_gap)
                window = text[window_start:window_end]
                idx = window.find(phrase)
                if idx >= 0:
                    remove_at = window_start + idx
                    text = text[:remove_at] + text[remove_at + length :]
                    changed = True
                    removed = True
                    break
            if not removed:
                i += 1
    return text


@dataclass
class DedupeState:
    confirmed_prefix: str = ""
    mutable_tail: str = ""
    previous_merged_text: str = ""
    stable_decode_count: int = 0
    low_confidence_count: int = 0


@dataclass
class MergeResult:
    merged_text: str
    case: Literal[
        "initial",
        "subset",
        "exact_overlap",
        "fuzzy_overlap",
        "tail_extension",
        "no_overlap_kept",
        "no_overlap_boundary",
        "no_overlap_appended",
    ]
    confirmed_prefix: str = ""
    mutable_tail: str = ""


def _window_chars(stride_ms: int) -> int:
    return max(80, math.ceil(stride_ms * CHARS_PER_SEC_JA / 1000))


def merge_overlap_decode(
    state: DedupeState,
    raw_decode: str,
    *,
    stride_ms: int,
    acoustic_boundary: bool = False,
) -> MergeResult:
    new_text = normalize_text(raw_decode)
    current_text = state.confirmed_prefix + state.mutable_tail
    state.previous_merged_text = current_text

    if not current_text:
        state.mutable_tail = new_text
        return MergeResult(
            merged_text=new_text,
            case="initial",
            confirmed_prefix="",
            mutable_tail=new_text,
        )

    if new_text and new_text in current_text:
        state.stable_decode_count += 1
        return MergeResult(
            merged_text=current_text,
            case="subset",
            confirmed_prefix=state.confirmed_prefix,
            mutable_tail=state.mutable_tail,
        )

    win = _window_chars(stride_ms)
    tail_slice = current_text[-win:]
    head_slice = new_text[:win]

    overlap = longest_suffix_prefix_exact(tail_slice, head_slice)
    case = "exact_overlap"
    if overlap < MIN_OVERLAP_CHARS:
        overlap = longest_suffix_prefix_fuzzy(
            tail_slice,
            head_slice,
            max_norm_lev=0.15,
            window=MIN_OVERLAP_CHARS * 2,
        )
        if overlap >= MIN_OVERLAP_CHARS:
            case = "fuzzy_overlap"
        else:
            overlap = 0

    if overlap >= MIN_OVERLAP_CHARS:
        merged = current_text + new_text[overlap:]
        merged = dedup_adjacent_phrases(merged)
        state.mutable_tail = merged[len(state.confirmed_prefix) :]
        state.low_confidence_count = 0
        return MergeResult(
            merged_text=merged,
            case=case,
            confirmed_prefix=state.confirmed_prefix,
            mutable_tail=state.mutable_tail,
        )

    if state.mutable_tail:
        prefix_len = min(len(state.mutable_tail), 20)
        if new_text.startswith(state.mutable_tail[:prefix_len]):
            merged = state.confirmed_prefix + new_text
            state.mutable_tail = new_text
            state.low_confidence_count = 0
            return MergeResult(
                merged_text=merged,
                case="tail_extension",
                confirmed_prefix=state.confirmed_prefix,
                mutable_tail=state.mutable_tail,
            )

    if acoustic_boundary:
        return MergeResult(
            merged_text=current_text,
            case="no_overlap_boundary",
            confirmed_prefix=state.confirmed_prefix,
            mutable_tail=state.mutable_tail,
        )

    state.low_confidence_count += 1

    # Append only if the start of new_text is NOT approximately already captured.
    # _approx_in_tail uses fuzzy matching to detect ASR kanji/kana variants so
    # that e.g. "ジャム" vs "ジャパニーズ" sharing a long common prefix are treated
    # as the same content and the duplicate is suppressed.
    check_new = new_text[:20]
    if check_new and not _approx_in_tail(check_new, current_text):
        merged = dedup_adjacent_phrases(current_text + new_text)
        state.mutable_tail = merged[len(state.confirmed_prefix) :]
        state.low_confidence_count = 0
        return MergeResult(
            merged_text=merged,
            case="no_overlap_appended",
            confirmed_prefix=state.confirmed_prefix,
            mutable_tail=state.mutable_tail,
        )

    return MergeResult(
        merged_text=current_text,
        case="no_overlap_kept",
        confirmed_prefix=state.confirmed_prefix,
        mutable_tail=state.mutable_tail,
    )


def _longest_common_prefix(a: str, b: str) -> str:
    limit = min(len(a), len(b))
    index = 0
    while index < limit and a[index] == b[index]:
        index += 1
    return a[:index]


def promote_stable_prefix(state: DedupeState, *, current_merged: str) -> None:
    """Promote the stable prefix shared by 2 consecutive merged decodes."""
    previous = strip_trailing_punct(state.previous_merged_text)
    current = strip_trailing_punct(current_merged)
    common = _longest_common_prefix(previous, current)
    if len(common) > len(state.confirmed_prefix):
        state.confirmed_prefix = common
        state.mutable_tail = current_merged[len(common) :]
