# Đề xuất cải thiện transcript dài, dịch theo ngữ cảnh và hiển thị segment

## 1. Bối cảnh

Khi test app bằng audio tiếng Nhật phát từ YouTube, trải nghiệm hiện tại cho thấy các vấn đề chính:

1. Transcript thường bị cắt thành nhiều mảnh ngắn, đôi khi lặp lại hoặc gần giống nhau.
2. Translation được bắn ra quá sớm, khi câu tiếng Nhật chưa đủ ngữ cảnh, nên bản dịch khó đọc hoặc thiếu ý.
3. Time display đang bám theo từng lần render segment, chưa phản ánh đúng "một lượt phát ngôn" hay "một đoạn giao tiếp".
4. UI đang hiển thị nhiều card ngắn, nhãn `Speaker: Unknown`, `Gateway`, thời gian lặp lại, làm người đọc bị nhiễu.

Mục tiêu của tài liệu này là mô tả:

- root cause trong code hiện tại,
- hướng xử lý khả thi với tech stack hiện tại,
- những giới hạn mà stack hiện tại chưa giải quyết tốt,
- phần nào cần thêm component hoặc thay đổi kiến trúc nếu muốn chất lượng ở mức dùng thật cho meeting/video dài.

## 2. Hiện trạng implementation

### 2.1 Audio pipeline hiện tại

- Audio được đưa về mono 16 kHz.
- `BATCH_SAMPLES = 3200`, tức mỗi batch là khoảng `200 ms` audio ở 16 kHz.
- Tham chiếu: `src-tauri/src/audio/mod.rs`, `src-tauri/src/audio/pcm.rs`.

Điều này là hợp lý cho capture real-time, nhưng mới chỉ là batch transport. Nó chưa phải là đơn vị ngữ nghĩa để hiển thị cho người dùng.

### 2.2 ASR window hiện tại

`FrameBuffer` trong `scripts/asr/base.py` đang:

- gom audio đến `window_ms = 1500 ms`,
- khi đủ 1.5 giây thì chạy ASR,
- sau đó giữ lại nửa buffer (`self.window // 2`), tức overlap khoảng `750 ms`.

Hệ quả:

- app suy luận rất sớm,
- mỗi lần suy luận chỉ có khoảng ngữ cảnh ngắn,
- overlap 50% làm các lần decode liên tiếp có nội dung chồng lấp.

### 2.3 Translation hiện tại

Trong `scripts/local_pipeline.py`, mỗi `seg` không phải partial sẽ:

1. emit event `result`,
2. ngay lập tức gọi `router.translate(seg.text)`,
3. emit `translated`.

Tức là:

- transcript chưa được gom thành "một câu đủ nghĩa",
- translation đang chạy trên fragment ASR đầu ra của từng cửa sổ 1.5 giây,
- không có cơ chế "đợi thêm ngữ cảnh rồi dịch lại".

### 2.4 UI state hiện tại

Trong `src/js/ui.js`:

- UI đang append/update segment theo nội dung text gần đúng (`originalsMatch`),
- chưa có `utterance_id` ổn định từ backend,
- time của segment được set bằng `new Date().toLocaleTimeString(...)` lúc event tới,
- UI vẫn render `Speaker: Unknown` dù hệ thống chưa có diarization thật,
- một fragment mới dễ trở thành một card mới thay vì revision của cùng một utterance.

### 2.5 Điều này giải thích ảnh test hiện tại

Ảnh người dùng cung cấp cho thấy:

- các card ngắn,
- nội dung gần lặp,
- mỗi card có time riêng,
- UI chiếm nhiều chỗ cho metadata hơn nội dung thực.

Đây là hệ quả trực tiếp của:

1. cửa sổ ASR quá ngắn,
2. overlap mà không có reconciliation tốt,
3. translation bắn ra ngay khi có fragment,
4. UI không có model "draft -> revised -> final".

## 3. Root cause theo từng pain point

### 3.1 "Phải ra được 1 câu dài có nghĩa"

Hiện tại **chưa đạt**, vì:

- decoder chạy trên cửa sổ 1.5 giây,
- chưa có silence-based finalization,
- chưa có utterance buffer để gộp nhiều lần decode thành một câu hoàn chỉnh.

### 3.2 "Translation không cần tức thì; cần đợi đủ ngữ cảnh"

Hiện tại **chưa đạt**, vì translation được chạy ngay sau mỗi `result`.

Kết quả là:

