# Meeting Translator — Mô tả kiến trúc & hướng triển khai

> Tài liệu này mô tả kiến trúc mục tiêu cho ứng dụng `meeting-translator`, dựa trên kinh nghiệm triển khai từ `my-translator` và các ghi chú PoC trong `meeting-translator-PoC`. Use case chính: nghe audio cuộc họp với khách Nhật, chuyển giọng nói tiếng Nhật thành text, dịch sang tiếng Việt và hiển thị nhanh trên overlay.

---

## 1. Kiến trúc tổng thể

```
┌──────────────────────────────────────────────────────────────────────────┐
│                    Tauri 2 App (meeting overlay window)                  │
│                                                                          │
│   Frontend (WebView, src/)            Backend (Rust, src-tauri/)         │
│   ┌──────────────────────────┐        ┌──────────────────────────────┐   │
│   │ index.html               │        │ lib.rs / main.rs             │   │
│   │ js/app.js (controller)   │ <──────│   • register tauri commands  │   │
│   │ js/local-pipeline-client │  IPC   │   • manage settings/state    │   │
│   │ js/ui.js (TranscriptUI)  │ Channel│ commands/audio.rs            │   │
│   │ js/settings.js           │        │ commands/local_pipeline.rs   │   │
│   └──────────────────────────┘        │ commands/transcript.rs       │   │
│                                       │ commands/settings.rs         │   │
│                                       │ audio/system_audio.rs (mac)  │   │
│                                       │ audio/wasapi.rs (win)        │   │
│                                       │ audio/microphone.rs (cpal)   │   │
│                                       └──────────────────────────────┘   │
└──────────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
                      Python / local sidecar
                              │
           ┌──────────────────┴──────────────────┐
           ▼                                     ▼
  Local ASR adapter                       Translation Router
  - primary: Kotoba-Whisper               - primary: self-hosted LLM Gateway
    MLX hoặc faster/distilled             - fallback: local Gemma 3
  - fallback: Whisper large-v3-turbo      - context/glossary injection
```

Tauri 2 vẫn là khung chính giống `my-translator`: **Rust** xử lý capability native như bắt system audio/microphone, quản lý process sidecar và lưu file; **WebView** render UI overlay bằng HTML/CSS/JS. Hai phía giao tiếp qua `invoke()` và `tauri::ipc::Channel`.

Khác biệt lớn so với `my-translator`: `meeting-translator` không phải tool dịch/TTS đa năng. Ứng dụng tập trung vào một workflow hẹp:

1. Bắt audio cuộc họp.
2. Speech-to-text tiếng Nhật.
3. Dịch text tiếng Nhật sang tiếng Việt.
4. Hiển thị overlay để người dùng theo kịp meeting.
5. Lưu transcript Markdown để xem lại.

---

## 2. Product scope

### Use case chính

- Người dùng join Google Meet, Microsoft Teams, Zoom hoặc cuộc họp tương tự.
- Audio chủ yếu là khách Nhật nói.
- Mục tiêu là hiểu nhanh nội dung để theo kịp cuộc họp, không phải tạo transcript pháp lý hoàn hảo.
- Latency dịch `2-5 giây` được chấp nhận.
- UI là popup/overlay nhỏ, luôn nổi, dễ đọc trong lúc đang họp.

### V1 cần làm

- Capture audio từ `system audio`, `microphone`, hoặc `both`.
- Chạy ASR local để chuyển tiếng Nhật thành transcript.
- Dịch `JA -> VI` bằng LLM Gateway do team tự host.
- Fallback sang Gemma 3 local khi gateway lỗi hoặc khi cần chế độ bảo mật hơn.
- Hiển thị bản dịch tiếng Việt, có thể bật/tắt original tiếng Nhật.
- Lưu transcript local thành Markdown.

### V1 không làm

