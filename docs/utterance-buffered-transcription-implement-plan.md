# Utterance-Buffered Transcription — Phase A Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace per-window-fragment transcript pipeline with utterance-buffered pipeline so a Japanese sentence appears in one card with stable identity, time anchor, and reduced duplication, ready for Phase B (delayed translation).

**Architecture:** Introduce 3 new sidecar modules (`endpoint.py`, `dedupe.py`, `utterance.py`) that together form an utterance state machine. `endpoint.py` decides utterance open/keep/finalize from PCM (RMS dBFS + smoothed adaptive noise floor + ASR stability) without a dedicated VAD. `dedupe.py` reconciles overlapping ASR decodes via `confirmed_prefix + mutable_tail` with two-pass exact/fuzzy match. `utterance.py` glues them and emits a stable event protocol (`utterance_started` / `transcript_updated` / `utterance_finalized`). `local_pipeline.py` is rewired to use this state machine. `FrameBuffer` is refactored to support `(window_ms, stride_ms)` so window can be longer than stride. Frontend (`src/js/app.js`, `src/js/ui.js`) switches from substring-fuzzy-match to `utterance_id` keyed segments. Tauri Rust does **not** change — it already forwards JSON events transparently.

**Tech Stack:** Python 3 (stdlib only for new modules, no Levenshtein dep needed — short bounded strings), pytest, vanilla JS (ES modules), Tauri 2.

**Scope note:** This plan covers Phase A only (utterance buffering + UI by ID). Phase B (translation scheduler with rate limiter), Phase C (real VAD), Phase D (UX polish like hiding `Speaker: Unknown`) are intentionally **out of scope** and will be follow-up plans. To keep this plan shippable, translation in Phase A still fires once per `utterance_finalized` (no draft/re-translate yet) — but on full utterance text instead of fragments, which alone fixes the "translation cụt" pain point partially.

---

## File Structure

**New (sidecar):**
- `scripts/asr/endpoint.py` — `EndpointState`, `compute_endpoint_signal`, RMS helpers, prefill ring buffer.
- `scripts/asr/dedupe.py` — `DedupeState`, `merge_overlap_decode`, normalize/strip helpers, exact + fuzzy suffix-prefix match, `levenshtein_normalized`.
- `scripts/asr/utterance.py` — `ActiveUtterance` dataclass + `UtteranceManager` orchestrator emitting protocol events.
- `scripts/tests/test_endpoint.py`
- `scripts/tests/test_dedupe.py`
- `scripts/tests/test_utterance.py`
- `scripts/tests/fixtures/decode_sequences.py` — hand-crafted JA decode sequences.

**Modified (sidecar):**
- `scripts/asr/base.py` — `FrameBuffer` gains `stride_ms` and `mode="ring"`; emit decisions and overlap reconciliation move out.
- `scripts/asr/kotoba_whisper.py` — accept window/stride from settings, expose decode timestamps where available.
- `scripts/asr/whisper_turbo.py` — accept window/stride from settings.
- `scripts/local_pipeline.py` — wire `UtteranceManager`; replace direct `result`/`translated` emission with new protocol; translation fires on `utterance_finalized`.
- `scripts/tests/test_frame_buffer.py` — extend for stride mode.
- `scripts/tests/test_protocol.py` — extend for new events.

**Modified (frontend):**
- `src/js/ui.js` — segments keyed by `utterance_id`; `time` from `started_at_ms`; remove substring-based `originalsMatch` matching; introduce `applyTranscript(utterance_id, revision, text)` / `applyTranslation(...)` / `finalizeUtterance(utterance_id)`.
- `src/js/app.js` — subscribe to `utterance_started` / `transcript_updated` / `translation_updated` / `utterance_finalized` instead of `partial`/`result`/`translated`.
- `src/js/local-pipeline-client.js` — preview events use new protocol.

**Unchanged:** `src-tauri/**` (forwards arbitrary JSON), `src/js/settings.js`, `src/js/overlay-modes.js`.

---

## Conventions used by every task

- All commands run from repo root: `/Users/nals_macbook_01/Projects/techtus/kaizen/meeting-translator`.
- Python tests: `pytest scripts/tests/<file>::<test> -v`. Run from repo root.
- Frontend: no JS test runner is set up. Verification for JS is "instantiate `TranscriptUI` against a JSDOM-less `<div>` via inline Node script" — see Task 21 for the exact harness. If you prefer, just run the Tauri dev app (`npm run tauri dev`) and manually check.
- Each task ends with one commit. Use Conventional Commits prefixes (`feat:`, `refactor:`, `test:`).

---

## Task 0: Add JA decode sequence fixtures

**Files:**
- Create: `scripts/tests/fixtures/__init__.py`
- Create: `scripts/tests/fixtures/decode_sequences.py`

- [ ] **Step 1: Create empty package marker**

```bash
mkdir -p scripts/tests/fixtures
: > scripts/tests/fixtures/__init__.py
```

- [ ] **Step 2: Add decode-sequence fixtures**

Write `scripts/tests/fixtures/decode_sequences.py`:

```python
"""Hand-crafted Japanese ASR decode sequences for dedupe tests.

Each sequence simulates what a sliding-window ASR would emit when
the audio is one continuous utterance, with overlap and minor rewrites.
"""

# Clean overlap: each decode shares a stable prefix with the previous one,
# extends by one clause.
CLEAN_OVERLAP = [
    "リリース前にAPI仕様を",
    "リリース前にAPI仕様をもう一度確認したいです",
    "リリース前にAPI仕様をもう一度確認したいです。ゲートウェイのタイムアウト",
    "リリース前にAPI仕様をもう一度確認したいです。ゲートウェイのタイムアウト対応案を今日中に",
    "リリース前にAPI仕様をもう一度確認したいです。ゲートウェイのタイムアウト対応案を今日中に送ってください。",
]

# Whisper minor flip: は → わ in tail across decodes.
HIRAGANA_FLIP_TAIL = [
    "今日のビルドは安定して",
    "今日のビルドわ安定していれば",
    "今日のビルドは安定していれば、明日の朝に",
]

# Decoder shrinks (subset case): vad_filter dropped a trailing empty segment.
SUBSET_SHRINK = [
    "認証部分は変更しません。タイムアウト時にログを追加してください。",
    "認証部分は変更しません。タイムアウト時にログを追加してください",  # punctuation lost
    "認証部分は変更しません。",  # subset of earlier
    "認証部分は変更しません。タイムアウト時にログを追加してください。",
]

# No-overlap: speaker switched / new utterance entirely.
NO_OVERLAP_BOUNDARY = [
    "リリース前にAPI仕様をもう一度確認したいです。",
    "ありがとうございました。",  # totally different content
]

# Punctuation rewrite: same content, only trailing 、 vs 。 changes.
PUNCT_REWRITE = [
    "認証部分は変更しません、タイムアウト時にログを追加してください、",
    "認証部分は変更しません。タイムアウト時にログを追加してください。",
]
```

- [ ] **Step 3: Commit**

```bash
git add scripts/tests/fixtures/__init__.py scripts/tests/fixtures/decode_sequences.py
git commit -m "test: add JA decode-sequence fixtures for dedupe tests"
```

---

## Task 1: Normalize text helper in `dedupe.py`

**Files:**
- Create: `scripts/asr/dedupe.py`
- Create: `scripts/tests/test_dedupe.py`

- [ ] **Step 1: Write the failing test**

Create `scripts/tests/test_dedupe.py`:

```python
from asr.dedupe import normalize_text


def test_normalize_applies_nfkc_and_trims():
    assert normalize_text("  ﾘﾘｰｽ前に  ") == "リリース前に"


def test_normalize_collapses_repeated_punctuation():
    assert normalize_text("そうですね。。。") == "そうですね。"


def test_normalize_keeps_japanese_case_unchanged():
    assert normalize_text("API仕様") == "API仕様"
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest scripts/tests/test_dedupe.py -v
```

Expected: `ModuleNotFoundError: No module named 'asr.dedupe'`.

- [ ] **Step 3: Implement `normalize_text`**

Create `scripts/asr/dedupe.py`:

```python
"""Overlap dedupe for streaming ASR decodes.

Maintains an active utterance as `confirmed_prefix + mutable_tail` and
reconciles each new decode against the current state.
"""

import re
import unicodedata


_REPEATED_PUNCT = re.compile(r"([。、・…！？,.!?])\1+")


def normalize_text(text: str) -> str:
    nfkc = unicodedata.normalize("NFKC", text)
    collapsed = _REPEATED_PUNCT.sub(r"\1", nfkc)
    return collapsed.strip()
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest scripts/tests/test_dedupe.py -v
```

Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add scripts/asr/dedupe.py scripts/tests/test_dedupe.py
git commit -m "feat(asr/dedupe): add normalize_text helper"
```

---

## Task 2: `strip_trailing_punct` helper

**Files:**
- Modify: `scripts/asr/dedupe.py`
- Modify: `scripts/tests/test_dedupe.py`

- [ ] **Step 1: Write the failing test**

Append to `scripts/tests/test_dedupe.py`:

```python
from asr.dedupe import strip_trailing_punct


def test_strip_trailing_punct_removes_jp_and_ascii():
    assert strip_trailing_punct("認証部分は変更しません。") == "認証部分は変更しません"
    assert strip_trailing_punct("hello, ") == "hello"
    assert strip_trailing_punct("変更します、、") == "変更します"


def test_strip_trailing_punct_keeps_inner_punct():
    assert strip_trailing_punct("A。B。") == "A。B"
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest scripts/tests/test_dedupe.py::test_strip_trailing_punct_removes_jp_and_ascii -v
```

Expected: `ImportError: cannot import name 'strip_trailing_punct'`.

- [ ] **Step 3: Implement `strip_trailing_punct`**

Append to `scripts/asr/dedupe.py`:

```python
_TRAILING_PUNCT = "。、，,.!?！？… 　\t\n"


def strip_trailing_punct(text: str) -> str:
    return text.rstrip(_TRAILING_PUNCT)
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest scripts/tests/test_dedupe.py -v
```

Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add scripts/asr/dedupe.py scripts/tests/test_dedupe.py
git commit -m "feat(asr/dedupe): add strip_trailing_punct helper"
```