- câu dịch dễ bị cụt,
- nếu mệnh đề chính xuất hiện ở cuối câu tiếng Nhật thì bản dịch sớm thường sai hướng,
- app chưa có re-translate policy.

### 3.3 "Time display chỉ nên hiện khi đủ ngữ cảnh / bắt đầu đoạn mới"

Hiện tại **chưa đạt**, vì time được gán theo từng event UI chứ không gắn với một `utterance_started_at`.

## 4. Mục tiêu hành vi mong muốn

Đề xuất target behavior:

1. Một đoạn nói liên tục nên được gom thành **một utterance**.
2. UI được phép hiện transcript nháp trước, nhưng không nên coi đó là segment cuối cùng.
3. Translation chỉ nên bắt đầu khi:
   - utterance đủ dài, hoặc
   - utterance ổn định trong một khoảng thời gian, hoặc
   - utterance đã kết thúc theo silence / punctuation rule.
4. Nếu utterance được mở rộng sau lần dịch đầu, app được phép **dịch lại** để cải thiện ngữ cảnh.
5. Time nên là **thời điểm bắt đầu utterance**, không phải thời điểm render từng update.

## 5. Đề xuất kiến trúc xử lý

## 5.1 Tầng 1: Utterance Aggregator trong sidecar

Thay vì coi mỗi kết quả ASR là một segment cuối cùng, sidecar nên duy trì một state machine cho utterance đang mở.

### State đề xuất

```text
Idle
  -> Listening
  -> DraftingTranscript
  -> DraftingTranslation
  -> Finalized
```

### Dữ liệu cần giữ cho mỗi utterance

```text
utterance_id
started_at_ms
last_audio_at_ms
last_asr_update_ms
transcript_draft
transcript_final
translation_draft
translation_final
revision
status
```

### Logic đề xuất

1. Audio batch vẫn giữ nhịp nhỏ (`~200 ms`) để capture mượt.
2. ASR decode không emit card mới ngay.
3. Kết quả ASR mới sẽ update `active_utterance.transcript_draft`.
4. Chỉ finalize utterance khi thỏa một trong các điều kiện:
   - silence đủ lâu,
   - transcript kết thúc bằng câu / mệnh đề rõ ràng,
   - utterance vượt max duration và cần chốt để tránh giữ quá lâu.

### Heuristic khuyến nghị cho Phase 1.5

Cho audio YouTube / system audio:

- `asr_window_ms`: 4000-6000 ms
- `asr_stride_ms`: 1000-1500 ms
- `silence_finalize_ms`: 1200-1800 ms
- `max_utterance_ms`: 12000-15000 ms

Cho mic meeting:

- `asr_window_ms`: 3000-5000 ms
- `asr_stride_ms`: 800-1200 ms
- `silence_finalize_ms`: 700-1200 ms

Lý do:

- YouTube audio thường sạch và ít ngập ngừng hơn mic, nên có thể đợi lâu hơn để lấy đủ câu.
- Nếu vẫn giữ cửa sổ 1.5 giây như hiện tại thì rất khó đạt câu dài có nghĩa.

### Hai quyết định kỹ thuật phải chốt trước khi vào Phase A

Feedback "chưa nên vào Phase A nếu chưa chốt signal endpoint và overlap dedupe" là **đúng**.

Nếu không chốt 2 điểm này trước:

- utterance state machine sẽ không có tiêu chí ổn định để mở / đóng segment,
- transcript revision sẽ dễ oscillate,
- UI sẽ chỉ được refactor cách render, nhưng nội dung vẫn vụn và lặp.

Do đó, trước Phase A cần đóng 2 quyết định sau ở mức implementation:

1. endpoint signal tạm thời khi **chưa có VAD**,
2. thuật toán **dedupe / merge** giữa các lần decode chồng lấp.

### 5.1.1 Quyết định A - endpoint signal khi chưa có VAD

Không nên dùng chỉ một tín hiệu đơn lẻ như:

- chỉ silence theo amplitude, hoặc
- chỉ punctuation, hoặc
- chỉ "text không đổi".

Các tín hiệu đó riêng lẻ đều yếu:

- amplitude một mình dễ sai với YouTube audio nén / background music,
- punctuation một mình phụ thuộc chất lượng ASR,
- text stability một mình dễ bị delay hoặc treo utterance quá lâu.

#### Đề xuất chốt kỹ thuật

Trước khi có VAD chuyên dụng, dùng **hybrid endpoint heuristic** gồm 3 nhóm signal:

1. **Acoustic silence**
   - tính `RMS dBFS` trên từng batch `200 ms` (giá trị tuyệt đối, thường âm: -60 dBFS khi yên, -25..-35 dBFS khi có speech),
   - làm mượt bằng moving average trên cửa sổ trượt `600-800 ms` (= 3-4 batch),
   - duy trì `noise_floor_db` thích ứng. Lưu ý: tất cả ngưỡng dùng dạng **delta tương đối** (`noise_floor_db + N dB`), không phải absolute dBFS.

   **Policy update `noise_floor_db`:**
   - chỉ update khi `silence_accum_ms > 1500 ms` (đã chắc chắn yên, tránh ăn theo vi-pause trong câu),
   - **freeze hoàn toàn** khi đang có `active_utterance` để tránh drift theo speech,
   - hoặc thay bằng cách robust hơn: lấy **percentile p10 của smoothed RMS** trên cửa sổ trượt `5-10 s`, không cần điều kiện rõ ràng.

2. **ASR stability**
   - transcript draft "ổn định" được định nghĩa bằng metric cụ thể, không bằng cảm tính:
     - `len(current_merged_text) - len(previous_merged_text) <= K_chars` (`K_chars = 3-5`), **hoặc**
     - `normalized_levenshtein(previous_merged_text, current_merged_text) < 0.05`,
   - phải thỏa metric này trong ít nhất `N = 2` lần decode liên tiếp mới coi là stable.

3. **Text boundary hint**
   - có dấu kết thúc / ngắt ý (`。`, `！`, `？`, `…`),
   - hoặc đạt `max_utterance_ms`.

#### Rule cụ thể đề xuất

Mở utterance mới khi thỏa một trong các điều kiện:

- smoothed RMS > `noise_floor_db + 8 dB` trong ít nhất `2` frame liên tiếp (`~400 ms`), hoặc
- 1 frame mạnh (`+ 12 dB`) + 1 frame xác nhận (`+ 6 dB`) ngay sau đó (giảm clip mở đầu câu nhanh), hoặc
- decode đầu tiên trả ra transcript không rỗng.

**Backfill audio:**
Khi mở utterance mới, kéo lại `~400-600 ms` audio đã capture **trước** thời điểm trigger (giữ trong ring buffer ngắn ở sidecar) và đẩy vào buffer của utterance, để không mất phần đầu câu trong khoảng "chờ xác nhận onset".

Giữ utterance đang mở khi:

- vẫn còn text mới tăng thêm, hoặc
- RMS vẫn trên `noise_floor_db + 4 dB`, hoặc
- decode mới xảy ra chưa quá `asr_stride_ms * 2`.

Finalize utterance khi **đồng thời** thỏa:

1. silence tích lũy >= `silence_finalize_ms`,
2. transcript "stable" theo metric đã định nghĩa ở mục **ASR stability** (delta length ≤ `K_chars` hoặc Levenshtein < 0.05) trong ít nhất `2` lần decode liên tiếp,
3. và thêm một trong các điều kiện:
   - có punctuation kết thúc,
   - hoặc đã chạm `max_utterance_ms`,
   - hoặc silence đã vượt ngưỡng cứng `hard_silence_ms` (ví dụ `2200-2800 ms`).

#### Dữ liệu sidecar cần giữ thêm

```text
last_rms_db
smoothed_rms_db
noise_floor_db
noise_floor_frozen      # true khi đang trong active_utterance
silence_accum_ms
last_non_silent_at_ms
last_meaningful_asr_update_ms
stable_decode_count
prefill_audio_ring      # ring buffer ~600 ms để backfill onset
```

#### Vì sao chọn cách này

- Không cần dependency mới.
- Tính được trực tiếp từ PCM đã có trong sidecar.
- Kết hợp cả audio signal và transcript signal nên ổn định hơn dùng mỗi amplitude.
- Dễ thay thế sau này bằng VAD thật mà không phải bỏ toàn bộ state machine.

#### Những gì chưa giải quyết hoàn toàn

Heuristic này vẫn chưa tốt bằng VAD trong các case:

- background music lớn,
- nhiều người nói chồng nhau,
- câu nói nhỏ dần / trailing speech,
- audio YouTube có bed music liên tục.

Nó là phương án **tạm chấp nhận được để vào Phase A**, không phải đích cuối.

### 5.1.2 Quyết định B - thuật toán dedupe overlap decode

Vấn đề gốc:

- ASR đang decode bằng sliding window có overlap,
- mỗi decode mới thường chứa lại phần cuối của decode trước,
- đôi khi decoder còn rewrite một ít ở phần đuôi.