- Không cần TTS đọc bản dịch.
- Không cần two-way translation đầy đủ như `my-translator`.
- Không cần Soniox trong happy path.
- Không cần login/auth/backend app riêng.
- Không tích hợp calendar, note-taking, action extraction ở phase đầu.

---

## 3. Runtime flow chính

```
[Google Meet / Teams / Zoom audio] + [microphone optional]
        │
        ▼
[Rust audio capture]
        │  - system audio: ScreenCaptureKit (macOS) / WASAPI loopback (Windows)
        │  - microphone: cpal
        │  - both: merge system + mic vào một stream
        │  - chuẩn hoá: PCM s16le, 16 kHz, mono
        │  - batch khoảng 200 ms trước khi gửi qua IPC
        ▼
[Frontend controller]
        │  nhận PCM qua Tauri Channel
        ▼
[Local sidecar]
        │
        ├─► [ASR adapter]
        │      - primary: Kotoba-Whisper bản MLX hoặc faster/distilled
        │      - fallback: Whisper large-v3-turbo
        │      - output: finalized/provisional JA segments
        │
        └─► [Translation Router]
               - primary: LLM Gateway self-hosted
               - fallback: Gemma 3 local
               - input: text JA + context/glossary
               - output: text VI
        ▼
[Overlay UI]
        │  hiển thị translation, original optional, speaker label nếu có
        ▼
[Transcript persistence]
        lưu Markdown local khi stop hoặc khi user yêu cầu
```

Sequence khi user bấm **Start**:

1. Frontend load settings và kiểm tra local runtime.
2. Rust start audio capture theo source user chọn.
3. Rust gửi PCM batch qua `Channel<Vec<u8>>`.
4. Frontend forward PCM sang local sidecar.
5. ASR local tạo transcript tiếng Nhật theo segment.
6. Translation Router gọi LLM Gateway với timeout tối đa khoảng `5000 ms`.
7. Nếu gateway timeout/lỗi, router gọi Gemma 3 local cho segment đó.
8. UI render bản dịch tiếng Việt, optionally render original tiếng Nhật.
9. Khi **Stop**, app stop capture, stop sidecar và lưu transcript Markdown.

---

## 4. Audio capture

Phần audio có thể reuse phần khó nhất từ `my-translator`:

| Nguồn | Module | Vai trò |
|---|---|---|
| System audio macOS | `audio/system_audio.rs` | Dùng ScreenCaptureKit để bắt audio đang phát từ meeting app/browser. |
| System audio Windows | `audio/wasapi.rs` | Dùng WASAPI loopback để bắt audio đầu ra. |
| Microphone | `audio/microphone.rs` | Dùng `cpal` để bắt giọng người dùng. |
| Audio command bridge | `commands/audio.rs` | Start/stop capture, merge source `both`, batch PCM và forward qua Tauri Channel. |

Định dạng chuẩn hoá cho pipeline:

- `PCM s16le`
- `16 kHz`
- `mono`
- batch khoảng `200 ms`

Nguồn `both` hữu ích khi:

- `system audio` nghe khách Nhật qua loa/headset.
- `microphone` ghi lại phản hồi của người dùng.
- Phase đầu có thể vẫn gom chung stream; speaker attribution theo voice/tone đưa vào plan nghiên cứu nếu chưa đủ tin cậy.

---

## 5. Speech-to-text

ASR nên chạy local để đảm bảo audio cuộc họp không rời khỏi máy người dùng. Scope ASR của `meeting-translator` chỉ giữ 2 lựa chọn: Kotoba-Whisper làm primary và Whisper large-v3-turbo làm fallback.

### Engine đề xuất

| Engine | Trạng thái | Lý do |
|---|---|---|
| `kotoba_whisper` | Primary | Ưu tiên bản MLX nếu có runtime ổn định; nếu chưa, dùng bản faster/distilled qua `faster-whisper`/CTranslate2. Phù hợp nhất với tiếng Nhật meeting. |
| `whisper_large_v3_turbo` | Fallback | Model Whisper generic đã phổ biến, dễ giữ làm đường dự phòng khi Kotoba-Whisper chưa sẵn sàng hoặc gặp lỗi runtime. |