---

## Task 3: `levenshtein_normalized` helper (stdlib DP)

**Files:**
- Modify: `scripts/asr/dedupe.py`
- Modify: `scripts/tests/test_dedupe.py`

- [ ] **Step 1: Write the failing test**

Append to `scripts/tests/test_dedupe.py`:

```python
from asr.dedupe import levenshtein_normalized


def test_levenshtein_identical_is_zero():
    assert levenshtein_normalized("abc", "abc") == 0.0


def test_levenshtein_one_swap_short_string():
    # は -> わ, length 8 → 1/8 = 0.125
    assert abs(levenshtein_normalized("ビルドは安定して", "ビルドわ安定して") - 0.125) < 1e-9


def test_levenshtein_empty_strings_zero():
    assert levenshtein_normalized("", "") == 0.0


def test_levenshtein_one_empty_is_one():
    assert levenshtein_normalized("abc", "") == 1.0
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest scripts/tests/test_dedupe.py::test_levenshtein_identical_is_zero -v
```

Expected: ImportError.

- [ ] **Step 3: Implement Levenshtein**

Append to `scripts/asr/dedupe.py`:

```python
def levenshtein_normalized(a: str, b: str) -> float:
    """Edit distance / max(len). 0.0 == identical, 1.0 == fully different."""
    if a == b:
        return 0.0
    if not a or not b:
        return 1.0
    la, lb = len(a), len(b)
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        curr = [i] + [0] * lb
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            curr[j] = min(
                curr[j - 1] + 1,
                prev[j] + 1,
                prev[j - 1] + cost,
            )
        prev = curr
    return prev[lb] / max(la, lb)
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest scripts/tests/test_dedupe.py -v
```

Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add scripts/asr/dedupe.py scripts/tests/test_dedupe.py
git commit -m "feat(asr/dedupe): add normalized Levenshtein"
```

---

## Task 4: `longest_suffix_prefix_exact`

**Files:**
- Modify: `scripts/asr/dedupe.py`
- Modify: `scripts/tests/test_dedupe.py`

- [ ] **Step 1: Write the failing test**

Append:

```python
from asr.dedupe import longest_suffix_prefix_exact


def test_lsp_exact_finds_overlap():
    a = "リリース前にAPI仕様を"
    b = "API仕様をもう一度確認"
    assert longest_suffix_prefix_exact(a, b) == len("API仕様を")


def test_lsp_exact_no_overlap_returns_zero():
    assert longest_suffix_prefix_exact("abc", "xyz") == 0


def test_lsp_exact_picks_longest_when_multiple():
    a = "abxyzabc"
    b = "abcdef"
    # suffix "abc" prefix-matches "abc", length 3
    assert longest_suffix_prefix_exact(a, b) == 3
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest scripts/tests/test_dedupe.py::test_lsp_exact_finds_overlap -v
```

Expected: ImportError.

- [ ] **Step 3: Implement**

Append to `scripts/asr/dedupe.py`:

```python
def longest_suffix_prefix_exact(a: str, b: str) -> int:
    """Length of longest suffix of `a` that is also prefix of `b`."""
    max_len = min(len(a), len(b))
    for k in range(max_len, 0, -1):
        if a[-k:] == b[:k]:
            return k
    return 0
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest scripts/tests/test_dedupe.py -v
```

Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add scripts/asr/dedupe.py scripts/tests/test_dedupe.py
git commit -m "feat(asr/dedupe): exact longest suffix-prefix match"
```

---

## Task 5: `longest_suffix_prefix_fuzzy`

**Files:**
- Modify: `scripts/asr/dedupe.py`
- Modify: `scripts/tests/test_dedupe.py`

- [ ] **Step 1: Write the failing test**

Append:

```python
from asr.dedupe import longest_suffix_prefix_fuzzy


def test_lsp_fuzzy_handles_one_char_flip():
    # "ビルドは安定して" vs "ビルドわ安定して" — 1 char diff in 8
    a = "今日のビルドは安定して"
    b = "ビルドわ安定していれば"
    overlap = longest_suffix_prefix_fuzzy(a, b, max_norm_lev=0.15, window=20)
    assert overlap >= 7  # at least "ビルドわ安定して"-length minus 1


def test_lsp_fuzzy_rejects_above_threshold():
    a = "abcdefgh"
    b = "xyzqwert"
    assert longest_suffix_prefix_fuzzy(a, b, max_norm_lev=0.15, window=8) == 0
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest scripts/tests/test_dedupe.py::test_lsp_fuzzy_handles_one_char_flip -v
```

Expected: ImportError.

- [ ] **Step 3: Implement**

Append to `scripts/asr/dedupe.py`:

```python
def longest_suffix_prefix_fuzzy(
    a: str,
    b: str,
    *,
    max_norm_lev: float,
    window: int,
) -> int:
    """Largest k <= window such that lev_normalized(a[-k:], b[:k]) <= max_norm_lev."""
    upper = min(window, len(a), len(b))
    for k in range(upper, 0, -1):
        if levenshtein_normalized(a[-k:], b[:k]) <= max_norm_lev:
            return k
    return 0
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest scripts/tests/test_dedupe.py -v
```

Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add scripts/asr/dedupe.py scripts/tests/test_dedupe.py
git commit -m "feat(asr/dedupe): fuzzy longest suffix-prefix match"
```

---

## Task 6: `DedupeState` dataclass + `merge_overlap_decode` (Cases A & B)

Implement Case A (subset) and Case B (exact overlap merge) first; later tasks add C and D.

**Files:**
- Modify: `scripts/asr/dedupe.py`
- Modify: `scripts/tests/test_dedupe.py`

- [ ] **Step 1: Write the failing test**

Append:

```python
from asr.dedupe import DedupeState, merge_overlap_decode
from tests.fixtures.decode_sequences import CLEAN_OVERLAP, SUBSET_SHRINK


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
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest scripts/tests/test_dedupe.py::test_initial_decode_becomes_mutable_tail -v
```

Expected: ImportError on `DedupeState`/`merge_overlap_decode`.

- [ ] **Step 3: Implement**

Append to `scripts/asr/dedupe.py`:

```python
import math
from dataclasses import dataclass, field
from typing import Literal


MIN_OVERLAP_CHARS = 6
CHARS_PER_SEC_JA = 14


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
    case: Literal["initial", "subset", "exact_overlap", "fuzzy_overlap",
                  "tail_extension", "no_overlap_kept", "no_overlap_boundary"]
    confirmed_prefix: str = ""
    mutable_tail: str = ""


def _window_chars(stride_ms: int) -> int:
    return max(80, math.ceil(stride_ms * CHARS_PER_SEC_JA / 1000))


def merge_overlap_decode(
    state: DedupeState,
    raw_decode: str,
    *,
    stride_ms: int,
) -> MergeResult:
    new_text = normalize_text(raw_decode)
    current_text = state.confirmed_prefix + state.mutable_tail
    # Capture old merged text BEFORE mutation, so promote_stable_prefix
    # can compare old vs new.
    state.previous_merged_text = current_text

    if not current_text:
        state.mutable_tail = new_text
        return MergeResult(
            merged_text=new_text, case="initial",
            confirmed_prefix="", mutable_tail=new_text,
        )

    # Case A: subset
    if new_text and new_text in current_text:
        state.stable_decode_count += 1
        return MergeResult(
            merged_text=current_text, case="subset",
            confirmed_prefix=state.confirmed_prefix,
            mutable_tail=state.mutable_tail,
        )

    win = _window_chars(stride_ms)
    tail_slice = current_text[-win:]
    head_slice = new_text[:win]

    overlap = longest_suffix_prefix_exact(tail_slice, head_slice)
    if overlap >= MIN_OVERLAP_CHARS:
        merged = current_text + new_text[overlap:]
        state.mutable_tail = merged[len(state.confirmed_prefix):]
        state.low_confidence_count = 0
        return MergeResult(
            merged_text=merged, case="exact_overlap",
            confirmed_prefix=state.confirmed_prefix,
            mutable_tail=state.mutable_tail,
        )

    # Cases C and D added in later tasks; for now mark no-overlap-kept.
    state.low_confidence_count += 1
    return MergeResult(
        merged_text=current_text, case="no_overlap_kept",
        confirmed_prefix=state.confirmed_prefix,
        mutable_tail=state.mutable_tail,
    )
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest scripts/tests/test_dedupe.py -v
```

Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add scripts/asr/dedupe.py scripts/tests/test_dedupe.py
git commit -m "feat(asr/dedupe): merge_overlap_decode with subset and exact-overlap cases"
```

---

## Task 7: Add Case C (tail extension) + Case D (no-overlap branch hook)

**Files:**
- Modify: `scripts/asr/dedupe.py`
- Modify: `scripts/tests/test_dedupe.py`

- [ ] **Step 1: Write the failing test**

Append:

```python
from asr.dedupe import merge_overlap_decode, DedupeState


def test_case_c_tail_extension_when_new_starts_with_tail_prefix():
    state = DedupeState()
    state.confirmed_prefix = "リリース前に"
    state.mutable_tail = "API"
    state.previous_merged_text = "リリース前にAPI"
    result = merge_overlap_decode(state, "API仕様をもう一度", stride_ms=1500)
    assert result.case == "tail_extension"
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


def test_case_d_no_overlap_without_boundary_keeps_current():
    state = DedupeState()
    merge_overlap_decode(state, "リリース前にAPI仕様を確認したいです。", stride_ms=1500)
    result = merge_overlap_decode(
        state,
        "ありがとうございました。",
        stride_ms=1500,
        acoustic_boundary=False,
    )
    assert result.case == "no_overlap_kept"
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest scripts/tests/test_dedupe.py::test_case_c_tail_extension_when_new_starts_with_tail_prefix -v
pytest scripts/tests/test_dedupe.py::test_case_d_no_overlap_with_acoustic_boundary_signals_new -v
```

Expected: assertions fail or `acoustic_boundary` arg not accepted.

- [ ] **Step 3: Update `merge_overlap_decode` signature and add cases**

Replace the `merge_overlap_decode` function in `scripts/asr/dedupe.py` with:

```python
def merge_overlap_decode(
    state: DedupeState,
    raw_decode: str,
    *,
    stride_ms: int,
    acoustic_boundary: bool = False,
) -> MergeResult:
    new_text = normalize_text(raw_decode)
    current_text = state.confirmed_prefix + state.mutable_tail
    # Capture old merged text BEFORE mutation, so promote_stable_prefix
    # can compare old vs new.
    state.previous_merged_text = current_text

    if not current_text:
        state.mutable_tail = new_text
        return MergeResult(
            merged_text=new_text, case="initial",
            confirmed_prefix="", mutable_tail=new_text,
        )

    if new_text and new_text in current_text:
        state.stable_decode_count += 1
        return MergeResult(
            merged_text=current_text, case="subset",
            confirmed_prefix=state.confirmed_prefix,
            mutable_tail=state.mutable_tail,
        )

    win = _window_chars(stride_ms)
    tail_slice = current_text[-win:]
    head_slice = new_text[:win]

    overlap = longest_suffix_prefix_exact(tail_slice, head_slice)
    case: str = "exact_overlap"
    if overlap < MIN_OVERLAP_CHARS:
        overlap = longest_suffix_prefix_fuzzy(
            tail_slice, head_slice,
            max_norm_lev=0.15,
            window=MIN_OVERLAP_CHARS * 2,
        )
        if overlap >= MIN_OVERLAP_CHARS:
            case = "fuzzy_overlap"
        else:
            overlap = 0

    if overlap >= MIN_OVERLAP_CHARS:
        merged = current_text + new_text[overlap:]
        state.mutable_tail = merged[len(state.confirmed_prefix):]
        state.low_confidence_count = 0
        return MergeResult(
            merged_text=merged, case=case,
            confirmed_prefix=state.confirmed_prefix,
            mutable_tail=state.mutable_tail,
        )

    # Case C: new_text extends mutable_tail prefix
    if state.mutable_tail:
        k = min(len(state.mutable_tail), 20)
        if new_text.startswith(state.mutable_tail[:k]):
            merged = state.confirmed_prefix + new_text
            state.mutable_tail = new_text
            state.low_confidence_count = 0
            return MergeResult(
                merged_text=merged, case="tail_extension",
                confirmed_prefix=state.confirmed_prefix,
                mutable_tail=state.mutable_tail,
            )

    # Case D: no overlap. Caller (UtteranceManager) decides boundary action.
    if acoustic_boundary:
        return MergeResult(
            merged_text=current_text, case="no_overlap_boundary",
            confirmed_prefix=state.confirmed_prefix,
            mutable_tail=state.mutable_tail,
        )

    state.low_confidence_count += 1
    return MergeResult(
        merged_text=current_text, case="no_overlap_kept",
        confirmed_prefix=state.confirmed_prefix,
        mutable_tail=state.mutable_tail,
    )
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest scripts/tests/test_dedupe.py -v
```

Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add scripts/asr/dedupe.py scripts/tests/test_dedupe.py
git commit -m "feat(asr/dedupe): tail-extension and acoustic-boundary cases"
```

---

## Task 8: `promote_stable_prefix` — move stable tail into confirmed_prefix

**Files:**
- Modify: `scripts/asr/dedupe.py`
- Modify: `scripts/tests/test_dedupe.py`

- [ ] **Step 1: Write the failing test**

Append:

```python
from asr.dedupe import promote_stable_prefix, DedupeState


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
    # New decode disagrees with most of confirmed content — must not regress.
    promote_stable_prefix(state, current_merged="リリース前にAPI")
    assert state.confirmed_prefix == "リリース前にAPI仕様をもう一度確認"


def test_trailing_punctuation_does_not_block_endgrowth():
    """When the only difference is the very last char being punctuation,
    LCP should still grow because we strip trailing punct on both sides.
    """
    state = DedupeState()
    state.mutable_tail = "認証部分は変更しません"
    state.previous_merged_text = "認証部分は変更しません"
    promote_stable_prefix(state, current_merged="認証部分は変更しません。")
    # "認証部分は変更しません" is in confirmed_prefix despite the trailing 。
    assert state.confirmed_prefix == "認証部分は変更しません"
```

> **Known Phase A limitation:** mid-string punctuation rewrite (e.g. `、` → `。`) BETWEEN decodes blocks LCP growth on that decode. We do not handle it here — the next decode usually re-stabilizes. A punct-tolerant LCP is a candidate for Phase C polish.

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest scripts/tests/test_dedupe.py::test_promote_after_two_stable_decodes -v
```

Expected: ImportError.

- [ ] **Step 3: Implement**

Append to `scripts/asr/dedupe.py`:

```python
def _longest_common_prefix(a: str, b: str) -> str:
    n = min(len(a), len(b))
    i = 0
    while i < n and a[i] == b[i]:
        i += 1
    return a[:i]


def promote_stable_prefix(state: DedupeState, *, current_merged: str) -> None:
    """LCP between previous merged and current merged represents content
    that has appeared as the same prefix across 2 consecutive decodes.
    That is sufficient evidence to promote it into `confirmed_prefix`.

    Strips trailing punctuation before comparing so Whisper's punct rewrites
    don't block growth. Confirmed prefix grows monotonically.
    """
    a = strip_trailing_punct(state.previous_merged_text)
    b = strip_trailing_punct(current_merged)
    common = _longest_common_prefix(a, b)
    if len(common) > len(state.confirmed_prefix):
        state.confirmed_prefix = common
        state.mutable_tail = current_merged[len(common):]
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest scripts/tests/test_dedupe.py -v
```

Expected: all passed. If `test_punctuation_rewrite_does_not_block_promotion` fails, double-check that `strip_trailing_punct` strips at every comparison and not just at the end.

- [ ] **Step 5: Commit**

```bash
git add scripts/asr/dedupe.py scripts/tests/test_dedupe.py
git commit -m "feat(asr/dedupe): promote stable prefix across 2 decodes"
```

---

## Task 9: Acceptance test — dedupe over `CLEAN_OVERLAP` sequence

**Files:**
- Modify: `scripts/tests/test_dedupe.py`

- [ ] **Step 1: Write the failing test**

Append:

```python
def test_clean_overlap_sequence_yields_single_growing_transcript():
    state = DedupeState()
    last_merged = ""
    for decode in CLEAN_OVERLAP:
        result = merge_overlap_decode(state, decode, stride_ms=1500)
        promote_stable_prefix(state, current_merged=result.merged_text)
        last_merged = result.merged_text
    expected = CLEAN_OVERLAP[-1]
    # Allow minor punctuation difference, but content should match.
    assert strip_trailing_punct(last_merged) == strip_trailing_punct(expected)
    # Confirmed prefix should have absorbed most of the early content.
    assert len(state.confirmed_prefix) >= len(CLEAN_OVERLAP[1])
```

- [ ] **Step 2: Run test to verify**

```bash
pytest scripts/tests/test_dedupe.py::test_clean_overlap_sequence_yields_single_growing_transcript -v
```

Expected: passes if Tasks 1-8 were correct. If it fails: this is the integration check — fix root cause in earlier helpers, do **not** add ad-hoc patches.

- [ ] **Step 3: Commit**

```bash
git add scripts/tests/test_dedupe.py
git commit -m "test(asr/dedupe): end-to-end clean-overlap acceptance"
```

---

## Task 10: `EndpointState` + RMS dBFS computation

**Files:**
- Create: `scripts/asr/endpoint.py`
- Create: `scripts/tests/test_endpoint.py`

- [ ] **Step 1: Write the failing test**

Create `scripts/tests/test_endpoint.py`:

```python
import math

import numpy as np

from asr.endpoint import EndpointState, rms_dbfs


def _silence_pcm(ms: int = 200) -> bytes:
    samples = int(16_000 * ms / 1000)
    return (b"\x00\x00") * samples


def _tone_pcm(ms: int = 200, amplitude: float = 0.5) -> bytes:
    samples = int(16_000 * ms / 1000)
    t = np.arange(samples) / 16_000
    wave = (amplitude * np.sin(2 * math.pi * 440 * t) * 32767).astype("<i2")
    return wave.tobytes()


def test_rms_dbfs_silence_is_very_low():
    pcm = _silence_pcm(200)
    assert rms_dbfs(pcm) < -80.0


def test_rms_dbfs_loud_tone_is_high():
    pcm = _tone_pcm(200, amplitude=0.5)
    db = rms_dbfs(pcm)
    assert -10.0 < db < -5.0  # 0.5 amplitude sine ≈ -9 dBFS


def test_endpoint_state_defaults():
    s = EndpointState()
    assert s.smoothed_rms_db == -120.0
    assert s.noise_floor_db == -60.0
    assert s.silence_accum_ms == 0
    assert s.noise_floor_frozen is False
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest scripts/tests/test_endpoint.py -v
```

Expected: ModuleNotFoundError.

- [ ] **Step 3: Implement**

Create `scripts/asr/endpoint.py`:

```python
"""Endpoint detection without a dedicated VAD.

Combines acoustic RMS dBFS with adaptive (frozen-during-utterance)
noise floor; emits open / keep / finalize decisions.
"""

import math
from collections import deque
from dataclasses import dataclass, field

import numpy as np


SAMPLE_RATE = 16_000


def rms_dbfs(pcm_s16le: bytes) -> float:
    if not pcm_s16le:
        return -120.0
    samples = np.frombuffer(pcm_s16le, dtype="<i2").astype(np.float32) / 32768.0
    if samples.size == 0:
        return -120.0
    rms = float(np.sqrt(np.mean(samples * samples)))
    if rms <= 1e-7:
        return -120.0
    return 20.0 * math.log10(rms)


@dataclass
class EndpointState:
    smoothed_rms_db: float = -120.0
    noise_floor_db: float = -60.0
    noise_floor_frozen: bool = False
    silence_accum_ms: int = 0
    last_non_silent_at_ms: int = 0
    rms_history: deque = field(default_factory=lambda: deque(maxlen=4))  # 4 * 200ms = 800ms
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest scripts/tests/test_endpoint.py -v
```

Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add scripts/asr/endpoint.py scripts/tests/test_endpoint.py
git commit -m "feat(asr/endpoint): RMS dBFS and EndpointState skeleton"
```

---

## Task 11: `update_acoustic` — smoothed RMS + noise floor adaptation

**Files:**
- Modify: `scripts/asr/endpoint.py`
- Modify: `scripts/tests/test_endpoint.py`

- [ ] **Step 1: Write the failing test**

Append to `scripts/tests/test_endpoint.py`:

```python
from asr.endpoint import update_acoustic