Nếu chỉ append text mới, transcript sẽ lặp.
Nếu chỉ replace toàn bộ bằng decode mới, transcript sẽ rung và mất ổn định.

#### Đề xuất chốt kỹ thuật

Không merge theo "card text gần giống nhau" ở frontend.
Merge phải diễn ra từ sidecar, trên cùng một `active_utterance`, theo mô hình:

```text
confirmed_prefix + mutable_tail
```

Trong đó:

- `confirmed_prefix`: phần đã ổn định qua nhiều lần decode, không rewrite nữa,
- `mutable_tail`: phần cuối còn có thể bị ASR sửa lại.

#### Rule merge đề xuất

Mỗi lần có `new_decode_text`:

1. Normalize text:
   - Unicode NFKC,
   - trim space dư,
   - chuẩn hóa punctuation lặp,
   - giữ nguyên nội dung tiếng Nhật, không lowercase bừa.

2. Chỉ so overlap trên:
   - `tail_window` cuối của transcript hiện tại,
   - với `head_window` đầu của decode mới,
   - kích thước window **scale theo stride** để cover trường hợp speech rate cao:
     `window_chars = max(80, ceil(stride_ms * chars_per_sec_estimate / 1000))` với `chars_per_sec_estimate ≈ 12-16` cho tiếng Nhật.

3. Tìm `best_overlap_len`:
   - **lần 1**: thử **exact** longest suffix/prefix match trên chuỗi ký tự sau normalize,
   - **lần 2 (fallback)**: nếu exact không tìm được overlap ≥ `min_overlap_chars`, dùng **fuzzy** với `normalized_levenshtein ≤ 0.15` trên cửa sổ `min_overlap_chars * 2`. Lý do: Whisper hay flip 「は/わ」, 「づ/ず」, hoặc kanji ↔ hiragana giữa 2 lần decode.
   - ngưỡng tối thiểu `min_overlap_chars = 6-10`,
   - ưu tiên overlap dài nhất và gần biên.

4. Tạo `merged_candidate`:
   - **case A — `new_text` là subset của `current_text`** (vd: faster-whisper với `vad_filter=True` bỏ 1 segment trống, hoặc decoder rút gọn): giữ nguyên `current_text`, không replace, không append. Chỉ tăng `stable_decode_count`.
   - **case B — overlap đủ ngưỡng**: `current_text + new_decode_text[overlap:]`.
   - **case C — decode mới là bản mở rộng hợp lệ của tail cũ** (`new_text[:k]` khớp prefix với `mutable_tail` với `k = min(len(mutable_tail), 20)`): replace tail bằng decode mới.
   - **case D — không tìm được overlap đáng tin**: phối hợp với endpoint signal ở mục 5.1.1:
     - nếu acoustic signal cũng cho thấy boundary (silence ≥ `silence_finalize_ms / 2` hoặc RMS đã rớt dưới `noise_floor + 4 dB`) → finalize utterance hiện tại + mở utterance mới với `new_text`,
     - ngược lại → giữ nguyên `current_text`, đánh dấu `low_confidence_revision`, đợi stride decode kế.

5. Tính `stable_prefix` giữa:
   - `previous_merged_candidate`
   - `current_merged_candidate`

   Lưu ý: trước khi compute `longest_common_prefix`, **strip / normalize trailing punctuation** ở điểm cắt (`、` `。` `,` `.` space). Whisper hay rewrite punctuation nhẹ giữa các decode; nếu so theo ký tự thô, prefix sẽ không bao giờ promote được.

6. Chuyển một phần từ `mutable_tail` sang `confirmed_prefix` nếu:
   - phần đó không đổi qua ít nhất `2` lần decode liên tiếp (so theo rule đã strip punctuation ở bước 5), hoặc
   - kết thúc bằng punctuation mạnh (`。` `！` `？`).

#### Pseudocode mức cao