### Output contract

Sidecar gửi event JSON về frontend:

```json
{ "type": "ready" }
{ "type": "status", "message": "loading asr model" }
{ "type": "partial", "text": "..." }
{ "type": "result", "original": "...", "language": "ja", "speaker": null, "timing": { "asr_ms": 820 } }
{ "type": "error", "message": "..." }
```

Speaker diarization không phải yêu cầu bắt buộc của V1. Nếu ASR/runtime có thể phân biệt speaker đủ tốt thì UI hiển thị speaker label; nếu chưa, ghi rõ là `Unknown` hoặc bỏ label và đưa diarization vào phase nghiên cứu.

---

## 6. Translation Router

Translation là điểm khác biệt quan trọng so với bản PoC local-only: `meeting-translator` dùng **LLM Gateway tự host làm primary**, fallback sang **Gemma 3 local**.

### Policy

- Primary engine: `llm_gateway_with_local_fallback`.
- Gateway timeout mặc định: `5000 ms`.
- Không retry gateway nhiều lần trong cùng segment để tránh vượt latency.
- Fallback sang Gemma 3 local khi:
  - gateway timeout;
  - HTTP `5xx`;
  - lỗi network/DNS/TLS;
  - response rỗng hoặc parse fail;
  - circuit breaker đang mở.
- Circuit breaker:
  - sau `3` lỗi liên tiếp, tạm dùng local trong `30s`;
  - sau cooldown, probe gateway lại bằng segment tiếp theo.

### Trust boundary

```
+-------------------------- USER MACHINE --------------------------+
|                                                                  |
|  Audio capture -> Local ASR -> JA transcript text                 |
|                                  │                               |
|                                  ▼                               |
|                          Translation Router                      |
|                         ┌────────┴────────┐                      |
|                         ▼                 ▼                      |
|                  Local Gemma 3      HTTPS Gateway                |
|                                                                  |
+-----------------------------------┬------------------------------+
                                    │
                                    ▼
                         Self-hosted LLM Gateway
                         team-controlled server
```

Chỉ text transcript tiếng Nhật, context và glossary được gửi tới gateway. Audio/PCM không gửi ra ngoài. Với meeting nhạy cảm, có thể chọn profile `gemma3_local` để full-local.

### Prompt định hướng

Router nên dùng prompt ổn định, ngắn và deterministic:

- Dịch từ tiếng Nhật sang tiếng Việt.
- Giữ nguyên tên riêng, tên dự án, ticket ID, URL, command.
- Không tự thêm nội dung không có trong original.
- Ưu tiên dễ hiểu trong bối cảnh meeting kỹ thuật/business.
- Nếu câu chưa đủ ngữ cảnh, dịch sát nghĩa và không đoán quá xa.

Context/glossary được inject vào request:

- `meeting_topic`
- `project_name`
- `participants`
- `domain_terms`
- `translation_terms`
- `recent_segments` khoảng 3-5 cặp original/translation gần nhất.

---

## 7. Settings & persistence

Settings nên tối giản hơn `my-translator`.

### Settings chính

- Audio source: `system` / `microphone` / `both`.
- ASR engine: `kotoba_whisper` / `whisper_large_v3_turbo`.
- Translation engine:
  - `llm_gateway_with_local_fallback` (default);
  - `llm_gateway`;
  - `gemma3_local`.
- Gateway:
  - base URL;
  - model name;
  - timeout;
  - API key reference nếu cần, ưu tiên keychain thay vì plaintext.
- Local Gemma 3:
  - model path;
  - runtime/device;
  - quantization profile.
- Display:
  - font size;
  - max visible lines/chars;
  - show/hide original JA;
  - compact mode;
  - always-on-top.
- Meeting context/glossary.

### Transcript

Mỗi session lưu Markdown local:

```markdown
---
date: 2026-04-30
duration: 00:42:10
source_lang: ja
target_lang: vi
audio_source: system
asr_engine: kotoba_whisper
translation_engine: llm_gateway_with_local_fallback
segments: 128
---

## Transcript

### 10:03:21

**JA:** ...

**VI:** ...
```

Transcript chỉ lưu local, không cần server storage. UI có thể thêm nút Copy/Open folder giống `my-translator`.

---

## 8. UI/UX overlay

Giao diện nên là meeting companion, không phải dashboard.

### View chính

- Overlay nhỏ, luôn nổi, có thể pin/unpin.
- Bản dịch tiếng Việt là nội dung chính.
- Original tiếng Nhật là optional, dùng để debug hoặc kiểm chứng.
- Trạng thái rõ ràng:
  - listening;
  - transcribing;
  - translating;
  - gateway fallback;
  - local-only.

### Controls cần có

- Start/Stop.
- Audio source selector.
- Show/hide original.
- Copy current transcript.
- Open transcript folder.
- Settings.
- Compact mode.

### Controls không cần ở V1

- TTS provider.
- Two-way translation selector.
- Language pair phức tạp.
- Auto-update UI nếu chưa cần distribution rộng.

---

## 9. Reuse từ `my-translator`

| Thành phần | Mức reuse | Ghi chú |
|---|---|---|
| Tauri 2 app shell | Cao | Giữ mô hình Rust backend + WebView frontend. |
| Audio capture Rust | Cao | Đây là phần native khó nhất, nên reuse tối đa. |
| Audio command bridge | Cao | Reuse batch 200 ms và Tauri Channel. |
| Transcript UI renderer | Trung bình-cao | Giữ original/translation/provisional, giản lược phần language/two-way nếu không cần. |
| Transcript persistence | Cao | Lưu Markdown local phù hợp cả hai app. |
| Local sidecar pattern | Cao | Reuse mô hình spawn process, stdin/stdout JSON, lifecycle start/stop. |
| Soniox client | Thấp | Không nằm trong happy path của app mới. |
| TTS modules | Không dùng V1 | Bỏ để tránh scope creep và feedback loop. |
| Settings tabs lớn | Trung bình | Rút gọn thành settings phục vụ meeting. |

---

## 10. Roadmap triển khai

### Phase 1 — Meeting translator usable

- Port Tauri shell và overlay.
- Reuse audio capture `system` / `mic` / `both`.
- Tích hợp local ASR default cho tiếng Nhật.
- Tích hợp Translation Router với LLM Gateway primary và Gemma 3 fallback.
- Lưu transcript Markdown.
- Test thực tế với Google Meet / Teams.

### Phase 2 — Chất lượng meeting

- Glossary theo project/domain.
- Context template cho từng khách hàng/dự án.
- Rolling context để dịch nhất quán thuật ngữ.
- Highlight đoạn ASR confidence thấp nếu engine hỗ trợ.
- Tối ưu latency p95 dưới `5s`.

### Phase 3 — Speaker & meeting intelligence

- Nghiên cứu speaker diarization theo voice/tone.
- Tách khách hàng/người dùng nếu audio source cho phép.
- Summary sau họp.
- Action item extraction.
- Export format cho note nội bộ.

---

## 11. Tóm tắt hướng triển khai

- Dùng Tauri 2 giống `my-translator` vì đã chứng minh được khả năng bắt audio native và làm overlay desktop.
- Audio capture local, chuẩn hoá về `PCM s16le / 16kHz / mono`.
- ASR chạy local để không gửi audio meeting ra ngoài.
- Dịch text `JA -> VI` bằng LLM Gateway tự host, fallback Gemma 3 local.
- Không thêm TTS và không mở rộng thành translation tool đa năng ở V1.
- UI ưu tiên đọc nhanh trong meeting: bản dịch tiếng Việt là trung tâm, original tiếng Nhật optional.
- Transcript lưu local dưới dạng Markdown để review sau họp.