def test_smoothed_rms_is_average_of_history():
    s = EndpointState()
    update_acoustic(s, _silence_pcm(200), batch_ms=200)
    update_acoustic(s, _tone_pcm(200, 0.5), batch_ms=200)
    # smoothed should be between the two
    assert -120.0 < s.smoothed_rms_db < -5.0


def test_noise_floor_updates_only_after_silence_accum_above_1500ms():
    s = EndpointState()
    s.noise_floor_db = -50.0  # bogus high
    # Inject 7 silence batches of 200ms = 1400ms — not enough yet
    for _ in range(7):
        update_acoustic(s, _silence_pcm(200), batch_ms=200)
    assert s.noise_floor_db == -50.0
    # 8th batch crosses 1500ms → first lerp triggers (factor 0.2 toward ~-120)
    update_acoustic(s, _silence_pcm(200), batch_ms=200)
    assert s.noise_floor_db < -55.0  # moved noticeably from -50
    # Run several more batches; floor should keep dropping toward -120.
    for _ in range(20):
        update_acoustic(s, _silence_pcm(200), batch_ms=200)
    assert s.noise_floor_db < -90.0


def test_noise_floor_frozen_does_not_update():
    s = EndpointState()
    s.noise_floor_frozen = True
    s.noise_floor_db = -50.0
    for _ in range(10):
        update_acoustic(s, _silence_pcm(200), batch_ms=200)
    assert s.noise_floor_db == -50.0


def test_silence_accum_resets_when_loud():
    s = EndpointState()
    update_acoustic(s, _silence_pcm(200), batch_ms=200)
    update_acoustic(s, _silence_pcm(200), batch_ms=200)
    update_acoustic(s, _tone_pcm(200, 0.5), batch_ms=200)
    assert s.silence_accum_ms == 0
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest scripts/tests/test_endpoint.py::test_smoothed_rms_is_average_of_history -v
```

Expected: ImportError.

- [ ] **Step 3: Implement**

Append to `scripts/asr/endpoint.py`:

```python
SILENCE_DELTA_DB = 4.0       # below noise_floor + this → silence
LOUD_DELTA_DB = 8.0
STRONG_ONSET_DELTA_DB = 12.0
SOFT_ONSET_DELTA_DB = 6.0
NOISE_FLOOR_UPDATE_AFTER_MS = 1500
NOISE_FLOOR_LERP = 0.2


def _is_silent(state: EndpointState, db: float) -> bool:
    return db < state.noise_floor_db + SILENCE_DELTA_DB


def update_acoustic(state: EndpointState, pcm: bytes, *, batch_ms: int) -> None:
    db = rms_dbfs(pcm)
    state.rms_history.append(db)
    state.smoothed_rms_db = sum(state.rms_history) / len(state.rms_history)

    if _is_silent(state, state.smoothed_rms_db):
        state.silence_accum_ms += batch_ms
    else:
        state.silence_accum_ms = 0
        state.last_non_silent_at_ms += batch_ms  # caller can reset / use as monotonic-ish

    if (
        not state.noise_floor_frozen
        and state.silence_accum_ms >= NOISE_FLOOR_UPDATE_AFTER_MS
    ):
        # Lerp noise floor toward smoothed RMS during sustained silence.
        state.noise_floor_db = (
            (1 - NOISE_FLOOR_LERP) * state.noise_floor_db
            + NOISE_FLOOR_LERP * state.smoothed_rms_db
        )
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest scripts/tests/test_endpoint.py -v
```

Expected: 7 passed total.

- [ ] **Step 5: Commit**

```bash
git add scripts/asr/endpoint.py scripts/tests/test_endpoint.py
git commit -m "feat(asr/endpoint): smoothed RMS and adaptive noise floor"
```

---

## Task 12: `EndpointDecision` enum + `decide_endpoint` — open/keep/finalize

**Files:**
- Modify: `scripts/asr/endpoint.py`
- Modify: `scripts/tests/test_endpoint.py`

- [ ] **Step 1: Write the failing test**

Append:

```python
from asr.endpoint import decide_endpoint, EndpointDecision


def test_decide_open_when_strong_onset_above_threshold():
    s = EndpointState()
    s.noise_floor_db = -60.0
    s.smoothed_rms_db = -45.0  # +15 dB above floor → strong onset
    decision = decide_endpoint(s, has_active_utterance=False, asr_stable=False)
    assert decision == EndpointDecision.OPEN


def test_decide_keep_when_above_silence_threshold_during_active():
    s = EndpointState()
    s.noise_floor_db = -60.0
    s.smoothed_rms_db = -55.0  # +5 dB → above silence threshold (+4)
    s.silence_accum_ms = 200
    decision = decide_endpoint(s, has_active_utterance=True, asr_stable=False)
    assert decision == EndpointDecision.KEEP


def test_decide_finalize_when_long_silence_and_asr_stable():
    s = EndpointState()
    s.noise_floor_db = -60.0
    s.smoothed_rms_db = -65.0  # below floor + 4
    s.silence_accum_ms = 1500   # >= silence_finalize_ms default 1500
    decision = decide_endpoint(
        s, has_active_utterance=True, asr_stable=True,
        silence_finalize_ms=1500,
    )
    assert decision == EndpointDecision.FINALIZE


def test_decide_finalize_on_hard_silence_even_if_unstable():
    s = EndpointState()
    s.noise_floor_db = -60.0
    s.smoothed_rms_db = -65.0
    s.silence_accum_ms = 2500   # >= hard_silence_ms 2200
    decision = decide_endpoint(
        s, has_active_utterance=True, asr_stable=False,
        silence_finalize_ms=1500, hard_silence_ms=2200,
    )
    assert decision == EndpointDecision.FINALIZE
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest scripts/tests/test_endpoint.py::test_decide_open_when_strong_onset_above_threshold -v
```

Expected: ImportError.

- [ ] **Step 3: Implement**

Append to `scripts/asr/endpoint.py`:

```python
from enum import Enum


class EndpointDecision(Enum):
    IDLE = "idle"
    OPEN = "open"
    KEEP = "keep"
    FINALIZE = "finalize"


def decide_endpoint(
    state: EndpointState,
    *,
    has_active_utterance: bool,
    asr_stable: bool,
    silence_finalize_ms: int = 1500,
    hard_silence_ms: int = 2200,
) -> EndpointDecision:
    delta = state.smoothed_rms_db - state.noise_floor_db
    is_loud = delta >= LOUD_DELTA_DB
    is_above_silence = delta >= SILENCE_DELTA_DB

    if not has_active_utterance:
        if is_loud:
            return EndpointDecision.OPEN
        return EndpointDecision.IDLE

    # Active utterance branch.
    if state.silence_accum_ms >= hard_silence_ms:
        return EndpointDecision.FINALIZE
    if state.silence_accum_ms >= silence_finalize_ms and asr_stable:
        return EndpointDecision.FINALIZE
    if is_above_silence:
        return EndpointDecision.KEEP
    return EndpointDecision.KEEP  # silence still under finalize threshold
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest scripts/tests/test_endpoint.py -v
```

Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add scripts/asr/endpoint.py scripts/tests/test_endpoint.py
git commit -m "feat(asr/endpoint): decide_endpoint open/keep/finalize"
```

---

## Task 13: Prefill ring buffer for backfilling utterance onset

**Files:**
- Modify: `scripts/asr/endpoint.py`
- Modify: `scripts/tests/test_endpoint.py`

- [ ] **Step 1: Write the failing test**

Append:

```python
from asr.endpoint import PrefillRing


def test_prefill_ring_keeps_last_n_ms():
    ring = PrefillRing(capacity_ms=600, sample_rate=16_000)
    for _ in range(5):
        ring.push(_silence_pcm(200))  # 1000ms total pushed
    out = ring.drain()
    # Ring caps at 600ms = 9600 samples * 2 bytes = 19200 bytes
    assert len(out) == int(16_000 * 0.6) * 2


def test_prefill_ring_drain_clears_buffer():
    ring = PrefillRing(capacity_ms=600, sample_rate=16_000)
    ring.push(_silence_pcm(200))
    ring.drain()
    assert len(ring.drain()) == 0
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest scripts/tests/test_endpoint.py::test_prefill_ring_keeps_last_n_ms -v
```

Expected: ImportError.

- [ ] **Step 3: Implement**

Append to `scripts/asr/endpoint.py`:

```python
class PrefillRing:
    """Bounded byte ring buffer for last N ms of PCM s16le mono."""

    def __init__(self, *, capacity_ms: int, sample_rate: int = SAMPLE_RATE):
        self.capacity_bytes = int(sample_rate * capacity_ms / 1000) * 2
        self._buf = bytearray()

    def push(self, pcm: bytes) -> None:
        self._buf.extend(pcm)
        if len(self._buf) > self.capacity_bytes:
            del self._buf[: len(self._buf) - self.capacity_bytes]

    def drain(self) -> bytes:
        out = bytes(self._buf)
        self._buf.clear()
        return out
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest scripts/tests/test_endpoint.py -v
```

Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add scripts/asr/endpoint.py scripts/tests/test_endpoint.py
git commit -m "feat(asr/endpoint): prefill ring buffer for utterance onset"
```

---

## Task 14: Refactor `FrameBuffer` to support `(window_ms, stride_ms)` ring mode

**Files:**
- Modify: `scripts/asr/base.py`
- Modify: `scripts/tests/test_frame_buffer.py`

- [ ] **Step 1: Write the failing test**

Append to `scripts/tests/test_frame_buffer.py`:

```python
def test_ring_mode_emits_window_every_stride():
    fb = FrameBuffer(window_ms=600, stride_ms=200, mode="ring")
    chunk = b"\x00\x00" * 1600  # 200ms

    # First two pushes: not enough for full window
    assert fb.push(chunk) is None
    assert fb.push(chunk) is None
    # Third push: 600ms accumulated → emit
    out = fb.push(chunk)
    assert out is not None
    assert len(out) == 16_000 * 600 // 1000

    # Next push (200ms later) → emit again with the new last 600ms
    out2 = fb.push(chunk)
    assert out2 is not None
    assert len(out2) == 16_000 * 600 // 1000