```text
state = {
  confirmed_prefix,
  mutable_tail,
  previous_merged_text,
  stable_decode_count,
  low_confidence_count
}

new_text = normalize(asr_decode)         # NFKC + trim + collapse repeated punct
current_text = confirmed_prefix + mutable_tail

window_chars = max(80, ceil(stride_ms * 14 / 1000))
tail_slice = current_text[-window_chars:]
head_slice = new_text[:window_chars]

# Case A: new_text là subset của current_text
if new_text in current_text:
    merged = current_text
    stable_decode_count += 1
    return merged

# Case B: exact overlap, fallback fuzzy
overlap = longest_suffix_prefix_exact(tail_slice, head_slice)
if overlap < min_overlap_chars:
    overlap = longest_suffix_prefix_fuzzy(
        tail_slice, head_slice,
        max_norm_levenshtein=0.15,
        window=min_overlap_chars * 2,
    )

if overlap >= min_overlap_chars:
    merged = current_text + new_text[overlap:]
# Case C: decode mới mở rộng tail cũ
elif new_text.startswith(mutable_tail[: min(len(mutable_tail), 20)]):
    merged = confirmed_prefix + new_text
# Case D: không có overlap đáng tin → tham chiếu endpoint signal
else:
    if acoustic_boundary_detected(endpoint_state):
        finalize(active_utterance)
        open_new_utterance_with(new_text)
        return
    merged = current_text
    low_confidence_count += 1
    if low_confidence_count >= 2:
        # giữ draft, đợi stride kế hoặc force finalize nếu đạt hard_silence_ms
        ...

# Promote stable prefix (strip trailing punctuation trước khi so)
stable_prefix = longest_common_prefix(
    strip_trailing_punct(previous_merged_text),
    strip_trailing_punct(merged),
)

if stable_prefix grew and remained unchanged for >= 2 decodes:
    move stable part into confirmed_prefix
    keep the rest in mutable_tail
```

#### Tại sao chọn confirmed prefix + mutable tail

Với ASR streaming, phần đầu câu thường ổn định sớm hơn phần cuối.

Nếu toàn bộ transcript đều mutable:

- UI sẽ nhảy nhiều,
- translation scheduler khó biết khi nào đủ ngữ cảnh,
- time/segment boundary sẽ không ổn định.

Nếu tách prefix ổn định ra sớm:

- phần đầu câu giữ nguyên,
- chỉ phần đuôi còn revise,
- translation có thể dựa vào "stable enough transcript" thay vì chờ full final.

#### Fallback an toàn

Nếu overlap confidence thấp liên tiếp `>= 2` lần:

- không append bừa,
- giữ utterance ở trạng thái draft,
- chờ thêm một stride decode nữa,
- hoặc force finalize utterance hiện tại rồi mở utterance mới nếu acoustic signal cũng cho thấy boundary mới.

### 5.1.3 Kết luận thực thi trước Phase A

Trước khi viết `active_utterance` state machine đầy đủ, cần chốt và code spike cho:

1. hàm `compute_endpoint_signal(...)`
2. hàm `merge_overlap_decode(current_text, new_text, state)`

Chỉ khi 2 hàm này cho output đủ ổn trên sample YouTube / mic thật thì mới đáng đầu tư tiếp vào:

- event protocol mới,
- UI reconciliation theo `utterance_id`,
- translation scheduler theo revision.

## 5.2 Tầng 2: Translation Scheduler theo ngữ cảnh

Translation không nên bắn ra ở mọi lần update transcript.

### Input cho scheduler — không phải `current_text` thô

Scheduler **không** dịch trên `current_text = confirmed_prefix + mutable_tail` thô. Lý do: `mutable_tail` còn oscillate, dịch trên đó sẽ tạo re-translation rác và đốt CPU Gemma local.

Đầu vào cho mỗi lần dịch là:

```text
translate_input = confirmed_prefix + stable_portion_of_mutable_tail
```

Trong đó `stable_portion_of_mutable_tail` là phần đầu của `mutable_tail` đã không đổi qua **≥ 1 lần decode liên tiếp** (yếu hơn ngưỡng promote sang `confirmed_prefix` là 2 lần — chấp nhận hơn vì translation revise được).

### Policy đề xuất

#### Draft translation

Chỉ chạy khi thỏa ít nhất một điều kiện trên `translate_input`:

- `len(translate_input) >= 15-25` ký tự tiếng Nhật, hoặc
- `confirmed_prefix` vừa kết thúc bằng punctuation mạnh (`。` `！` `？`), hoặc
- `translate_input` không đổi trong `2500-4000 ms`.

#### Re-translation

Chỉ chạy lại khi:

- `confirmed_prefix` tăng thêm ≥ `8-12` ký tự so với lần dịch trước (không tính `mutable_tail`), hoặc
- cuối câu trong `translate_input` thay đổi theo hướng làm đổi nghĩa (vd: thêm động từ phủ định ở cuối), hoặc
- utterance được finalize.

Có **rate limiter cứng**: tối đa 1 re-translate mỗi `3000 ms` cho cùng một utterance, kể cả khi điều kiện trên thỏa nhiều lần. Nếu request mới đến trong khi translate trước chưa xong → coalesce, chỉ giữ request mới nhất.

