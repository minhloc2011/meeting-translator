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

# Whisper minor flip: は -> わ in tail across decodes.
HIRAGANA_FLIP_TAIL = [
    "今日のビルドは安定して",
    "今日のビルドわ安定していれば",
    "今日のビルドは安定していれば、明日の朝に",
]

# Decoder shrinks (subset case): vad_filter dropped a trailing empty segment.
SUBSET_SHRINK = [
    "認証部分は変更しません。タイムアウト時にログを追加してください。",
    "認証部分は変更しません。タイムアウト時にログを追加してください",
    "認証部分は変更しません。",
    "認証部分は変更しません。タイムアウト時にログを追加してください。",
]

# No-overlap: speaker switched / new utterance entirely.
NO_OVERLAP_BOUNDARY = [
    "リリース前にAPI仕様をもう一度確認したいです。",
    "ありがとうございました。",
]

# Punctuation rewrite: same content, only trailing 、 vs 。 changes.
PUNCT_REWRITE = [
    "認証部分は変更しません、タイムアウト時にログを追加してください、",
    "認証部分は変更しません。タイムアウト時にログを追加してください。",
]