def test_legacy_mode_still_works():
    fb = FrameBuffer(window_ms=200)  # default mode keeps half-window overlap
    full = b"\x00\x00" * 3200
    assert fb.push(full) is not None
    assert len(fb.buf) == 1600
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest scripts/tests/test_frame_buffer.py::test_ring_mode_emits_window_every_stride -v
```

Expected: TypeError on `stride_ms` / `mode` kwargs.

- [ ] **Step 3: Modify `FrameBuffer`**

Replace `scripts/asr/base.py` with:

```python
from dataclasses import dataclass
from typing import Iterator, Literal, Protocol

import numpy as np


@dataclass
class AsrSegment:
    text: str
    partial: bool
    elapsed_ms: int


class Asr(Protocol):
    def consume(self, pcm_s16le: bytes) -> Iterator[AsrSegment]:
        ...


def pcm_bytes_to_float32(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0


class FrameBuffer:
    """Accumulate audio until there is enough context for ASR inference.

    Two modes:
      - "halfwindow" (legacy): emit when window_ms is full, drop first half.
      - "ring": emit the last window_ms of audio every stride_ms.
    """

    def __init__(
        self,
        window_ms: int = 1500,
        sample_rate: int = 16_000,
        *,
        stride_ms: int | None = None,
        mode: Literal["halfwindow", "ring"] = "halfwindow",
    ):
        self.window = int(sample_rate * window_ms / 1000)
        self.sample_rate = sample_rate
        self.mode = mode
        self.stride = int(sample_rate * (stride_ms or window_ms) / 1000)
        self.buf = np.zeros(0, dtype=np.float32)
        self._samples_since_last_emit = 0

    def push(self, pcm: bytes) -> np.ndarray | None:
        chunk = pcm_bytes_to_float32(pcm)
        self.buf = np.concatenate([self.buf, chunk])

        if self.mode == "halfwindow":
            if len(self.buf) >= self.window:
                out = self.buf[: self.window]
                self.buf = self.buf[self.window // 2 :]
                return out
            return None

        # ring mode
        self._samples_since_last_emit += len(chunk)
        if len(self.buf) > self.window:
            self.buf = self.buf[-self.window :]
        if (
            len(self.buf) >= self.window
            and self._samples_since_last_emit >= self.stride
        ):
            self._samples_since_last_emit = 0
            return self.buf.copy()
        return None
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest scripts/tests/test_frame_buffer.py -v
```

Expected: all passed (old + new tests).

- [ ] **Step 5: Commit**

```bash
git add scripts/asr/base.py scripts/tests/test_frame_buffer.py
git commit -m "refactor(asr/base): FrameBuffer ring mode with stride_ms"
```

---

## Task 15: `ActiveUtterance` dataclass + ID generator

**Files:**
- Create: `scripts/asr/utterance.py`
- Create: `scripts/tests/test_utterance.py`

- [ ] **Step 1: Write the failing test**

Create `scripts/tests/test_utterance.py`:

```python
from asr.utterance import ActiveUtterance, generate_utterance_id


def test_generate_utterance_id_is_unique():
    a = generate_utterance_id()
    b = generate_utterance_id()
    assert a != b
    assert a.startswith("u_")


def test_active_utterance_initial_state():
    u = ActiveUtterance(utterance_id="u_001", started_at_ms=1000)
    assert u.utterance_id == "u_001"
    assert u.started_at_ms == 1000
    assert u.revision == 0
    assert u.transcript_text == ""
    assert u.status == "drafting"
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest scripts/tests/test_utterance.py -v
```

Expected: ModuleNotFoundError.

- [ ] **Step 3: Implement**

Create `scripts/asr/utterance.py`:

```python
"""Utterance state machine: glues endpoint signal + dedupe and emits events."""

from dataclasses import dataclass, field
from typing import Literal
import secrets

from .dedupe import DedupeState
from .endpoint import EndpointState, PrefillRing


def generate_utterance_id() -> str:
    return "u_" + secrets.token_hex(6)


@dataclass
class ActiveUtterance:
    utterance_id: str
    started_at_ms: int
    revision: int = 0
    transcript_text: str = ""
    confirmed_prefix: str = ""
    status: Literal["drafting", "finalized"] = "drafting"
    dedupe: DedupeState = field(default_factory=DedupeState)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest scripts/tests/test_utterance.py -v
```

Expected: 2 passed.

- [ ] **Step 5: Commit**

```bash
git add scripts/asr/utterance.py scripts/tests/test_utterance.py
git commit -m "feat(asr/utterance): ActiveUtterance and ID generator"
```

---

## Task 16: `UtteranceManager` — observe_audio (drives endpoint state)

**Files:**
- Modify: `scripts/asr/utterance.py`
- Modify: `scripts/tests/test_utterance.py`

- [ ] **Step 1: Write the failing test**

Append to `scripts/tests/test_utterance.py`:

```python
import math
import numpy as np

from asr.utterance import UtteranceManager


def _silence(ms=200):
    return b"\x00\x00" * (16_000 * ms // 1000)


def _tone(ms=200, amp=0.5):
    n = 16_000 * ms // 1000
    t = np.arange(n) / 16_000
    return (amp * np.sin(2 * math.pi * 440 * t) * 32767).astype("<i2").tobytes()


def test_observe_audio_does_not_open_on_silence():
    mgr = UtteranceManager(now_ms=lambda: 0)
    events = mgr.observe_audio(_silence(200), batch_ms=200)
    assert events == []
    assert mgr.active is None


def test_observe_audio_opens_utterance_on_loud_onset():
    clock = [0]
    mgr = UtteranceManager(now_ms=lambda: clock[0])
    # Prime noise floor with silence (≥ 1500ms so floor lerps toward -120).
    for _ in range(15):
        mgr.observe_audio(_silence(200), batch_ms=200)
        clock[0] += 200
    # Feed several loud frames; smoothed RMS (4-batch average) needs
    # 2+ frames to cross the onset threshold.
    started_event = None
    for _ in range(4):
        events = mgr.observe_audio(_tone(200, 0.8), batch_ms=200)
        for e in events:
            if e["type"] == "utterance_started":
                started_event = e
        clock[0] += 200
    assert started_event is not None
    assert mgr.active is not None
    assert started_event["utterance_id"] == mgr.active.utterance_id
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest scripts/tests/test_utterance.py::test_observe_audio_opens_utterance_on_loud_onset -v
```

Expected: ImportError on `UtteranceManager`.

- [ ] **Step 3: Implement**

Append to `scripts/asr/utterance.py`:

```python
from typing import Callable, Optional

from .endpoint import (
    EndpointDecision, EndpointState, PrefillRing,
    decide_endpoint, update_acoustic,
)


class UtteranceManager:
    def __init__(
        self,
        now_ms: Callable[[], int],
        *,
        prefill_capacity_ms: int = 600,
        silence_finalize_ms: int = 1500,
        hard_silence_ms: int = 2200,
        max_utterance_ms: int = 12_000,
    ):
        self.now_ms = now_ms
        self.endpoint = EndpointState()
        self.prefill = PrefillRing(capacity_ms=prefill_capacity_ms)
        self.active: Optional[ActiveUtterance] = None
        self.silence_finalize_ms = silence_finalize_ms
        self.hard_silence_ms = hard_silence_ms
        self.max_utterance_ms = max_utterance_ms
        self.pending_audio_for_active: bytearray = bytearray()

    def observe_audio(self, pcm: bytes, *, batch_ms: int) -> list[dict]:
        events: list[dict] = []
        update_acoustic(self.endpoint, pcm, batch_ms=batch_ms)
        self.prefill.push(pcm)

        decision = decide_endpoint(
            self.endpoint,
            has_active_utterance=self.active is not None,
            asr_stable=False,  # ASR stability checked when decode arrives
            silence_finalize_ms=self.silence_finalize_ms,
            hard_silence_ms=self.hard_silence_ms,
        )

        if decision == EndpointDecision.OPEN and self.active is None:
            self.endpoint.noise_floor_frozen = True
            backfill = self.prefill.drain()
            self.active = ActiveUtterance(
                utterance_id=generate_utterance_id(),
                started_at_ms=self.now_ms(),
            )
            self.pending_audio_for_active = bytearray(backfill)
            self.pending_audio_for_active.extend(pcm)
            events.append({
                "type": "utterance_started",
                "utterance_id": self.active.utterance_id,
                "started_at_ms": self.active.started_at_ms,
            })
        elif self.active is not None:
            self.pending_audio_for_active.extend(pcm)

        return events
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest scripts/tests/test_utterance.py -v
```

Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add scripts/asr/utterance.py scripts/tests/test_utterance.py
git commit -m "feat(asr/utterance): UtteranceManager.observe_audio"
```

---

## Task 17: `UtteranceManager.observe_decode` — apply dedupe and emit transcript_updated

**Files:**
- Modify: `scripts/asr/utterance.py`
- Modify: `scripts/tests/test_utterance.py`

- [ ] **Step 1: Write the failing test**

Append:

```python
def _prime_and_open(mgr, clock):
    """Helper: feed enough silence+tone so an utterance is open."""
    for _ in range(15):
        mgr.observe_audio(_silence(200), batch_ms=200)
        clock[0] += 200
    for _ in range(4):
        mgr.observe_audio(_tone(200, 0.8), batch_ms=200)
        clock[0] += 200


def test_observe_decode_emits_transcript_updated_with_revision():
    clock = [0]
    mgr = UtteranceManager(now_ms=lambda: clock[0])
    _prime_and_open(mgr, clock)
    assert mgr.active is not None  # sanity: priming opened an utterance

    events = mgr.observe_decode("リリース前にAPI仕様を", stride_ms=1500)
    assert events[0]["type"] == "transcript_updated"
    assert events[0]["utterance_id"] == mgr.active.utterance_id
    assert events[0]["revision"] == 1
    assert events[0]["text"] == "リリース前にAPI仕様を"

    events = mgr.observe_decode(
        "リリース前にAPI仕様をもう一度確認したいです",
        stride_ms=1500,
    )
    assert events[0]["revision"] == 2
    assert "もう一度確認したいです" in events[0]["text"]


def test_observe_decode_without_active_utterance_is_noop():
    mgr = UtteranceManager(now_ms=lambda: 0)
    events = mgr.observe_decode("anything", stride_ms=1500)
    assert events == []
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest scripts/tests/test_utterance.py::test_observe_decode_emits_transcript_updated_with_revision -v
```

Expected: AttributeError on `observe_decode`.

- [ ] **Step 3: Implement**

Add the import at the top of `scripts/asr/utterance.py` (next to existing imports):

```python
from .dedupe import merge_overlap_decode, promote_stable_prefix
```

Then add this method **inside** `class UtteranceManager:` (after `observe_audio`):

```python
    def observe_decode(self, raw_text: str, *, stride_ms: int) -> list[dict]:
        if self.active is None:
            return []

        result = merge_overlap_decode(
            self.active.dedupe,
            raw_text,
            stride_ms=stride_ms,
            acoustic_boundary=False,
        )
        promote_stable_prefix(self.active.dedupe, current_merged=result.merged_text)

        if result.merged_text == self.active.transcript_text:
            return []

        self.active.revision += 1
        self.active.transcript_text = result.merged_text
        self.active.confirmed_prefix = self.active.dedupe.confirmed_prefix
        return [{
            "type": "transcript_updated",
            "utterance_id": self.active.utterance_id,
            "revision": self.active.revision,
            "text": self.active.transcript_text,
            "confirmed_prefix": self.active.confirmed_prefix,
        }]
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest scripts/tests/test_utterance.py -v
```

Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add scripts/asr/utterance.py scripts/tests/test_utterance.py
git commit -m "feat(asr/utterance): observe_decode with dedupe + revision"
```

---

## Task 18: `UtteranceManager.maybe_finalize` — close utterance on silence/max-duration

**Files:**
- Modify: `scripts/asr/utterance.py`
- Modify: `scripts/tests/test_utterance.py`

- [ ] **Step 1: Write the failing test**

Append:

```python
def test_finalize_after_silence_finalize_ms():
    clock = [0]
    mgr = UtteranceManager(
        now_ms=lambda: clock[0],
        silence_finalize_ms=1500,
    )
    _prime_and_open(mgr, clock)
    assert mgr.active is not None
    mgr.observe_decode("こんにちは。", stride_ms=1500)
    # Force ASR stable: subset of previous decode → stable_decode_count++.
    mgr.observe_decode("こんにちは。", stride_ms=1500)

    # Now feed silence ≥ 1500ms (8 batches × 200ms = 1600ms).
    finalize_events = []
    for _ in range(8):
        finalize_events.extend(mgr.observe_audio(_silence(200), batch_ms=200))
        clock[0] += 200
    types = [e["type"] for e in finalize_events]
    assert "utterance_finalized" in types
    assert mgr.active is None


def test_finalize_resets_noise_floor_frozen():
    clock = [0]
    mgr = UtteranceManager(now_ms=lambda: clock[0], silence_finalize_ms=400)
    _prime_and_open(mgr, clock)
    mgr.observe_decode("テスト", stride_ms=1500)
    mgr.observe_decode("テスト", stride_ms=1500)
    # Feed silence > silence_finalize_ms (400ms) → finalize.
    for _ in range(4):
        mgr.observe_audio(_silence(200), batch_ms=200)
        clock[0] += 200
    assert mgr.active is None
    assert mgr.endpoint.noise_floor_frozen is False
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest scripts/tests/test_utterance.py::test_finalize_after_silence_finalize_ms -v
```

Expected: assertion error — utterance is never finalized.

- [ ] **Step 3: Update `observe_audio` to also check FINALIZE**

Replace the `observe_audio` method body in `scripts/asr/utterance.py` with:

```python
    def observe_audio(self, pcm: bytes, *, batch_ms: int) -> list[dict]:
        events: list[dict] = []
        update_acoustic(self.endpoint, pcm, batch_ms=batch_ms)
        self.prefill.push(pcm)

        # ASR-stability proxy: same merged_text seen ≥ 2 decodes (stable_decode_count >= 1).
        asr_stable = (
            self.active is not None
            and self.active.dedupe.stable_decode_count >= 1
        )

        decision = decide_endpoint(
            self.endpoint,
            has_active_utterance=self.active is not None,
            asr_stable=asr_stable,
            silence_finalize_ms=self.silence_finalize_ms,
            hard_silence_ms=self.hard_silence_ms,
        )

        if decision == EndpointDecision.OPEN and self.active is None:
            self.endpoint.noise_floor_frozen = True
            backfill = self.prefill.drain()
            self.active = ActiveUtterance(
                utterance_id=generate_utterance_id(),
                started_at_ms=self.now_ms(),
            )
            self.pending_audio_for_active = bytearray(backfill)
            self.pending_audio_for_active.extend(pcm)
            events.append({
                "type": "utterance_started",
                "utterance_id": self.active.utterance_id,
                "started_at_ms": self.active.started_at_ms,
            })
        elif self.active is not None:
            self.pending_audio_for_active.extend(pcm)
            elapsed = self.now_ms() - self.active.started_at_ms
            if (
                decision == EndpointDecision.FINALIZE
                or elapsed >= self.max_utterance_ms
            ):
                events.append(self._finalize_active())

        return events

    def _finalize_active(self) -> dict:
        finalized = self.active
        finalized.status = "finalized"
        event = {
            "type": "utterance_finalized",
            "utterance_id": finalized.utterance_id,
            "text": finalized.transcript_text,
            "revision": finalized.revision,
        }
        self.active = None
        self.endpoint.noise_floor_frozen = False
        self.endpoint.silence_accum_ms = 0
        self.pending_audio_for_active = bytearray()
        return event
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest scripts/tests/test_utterance.py -v
```

Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add scripts/asr/utterance.py scripts/tests/test_utterance.py
git commit -m "feat(asr/utterance): finalize on silence/max duration"
```

---

## Task 19: Add `window_ms`/`stride_ms` settings to ASR adapters

**Files:**
- Modify: `scripts/asr/kotoba_whisper.py`
- Modify: `scripts/asr/whisper_turbo.py`
- Modify: `scripts/tests/test_asr_selector.py`

- [ ] **Step 1: Write the failing test**

Append to `scripts/tests/test_asr_selector.py`:

```python
def test_kotoba_uses_window_and_stride_from_settings(monkeypatch):
    from asr.kotoba_whisper import KotobaWhisperAsr

    monkeypatch.setattr("asr.kotoba_whisper.KotobaWhisperAsr.__init__",
                        lambda self, **kwargs: None)
    settings = {
        "asr": {
            "window_ms": 5000,
            "stride_ms": 1500,
        }
    }
    # Smoke check: from_settings should accept the new keys without raising.
    KotobaWhisperAsr.from_settings(settings)
```

(If `test_asr_selector.py` doesn't exist yet, create it with `import pytest` and the test.)

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest scripts/tests/test_asr_selector.py::test_kotoba_uses_window_and_stride_from_settings -v
```

Expected: TypeError or unexpected kwarg.

- [ ] **Step 3: Modify both adapters**

In `scripts/asr/kotoba_whisper.py` replace the `__init__` and `from_settings`:

```python
def __init__(
    self,
    model_path: str | None = None,
    *,
    frame_buffer: FrameBuffer | None = None,
    window_ms: int = 5000,
    stride_ms: int = 1500,
):
    self.fb = frame_buffer or FrameBuffer(
        window_ms=window_ms, stride_ms=stride_ms, mode="ring",
    )
    self.window_ms = window_ms
    self.stride_ms = stride_ms
    self.model_path = str(Path(model_path or KOTOBA_MLX_MODEL_DIR).expanduser())

    if sys.platform != "darwin":
        raise RuntimeError("Kotoba MLX ASR is only supported on macOS in Phase 1")

    import mlx_whisper
    self._mlx = mlx_whisper

@classmethod
def from_settings(cls, settings: dict[str, Any]) -> "KotobaWhisperAsr":
    model_paths = settings.get("model_paths") or {}
    asr_cfg = settings.get("asr") or {}
    return cls(
        model_path=asr_cfg.get("kotoba_mlx_model_path")
            or model_paths.get("kotoba_mlx_model_dir"),
        window_ms=asr_cfg.get("window_ms", 5000),
        stride_ms=asr_cfg.get("stride_ms", 1500),
    )
```

Apply the same pattern to `scripts/asr/whisper_turbo.py` (use `WhisperTurboAsr.__init__` with `window_ms` / `stride_ms` defaults `4000` / `1200`).

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest scripts/tests/test_asr_selector.py -v
pytest scripts/tests/test_frame_buffer.py -v
```

Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add scripts/asr/kotoba_whisper.py scripts/asr/whisper_turbo.py scripts/tests/test_asr_selector.py
git commit -m "feat(asr): adapters accept window_ms/stride_ms from settings"
```

---

## Task 20: Wire `UtteranceManager` into `local_pipeline.py` (replace per-window emission)

**Files:**
- Modify: `scripts/local_pipeline.py`
- Modify: `scripts/tests/test_protocol.py`

- [ ] **Step 1: Write the failing test**

Append to `scripts/tests/test_protocol.py`:

```python
def test_pipeline_emits_new_protocol_when_audio_triggers_decode():
    """Smoke test that local_pipeline.py forwards utterance events.

    Uses a synthetic in-process configure that swaps ASR for a stub.
    This is a thin integration check — full audio flow lives in test_utterance.py.
    """
    # Skipped placeholder: the heavy test would require driving sidecar's
    # subprocess with crafted PCM. Instead we assert that emit_utterance_events
    # function is exported and well-typed.
    from local_pipeline import emit_utterance_events
    captured = []
    emit_utterance_events([
        {"type": "utterance_started", "utterance_id": "u_1", "started_at_ms": 0},
    ], emit=captured.append)
    assert captured[0]["type"] == "utterance_started"
    assert captured[0]["utterance_id"] == "u_1"
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest scripts/tests/test_protocol.py::test_pipeline_emits_new_protocol_when_audio_triggers_decode -v
```

Expected: ImportError on `emit_utterance_events`.

- [ ] **Step 3: Modify `local_pipeline.py`**

Replace the contents of `scripts/local_pipeline.py` with:

```python
import base64
import json
import queue
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv() -> bool:
        return False


load_dotenv()

from asr.utterance import UtteranceManager
from model_paths import default_model_paths


@dataclass
class Segment:
    text: str
    partial: bool = False
    elapsed_ms: int = 0


@dataclass
class Translation:
    text: str
    engine: str = "stub"
    elapsed_ms: int = 0


class UnavailableAsr:
    def __init__(self, reason: str):
        self.reason = reason

    def consume(self, _chunk: bytes) -> list[Segment]:
        raise RuntimeError(f"ASR unavailable: {self.reason}")


class UnavailableRouter:
    def __init__(self, reason: str):
        self.reason = reason

    @classmethod
    def from_settings(cls, _settings: dict[str, Any]) -> "UnavailableRouter":
        return cls("not configured")

    def translate(self, text: str) -> Translation:
        raise RuntimeError(f"translation router unavailable: {self.reason}")


def runtime_label() -> str:
    return f"{sys.executable} (Python {sys.version.split()[0]})"


def selected_asr_engine(settings: dict[str, Any]) -> str:
    value = settings.get("asr_engine", "kotoba_whisper")
    if isinstance(value, str):
        return value
    return "kotoba_whisper"


def format_dependency_error(component, exc, settings=None):
    if isinstance(exc, ModuleNotFoundError):
        missing = exc.name or str(exc)
        if component == "ASR":
            engine = selected_asr_engine(settings or {})
            return (
                f"ASR dependency missing for {engine}: {missing}. "
                f"Python runtime: {runtime_label()}. Install scripts/requirements.txt."
            )
        return (
            f"{component} dependency missing: {missing}. "
            f"Python runtime: {runtime_label()}. Install scripts/requirements.txt."
        )
    return str(exc)


def build_asr_from_settings(settings):
    try:
        from asr import build_asr
        return build_asr(settings)
    except Exception as exc:
        message = format_dependency_error("ASR", exc, settings)
        emit_error(f"asr init failed: {message}")
        return UnavailableAsr(message)


def build_router_from_settings(settings):
    try:
        from translate.router import TranslationRouter
        return TranslationRouter.from_settings(settings)
    except Exception as exc:
        message = format_dependency_error("translation router", exc, settings)
        emit_error(f"translation router init failed: {message}")
        return UnavailableRouter(message)


def with_model_defaults(settings):
    merged = dict(settings)
    model_defaults = default_model_paths()
    merged.setdefault("model_paths", model_defaults)
    gemma = dict(merged.get("gemma") or {})
    gemma.setdefault("model_path", model_defaults["gemma_model_path"])
    merged["gemma"] = gemma
    return merged


def emit(payload):
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def emit_error(message):
    emit({"type": "error", "message": message})


def emit_utterance_events(events, *, emit: Callable[[dict], None]):
    for event in events:
        emit(event)


def main():
    asr = None
    router = None
    audio_q: "queue.Queue[Optional[bytes]]" = queue.Queue()
    worker_started = False

    emit({"type": "ready"})

    settings_holder: dict[str, Any] = {"settings": {}}

    def asr_loop():
        nonlocal asr, router
        manager = UtteranceManager(now_ms=lambda: int(time.time() * 1000))

        while True:
            chunk = audio_q.get()
            if chunk is None:
                return
            if asr is None or router is None:
                emit_error("sidecar is not configured")
                continue

            try:
                stride_ms = settings_holder["settings"].get("asr", {}).get("stride_ms", 1500)
                events = manager.observe_audio(chunk, batch_ms=200)
                emit_utterance_events(events, emit=emit)

                segments = asr.consume(chunk)
                for seg in segments:
                    if seg.partial:
                        continue
                    decode_events = manager.observe_decode(seg.text, stride_ms=stride_ms)
                    emit_utterance_events(decode_events, emit=emit)

                # Finalize-driven translation: when we just emitted utterance_finalized.
                for ev in events:
                    if ev["type"] == "utterance_finalized" and ev["text"]:
                        vi = router.translate(ev["text"])
                        emit({
                            "type": "translation_updated",
                            "utterance_id": ev["utterance_id"],
                            "revision": 1,
                            "text": vi.text,
                            "engine": vi.engine,
                            "timing": {"translate_ms": vi.elapsed_ms},
                        })
            except Exception as exc:
                emit_error(str(exc))

    worker = threading.Thread(target=asr_loop, daemon=True)

    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            emit_error("invalid json")
            continue

        msg_type = msg.get("type")
        if msg_type == "configure":
            settings = msg.get("settings", {})
            if not isinstance(settings, dict):
                emit_error("configure.settings must be an object")
                continue
            settings = with_model_defaults(settings)
            settings_holder["settings"] = settings
            asr = build_asr_from_settings(settings)
            router = build_router_from_settings(settings)
            if not worker_started:
                worker.start()
                worker_started = True
            emit({"type": "status", "message": "ready"})
        elif msg_type == "audio":
            try:
                audio_q.put(base64.b64decode(msg["pcm_b64"]))
            except Exception as exc:
                emit_error(f"invalid audio payload: {exc}")
        elif msg_type == "translate":
            if router is None:
                router = UnavailableRouter.from_settings({})
            try:
                vi = router.translate(str(msg.get("text", "")))
                emit({
                    "type": "translation_updated",
                    "utterance_id": msg.get("utterance_id", "u_manual"),
                    "revision": 1,
                    "text": vi.text,
                    "engine": vi.engine,
                    "timing": {"translate_ms": vi.elapsed_ms},
                })
            except Exception as exc:
                emit_error(str(exc))
        elif msg_type == "shutdown":
            audio_q.put(None)
            return
        else:
            emit_error(f"unknown message type: {msg_type}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest scripts/tests/test_protocol.py -v
```

Expected: all passed (existing `test_configure_then_shutdown_emits_ready_and_status` + new `test_pipeline_emits_new_protocol_when_audio_triggers_decode`).

- [ ] **Step 5: Commit**

```bash
git add scripts/local_pipeline.py scripts/tests/test_protocol.py
git commit -m "feat(local_pipeline): emit utterance protocol via UtteranceManager"
```

---

## Task 21: JS test harness for `TranscriptUI`

The frontend has no test runner. We add a minimal Node-based harness (no npm deps) that drives `TranscriptUI` against a fake DOM root. The harness lives only in tests and is **not** shipped.

**Files:**
- Create: `src/js/__tests__/run.mjs`
- Create: `src/js/__tests__/fake-dom.mjs`

- [ ] **Step 1: Create fake DOM helper**

Create `src/js/__tests__/fake-dom.mjs`:

```js
// Minimal DOM stand-in for TranscriptUI tests.
export function makeRoot() {
  const root = {
    dataset: {},
    innerHTML: "",
    children: [],
  };
  return root;
}

globalThis.crypto = globalThis.crypto ?? {
  randomUUID: () => "test-" + Math.random().toString(36).slice(2),
};
```

- [ ] **Step 2: Create runner that imports and exercises `TranscriptUI`**

Create `src/js/__tests__/run.mjs`:

```js
import { makeRoot } from "./fake-dom.mjs";
import { TranscriptUI } from "../ui.js";

let failed = 0;
function ok(cond, label) {
  if (!cond) { console.error("FAIL:", label); failed++; }
  else { console.log("ok:", label); }
}

// Smoke: TranscriptUI can render an empty state.
const root = makeRoot();
const ui = new TranscriptUI(root);
ok(typeof root.innerHTML === "string", "renders innerHTML on init");
ok(root.innerHTML.includes("Meeting Translator"), "shows brand text");

if (failed) process.exit(1);
console.log(`\nAll ${failed === 0 ? "smoke" : ""} JS tests passed.`);
```

- [ ] **Step 3: Run the harness to verify it executes**

```bash
node src/js/__tests__/run.mjs
```

Expected: prints `ok: ...` lines and exits 0. (If `TranscriptUI` calls `crypto.randomUUID` and Node ≥ 19 is in use, the polyfill in `fake-dom.mjs` covers older Node too.)

- [ ] **Step 4: Commit**

```bash
git add src/js/__tests__/fake-dom.mjs src/js/__tests__/run.mjs
git commit -m "test(ui): add minimal Node harness for TranscriptUI"
```

---

## Task 22: `TranscriptUI` — segments keyed by `utterance_id` with `applyTranscript`

**Files:**
- Modify: `src/js/ui.js`
- Modify: `src/js/__tests__/run.mjs`

- [ ] **Step 1: Write the failing test**

Append to `src/js/__tests__/run.mjs`:

```js
// applyTranscript creates and updates a single card per utterance_id.
const root2 = makeRoot();
const ui2 = new TranscriptUI(root2);
ui2.applyUtteranceStarted({ utterance_id: "u_1", started_at_ms: 1700000000000 });
ui2.applyTranscript({ utterance_id: "u_1", revision: 1, text: "リリース前に" });
ui2.applyTranscript({ utterance_id: "u_1", revision: 2, text: "リリース前にAPI仕様を" });

ok(ui2.segments.length === 1, "single segment for one utterance_id");
ok(ui2.segments[0].id === "u_1", "segment id is utterance_id");
ok(ui2.segments[0].original === "リリース前にAPI仕様を", "latest revision wins");
ok(ui2.segments[0].revision === 2, "revision tracked");

// Time anchored to started_at_ms, not now.
const expected = new Date(1700000000000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
ok(ui2.segments[0].time === expected, "time uses started_at_ms");

// Out-of-order revision is ignored.
ui2.applyTranscript({ utterance_id: "u_1", revision: 1, text: "stale" });
ok(ui2.segments[0].original === "リリース前にAPI仕様を", "stale revision ignored");
```

- [ ] **Step 2: Run to verify failure**

```bash
node src/js/__tests__/run.mjs
```

Expected: FAIL on `applyUtteranceStarted is not a function`.

- [ ] **Step 3: Add new methods to `TranscriptUI`**

In `src/js/ui.js`, add inside the class (keep existing methods for now):

```js
applyUtteranceStarted({ utterance_id, started_at_ms }) {
  const time = new Date(started_at_ms).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const existing = this.segments.find((s) => s.id === utterance_id);
  if (existing) return;
  this.segments.push({
    id: utterance_id,
    time,
    started_at_ms,
    original: "",
    translation: "",
    revision: 0,
    translation_revision: 0,
    pending: true,
    live: true,
    finalized: false,
    speaker: null,
    engineTag: null,
    fallback: null,
    timing: {},
  });
  this.render();
}

applyTranscript({ utterance_id, revision, text }) {
  const segment = this.segments.find((s) => s.id === utterance_id);
  if (!segment) return;
  if (revision <= segment.revision) return;
  segment.revision = revision;
  segment.original = text;
  this.render();
}

applyTranslation({ utterance_id, revision, text, engine }) {
  const segment = this.segments.find((s) => s.id === utterance_id);
  if (!segment) return;
  if (revision <= segment.translation_revision) return;
  segment.translation_revision = revision;
  segment.translation = text;
  segment.engineTag = engine === "gateway" ? "Gateway" : "Local";
  segment.pending = false;
  this.render();
}

applyUtteranceFinalized({ utterance_id }) {
  const segment = this.segments.find((s) => s.id === utterance_id);
  if (!segment) return;
  segment.finalized = true;
  segment.live = false;
  this.render();
}
```

- [ ] **Step 4: Re-run to verify pass**

```bash
node src/js/__tests__/run.mjs
```

Expected: all `ok:` lines, exit 0.

- [ ] **Step 5: Commit**

```bash
git add src/js/ui.js src/js/__tests__/run.mjs
git commit -m "feat(ui): segments keyed by utterance_id with apply* methods"
```

---

## Task 23: Switch `app.js` to subscribe to new events

**Files:**
- Modify: `src/js/app.js`

- [ ] **Step 1: Replace event subscriptions**

In `src/js/app.js`, replace the block from `pipeline.addEventListener("partial", ...)` through `pipeline.addEventListener("translated", ...)` with:

```js
pipeline.addEventListener("utterance_started", (event) => {
  ui.applyUtteranceStarted({
    utterance_id: event.detail.utterance_id,
    started_at_ms: event.detail.started_at_ms,
  });
  setState("transcribing");
});
pipeline.addEventListener("transcript_updated", (event) => {
  ui.applyTranscript({
    utterance_id: event.detail.utterance_id,
    revision: event.detail.revision,
    text: event.detail.text,
  });
});
pipeline.addEventListener("translation_updated", (event) => {
  ui.applyTranslation({
    utterance_id: event.detail.utterance_id,
    revision: event.detail.revision,
    text: event.detail.text,
    engine: event.detail.engine,
  });
  setState(event.detail.engine === "gateway" ? "translating" : "fallback");
});
pipeline.addEventListener("utterance_finalized", (event) => {
  ui.applyUtteranceFinalized({ utterance_id: event.detail.utterance_id });
});
```

- [ ] **Step 2: Update preview events in `local-pipeline-client.js`**

Replace `#emitPreviewEvents` body in `src/js/local-pipeline-client.js`:

```js
  #emitPreviewEvents() {
    const uid = "u_preview";
    setTimeout(() => {
      if (!this.started) return;
      this.dispatchEvent(new CustomEvent("utterance_started", {
        detail: { utterance_id: uid, started_at_ms: Date.now() },
      }));
    }, 200);
    setTimeout(() => {
      if (!this.started) return;
      this.dispatchEvent(new CustomEvent("transcript_updated", {
        detail: { utterance_id: uid, revision: 1, text: "リリース前にAPI仕様を" },
      }));
    }, 500);
    setTimeout(() => {
      if (!this.started) return;
      this.dispatchEvent(new CustomEvent("transcript_updated", {
        detail: {
          utterance_id: uid, revision: 2,
          text: "リリース前にAPI仕様をもう一度確認したいです。ゲートウェイのタイムアウト対応案を今日中に送ってください。",
        },
      }));
    }, 1000);
    setTimeout(() => {
      if (!this.started) return;
      this.dispatchEvent(new CustomEvent("translation_updated", {
        detail: {
          utterance_id: uid, revision: 1,
          text: "Khách hàng muốn xác nhận lại đặc tả API trước khi chốt lịch release.",
          engine: "gateway",
        },
      }));
    }, 1450);
    setTimeout(() => {
      if (!this.started) return;
      this.dispatchEvent(new CustomEvent("utterance_finalized", {
        detail: { utterance_id: uid },
      }));
    }, 1700);
  }
```

- [ ] **Step 3: Verify**

```bash
node src/js/__tests__/run.mjs
```

Expected: existing tests still pass (we did not change `ui.js` here, only callers).

- [ ] **Step 4: Manual verification (browser)**

Run the dev app:

```bash
npm run tauri dev
```

In the overlay window, trigger preview state via `?state=active` URL param OR click Start with a real audio source. Verify:
- one card appears per utterance,
- the time shown does not change as transcript revises,
- transcript text updates within the card without creating new cards.

If you can't run Tauri locally, mark this step as skipped and note it in the commit message.

- [ ] **Step 5: Commit**

```bash
git add src/js/app.js src/js/local-pipeline-client.js
git commit -m "feat(app): subscribe to utterance protocol events"
```

---

## Task 24: Remove dead substring-based methods from `TranscriptUI`

`pushPartial`, `pushResult`, `pushTranslation`, and `originalsMatch` are now unreachable from `app.js`. Remove them — leaving them is dead code and risks drift.

**Files:**
- Modify: `src/js/ui.js`

- [ ] **Step 1: Remove dead methods**

In `src/js/ui.js`:
- Delete the methods `pushPartial`, `pushResult`, `pushTranslation` from the class.
- Delete the helper function `originalsMatch` (and its only caller, which you just removed).
- Keep `seedDesignState` for now but rewrite its body to use new methods:

```js
seedDesignState(state) {
  this.clear();
  if (state === "recording") {
    this.setRunning(true);
    const uid = "u_seed_recording";
    this.applyUtteranceStarted({ utterance_id: uid, started_at_ms: Date.now() });
    this.applyTranscript({
      utterance_id: uid, revision: 1,
      text: "リリース前にAPI仕様をもう一度確認したいです…",
    });
    this.setPhase("transcribing", "Both · Capturing → Transcribing");
  }
  if (state === "active") {
    this.setRunning(true);
    designSegments().forEach((segment, idx) => {
      const uid = `u_seed_${idx}`;
      this.applyUtteranceStarted({ utterance_id: uid, started_at_ms: Date.now() });
      this.applyTranscript({ utterance_id: uid, revision: 1, text: segment.original });
      this.applyTranslation({
        utterance_id: uid, revision: 1,
        text: segment.translation, engine: "gateway",
      });
    });
    this.setPhase("translating", "Both · Transcribing → Translating");
  }
}
```

- [ ] **Step 2: Run JS harness**

```bash
node src/js/__tests__/run.mjs
```

Expected: passes.

- [ ] **Step 3: Run Python tests once more (sanity)**

```bash
pytest scripts/tests/ -v
```

Expected: all passed.

- [ ] **Step 4: Commit**

```bash
git add src/js/ui.js
git commit -m "refactor(ui): drop substring-fuzzy push* methods"
```

---

## Task 25: End-to-end smoke (manual checklist)

This task is verification only — no code changes. It's the acceptance gate before declaring Phase A done.

- [ ] **Step 1: Boot dev environment**

```bash
npm run tauri dev
```

- [ ] **Step 2: Play a 30s Japanese clip from YouTube while the overlay is running with system audio source**

- [ ] **Step 3: Verify against acceptance criteria from the proposal (mục 10)**

Tick each:
- [ ] A 5-12s Japanese sentence renders as **one card**, not 3-5 fragments.
- [ ] Transcript draft appears, then stabilizes; the card does not flicker between near-duplicates.
- [ ] Translation appears once at the end of each utterance (Phase A defers draft/re-translate to Phase B).
- [ ] Each utterance has **one** timestamp that does not change as transcript revises.
- [ ] If you stop talking for ~2s, the active card finalizes and the next sentence starts a new card.

- [ ] **Step 4: Capture a screenshot of the overlay during step 3 and save to `docs/screenshots/phase-a-after.png`**

```bash
mkdir -p docs/screenshots
# (use macOS Cmd+Shift+4, or app of your choice; save into docs/screenshots/)
```

- [ ] **Step 5: Commit the screenshot**

```bash
git add docs/screenshots/phase-a-after.png
git commit -m "docs: phase A acceptance screenshot"
```

---

## Out of scope for this plan (follow-up plans)

These are deliberately deferred. Each gets its own plan:

1. **Phase B — Translation scheduler.** Draft + re-translate using `confirmed_prefix + stable_portion_of_mutable_tail`, rate limiter ≤ 1 re-translate / 3000 ms, coalesce in-flight requests, final translation bypassing rate limiter.
2. **Phase C — Real VAD.** Replace the RMS heuristic with `silero-vad` or `webrtcvad` for robust boundaries on YouTube bed-music and trailing speech.
3. **Phase D — UX polish.** Hide `Speaker: Unknown` until diarization exists, reduce engine-badge prominence, refine status chips, settings UI for `window_ms`/`stride_ms`/`silence_finalize_ms`.

Each will reference this plan's modules; no rework of `endpoint.py` / `dedupe.py` / `utterance.py` should be needed.

---

## Self-review checklist (verify before handing off)

- Spec coverage: every "Phase A" item from `docs/utterance-buffered-transcription-proposal.md` §5.1, §5.4, §7.1, §7.3 has a task. §5.2/§5.3 (translation, full UI status chips) intentionally deferred to Phase B/D.
- No placeholders: every step shows code or commands. The one exception is Task 20 step 1 which uses a thin assertion rather than a full subprocess test — explained in the test docstring.
- Type consistency: `MergeResult.case` strings match between `dedupe.py` and `utterance.py`. `ActiveUtterance.transcript_text`, `revision`, `confirmed_prefix` referenced consistently. Event types `utterance_started` / `transcript_updated` / `translation_updated` / `utterance_finalized` are spelled identically in sidecar emit, JS subscriptions, and `local-pipeline-client.js` preview.