#### Final translation

Bắt buộc chạy lại một lần khi utterance chuyển sang `finalized`, **bypass rate limiter**.

### Tại sao cần policy này

Tiếng Nhật thường:

- giữ động từ / kết luận ở cuối,
- có nhiều mệnh đề nối,
- fragment đầu câu thường không đủ để dịch tự nhiên sang tiếng Việt.

Nên "dịch chậm hơn một chút nhưng đủ ngữ cảnh" là hướng đúng hơn "dịch tức thì nhưng vụn".

## 5.3 Tầng 3: UI model theo `utterance_id`

Frontend cần bỏ cách match bằng nội dung gần đúng.

### Nên đổi sang event model như sau

```json
{ "type": "utterance_started", "utterance_id": "u_001", "started_at_ms": 1712345678 }
{ "type": "transcript_updated", "utterance_id": "u_001", "revision": 3, "text": "..." }
{ "type": "translation_updated", "utterance_id": "u_001", "revision": 1, "text": "..." }
{ "type": "utterance_finalized", "utterance_id": "u_001" }
```

### UI behavior đề xuất

Mỗi utterance chỉ có **một card**:

- time: lấy từ `started_at_ms`,
- original JA: cập nhật dần,
- translation VI: chỉ xuất hiện khi có đủ ngữ cảnh,
- status chip:
  - `Listening`
  - `Transcript draft`
  - `Translating`
  - `Final`

### Những gì nên bỏ hoặc giảm hiển thị

- Không nên hiện `Speaker: Unknown` nếu hệ thống chưa có speaker thật.
- Không nên hiện `Gateway`/`Local` quá to hơn nội dung chính.
- Không nên tạo card mới chỉ vì transcript thay đổi revision.

## 5.4 Tầng 4: Time display theo utterance

### Đề xuất

- Ghi `started_at_ms` khi sidecar mở utterance mới.
- UI chỉ hiển thị một time cho utterance đó.
- Nếu transcript được revise 3-4 lần thì time vẫn giữ nguyên.

### Kết quả

Người dùng đọc sẽ hiểu:

- đây là một đoạn nói kéo dài từ mốc nào,
- không bị nhầm mỗi lần revise là một đoạn mới.

## 6. Tech stack hiện tại có đáp ứng được không?

## 6.1 Câu trả lời ngắn

**Có thể đáp ứng phần lớn yêu cầu với stack hiện tại, nhưng chưa đủ nếu giữ nguyên implementation hiện tại.**

Stack hiện tại:

- Tauri 2
- Rust audio capture
- Python sidecar
- `mlx-whisper` / `faster-whisper`
- `llama-cpp-python` cho Gemma local

đủ để làm:

- capture real-time,
- utterance buffering,
- delayed translation,
- re-translation,
- UI cập nhật theo revision.

## 6.2 Những gì stack hiện tại làm được ngay

1. **Gemma 3 làm translator chính**
   - Đã có profile `gemma3_local`.
   - Runtime settings hiện tại đã đổi được.
   - Nhưng nên chỉ translate sau khi transcript ổn định, nếu không latency và chất lượng sẽ không tốt.

2. **Delayed translation**
   - Có thể làm hoàn toàn trong `scripts/local_pipeline.py`.

3. **Re-translation**
   - Có thể làm trong sidecar bằng cách giữ `active_utterance` và `revision`.

4. **Time display theo utterance**
   - Có thể làm nếu backend gửi `utterance_id` và `started_at_ms`.

## 6.3 Những gì stack hiện tại chưa mạnh

### A. Endpointing / VAD cho utterance boundary

Hiện tại codebase chưa có VAD chuyên dụng.

Trước khi có VAD, tài liệu này chốt phương án tạm:

- RMS dBFS thích ứng,
- text stability,
- punctuation / max duration,

thành một hybrid endpoint heuristic.

Nếu chỉ dùng:

- fixed window,
- punctuation heuristic,
- độ dài text,

thì vẫn cải thiện được nhiều, nhưng chưa thật ổn ở audio lẫn tiếng ồn / câu ngập ngừng.

### B. Timestamps / token alignment

Adapter `KotobaWhisperAsr` hiện tại chỉ lấy `result["text"]`.
Nó chưa đẩy word timestamps / segment timestamps lên pipeline.

Nếu muốn UI tốt hơn nữa:

- cần adapter lấy được `segments` / `timestamps`,
- hoặc chuyển engine chính sang `faster-whisper` cho case cần timing ổn định hơn.

### C. Speaker diarization

Pain point hiện tại có `Speaker: Unknown`, nhưng thực ra hệ thống chưa có speaker detection thật.

Muốn giải quyết bài bản cần thêm:

- `pyannote.audio`, hoặc
- separation/diarization stack khác,
- hoặc kiến trúc capture tách riêng nguồn mic và system với metadata rõ hơn.

Điều này **không phải thứ stack hiện tại giải quyết sẵn**.

## 6.4 Những gì nên bổ sung nếu muốn chất lượng production

### Khuyến nghị bổ sung

1. **VAD / endpoint detector**
   - `silero-vad` hoặc
   - `webrtcvad`

2. **Utterance state machine**
   - tự viết trong sidecar, không cần dependency lớn.

3. **Stable event protocol**
   - thêm `utterance_id`, `revision`, `status`, `started_at_ms`.

4. **UI reconciliation theo ID**
   - bỏ fuzzy match bằng substring.

5. **Optional sentence post-processor**
   - để gộp / làm sạch punctuation tiếng Nhật trước khi translate.

## 7. Hướng giải pháp chi tiết theo pain point

## 7.1 Pain point 1: "Speech to text phải ra câu dài có nghĩa"

### Hướng xử lý

- Tăng ASR window lên 4-6 giây.
- Dùng stride ngắn hơn window thay vì finalize ngay mỗi 1.5 giây.
- Gom nhiều revision của transcript vào cùng một utterance.
- Chỉ finalize khi silence đủ lâu hoặc max utterance duration chạm ngưỡng.

### Nếu chỉ sửa tối thiểu

Chỉ cần:

- đổi `FrameBuffer.window_ms`,
- thêm `active_utterance`,
- không emit `result` là final ngay,

đã có thể cải thiện đáng kể.

### Nếu muốn tốt hơn nữa

Thêm VAD để boundary ổn định hơn.

## 7.2 Pain point 2: "Translate nên đợi đủ ngữ cảnh, có thể dịch lại"

### Hướng xử lý

- Tách transcript pipeline và translation pipeline.
- Translation chạy theo debounce / threshold.
- Cho phép `draft translation` rồi `final translation`.

### Đề xuất event UI

```text
Transcript draft
Translation pending
Translation draft
Translation final
```

### Gemma 3 làm model chính có khả thi không?

**Có**, nhưng:

- nên coi nó là translator của utterance, không phải translator của fragment 1-2 giây,
- nếu chạy quá dày, `llama-cpp-python` trên local sẽ tốn CPU/RAM và tạo cảm giác chậm.

Do đó, nếu dùng Gemma local làm primary:

- càng cần delayed translation,
- càng nên có re-translate theo revision thay vì dịch mọi fragment.

## 7.3 Pain point 3: "Time display chỉ nên hiện khi đủ ngữ cảnh / đoạn mới"

### Hướng xử lý

- Time lấy tại thời điểm sidecar quyết định mở utterance mới.
- UI không tạo time mới ở mỗi lần update transcript/translation.
- Một utterance có nhiều revision nhưng chỉ một time anchor.

## 8. Đề xuất thay đổi file theo module

### Backend / sidecar

- `scripts/asr/endpoint.py` **(mới)**
  - chứa hàm `compute_endpoint_signal(pcm_batch, state) -> EndpointSignal`,
  - quản lý `noise_floor_db` (adaptive + freeze policy), `smoothed_rms_db`, `silence_accum_ms`, `prefill_audio_ring`,
  - phải có unit test với fixture audio JA + silence segment thật trước khi tích hợp vào pipeline.

- `scripts/asr/dedupe.py` **(mới)**
  - chứa hàm `merge_overlap_decode(current_text, new_text, state) -> MergeResult`,
  - chứa helper: `normalize_nfkc`, `longest_suffix_prefix_exact`, `longest_suffix_prefix_fuzzy`, `strip_trailing_punct`,
  - quản lý `confirmed_prefix`, `mutable_tail`, `previous_merged_text`, `stable_decode_count`, `low_confidence_count`,
  - phải có unit test với fixture transcript thật (sample các decode liên tiếp từ 1 utterance JA dài) trước khi tích hợp.

- `scripts/asr/base.py`
  - tăng window, thêm option stride/window profile,
  - cho phép overlap decode mà không tự overlap trong `FrameBuffer` (overlap reconciliation chuyển sang `dedupe.py`).

- `scripts/local_pipeline.py`
  - thêm `active_utterance` state machine, kết hợp signal từ `endpoint.py` và `dedupe.py`,
  - tách transcript update và translation scheduler (scheduler dùng `confirmed_prefix + stable_portion_of_mutable_tail` làm input, có rate limiter + coalesce),
  - thêm event protocol theo `utterance_id` (`utterance_started` / `transcript_updated` / `translation_updated` / `utterance_finalized`).

- `scripts/asr/kotoba_whisper.py`
  - nếu thư viện cho phép, lấy segment/timestamp thay vì text thuần.

- `scripts/asr/whisper_turbo.py`
  - tận dụng segment output rõ hơn cho timing / finalize,
  - đã có `vad_filter=True` — có thể đẩy segment timestamps lên endpoint signal phụ.

- `scripts/translate/router.py`
  - giữ như translator backend,
  - không nên là nơi quyết định utterance boundary.

### Frontend

- `src/js/app.js`
  - subscribe event mới theo utterance

- `src/js/ui.js`
  - đổi từ append card theo text sang update card theo `utterance_id`
  - render status gọn hơn
  - time theo utterance start

- `src/js/settings.js`
  - có thể thêm settings nâng cao cho:
    - translation delay
    - silence finalize
    - mode `live` vs `contextual`

- `src-tauri/src/settings.rs`
  - thêm schema nếu muốn persist các tuning knobs

## 9. Phân kỳ triển khai khuyến nghị

## Phase A - Ổn định transcript theo utterance

Mục tiêu:

- giảm fragment ngắn,
- giảm duplicate,
- có time anchor đúng.

Việc làm:

0. chốt và spike:
   - `compute_endpoint_signal(...)`
   - `merge_overlap_decode(...)`
1. tăng ASR window,
2. thêm `active_utterance`,
3. emit `utterance_id`,
4. update UI theo ID.

## Phase B - Translation theo ngữ cảnh

Mục tiêu:

- dịch chậm hơn nhưng dễ hiểu hơn.

Việc làm:

1. thêm debounce / threshold cho translation,
2. thêm re-translate khi transcript thay đổi đủ lớn,
3. chốt final translation khi utterance finalize.

## Phase C - Nâng chất lượng boundary

Mục tiêu:

- ít cắt nhầm câu,
- ít giữ quá lâu.

Việc làm:

1. thêm VAD / endpoint detector,
2. tune riêng cho system audio vs mic.

## Phase D - UX polish

Mục tiêu:

- ít metadata thừa,
- dễ đọc trên overlay,
- ưu tiên nội dung hơn trạng thái kỹ thuật.

Việc làm:

1. ẩn `Speaker: Unknown`,
2. giảm prominence của badge engine,
3. một card một utterance,
4. chỉ show latest finalized / active revisions hợp lý.

## 10. Acceptance criteria đề xuất

Khi phát một video tiếng Nhật trên YouTube:

1. Một câu dài 5-12 giây không bị bẻ thành 3-5 card gần giống nhau.
2. Transcript tiếng Nhật xuất hiện trước ở dạng draft, rồi ổn định thành một câu có nghĩa.
3. Translation có thể xuất hiện chậm hơn 2-5 giây, nhưng đọc tự nhiên hơn.
4. Nếu transcript được mở rộng, translation được cập nhật lại tại cùng card cũ.
5. Mỗi utterance chỉ có một timestamp.
6. UI không hiển thị `Speaker: Unknown` trừ khi thật sự có diarization.

## 11. Kết luận

Pain point hiện tại **không phải do audio capture thất bại**, mà chủ yếu do mô hình dữ liệu và chiến lược streaming còn quá "chunk-oriented" thay vì "utterance-oriented".

Nếu tiếp tục giữ:

- cửa sổ ASR ngắn,
- dịch ngay theo từng fragment,
- UI append theo text,

thì rất khó đạt trải nghiệm đọc tốt cho YouTube hoặc meeting dài.

Ngược lại, nếu chuyển sang:

- utterance buffer,
- delayed translation,
- re-translation,
- stable segment identity,

thì tech stack hiện tại vẫn đủ để xử lý phần lớn yêu cầu mà chưa cần đổi nền tảng.

Phần nên bổ sung sớm nhất là:

1. **endpoint heuristic tạm thời khi chưa có VAD**
2. **overlap dedupe / merge strategy**
3. **utterance aggregator + translation scheduler**

Nếu muốn chất lượng tốt hơn nữa ở boundary, cần thêm **VAD / endpointing** chuyên dụng.
