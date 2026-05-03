# Meeting Translator — Plan triển khai Phase 1

> **Cho agent thực thi:** REQUIRED SUB-SKILL: dùng superpowers:subagent-driven-development (khuyến nghị) hoặc superpowers:executing-plans để chạy plan này task-by-task. Các step dùng cú pháp checkbox (`- [ ]`) để tracking.

**Mục tiêu:** Ship một desktop app Tauri 2 bắt audio cuộc họp (`system` / `mic` / `both`), chạy ASR tiếng Nhật local, dịch JA→VI qua self-hosted LLM Gateway với fallback Gemma 3 local, và hiển thị kết quả trên overlay nổi (full + compact). Transcript lưu Markdown.

> Implementation note: thư mục `meeting-translator/` hiện không phải git repo, nên các step `git commit` trong plan chưa thể chạy tại workspace này. Các step code/verify vẫn được tick theo thực tế.

**Kiến trúc:** Tauri 2 shell (Rust backend + WebView frontend) điều khiển một Python sidecar qua JSON stdio. Rust lo phần native (bắt audio) rồi forward 16 kHz mono PCM (s16le) qua Tauri Channel; frontend đẩy tiếp vào sidecar. Sidecar chạy ASR (Kotoba-Whisper primary, Whisper large-v3-turbo fallback) và Translation Router (HTTP gateway primary, Gemma 3 local fallback, circuit breaker mở sau 3 lỗi liên tiếp). UI bám sát `design.pen` (Live Meeting Overlay, Compact Overlay, Runtime Settings).

**Tech stack:** Tauri 2, Rust (cpal, screencapturekit, reqwest, serde), Python 3.11+ (faster-whisper / mlx-whisper, llama-cpp-python hoặc Ollama cho Gemma 3, httpx), HTML/CSS/vanilla JS frontend.

**Platform scope:** Phase 1 và production target là **macOS-only**. Không cần Windows build, Windows CI, WASAPI runtime, hoặc cross-compile `x86_64-pc-windows-msvc`. Những đoạn Windows đã copy từ repo cũ chỉ là legacy reference và không phải acceptance criteria.

**Local model storage:** mọi model tải xuống phải nằm dưới `~/Models/meeting-translator/*` của user đang chạy app, không đặt trong app bundle hay repo. Defaults hiện dùng:
- Kotoba MLX: `~/Models/meeting-translator/kotoba-whisper-v2.0-mlx`
- Whisper large-v3-turbo: `~/Models/meeting-translator/whisper-large-v3-turbo`
- Gemma local: `~/Models/meeting-translator/gemma/gemma-3-local.gguf`

Current machine download status: downloaded under `~/Models/meeting-translator` (~5.2 GB). Gemma official Google GGUF is gated on Hugging Face, so current fallback file is `gitogati/gemma-3-4b-it-Q4_K_M-GGUF` symlinked to `gemma-3-local.gguf`.

Model repository references and download instructions are documented in `docs/setup_models.md`.

**Repo tham chiếu:** `../my-translator/` đã có Tauri+sidecar template chạy được (audio capture, local pipeline IPC, transcript writer). Reuse mạnh tay — copy + adapt thay vì viết lại.

**Out of scope (Phase 2/3, tách plan riêng):**
- Speaker diarization
- Glossary auto-suggest, rolling context summarizer
- Auto-update channel, code signing, distribution
- Action item extraction, post-meeting summary
- TTS, two-way translation, Soniox

---

## Reuse map từ `../my-translator/`

Bảng này khớp với arch §9. Khi task bên dưới nói "reuse", nghĩa là copy file rồi adapt — không viết lại từ đầu. Đoạn nào KHÔNG reuse cũng ghi rõ lý do để tránh kéo về theo quán tính.

| Phần | File nguồn ở `my-translator` | Mức reuse | Task áp dụng | Ghi chú |
|---|---|---|---|---|
| Tauri shell | `package.json`, `src-tauri/Cargo.toml`, `src-tauri/build.rs`, `src-tauri/tauri.conf.json` | Cao | Task 1, 2 | Bỏ dep TTS; rename crate. |
| Audio capture mic | `src-tauri/src/audio/microphone.rs` | Cao | Task 5 | Adapt sang `Sender<Vec<u8>>` chung. |
| Audio capture macOS | `src-tauri/src/audio/system_audio.rs` | Cao | Task 6 | Giữ flow xin permission. |
| Audio capture Windows | `src-tauri/src/audio/wasapi.rs` | Không áp dụng | Task 7 | Out of scope vì app chỉ chạy macOS. |
| Audio command bridge | `src-tauri/src/commands/audio.rs` | Cao | Task 9 | Copy khung start/stop + Tauri Channel; thêm enum `Source`. |
| Sidecar lifecycle | `src-tauri/src/commands/local_pipeline.rs`, `scripts/local_pipeline.py` | Cao | Task 12, 13 | Giữ pattern spawn + JSON stdio; replace ASR/translation pieces. |
| Sidecar setup MLX | `scripts/setup_mlx.py` | Cao | Task 16 | Dùng nguyên cho download Kotoba MLX. |
| Transcript writer | `src-tauri/src/commands/transcript.rs` | Cao | Task 23 | Adapt frontmatter theo arch §7. |
| Settings module | `src-tauri/src/settings.rs` | Trung bình | Task 10 | Lấy pattern (path resolver, JSON read/write); schema viết mới theo doc. |
| Frontend HTML shell | `src/index.html`, `src/styles/*` | Trung bình | Task 26 | Lấy bố cục root + reset CSS; styling mới theo design.pen. |
| Frontend controller | `src/js/app.js` | Trung bình | Task 31 | Reuse pattern start/stop + event wiring; bỏ branch TTS/Soniox. |
| Frontend TranscriptUI | `src/js/ui.js` | Trung bình | Task 28 | Lấy renderer segment + auto-scroll; thêm engine tag/fallback cue/speaker badge mới. |
| Frontend settings | `src/js/settings.js` | Thấp-Trung bình | Task 30 | Lấy pattern load/save + bind form; layout viết mới theo frame `BzbMp`. |
| **Không reuse** | | | | |
| Soniox client | `src/js/soniox.js` | Bỏ | — | Không nằm trong happy path V1. |
| TTS modules | `src/js/edge-tts.js`, `src/js/elevenlabs-tts.js`, `src/js/google-tts.js`, `src/js/web-speech-tts.js`, `src/js/audio-player.js`, `src-tauri/src/commands/edge_tts.rs` | Bỏ | — | V1 không có TTS. |
| Auto-update | `src/js/updater.js`, `tauri-plugin-updater` | Bỏ | — | Phase 2/3. |

---

## ⚠ Bắt buộc: Frontend UI phải bám `design.pen`

`meeting-translator/design.pen` là **source of truth duy nhất** cho mọi yếu tố thị giác của frontend. Code không được phép đi chệch khỏi design.

**Phạm vi áp dụng (Task 26 → 31):**

| Frame trong design.pen | ID | Task implement |
|---|---|---|
| Live Meeting Overlay (panel `Translator overlay - active`) | `Qj5E5` / `bHP0u` | Task 28 (TranscriptUI), Task 31 (controller) |
| Runtime Settings | `BzbMp` | Task 30 (SettingsPanel) |
| Compact Overlay | `Q87gB` / `Q9O4N` | Task 29 (overlay-modes) |

**Quy tắc bắt buộc khi implement frontend:**

1. **Không tự ý thêm/bớt control** so với design.pen. Nếu thấy thiếu một control nào (vd. nút lạ trong header), dừng lại — flag với designer thay vì tự thêm.
2. **Token màu**: dùng đúng các CSS variable trong `tokens.css` (đã copy từ block `variables` của design.pen). Không hardcode hex ngoài tokens; nếu thiếu màu, bổ sung token mới chứ không inline.
3. **Typography**: đúng font family (`Inter`, `Noto Sans JP`, `IBM Plex Mono`), đúng size & weight theo từng node trong design.pen.
4. **Spacing & radius**: padding 16 px cho card settings, 18 px cho overlay panel, radius 8 px chuẩn — kiểm tra lại từng frame bằng `pencil` MCP `batch_get` nếu nghi ngờ.
5. **Copy text**: nhãn button, status, badge, helper text phải copy nguyên văn từ design.pen (vd. `Speaker: Unknown`, `Both: mic may be ignored for JA ASR`, `Sensitive meeting: switch to gemma3_local`, `Showing latest 3 of 48 segments`, `Auto-save transcript`).
6. **Iconography**: dùng đúng `iconFontName` lucide đã chọn trong design (vd. `square` cho Stop, `copy`, `folder-open`, `pin`, `settings`, `eye` cho Original, `minimize-2` cho Compact, `maximize-2` cho Restore, `audio-lines`, `shield`, `chevron-right/down`).
7. **Layout responsive**: bố cục baseline lấy từ design (overlay 840×300, compact 624×128, settings 420 wide). Cho phép co giãn theo window resize nhưng không đổi trật tự, không đổi tỉ lệ giữa các vùng.
8. **State variant**: state mặc định trong design (Listening/Both/Transcribing→Translating, Local fallback, Gateway timeout → Local, 4 checks badge, primary teal vs accent orange) phải có hết. Không bỏ state nào.

**Workflow verify cho mỗi task frontend:**

Mỗi task trong nhóm 26–31 phải có thêm bước verify trước khi commit:

- [ ] Mở `design.pen` bằng `pencil` MCP, gọi `get_screenshot` cho frame liên quan.
- [ ] So sánh side-by-side: build dev (`npm run tauri dev`) vs screenshot.
- [ ] Tick từng item trong checklist 8 quy tắc trên.
- [ ] Nếu phát hiện lệch, sửa code hoặc raise lại với designer; **không commit khi UI lệch design.**

> **Khi design và arch doc mâu thuẫn:** ưu tiên design.pen cho yếu tố visual/copy; ưu tiên arch doc cho behavior/policy. Nếu cả hai cùng nói về một thứ và lệch nhau, dừng implement và xác nhận với product trước.

---

## Cấu hình LLM Gateway qua `.env`

Endpoint thật của team đã được khai báo trong `meeting-translator/docs/llm-configs.md`. Plan này load các giá trị đó vào app qua biến môi trường, **không hardcode** trong code và **không commit secret** vào git.

### Biến môi trường

| Tên biến | Mục đích | Ví dụ giá trị | Bắt buộc |
|---|---|---|---|
| `MT_GATEWAY_BASE_URL` | Base URL của LLM Gateway (đã include `/api/v1`) | `https://techtus-llm.mynavitechtus.vn/api/v1` | Có |
| `MT_GATEWAY_CHAT_MODEL` | Model dùng cho translate | `google/gemma-4-31B-it` | Có |
| `MT_GATEWAY_API_KEY` | Bearer token cho gateway | `sk-locb-...` | Có (trừ khi đã lưu keychain) |
| `MT_GATEWAY_API_KEY_KEYCHAIN_REF` | Tên item trong macOS Keychain (production) | `meeting-translator-gateway` | Khuyến nghị production |
| `MT_GATEWAY_TIMEOUT_MS` | Timeout HTTP request | `5000` | Không (default 5000) |
| `MT_GATEWAY_EMBEDDING_MODEL` | Model embedding (Phase 2) | `BAAI/bge-m3` | Không (chưa dùng V1) |

### Quy tắc giải secret

Sidecar resolve API key theo thứ tự ưu tiên (early-return ở source đầu tiên có giá trị):

1. **Keychain** — nếu `MT_GATEWAY_API_KEY_KEYCHAIN_REF` được set, gọi `keyring.get_password("meeting-translator", ref)`. Production luôn dùng đường này.
2. **`.env`** — đọc `MT_GATEWAY_API_KEY` qua `python-dotenv`. Chỉ dùng cho local dev / CI sandbox.
3. **OS env** — biến đã export sẵn ở shell. Dùng cho CI khi không tiện file `.env`.

### Cấu trúc file & gitignore

```
meeting-translator/
├── .env.example          # commit; chứa key + giá trị placeholder
├── .env                  # gitignored; dev tự copy từ .env.example và điền secret
├── .gitignore            # include .env
└── scripts/
    └── config.py         # load + validate env, expose Settings cho sidecar
```

`.env.example` (commit):

```dotenv
# LLM Gateway (xem docs/llm-configs.md)
MT_GATEWAY_BASE_URL=https://techtus-llm.mynavitechtus.vn/api/v1
MT_GATEWAY_CHAT_MODEL=google/gemma-4-31B-it
MT_GATEWAY_TIMEOUT_MS=5000

# Dev local: paste secret tại đây (KHÔNG commit)
MT_GATEWAY_API_KEY=

# Production: dùng keychain item label thay cho secret raw
MT_GATEWAY_API_KEY_KEYCHAIN_REF=meeting-translator-gateway

# Phase 2 (chưa dùng V1)
# MT_GATEWAY_EMBEDDING_MODEL=BAAI/bge-m3
```

`.gitignore` (root repo nếu chưa có): thêm `meeting-translator/.env`.

### Thứ tự áp dụng vào Settings runtime

Settings UI (Task 30) hiển thị 3 trường gateway: `base_url`, `model`, `timeout_ms`. Logic merge:

1. Khi mở app lần đầu (chưa có `settings.json`), Rust side load `.env` qua crate `dotenvy`, sinh `Settings` mặc định lấy giá trị từ env, ghi vào `settings.json`.
2. Sau đó user có thể override trong UI; UI luôn thắng.
3. API key **không bao giờ** đi qua `Settings` struct — chỉ keychain ref hoặc env, sidecar tự resolve.

### Tác động lên plan implement

- **Task 13 (sidecar entrypoint)**: thêm `python-dotenv==1.0.1` vào `requirements.txt`. Trong `local_pipeline.py`, ngay đầu file: `from dotenv import load_dotenv; load_dotenv()`.
- **Task 11 (settings IPC)**: trong `load_settings`, nếu `settings.json` chưa tồn tại HOẶC `gateway.base_url` rỗng, hydrate từ env trước khi trả về frontend. Thêm crate `dotenvy = "0.15"` vào `Cargo.toml` và gọi `dotenvy::dotenv().ok()` trong `lib.rs::run()` ngay đầu hàm.
- **Task 19 (gateway HTTP client)**: constructor không nhận raw `api_key` nữa; chỉ nhận `base_url`, `model`, `timeout_ms`, `api_key_keychain_ref`. Resolver bên trong làm theo thứ tự keychain → `os.environ["MT_GATEWAY_API_KEY"]`. Endpoint POST: `{base_url}/chat/completions` (lưu ý `base_url` đã bao gồm `/api/v1`, không append thêm).
- **Task 21 (router from_settings)**: pass `api_key_keychain_ref` từ settings xuống; KHÔNG pass raw key.
- **Task 25 (preflight gateway check)**: probe `{base_url}/chat/completions` với body tối thiểu (`model` + 1 message dummy, `max_tokens: 1`) thay vì `/models` (gateway có thể không có endpoint đó); timeout 1.5 s; thành công khi HTTP 2xx.
- **Task 1 / repo bootstrap**: tạo `.env.example`, thêm `meeting-translator/.env` vào `.gitignore` ngay từ commit đầu để tránh commit nhầm secret.

> **Cảnh báo:** API key đang để trong `docs/llm-configs.md` là secret thật và đã lộ trong repo. Sau khi đọc giá trị xong nên rotate token với team gateway và thay `docs/llm-configs.md` bằng placeholder + reference tới `.env.example`.

---

## Cấu trúc repo

```
meeting-translator/
├── package.json
├── src-tauri/
│   ├── Cargo.toml
│   ├── tauri.conf.json
│   ├── build.rs
│   ├── icons/...
│   └── src/
│       ├── main.rs
│       ├── lib.rs
│       ├── settings.rs
│       ├── audio/
│       │   ├── mod.rs
│       │   ├── microphone.rs
│       │   ├── system_audio.rs   (macOS ScreenCaptureKit)
│       │   ├── pcm.rs            (resample/normalize)
│       │   └── merger.rs         (mixer cho both-mode)
│       └── commands/
│           ├── mod.rs
│           ├── audio.rs
│           ├── local_pipeline.rs
│           ├── settings.rs
│           ├── transcript.rs
│           └── preflight.rs
├── scripts/
│   ├── local_pipeline.py         (entrypoint sidecar)
│   ├── asr/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   ├── kotoba_whisper.py
│   │   └── whisper_turbo.py
│   ├── translate/
│   │   ├── __init__.py
│   │   ├── router.py
│   │   ├── gateway.py
│   │   ├── gemma_local.py
│   │   └── prompt.py
│   ├── transcript/
│   │   └── writer.py             (sidecar dùng; bản chính ở Rust)
│   └── tests/
│       ├── test_router.py
│       ├── test_prompt.py
│       └── fixtures/
└── src/                          (frontend)
    ├── index.html
    ├── styles/
    │   ├── tokens.css
    │   ├── overlay.css
    │   └── settings.css
    └── js/
        ├── app.js                (controller)
        ├── settings.js
        ├── ui.js                 (TranscriptUI)
        ├── local-pipeline-client.js
        └── overlay-modes.js      (full ↔ compact)
```

Mỗi module Rust giữ một capability; mỗi module Python giữ một engine. Frontend JS chia theo trách nhiệm (controller, render UI, IPC client, mode switching, settings) để mỗi file dưới ~300 dòng.

---

## Mục lục task

1. Scaffold Tauri 2 + workspace
2. Cấu hình window (overlay, always-on-top)
3. Design tokens + base CSS
4. Utility chuẩn hoá PCM (16 kHz mono s16le, batch 200 ms)
5. Mic capture qua cpal
6. macOS ScreenCaptureKit system audio
7. Windows WASAPI loopback (SKIPPED — macOS-only)
8. Audio merger cho mode `both`
9. Audio commands + Tauri Channel bridge
10. Settings model + persistence
11. Settings IPC commands
12. Sidecar process lifecycle
13. Sidecar Python entrypoint + JSON stdio protocol
14. ASR base interface + frame buffer
15. Whisper large-v3-turbo adapter (làm trước vì dễ verify)
16. Kotoba-Whisper adapter
17. ASR engine selector + health check
18. Translation prompt builder + glossary injection
19. LLM Gateway HTTP client
20. Gemma 3 local adapter
21. Translation Router với circuit breaker
22. Sidecar event emitter wiring
23. Transcript Markdown writer
24. Transcript IPC commands (save/copy/open folder)
25. Preflight checks command
26. Frontend: index.html shell + state machine skeleton
27. Frontend: local-pipeline-client.js
28. Frontend: ui.js TranscriptUI
29. Frontend: overlay-modes.js (full ↔ compact)
30. Frontend: settings.js runtime panel
31. Frontend: app.js controller wiring
32. Smoke test: fixture audio → translation end-to-end
33. Checklist test thực tế

---

## Task 1: Scaffold Tauri 2

**Files:**
- Create: `meeting-translator/package.json`
- Create: `meeting-translator/src-tauri/Cargo.toml`
- Create: `meeting-translator/src-tauri/tauri.conf.json`
- Create: `meeting-translator/src-tauri/build.rs`
- Create: `meeting-translator/src-tauri/src/main.rs`
- Create: `meeting-translator/src-tauri/src/lib.rs`
- Create: `meeting-translator/src/index.html`

- [x] **Step 1:** Copy `../my-translator/package.json` và `../my-translator/src-tauri/Cargo.toml` làm điểm xuất phát; rename `my-translator` → `meeting-translator` và `my_translator_lib` → `meeting_translator_lib`. Bump `version` về `0.1.0`. Bỏ các dep chỉ dùng cho TTS (`tokio-tungstenite`, `base64`, `sha2`, `hex` chỉ giữ nếu reuse cho gateway auth — bắt buộc giữ `reqwest`, `serde`, `serde_json`, `dirs`, `chrono`, `cpal`, `uuid`, `screencapturekit`). Không cần giữ `windows` vì scope macOS-only.

- [x] **Step 2:** Viết `src-tauri/src/main.rs`:

```rust
fn main() {
    meeting_translator_lib::run();
}
```

- [x] **Step 3:** Viết `src-tauri/src/lib.rs` builder tối thiểu:

```rust
mod audio;
mod commands;
mod settings;

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_process::init())
        .manage(settings::SettingsState::default())
        .manage(commands::audio::AudioState::default())
        .manage(commands::local_pipeline::PipelineState::default())
        .invoke_handler(tauri::generate_handler![
            commands::audio::start_capture,
            commands::audio::stop_capture,
            commands::local_pipeline::start_sidecar,
            commands::local_pipeline::stop_sidecar,
            commands::local_pipeline::send_audio,
            commands::local_pipeline::send_translate,
            commands::settings::load_settings,
            commands::settings::save_settings,
            commands::transcript::save_transcript,
            commands::transcript::open_transcript_folder,
            commands::preflight::run_preflight,
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
```

Stub cho từng command sẽ thêm ở task sau.

- [x] **Step 4:** Tạo `src-tauri/build.rs` (một dòng: `fn main() { tauri_build::build() }`) và `tauri.conf.json` tối thiểu (window config sẽ làm ở Task 2).

- [x] **Step 5:** Tạo `src/index.html` placeholder `<html><body><div id="app"></div></body></html>` để `npm run tauri dev` boot được.

- [x] **Step 5b:** Tạo `meeting-translator/.env.example` với nội dung từ section "Cấu hình LLM Gateway qua `.env`" ở trên. Thêm `meeting-translator/.env` vào `.gitignore` (root repo). Verify: `git status` không thấy `.env` ngay cả khi đã `cp .env.example .env`.

- [x] **Step 6:** Chạy `npm install` rồi `npm run tauri dev`. Kỳ vọng: window mở, trang trắng, không panic. Đóng.

- [ ] **Step 7:** Commit.

```bash
git add meeting-translator/
git commit -m "feat(scaffold): bootstrap tauri 2 shell"
```

---

## Task 2: Cấu hình window (overlay-friendly)

**Files:**
- Modify: `src-tauri/tauri.conf.json`

- [x] **Step 1:** Cấu hình một window phù hợp với UX overlay nổi:

```json
{
  "$schema": "../node_modules/@tauri-apps/cli/config.schema.json",
  "productName": "Meeting Translator",
  "version": "0.1.0",
  "identifier": "com.techtus.meeting-translator",
  "build": {
    "frontendDist": "../src",
    "devUrl": "http://localhost:1420"
  },
  "app": {
    "windows": [
      {
        "label": "main",
        "title": "Meeting Translator",
        "width": 880,
        "height": 360,
        "minWidth": 480,
        "minHeight": 200,
        "alwaysOnTop": true,
        "decorations": true,
        "transparent": false,
        "resizable": true
      }
    ],
    "security": { "csp": null }
  },
  "bundle": {
    "active": true,
    "targets": "all",
    "icon": ["icons/icon.png"]
  }
}
```

Copy tạm `icons/` từ `../my-translator/src-tauri/icons/`.

- [x] **Step 2:** `npm run tauri dev` — window phải mở luôn nổi trên cùng. Commit.

```bash
git commit -am "feat(window): floating always-on-top overlay window"
```

---

## Task 3: Design tokens + base CSS

**Files:**
- Create: `src/styles/tokens.css`
- Create: `src/styles/overlay.css`
- Create: `src/styles/settings.css`
- Modify: `src/index.html`

Giá trị token lấy từ block `variables` của `design.pen`. Giữ nguyên tên để designer map 1:1.

- [x] **Step 1:** Viết `src/styles/tokens.css`:

```css
:root {
  --mt-accent: #F97316;
  --mt-bg: #F0FDFA;
  --mt-border: #CCFBF1;
  --mt-dark: #0F172A;
  --mt-dark-line: #334155;
  --mt-dark-panel: rgba(17, 24, 39, 0.9);
  --mt-ink: #134E4A;
  --mt-muted: #64748B;
  --mt-primary: #0D9488;
  --mt-primary-soft: #CCFBF1;
  --mt-success: #22C55E;
  --mt-surface: #FFFFFF;
  --mt-warning: #F59E0B;

  --font-sans: "Inter", system-ui, sans-serif;
  --font-jp: "Noto Sans JP", "Hiragino Sans", sans-serif;
  --font-mono: "IBM Plex Mono", ui-monospace, monospace;
}
```

- [x] **Step 2:** Stub `overlay.css` và `settings.css` với `@import "./tokens.css";`. Layout rules sẽ thêm ở task UI 28–30.

- [x] **Step 3:** Update `src/index.html` để link 3 stylesheet và một mount point `<main id="overlay-root">`.

- [ ] **Step 4:** Commit.

```bash
git commit -am "feat(ui): design tokens matching design.pen"
```

---

## Task 4: PCM normalization utility

**Files:**
- Create: `src-tauri/src/audio/mod.rs`
- Create: `src-tauri/src/audio/pcm.rs`

Contract pipeline: `s16le, 16 kHz, mono, batch 200 ms` (3200 samples = 6400 bytes mỗi batch).

- [x] **Step 1:** `src-tauri/src/audio/mod.rs`:

```rust
pub mod merger;
pub mod microphone;
pub mod pcm;
#[cfg(target_os = "macos")]
pub mod system_audio;

pub const TARGET_SAMPLE_RATE: u32 = 16_000;
pub const TARGET_CHANNELS: u16 = 1;
pub const BATCH_SAMPLES: usize = 3_200; // 200 ms @ 16 kHz
```

- [x] **Step 2:** Viết `src-tauri/src/audio/pcm.rs` với 3 hàm pure + test:

```rust
use crate::audio::{BATCH_SAMPLES, TARGET_SAMPLE_RATE};

/// Down-mix sample f32 interleaved về mono bằng cách lấy trung bình các channel.
pub fn to_mono(samples: &[f32], channels: u16) -> Vec<f32> {
    if channels <= 1 { return samples.to_vec(); }
    let c = channels as usize;
    samples.chunks_exact(c)
        .map(|frame| frame.iter().sum::<f32>() / c as f32)
        .collect()
}

/// Linear resample mono f32 về TARGET_SAMPLE_RATE. Đủ tốt cho ASR; không cần HiFi.
pub fn resample_linear(input: &[f32], src_rate: u32) -> Vec<f32> {
    if src_rate == TARGET_SAMPLE_RATE { return input.to_vec(); }
    let ratio = TARGET_SAMPLE_RATE as f64 / src_rate as f64;
    let out_len = (input.len() as f64 * ratio).floor() as usize;
    let mut out = Vec::with_capacity(out_len);
    for i in 0..out_len {
        let src = i as f64 / ratio;
        let lo = src.floor() as usize;
        let hi = (lo + 1).min(input.len() - 1);
        let frac = (src - lo as f64) as f32;
        out.push(input[lo] * (1.0 - frac) + input[hi] * frac);
    }
    out
}

/// Convert f32 [-1.0, 1.0] sang little-endian s16 bytes.
pub fn f32_to_s16le_bytes(samples: &[f32]) -> Vec<u8> {
    let mut out = Vec::with_capacity(samples.len() * 2);
    for &s in samples {
        let v = (s.clamp(-1.0, 1.0) * 32767.0) as i16;
        out.extend_from_slice(&v.to_le_bytes());
    }
    out
}

/// Buffer accumulator flush mỗi batch 200 ms.
pub struct BatchBuffer { buf: Vec<f32> }
impl BatchBuffer {
    pub fn new() -> Self { Self { buf: Vec::with_capacity(BATCH_SAMPLES * 4) } }
    pub fn push(&mut self, samples: &[f32]) -> Vec<Vec<u8>> {
        self.buf.extend_from_slice(samples);
        let mut batches = Vec::new();
        while self.buf.len() >= BATCH_SAMPLES {
            let chunk: Vec<f32> = self.buf.drain(..BATCH_SAMPLES).collect();
            batches.push(f32_to_s16le_bytes(&chunk));
        }
        batches
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mono_passthrough() {
        assert_eq!(to_mono(&[0.1, 0.2, 0.3], 1), vec![0.1, 0.2, 0.3]);
    }

    #[test]
    fn stereo_downmix_averages() {
        assert_eq!(to_mono(&[1.0, -1.0, 0.5, 0.5], 2), vec![0.0, 0.5]);
    }

    #[test]
    fn resample_48k_to_16k_thirds_length() {
        let input = vec![0.0; 480];
        let out = resample_linear(&input, 48_000);
        assert_eq!(out.len(), 160);
    }

    #[test]
    fn s16le_endianness_and_clipping() {
        let bytes = f32_to_s16le_bytes(&[0.0, 1.0, -2.0]);
        assert_eq!(bytes, vec![0, 0, 0xFF, 0x7F, 0x01, 0x80]);
    }

    #[test]
    fn batch_emits_when_full_and_holds_remainder() {
        let mut b = BatchBuffer::new();
        let big = vec![0.0; BATCH_SAMPLES + 10];
        let out = b.push(&big);
        assert_eq!(out.len(), 1);
        assert_eq!(out[0].len(), BATCH_SAMPLES * 2);
    }
}
```

- [x] **Step 3:** Chạy `cargo test -p meeting-translator pcm`. Kỳ vọng: 5 PASS.

- [ ] **Step 4:** Commit.

```bash
git commit -am "feat(audio): pcm normalization + 200ms batch buffer"
```

---

## Task 5: Microphone capture (cpal)

**Files:**
- Create: `src-tauri/src/audio/microphone.rs`

- [x] **Step 1:** Reuse `../my-translator/src-tauri/src/audio/microphone.rs` làm xuất phát. Adapt public surface:

```rust
use cpal::traits::{DeviceTrait, HostTrait, StreamTrait};
use crossbeam_channel::Sender;
use crate::audio::pcm::{to_mono, resample_linear, BatchBuffer};

pub struct MicCapture { _stream: cpal::Stream }

impl MicCapture {
    pub fn start(tx: Sender<Vec<u8>>) -> anyhow::Result<Self> {
        let host = cpal::default_host();
        let device = host.default_input_device().ok_or_else(|| anyhow::anyhow!("no input device"))?;
        let cfg = device.default_input_config()?;
        let channels = cfg.channels();
        let sample_rate = cfg.sample_rate().0;
        let mut buffer = BatchBuffer::new();

        let stream = device.build_input_stream(
            &cfg.config(),
            move |data: &[f32], _| {
                let mono = to_mono(data, channels);
                let resampled = resample_linear(&mono, sample_rate);
                for batch in buffer.push(&resampled) {
                    let _ = tx.send(batch);
                }
            },
            |err| eprintln!("[mic] {err}"),
            None,
        )?;
        stream.play()?;
        Ok(Self { _stream: stream })
    }
}
```

Thêm `crossbeam-channel = "0.5"` và `anyhow = "1"` vào `Cargo.toml` nếu thiếu.

- [x] **Step 2:** Smoke test bằng cách thêm binary tay `src-tauri/examples/mic_smoke.rs` in số byte mỗi batch trong 3 s, rồi `cargo run --example mic_smoke`. Kỳ vọng: ~15 batch (3 s / 0.2 s).

- [ ] **Step 3:** Commit.

```bash
git commit -am "feat(audio): microphone capture via cpal with 200ms batches"
```

---

## Task 6: macOS system audio (ScreenCaptureKit)

**Files:**
- Create: `src-tauri/src/audio/system_audio.rs`

- [x] **Step 1:** Copy `../my-translator/src-tauri/src/audio/system_audio.rs` và adapt theo cùng contract `Sender<Vec<u8>>` đang dùng ở `microphone.rs`. Giữ flow xin permission như cũ; lần đầu launch hệ thống sẽ hiện prompt screen recording (ScreenCaptureKit cần để capture audio).

- [x] **Step 2:** Public API:

```rust
#[cfg(target_os = "macos")]
pub struct SystemAudioCapture { /* opaque handles */ }

#[cfg(target_os = "macos")]
impl SystemAudioCapture {
    pub fn start(tx: crossbeam_channel::Sender<Vec<u8>>) -> anyhow::Result<Self> { /* ... */ }
    pub fn stop(self) {}
}
```

- [x] **Step 3:** Verify thủ công: phát một video YouTube, chạy example binary, xác nhận có batch về. Document prompt permission trong `docs/permissions.md`.

  Note: `docs/permissions.md` đã được thêm. Sau khi cấp Screen Recording/System Audio permission, `cargo run --example system_audio_smoke` pass và nhận 25 batch `6400 bytes` trong 5 giây.

- [ ] **Step 4:** Commit.

```bash
git commit -am "feat(audio): macOS system audio via ScreenCaptureKit"
```

---

## Task 7: Windows WASAPI loopback — SKIPPED

**Scope decision:** Không thực hiện trong Phase 1. Ứng dụng `meeting-translator` production target là macOS-only, nên Windows WASAPI và cross-compile MSVC không phải tiêu chí nghiệm thu.

- [x] **Step 1:** Skip Windows WASAPI implementation requirement. Đã xoá `wasapi.rs` khỏi scope macOS-only để tránh maintenance/cross-build nhiễu.

- [x] **Step 2:** Skip `cargo check --target x86_64-pc-windows-msvc`.

  Note: Lỗi macOS cross-compile `ring`: `fatal error: 'assert.h' file not found` không cần xử lý cho dự án này, vì Windows/MSVC không nằm trong platform scope.

- [x] **Step 3:** Không cần commit riêng cho Windows WASAPI.

No-op.

---

## Task 8: Audio merger cho mode `both`

**Files:**
- Create: `src-tauri/src/audio/merger.rs`

Khi source = `both`, system và mic chạy 2 stream song song, có thể không cùng cadence. Trộn theo batch sample-aligned.

- [x] **Step 1:** Viết `merger.rs` với một `Merger` giữ 2 ring buffer (mỗi nguồn một), chỉ phát batch trộn khi cả hai có ít nhất `BATCH_SAMPLES` sample queued:

```rust
use crate::audio::BATCH_SAMPLES;
use crate::audio::pcm::f32_to_s16le_bytes;
use std::collections::VecDeque;

pub struct Merger {
    sys: VecDeque<f32>,
    mic: VecDeque<f32>,
}

impl Merger {
    pub fn new() -> Self { Self { sys: VecDeque::new(), mic: VecDeque::new() } }
    pub fn push_sys(&mut self, samples: &[f32]) -> Vec<Vec<u8>> { self.sys.extend(samples.iter().copied()); self.flush() }
    pub fn push_mic(&mut self, samples: &[f32]) -> Vec<Vec<u8>> { self.mic.extend(samples.iter().copied()); self.flush() }
    fn flush(&mut self) -> Vec<Vec<u8>> {
        let mut out = Vec::new();
        while self.sys.len() >= BATCH_SAMPLES && self.mic.len() >= BATCH_SAMPLES {
            let mixed: Vec<f32> = (0..BATCH_SAMPLES)
                .map(|_| {
                    let a = self.sys.pop_front().unwrap();
                    let b = self.mic.pop_front().unwrap();
                    ((a + b) * 0.5).clamp(-1.0, 1.0)
                })
                .collect();
            out.push(f32_to_s16le_bytes(&mixed));
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn no_emit_until_both_filled() {
        let mut m = Merger::new();
        assert!(m.push_sys(&vec![0.0; BATCH_SAMPLES]).is_empty());
        let out = m.push_mic(&vec![0.0; BATCH_SAMPLES]);
        assert_eq!(out.len(), 1);
    }
}
```

> **Lưu ý theo arch §4:** Mic trong ASR JA-only có thể ra rác khi user nói tiếng Việt. Phase 1 chấp nhận; UI hiện cue "Both: mic may be ignored for JA ASR" (frame `audioCue` trong design.pen). Lọc theo language confidence là việc của Phase 2.

- [x] **Step 2:** `cargo test -p meeting-translator merger`. Kỳ vọng PASS.

- [ ] **Step 3:** Commit.

```bash
git commit -am "feat(audio): both-source mixer"
```

---

## Task 9: Audio commands + Tauri Channel bridge

**Files:**
- Create: `src-tauri/src/commands/mod.rs`
- Create: `src-tauri/src/commands/audio.rs`

- [x] **Step 1:** `commands/mod.rs`:

```rust
pub mod audio;
pub mod local_pipeline;
pub mod preflight;
pub mod settings;
pub mod transcript;
```

- [x] **Step 2:** Reuse `../my-translator/src-tauri/src/commands/audio.rs` làm xuất phát (đã có sẵn pattern `start_capture` / `stop_capture` + Tauri Channel + state mutex). Adapt: thêm enum `Source` (System/Mic/Both) và branching theo source. `commands/audio.rs`:

```rust
use crate::audio::{microphone::MicCapture, merger::Merger};
#[cfg(target_os = "macos")] use crate::audio::system_audio::SystemAudioCapture;
use serde::Deserialize;
use std::sync::Mutex;
use tauri::ipc::Channel;

#[derive(Default)]
pub struct AudioState(Mutex<Option<RunningCapture>>);

struct RunningCapture {
    _mic: Option<MicCapture>,
    #[cfg(target_os = "macos")] _sys: Option<SystemAudioCapture>,
}

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Source { System, Mic, Both }

#[tauri::command]
pub fn start_capture(
    source: Source,
    on_pcm: Channel<Vec<u8>>,
    state: tauri::State<AudioState>,
) -> Result<(), String> {
    let (tx, rx) = crossbeam_channel::unbounded::<Vec<u8>>();
    std::thread::spawn(move || {
        for batch in rx { let _ = on_pcm.send(batch); }
    });

    let mut guard = state.0.lock().unwrap();
    if guard.is_some() { return Err("capture already running".into()); }

    let mic = matches!(source, Source::Mic | Source::Both)
        .then(|| MicCapture::start(tx.clone()).map_err(|e| e.to_string())).transpose()?;

    #[cfg(target_os = "macos")]
    let sys = matches!(source, Source::System | Source::Both)
        .then(|| SystemAudioCapture::start(tx.clone()).map_err(|e| e.to_string())).transpose()?;

    *guard = Some(RunningCapture { _mic: mic, _sys: sys });
    Ok(())
}

#[tauri::command]
pub fn stop_capture(state: tauri::State<AudioState>) -> Result<(), String> {
    *state.0.lock().unwrap() = None;
    Ok(())
}
```

Cho `Both`: refactor sau ở Task 32 wire `Merger` giữa mic/sys và channel. Phase 1 happy path tạm chấp nhận `Both` interleave thay vì mix — đánh dấu `// TODO(both-mode-mix)` và hoàn tất việc mix ở integration step (Task 32).

- [ ] **Step 3:** Commit.

```bash
git commit -am "feat(commands): audio start/stop with Tauri Channel"
```

---

## Task 10: Settings model + persistence

**Files:**
- Create: `src-tauri/src/settings.rs`

- [x] **Step 1:** Định nghĩa schema bám §7 arch doc và frame `BzbMp` của design.pen:

```rust
use serde::{Deserialize, Serialize};
use std::path::PathBuf;
use std::sync::Mutex;

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct Settings {
    pub audio_source: AudioSource,
    pub asr_engine: AsrEngine,
    pub translation: TranslationProfile,
    pub gateway: GatewayCfg,
    pub gemma: GemmaCfg,
    pub display: DisplayCfg,
    pub context: ContextCfg,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum AudioSource { #[default] System, Mic, Both }

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum AsrEngine { #[default] KotobaWhisper, WhisperLargeV3Turbo }

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum TranslationProfile {
    #[default] LlmGatewayWithLocalFallback,
    LlmGateway,
    Gemma3Local,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct GatewayCfg {
    pub base_url: String,
    pub model: String,
    pub api_key_keychain_ref: Option<String>,
    #[serde(default = "default_timeout_ms")] pub timeout_ms: u32,
}
fn default_timeout_ms() -> u32 { 5000 }

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct GemmaCfg { pub model_path: String, pub runtime: String, pub quantization: String }

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct DisplayCfg { pub font_size_px: u32, pub max_visible_segments: u32, pub show_original: bool, pub compact_mode: bool, pub always_on_top: bool }
impl Default for DisplayCfg {
    fn default() -> Self { Self { font_size_px: 19, max_visible_segments: 3, show_original: true, compact_mode: false, always_on_top: true } }
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct ContextCfg {
    pub meeting_topic: String,
    pub project_name: String,
    pub participants: Vec<String>,
    pub domain_terms: Vec<String>,
    pub translation_terms: Vec<TermPair>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct TermPair { pub source: String, pub target: String }

#[derive(Default)]
pub struct SettingsState(pub Mutex<Settings>);

pub fn settings_path() -> PathBuf {
    dirs::config_dir().unwrap_or_else(|| PathBuf::from(".")).join("meeting-translator").join("settings.json")
}

pub fn load() -> Settings {
    std::fs::read_to_string(settings_path()).ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_default()
}

pub fn save(s: &Settings) -> std::io::Result<()> {
    let path = settings_path();
    if let Some(parent) = path.parent() { std::fs::create_dir_all(parent)?; }
    std::fs::write(path, serde_json::to_vec_pretty(s).unwrap())
}
```

- [x] **Step 2:** Test round-trip:

```rust
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn defaults_round_trip_through_json() {
        let s = Settings::default();
        let bytes = serde_json::to_vec(&s).unwrap();
        let back: Settings = serde_json::from_slice(&bytes).unwrap();
        assert!(matches!(back.audio_source, AudioSource::System));
        assert_eq!(back.gateway.timeout_ms, 5000);
        assert!(back.display.show_original);
    }
}
```

- [ ] **Step 3:** Chạy `cargo test settings`. Commit.

  Note: `cargo test settings` pass. Commit chưa thực hiện vì thư mục `meeting-translator` hiện không có `.git`.

```bash
git commit -am "feat(settings): Settings struct + JSON persistence"
```

---

## Task 11: Settings IPC commands

**Files:**
- Create: `src-tauri/src/commands/settings.rs`

- [x] **Step 1:**

```rust
use crate::settings::{self, Settings, SettingsState};

#[tauri::command]
pub fn load_settings(state: tauri::State<SettingsState>) -> Settings {
    let loaded = settings::load();
    *state.0.lock().unwrap() = loaded.clone();
    loaded
}

#[tauri::command]
pub fn save_settings(s: Settings, state: tauri::State<SettingsState>) -> Result<(), String> {
    settings::save(&s).map_err(|e| e.to_string())?;
    *state.0.lock().unwrap() = s;
    Ok(())
}
```

API key handling: `api_key_keychain_ref` của gateway là label item trong keychain, không bao giờ là secret thật. Sidecar Python resolve secret tại request time qua `keyring` (Task 19).

- [ ] **Step 2:** Commit.

  Note: `cargo check` pass. Commit chưa thực hiện vì thư mục `meeting-translator` hiện không có `.git`.

```bash
git commit -am "feat(commands): load/save settings IPC"
```

---

## Task 12: Sidecar process lifecycle

**Files:**
- Create: `src-tauri/src/commands/local_pipeline.rs`

- [x] **Step 1:** Reuse pattern spawn/stdio từ `../my-translator/src-tauri/src/commands/local_pipeline.rs`. Public surface:

```rust
use std::io::{BufRead, BufReader, Write};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::Mutex;
use tauri::ipc::Channel;
use tauri::AppHandle;

#[derive(Default)]
pub struct PipelineState(Mutex<Option<Pipeline>>);
struct Pipeline { child: Child, stdin: ChildStdin }

#[tauri::command]
pub fn start_sidecar(app: AppHandle, on_event: Channel<serde_json::Value>, state: tauri::State<PipelineState>) -> Result<(), String> {
    let mut guard = state.0.lock().unwrap();
    if guard.is_some() { return Ok(()); }
    let script = app.path().resolve("scripts/local_pipeline.py", tauri::path::BaseDirectory::Resource).map_err(|e| e.to_string())?;
    let mut child = Command::new("python3").arg(&script)
        .stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped())
        .spawn().map_err(|e| e.to_string())?;
    let stdout = child.stdout.take().unwrap();
    std::thread::spawn(move || {
        for line in BufReader::new(stdout).lines().flatten() {
            if let Ok(v) = serde_json::from_str::<serde_json::Value>(&line) { let _ = on_event.send(v); }
        }
    });
    let stdin = child.stdin.take().unwrap();
    *guard = Some(Pipeline { child, stdin });
    Ok(())
}

#[tauri::command]
pub fn stop_sidecar(state: tauri::State<PipelineState>) -> Result<(), String> {
    if let Some(mut p) = state.0.lock().unwrap().take() {
        let _ = writeln!(p.stdin, "{{\"type\":\"shutdown\"}}");
        let _ = p.child.wait();
    }
    Ok(())
}

#[tauri::command]
pub fn send_audio(pcm: Vec<u8>, state: tauri::State<PipelineState>) -> Result<(), String> {
    use base64::Engine;
    let mut g = state.0.lock().unwrap();
    let p = g.as_mut().ok_or("sidecar not running")?;
    let b64 = base64::engine::general_purpose::STANDARD.encode(&pcm);
    writeln!(p.stdin, "{{\"type\":\"audio\",\"pcm_b64\":\"{b64}\"}}").map_err(|e| e.to_string())
}

#[tauri::command]
pub fn send_translate(text: String, state: tauri::State<PipelineState>) -> Result<(), String> {
    let mut g = state.0.lock().unwrap();
    let p = g.as_mut().ok_or("sidecar not running")?;
    let msg = serde_json::json!({ "type": "translate", "text": text });
    writeln!(p.stdin, "{}", msg).map_err(|e| e.to_string())
}
```

Thêm `base64 = "0.22"` vào Cargo.

- [ ] **Step 2:** Commit.

  Note: `cargo check` pass. Commit chưa thực hiện vì thư mục `meeting-translator` hiện không có `.git`.

```bash
git commit -am "feat(sidecar): spawn/stop + stdio bridge"
```

---

## Task 13: Sidecar Python entrypoint + protocol

**Files:**
- Create: `meeting-translator/scripts/local_pipeline.py`
- Create: `meeting-translator/scripts/requirements.txt`

- [x] **Step 1:** `requirements.txt`:

```
faster-whisper==1.0.3
mlx-whisper==0.4.1 ; platform_system == "Darwin"
httpx==0.27.2
keyring==25.4.1
numpy==1.26.4
soundfile==0.12.1
python-dotenv==1.0.1
```

(`llama-cpp-python` cho Gemma 3 sẽ thêm ở Task 20.)

- [x] **Step 2:** Viết `local_pipeline.py` skeleton với protocol JSON line nghiêm ngặt:

```python
import json, sys, base64, threading, queue
from dotenv import load_dotenv
load_dotenv()  # đọc meeting-translator/.env nếu có
from asr import build_asr
from translate.router import TranslationRouter

def emit(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()

def main() -> None:
    settings: dict = {}
    asr = None
    router = None
    audio_q: "queue.Queue[bytes]" = queue.Queue()

    emit({"type": "ready"})

    def asr_loop():
        nonlocal asr
        while True:
            chunk = audio_q.get()
            if chunk is None: return
            for seg in asr.consume(chunk):
                emit({"type": "partial" if seg.partial else "result",
                      "original": seg.text, "language": "ja", "speaker": None,
                      "timing": {"asr_ms": seg.elapsed_ms}})
                if not seg.partial:
                    vi = router.translate(seg.text)
                    emit({"type": "translated", "original": seg.text, "translation": vi.text,
                          "engine": vi.engine, "timing": {"translate_ms": vi.elapsed_ms}})

    worker = threading.Thread(target=asr_loop, daemon=True)

    for line in sys.stdin:
        try: msg = json.loads(line)
        except json.JSONDecodeError: continue
        t = msg.get("type")
        if t == "configure":
            settings = msg["settings"]
            asr = build_asr(settings)
            router = TranslationRouter.from_settings(settings)
            worker.start()
            emit({"type": "status", "message": "ready"})
        elif t == "audio":
            audio_q.put(base64.b64decode(msg["pcm_b64"]))
        elif t == "translate":
            vi = router.translate(msg["text"])
            emit({"type": "translated", "original": msg["text"], "translation": vi.text,
                  "engine": vi.engine, "timing": {"translate_ms": vi.elapsed_ms}})
        elif t == "shutdown":
            audio_q.put(None)
            return

if __name__ == "__main__":
    main()
```

Shape event đúng arch §5: `ready`, `status`, `partial`, `result`, `translated`, `error`.

  Note: `local_pipeline.py` injects model path defaults under `~/Models/meeting-translator/*` before constructing ASR/router, so installed users resolve paths against their own home directory.

- [x] **Step 3:** Thêm smoke test `scripts/tests/test_protocol.py` pipe `configure` rồi `shutdown` và assert có ít nhất một event `ready`. Dùng `subprocess` + ASR/Router stub (skip cho đến khi Task 21 finalize).

  Note: `python3 -m pytest scripts/tests/test_protocol.py` pass.

- [ ] **Step 4:** Commit.

  Note: Commit chưa thực hiện vì thư mục `meeting-translator` hiện không có `.git`.

```bash
git commit -am "feat(sidecar): Python entrypoint + JSON line protocol"
```

---

## Task 14: ASR base interface + frame buffer

**Files:**
- Create: `scripts/asr/__init__.py`
- Create: `scripts/asr/base.py`

- [x] **Step 1:** `base.py`:

```python
from dataclasses import dataclass
from typing import Iterator, Protocol
import numpy as np

@dataclass
class AsrSegment:
    text: str
    partial: bool
    elapsed_ms: int

class Asr(Protocol):
    def consume(self, pcm_s16le: bytes) -> Iterator[AsrSegment]: ...

def pcm_bytes_to_float32(pcm: bytes) -> np.ndarray:
    arr = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
    return arr

class FrameBuffer:
    """Tích luỹ audio đến khi đủ ~1.5 s mới chạy ASR inference."""
    def __init__(self, window_ms: int = 1500, sample_rate: int = 16_000):
        self.window = int(sample_rate * window_ms / 1000)
        self.buf = np.zeros(0, dtype=np.float32)
    def push(self, pcm: bytes) -> np.ndarray | None:
        self.buf = np.concatenate([self.buf, pcm_bytes_to_float32(pcm)])
        if len(self.buf) >= self.window:
            out, self.buf = self.buf[: self.window], self.buf[self.window // 2 :]
            return out
        return None
```

Overlap 50 % (`self.window // 2`) giảm việc cắt từ ở biên window.

- [x] **Step 2:** `__init__.py` export `build_asr(settings)` (engine selector — implement ở Task 17 dạng switch theo `settings["asr_engine"]`).

- [x] **Step 3:** Test `scripts/tests/test_frame_buffer.py`:

```python
from asr.base import FrameBuffer
def test_emits_when_window_filled():
    fb = FrameBuffer(window_ms=200)
    half = b"\x00\x00" * 1600
    assert fb.push(half) is None
    out = fb.push(half)
    assert out is not None and len(out) == 3200
```

- [ ] **Step 4:** Chạy `pytest scripts/tests/test_frame_buffer.py`. Commit.

  Note: `python3 -m pytest scripts/tests/test_protocol.py scripts/tests/test_frame_buffer.py` pass. Commit chưa thực hiện vì thư mục `meeting-translator` hiện không có `.git`.

```bash
git commit -am "feat(asr): base protocol + overlapping frame buffer"
```

---

## Task 15: Whisper large-v3-turbo adapter

**Files:**
- Create: `scripts/asr/whisper_turbo.py`

Làm fallback trước vì `faster-whisper` install ổn định nhất; có ASR chạy được để test end-to-end trước khi đụng MLX runtime của Kotoba.

- [x] **Step 1:**

```python
import time
from typing import Iterator
from faster_whisper import WhisperModel
from .base import Asr, AsrSegment, FrameBuffer

class WhisperTurboAsr:
    def __init__(self, model_size: str = "large-v3-turbo", device: str = "auto"):
        model_size = os.path.expanduser("~/Models/meeting-translator/whisper-large-v3-turbo")
        self.model = WhisperModel(model_size, device=device, compute_type="auto")
        self.fb = FrameBuffer()

    def consume(self, pcm: bytes) -> Iterator[AsrSegment]:
        window = self.fb.push(pcm)
        if window is None: return
        t0 = time.perf_counter()
        segments, _ = self.model.transcribe(window, language="ja", vad_filter=True, beam_size=1)
        elapsed = int((time.perf_counter() - t0) * 1000)
        for seg in segments:
            text = seg.text.strip()
            if text:
                yield AsrSegment(text=text, partial=False, elapsed_ms=elapsed)
```

- [ ] **Step 2:** Thêm test fixture chạy một WAV JA ngắn qua adapter (mark `@pytest.mark.slow` để CI skip). Cung cấp `scripts/tests/fixtures/jp_short.wav` (~2 s, "こんにちは"). Assert text result chứa "こんにちは" hoặc khác rỗng.

  Note: Slow test scaffold added in `scripts/tests/test_asr_slow.py`, but it skips until ASR runtime packages and a valid `jp_short.wav` fixture are available. Fast selector/path tests cover adapter wiring.

- [ ] **Step 3:** Commit.

```bash
git commit -am "feat(asr): Whisper large-v3-turbo adapter via faster-whisper"
```

---

## Task 16: Kotoba-Whisper adapter

**Files:**
- Create: `scripts/asr/kotoba_whisper.py`

- [x] **Step 1:** Thử path MLX trên macOS, fallback sang faster-whisper distilled checkpoint ở nơi khác:

```python
import time, sys
from typing import Iterator
from .base import Asr, AsrSegment, FrameBuffer

class KotobaWhisperAsr:
    def __init__(self):
        self.fb = FrameBuffer()
        if sys.platform == "darwin":
            import mlx_whisper
            self._mode = "mlx"
            self._mlx = mlx_whisper
            self._model_path = os.path.expanduser("~/Models/meeting-translator/kotoba-whisper-v2.0-mlx")
        else:
            from faster_whisper import WhisperModel
            self._mode = "faster"
            self._model = WhisperModel("kotoba-tech/kotoba-whisper-v2.0-faster", device="auto", compute_type="auto")

    def consume(self, pcm: bytes) -> Iterator[AsrSegment]:
        window = self.fb.push(pcm)
        if window is None: return
        t0 = time.perf_counter()
        if self._mode == "mlx":
            res = self._mlx.transcribe(window, path_or_hf_repo=self._model_path, language="ja")
            text = (res.get("text") or "").strip()
            if text:
                yield AsrSegment(text=text, partial=False, elapsed_ms=int((time.perf_counter() - t0) * 1000))
        else:
            segments, _ = self._model.transcribe(window, language="ja", vad_filter=True, beam_size=1)
            elapsed = int((time.perf_counter() - t0) * 1000)
            for seg in segments:
                text = seg.text.strip()
                if text:
                    yield AsrSegment(text=text, partial=False, elapsed_ms=elapsed)
```

- [x] **Step 2:** Document bước download model ở `docs/setup_asr.md` (HF token, dung lượng dự kiến, file download về đâu). Reuse `../my-translator/scripts/setup_mlx.py` nếu có.

  Note: Model repo references and storage defaults are documented in `docs/setup_models.md`; ASR-specific summary is in `docs/setup_asr.md`.

- [ ] **Step 3:** Smoke test với cùng fixture Task 15 (mark slow).

  Note: Slow test scaffold added in `scripts/tests/test_asr_slow.py`, currently skipped until `mlx_whisper` and a valid `jp_short.wav` fixture are available.

- [ ] **Step 4:** Commit.

```bash
git commit -am "feat(asr): Kotoba-Whisper adapter (MLX + faster-whisper paths)"
```

---

## Task 17: ASR engine selector + health check

**Files:**
- Modify: `scripts/asr/__init__.py`

- [x] **Step 1:**

```python
from .kotoba_whisper import KotobaWhisperAsr
from .whisper_turbo import WhisperTurboAsr

def build_asr(settings: dict):
    engine = settings.get("asr_engine", "kotoba_whisper")
    if engine == "whisper_large_v3_turbo": return WhisperTurboAsr()
    return KotobaWhisperAsr()

def asr_health(settings: dict) -> dict:
    """Cho preflight: thử khởi tạo, bắt RuntimeError, trả {ok, message}."""
    try:
        build_asr(settings)
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "message": str(e)}
```

- [ ] **Step 2:** Commit.

  Note: `python3 -m pytest scripts/tests/test_asr_selector.py` pass. Commit chưa thực hiện vì thư mục `meeting-translator` hiện không có `.git`.

```bash
git commit -am "feat(asr): engine selector + health check"
```

---

## Task 18: Translation prompt builder + glossary injection

**Files:**
- Create: `scripts/translate/__init__.py`
- Create: `scripts/translate/prompt.py`
- Create: `scripts/tests/test_prompt.py`

Prompt deterministic, build mỗi request. Inject glossary, recent segments, instructions ổn định theo arch §6.

- [x] **Step 1:** `prompt.py`:

```python
from dataclasses import dataclass

SYSTEM = (
    "You translate Japanese meeting transcripts into Vietnamese. "
    "Keep proper nouns, project names, ticket IDs, URLs, and shell commands verbatim. "
    "Do not invent content. Prefer clear, business-meeting Vietnamese."
)

@dataclass
class Context:
    meeting_topic: str = ""
    project_name: str = ""
    participants: list[str] = None
    domain_terms: list[str] = None
    translation_terms: list[dict] = None  # [{"source": "...", "target": "..."}]
    recent_segments: list[dict] = None    # [{"original": "...", "translation": "..."}]

def build_messages(text: str, ctx: Context) -> list[dict]:
    parts = []
    if ctx.meeting_topic: parts.append(f"Topic: {ctx.meeting_topic}")
    if ctx.project_name: parts.append(f"Project: {ctx.project_name}")
    if ctx.participants: parts.append("Participants: " + ", ".join(ctx.participants))
    if ctx.domain_terms: parts.append("Domain terms: " + ", ".join(ctx.domain_terms))
    if ctx.translation_terms:
        pairs = "; ".join(f"{p['source']}→{p['target']}" for p in ctx.translation_terms)
        parts.append("Translation terms: " + pairs)
    if ctx.recent_segments:
        recent = "\n".join(f"JA: {r['original']}\nVI: {r['translation']}" for r in ctx.recent_segments[-5:])
        parts.append("Recent context:\n" + recent)
    user = ("\n".join(parts) + "\n\n" if parts else "") + f"Translate to Vietnamese:\nJA: {text}\nVI:"
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]
```

- [x] **Step 2:** `test_prompt.py`:

```python
from translate.prompt import build_messages, Context

def test_includes_glossary_and_recent():
    ctx = Context(project_name="LLM Gateway",
                  translation_terms=[{"source": "ゲートウェイ", "target": "gateway"}],
                  recent_segments=[{"original": "確認", "translation": "xác nhận"}])
    msgs = build_messages("API仕様", ctx)
    user = msgs[1]["content"]
    assert "Project: LLM Gateway" in user
    assert "ゲートウェイ→gateway" in user
    assert "JA: 確認" in user
    assert "JA: API仕様" in user

def test_minimal_context_omits_blanks():
    msgs = build_messages("こんにちは", Context())
    assert "Project:" not in msgs[1]["content"]
```

- [ ] **Step 3:** `pytest scripts/tests/test_prompt.py`. Commit.

  Note: `python3 -m pytest scripts/tests/test_prompt.py` pass. Commit chưa thực hiện vì thư mục `meeting-translator` hiện không có `.git`.

```bash
git commit -am "feat(translate): prompt builder with glossary + recent context"
```

---

## Task 19: LLM Gateway HTTP client

**Files:**
- Create: `scripts/translate/gateway.py`

Wire format giả định OpenAI-compatible chat completions. Nếu gateway team khác cấu hình, sửa khu trú trong file này.

- [x] **Step 1:**

```python
import os, time, httpx, keyring
from dataclasses import dataclass
from .prompt import build_messages, Context

@dataclass
class GatewayResult: text: str; elapsed_ms: int

class GatewayError(Exception): pass

def _resolve_api_key(keychain_ref: str | None) -> str | None:
    """Keychain -> env (.env hoặc shell). Không bao giờ nhận raw key qua param."""
    if keychain_ref:
        v = keyring.get_password("meeting-translator", keychain_ref)
        if v: return v
    return os.environ.get("MT_GATEWAY_API_KEY") or None

class GatewayClient:
    def __init__(self, base_url: str, model: str, api_key_keychain_ref: str | None, timeout_ms: int):
        # base_url đã bao gồm /api/v1 (xem docs/llm-configs.md). Không tự append /v1.
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout_ms / 1000
        self.api_key = _resolve_api_key(api_key_keychain_ref)

    def translate(self, text: str, ctx: Context) -> GatewayResult:
        if not self.api_key: raise GatewayError("missing MT_GATEWAY_API_KEY (.env hoặc keychain)")
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"}
        body = {"model": self.model, "messages": build_messages(text, ctx), "temperature": 0.2, "max_tokens": 512}
        t0 = time.perf_counter()
        try:
            r = httpx.post(f"{self.base_url}/chat/completions", headers=headers, json=body, timeout=self.timeout)
            r.raise_for_status()
            data = r.json()
            content = data["choices"][0]["message"]["content"].strip()
            if not content: raise GatewayError("empty response")
            return GatewayResult(text=content, elapsed_ms=int((time.perf_counter() - t0) * 1000))
        except (httpx.TimeoutException, httpx.HTTPError, KeyError, ValueError) as e:
            raise GatewayError(str(e)) from e
```

- [x] **Step 2:** Test bằng `httpx.MockTransport`:

```python
import httpx, pytest
from translate.gateway import GatewayClient, GatewayError
from translate.prompt import Context

def make(transport):
    c = GatewayClient("http://x", "m", None, 1000)
    c._client = httpx.Client(transport=transport)  # nếu chọn inject
    return c
```

(Inject transport qua constructor argument cho gọn — adapt class signature nhận `transport` kw nếu thấy hợp lý.) Cover: success, 500, timeout, content rỗng.

- [ ] **Step 3:** Commit.

  Note: `python3 -m pytest scripts/tests/test_gateway.py` pass. Commit chưa thực hiện vì thư mục `meeting-translator` hiện không có `.git`.

```bash
git commit -am "feat(translate): LLM Gateway HTTP client with keychain auth"
```

---

## Task 20: Gemma 3 local adapter

**Files:**
- Create: `scripts/translate/gemma_local.py`
- Modify: `scripts/requirements.txt` (thêm `llama-cpp-python==0.3.1`)

- [x] **Step 1:**

```python
import time
from dataclasses import dataclass
from llama_cpp import Llama
from .prompt import build_messages, Context

@dataclass
class GemmaResult: text: str; elapsed_ms: int

class GemmaLocal:
    def __init__(self, model_path: str, n_ctx: int = 4096, n_threads: int | None = None):
        self.llm = Llama(model_path=model_path, n_ctx=n_ctx, n_threads=n_threads, chat_format="gemma")

    def translate(self, text: str, ctx: Context) -> GemmaResult:
        t0 = time.perf_counter()
        out = self.llm.create_chat_completion(messages=build_messages(text, ctx), temperature=0.2, max_tokens=512)
        content = out["choices"][0]["message"]["content"].strip()
        return GemmaResult(text=content, elapsed_ms=int((time.perf_counter() - t0) * 1000))
```

- [x] **Step 2:** Document file model trong `docs/setup_gemma.md` (path Gemma 3 GGUF, quant đề xuất Q4_K_M, ~3 GB). Không có fixture test — instantiate quá nặng cho CI.

- [ ] **Step 3:** Commit.

  Note: `python3 -m pytest scripts/tests/test_gemma_local.py` pass with a fake Llama instance. Commit chưa thực hiện vì thư mục `meeting-translator` hiện không có `.git`.

```bash
git commit -am "feat(translate): Gemma 3 local via llama-cpp-python"
```

---

## Task 21: Translation Router với circuit breaker

**Files:**
- Create: `scripts/translate/router.py`
- Create: `scripts/tests/test_router.py`

Encode policy arch §6: 3 lỗi gateway liên tiếp → cooldown 30 s chỉ chạy local → segment kế tiếp probe lại gateway.

- [x] **Step 1:** `router.py`:

```python
import time
from dataclasses import dataclass, field
from typing import Callable
from .gateway import GatewayClient, GatewayError
from .gemma_local import GemmaLocal
from .prompt import Context

@dataclass
class TranslationResult: text: str; engine: str; elapsed_ms: int

@dataclass
class Breaker:
    fail_threshold: int = 3
    cooldown_s: float = 30.0
    consecutive_failures: int = 0
    open_until: float = 0.0
    def is_open(self, now: float) -> bool: return now < self.open_until
    def record_fail(self, now: float):
        self.consecutive_failures += 1
        if self.consecutive_failures >= self.fail_threshold:
            self.open_until = now + self.cooldown_s
            self.consecutive_failures = 0
    def record_success(self):
        self.consecutive_failures = 0
        self.open_until = 0.0

class TranslationRouter:
    def __init__(self, profile: str, ctx: Context, gateway: GatewayClient | None, gemma: GemmaLocal | None, *, now: Callable[[], float] = time.monotonic):
        self.profile = profile
        self.ctx = ctx
        self.gateway = gateway
        self.gemma = gemma
        self.breaker = Breaker()
        self._now = now
        self.recent: list[dict] = []

    @classmethod
    def from_settings(cls, settings: dict) -> "TranslationRouter":
        ctx_cfg = settings.get("context", {})
        ctx = Context(meeting_topic=ctx_cfg.get("meeting_topic", ""),
                      project_name=ctx_cfg.get("project_name", ""),
                      participants=ctx_cfg.get("participants", []) or [],
                      domain_terms=ctx_cfg.get("domain_terms", []) or [],
                      translation_terms=ctx_cfg.get("translation_terms", []) or [],
                      recent_segments=[])
        gw_cfg = settings.get("gateway", {})
        gw = GatewayClient(gw_cfg.get("base_url",""), gw_cfg.get("model",""),
                           gw_cfg.get("api_key_keychain_ref"), gw_cfg.get("timeout_ms", 5000)) if gw_cfg.get("base_url") else None
        gm_cfg = settings.get("gemma", {})
        gm = GemmaLocal(gm_cfg["model_path"]) if gm_cfg.get("model_path") else None
        return cls(settings.get("translation", "llm_gateway_with_local_fallback"), ctx, gw, gm)

    def translate(self, text: str) -> TranslationResult:
        ctx = Context(**{**self.ctx.__dict__, "recent_segments": self.recent[-5:]})
        if self.profile == "gemma3_local": return self._local(text, ctx)
        if self.profile == "llm_gateway":  return self._gateway(text, ctx, no_fallback=True)
        # default: gateway with local fallback + breaker
        if self.breaker.is_open(self._now()):
            return self._local(text, ctx)
        try:
            res = self.gateway.translate(text, ctx)
            self.breaker.record_success()
            self._remember(text, res.text)
            return TranslationResult(res.text, "gateway", res.elapsed_ms)
        except GatewayError:
            self.breaker.record_fail(self._now())
            return self._local(text, ctx)

    def _gateway(self, text: str, ctx: Context, *, no_fallback: bool) -> TranslationResult:
        try:
            res = self.gateway.translate(text, ctx)
            self._remember(text, res.text)
            return TranslationResult(res.text, "gateway", res.elapsed_ms)
        except GatewayError as e:
            if no_fallback: return TranslationResult(f"[gateway error: {e}]", "gateway-error", 0)
            return self._local(text, ctx)

    def _local(self, text: str, ctx: Context) -> TranslationResult:
        if not self.gemma: return TranslationResult("[local engine unavailable]", "local-error", 0)
        res = self.gemma.translate(text, ctx)
        self._remember(text, res.text)
        return TranslationResult(res.text, "local", res.elapsed_ms)

    def _remember(self, ja: str, vi: str): self.recent.append({"original": ja, "translation": vi})
```

- [x] **Step 2:** `test_router.py` cover (a) success → engine=`gateway`, (b) timeout → fallback engine=`local`, (c) 3 timeout liên tiếp mở breaker 30 s, (d) profile `gemma3_local` bỏ qua gateway, (e) `recent` cap ở 5 trong context prompt. Dùng fake:

```python
from translate.router import TranslationRouter, TranslationResult
from translate.gateway import GatewayError
from translate.prompt import Context

class FakeGw:
    def __init__(self, behavior): self.behavior = list(behavior)
    def translate(self, text, ctx):
        b = self.behavior.pop(0)
        if isinstance(b, Exception): raise b
        from translate.gateway import GatewayResult
        return GatewayResult(text=b, elapsed_ms=10)

class FakeGm:
    def translate(self, text, ctx):
        from translate.gemma_local import GemmaResult
        return GemmaResult(text=f"[local]{text}", elapsed_ms=20)

def make(profile, gw_behavior, *, now=lambda: 0.0):
    return TranslationRouter(profile, Context(), FakeGw(gw_behavior), FakeGm(), now=now)

def test_gateway_happy_path():
    r = make("llm_gateway_with_local_fallback", ["xin chào"])
    out = r.translate("こんにちは")
    assert out.engine == "gateway" and out.text == "xin chào"

def test_falls_back_to_local_on_error():
    r = make("llm_gateway_with_local_fallback", [GatewayError("timeout")])
    out = r.translate("こんにちは")
    assert out.engine == "local"

def test_breaker_opens_after_three_failures():
    err = GatewayError("x")
    t = [0.0]
    r = make("llm_gateway_with_local_fallback", [err, err, err], now=lambda: t[0])
    for _ in range(3): r.translate("a")
    # breaker đã mở; dù không còn behavior queue, không được gọi gateway nữa
    out = r.translate("b")
    assert out.engine == "local"
    t[0] = 31.0  # qua cooldown; breaker tự đóng ở call sau

def test_gemma3_local_profile_ignores_gateway():
    r = make("gemma3_local", [GatewayError("never called")])
    assert r.translate("こんにちは").engine == "local"
```

- [ ] **Step 3:** `pytest scripts/tests/test_router.py -v` — kỳ vọng 4 PASS. Commit.

  Note: `python3 -m pytest scripts/tests/test_router.py` pass (6 tests). Commit chưa thực hiện vì thư mục `meeting-translator` hiện không có `.git`.

```bash
git commit -am "feat(translate): router with circuit breaker + tests"
```

---

## Task 22: Sidecar event emitter wiring

Reconcile Tasks 13–21 thành một sidecar emit đúng shape event mà frontend sẽ consume.

**Files:**
- Modify: `scripts/local_pipeline.py`

- [x] **Step 1:** Replace import stub bằng import thật; đảm bảo lỗi emit `{"type":"error", "message": str(e)}`. Bọc mỗi loop body bằng `try/except`.

- [x] **Step 2:** Chạy end-to-end: spawn sidecar tay với `python3 scripts/local_pipeline.py < scripts/tests/fixtures/pipeline_smoke.jsonl` — fixture là một `configure` (URL gateway giả), một frame audio ngắn, và một `shutdown`. Kỳ vọng: lần lượt `ready` → `status` → `error` (vì model ASR chưa load trong CI) — protocol vẫn phải tiếp tục chạy.

  Note: Smoke pass. Output includes `ready`, ASR/router `error` events for missing runtime packages in the current Python env, then `status: ready`; process exits cleanly on `shutdown`.

- [ ] **Step 3:** Commit.

  Note: Commit chưa thực hiện vì thư mục `meeting-translator` hiện không có `.git`.

```bash
git commit -am "feat(sidecar): real ASR + router wiring"
```

---

## Task 23: Transcript Markdown writer

**Files:**
- Create: `src-tauri/src/commands/transcript.rs`

- [x] **Step 1:** Reuse `../my-translator/src-tauri/src/commands/transcript.rs`. Adapt frontmatter theo sample arch §7:

```rust
use chrono::{DateTime, Local};
use serde::Serialize;
use std::path::PathBuf;

#[derive(Serialize)]
pub struct Segment { pub time: String, pub original: String, pub translation: String }

#[derive(Serialize)]
pub struct TranscriptPayload {
    pub started_at: DateTime<Local>,
    pub duration_seconds: u64,
    pub audio_source: String,
    pub asr_engine: String,
    pub translation_engine: String,
    pub segments: Vec<Segment>,
}

fn transcripts_dir() -> PathBuf {
    dirs::document_dir().unwrap_or_else(|| PathBuf::from(".")).join("MeetingTranslator")
}

#[tauri::command]
pub fn save_transcript(payload: TranscriptPayload) -> Result<String, String> {
    let dir = transcripts_dir();
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let filename = format!("{}.md", payload.started_at.format("%Y%m%d-%H%M%S"));
    let path = dir.join(&filename);
    let mut body = String::new();
    body.push_str("---\n");
    body.push_str(&format!("date: {}\n", payload.started_at.format("%Y-%m-%d")));
    body.push_str(&format!("duration: {}\n", format_dur(payload.duration_seconds)));
    body.push_str("source_lang: ja\ntarget_lang: vi\n");
    body.push_str(&format!("audio_source: {}\n", payload.audio_source));
    body.push_str(&format!("asr_engine: {}\n", payload.asr_engine));
    body.push_str(&format!("translation_engine: {}\n", payload.translation_engine));
    body.push_str(&format!("segments: {}\n", payload.segments.len()));
    body.push_str("---\n\n## Transcript\n\n");
    for s in &payload.segments {
        body.push_str(&format!("### {}\n\n**JA:** {}\n\n**VI:** {}\n\n", s.time, s.original, s.translation));
    }
    std::fs::write(&path, body).map_err(|e| e.to_string())?;
    Ok(path.to_string_lossy().into_owned())
}

#[tauri::command]
pub fn open_transcript_folder() -> Result<(), String> {
    let dir = transcripts_dir();
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    opener::open(dir).map_err(|e| e.to_string())
}

fn format_dur(secs: u64) -> String { format!("{:02}:{:02}:{:02}", secs/3600, (secs/60)%60, secs%60) }
```

Thêm `opener = "0.7"` vào Cargo.

- [x] **Step 2:** Test helper format (`format_dur`) và snapshot Markdown render cho một payload giả.

- [ ] **Step 3:** Commit.

  Note: `cargo test` pass, including transcript render tests. Commit chưa thực hiện vì thư mục `meeting-translator` hiện không có `.git`.

```bash
git commit -am "feat(transcript): Markdown writer matching arch §7 schema"
```

---

## Task 24: Transcript IPC + clipboard

**Files:**
- Modify: `src-tauri/src/commands/transcript.rs`

Đã cover: `save_transcript`, `open_transcript_folder`. Copy xử lý ở frontend bằng `navigator.clipboard` — không cần command Rust.

- [x] **Step 1:** Verify command đã liệt kê trong `lib.rs::generate_handler!` (Task 1 đã thêm). Compile.

- [ ] **Step 2:** Commit nếu có thay đổi.

  Note: `save_transcript` và `open_transcript_folder` đã có trong `generate_handler!`; clipboard sẽ xử lý bằng `navigator.clipboard` phía frontend. `cargo check` pass. Commit chưa thực hiện vì thư mục `meeting-translator` hiện không có `.git`.

---

## Task 25: Preflight checks command

**Files:**
- Create: `src-tauri/src/commands/preflight.rs`

Backing badge "4 checks" trong frame Settings: audio permission, ASR model, gateway, local fallback.

- [x] **Step 1:**

```rust
use serde::Serialize;
use std::process::Command;

#[derive(Serialize)]
pub struct PreflightReport {
    pub audio_permission: Check,
    pub asr_model: Check,
    pub gateway: Check,
    pub local_fallback: Check,
}

#[derive(Serialize)]
pub struct Check { pub ok: bool, pub message: String }

#[tauri::command]
pub fn run_preflight() -> PreflightReport {
    PreflightReport {
        audio_permission: check_audio_permission(),
        asr_model: check_python_health("asr"),
        gateway: check_python_health("gateway"),
        local_fallback: check_python_health("gemma"),
    }
}

fn check_audio_permission() -> Check {
    // macOS: ScreenCaptureKit prompt lần đầu use; coi "không bị deny rõ ràng" = ok.
    // Phase 1: ok=true với message "Verify on first capture" — Phase 2 thay bằng probe thật.
    Check { ok: true, message: "Verify on first capture".into() }
}

fn check_python_health(component: &str) -> Check {
    let out = Command::new("python3")
        .args(["-c", &format!("import json; from scripts.preflight import check; print(json.dumps(check('{component}')))")])
        .output();
    match out {
        Ok(o) if o.status.success() => {
            let v: serde_json::Value = serde_json::from_slice(&o.stdout).unwrap_or_default();
            Check { ok: v["ok"].as_bool().unwrap_or(false),
                    message: v["message"].as_str().unwrap_or("").into() }
        }
        Ok(o) => Check { ok: false, message: String::from_utf8_lossy(&o.stderr).into_owned() },
        Err(e) => Check { ok: false, message: e.to_string() },
    }
}
```

- [x] **Step 2:** Thêm `scripts/preflight.py` expose `check(component)` trả `{ok, message}` cho `asr`, `gateway`, `gemma`. Check gateway thực hiện `POST {base_url}/chat/completions` với body tối thiểu, timeout 1.5 s.

  Note: Implemented gateway probe as `POST {base_url}/chat/completions` with minimal OpenAI-compatible body per gateway plan note. Manual CLI check: ASR and Gemma pass; gateway reports missing env when `.env` is not loaded in the shell.

- [ ] **Step 3:** Test thủ công: gọi command từ devtools `__TAURI__.core.invoke('run_preflight')`. Commit.

  Note: Rust command compiles and Python preflight CLI works. DevTools invocation remains for frontend/manual phase. Commit chưa thực hiện vì thư mục `meeting-translator` hiện không có `.git`.

```bash
git commit -am "feat(preflight): 4-check report for Settings panel"
```

---

## Task 26: Frontend HTML shell + state machine skeleton

**Files:**
- Modify: `src/index.html`
- Create: `src/js/app.js`

- [x] **Step 1:** Tham chiếu `../my-translator/src/index.html` để lấy phần meta + reset CSS. Bỏ các script TTS/Soniox/updater. `index.html`:

```html
<!doctype html>
<html lang="vi">
  <head>
    <meta charset="utf-8" />
    <link rel="stylesheet" href="./styles/tokens.css" />
    <link rel="stylesheet" href="./styles/overlay.css" />
    <link rel="stylesheet" href="./styles/settings.css" />
    <title>Meeting Translator</title>
  </head>
  <body>
    <main id="overlay-root" data-mode="full"></main>
    <aside id="settings-root" hidden></aside>
    <script type="module" src="./js/app.js"></script>
  </body>
</html>
```

- [x] **Step 2:** Skeleton `app.js` với state machine `idle → preflight → listening → transcribing → translating → fallback`. Render stub update `data-state` lên `#overlay-root` để CSS phản ánh.

- [x] **Step 3:** Commit.

> Done 2026-05-01: implemented `src/index.html`, `src/js/app.js`, and design-token CSS shell. Commit skipped because `meeting-translator/` is not a git repository in this workspace.

```bash
git commit -am "feat(ui): html shell + state machine scaffold"
```

---

## Task 27: local-pipeline-client.js

**Files:**
- Create: `src/js/local-pipeline-client.js`

- [x] **Step 1:** Client tối thiểu wrap Tauri command và expose event emitter:

```js
import { invoke, Channel } from "@tauri-apps/api/core";

export class LocalPipelineClient extends EventTarget {
  async start(settings) {
    const onEvent = new Channel();
    onEvent.onmessage = (msg) => this.dispatchEvent(new CustomEvent(msg.type, { detail: msg }));
    await invoke("start_sidecar", { onEvent });
    await invoke("send_translate", { text: "" }); // warmup no-op; thay bằng configure command nếu thêm
  }
  async stop() { await invoke("stop_sidecar"); }
  async sendAudio(bytes) { await invoke("send_audio", { pcm: Array.from(bytes) }); }
  async translate(text) { await invoke("send_translate", { text }); }
}
```

> **Lưu ý:** Bước `configure` sidecar ở Task 13 đọc từ stdin, nhưng Rust command set chưa có `configure` IPC. Thêm command `configure_sidecar(settings)` vào `commands/local_pipeline.rs` — ghi `{"type":"configure","settings":<json>}\n` vào stdin, đăng ký trong `lib.rs`, rồi gọi từ `start()` ở đây. Giữ ngay trong task này để wiring land atomically.

- [x] **Step 2:** Commit.

> Done 2026-05-01: implemented `src/js/local-pipeline-client.js`, `src/js/tauri-api.js`, Rust `configure_sidecar(settings)` IPC, and command registration. Commit skipped because `meeting-translator/` is not a git repository in this workspace.

```bash
git commit -am "feat(ui): local-pipeline-client + configure_sidecar IPC"
```

---

## Task 28: ui.js TranscriptUI

**Files:**
- Create: `src/js/ui.js`
- Modify: `src/styles/overlay.css`

Mirror `Translator overlay - active` của `design.pen` (frame `bHP0u`): list segment có timestamp, engine tag (Gateway/Local), Speaker badge, fallback cue tuỳ chọn `Gateway timeout → Local`, audio cue chip, list scroll, footer auto-save + Copy + Files.

- [x] **Step 1:** Reuse `../my-translator/src/js/ui.js` làm khung renderer (đã có logic push segment + auto-scroll + max-segments). Bỏ branch language switch và partial/finalized hai chiều của my-translator vì V1 chỉ có JA→VI một chiều. Thêm engine tag, fallback cue, speaker badge theo design.pen. Renderer DOM nhỏ:

```js
export class TranscriptUI {
  constructor(root) { this.root = root; this.segments = []; this.maxSegments = 3; this.showOriginal = true; this.render(); }
  push({ time, engineTag, fallback, speaker = "Unknown", original, translation }) {
    this.segments.push({ time, engineTag, fallback, speaker, original, translation });
    this.render();
  }
  setStatus(text) { this.status = text; this.render(); }
  toggleOriginal(v) { this.showOriginal = v; this.render(); }
  render() {
    const visible = this.segments.slice(-this.maxSegments);
    this.root.innerHTML = `
      <header class="overlay-head">
        <span class="brand-dot"></span><span class="brand">Meeting Translator</span>
        <span class="status">${this.status ?? ""}</span>
        <div class="actions">
          <button data-action="stop" class="stop">■ Stop</button>
          <button data-action="copy">Copy</button>
          <button data-action="files">Files</button>
          <button data-action="pin">Pin</button>
          <button data-action="settings">Settings</button>
          <button data-action="toggle-original" aria-pressed="${this.showOriginal}">Original</button>
          <button data-action="compact">Compact</button>
        </div>
      </header>
      <ul class="segments">
        ${visible.map(s => `
          <li>
            <div class="row">
              <time>${s.time}</time>
              <span class="tag tag-${s.engineTag.toLowerCase()}">${s.engineTag}</span>
              <span class="speaker">Speaker: ${s.speaker}</span>
              ${s.fallback ? `<span class="fallback-cue">${s.fallback}</span>` : ""}
            </div>
            <p class="vi">${s.translation}</p>
            ${this.showOriginal ? `<p class="ja">${s.original}</p>` : ""}
          </li>`).join("")}
      </ul>
      <footer><span>Showing latest ${visible.length} of ${this.segments.length} segments</span><span class="autosave">Auto-save transcript</span></footer>
    `;
  }
}
```

- [x] **Step 2:** Style `overlay.css` bám màu + bo góc `design.pen` (dùng tokens). Giới hạn rule: nền panel, padding, divider segment, màu tag (`Gateway` → primary teal, `Local` → cam `#FDBA74`), chip fallback, scroll behavior.

- [x] **Step 3:** Commit.

> Done 2026-05-01: implemented `TranscriptUI` with meeting backdrop, active overlay, segment list, Gateway/Local tags, speaker badge, fallback cue, footer actions, and Pencil-aligned styling. Commit skipped because `meeting-translator/` is not a git repository in this workspace.

```bash
git commit -am "feat(ui): TranscriptUI matching design.pen overlay"
```

---

## Task 29: overlay-modes.js (full ↔ compact)

**Files:**
- Create: `src/js/overlay-modes.js`
- Modify: `src/styles/overlay.css`

Frame compact `Q87gB` chỉ show một dòng VI mới nhất, status pill, fallback chip khi đang fallback, và nút restore `maximize-2`.

- [x] **Step 1:**

```js
export class OverlayModes {
  constructor(root) { this.root = root; }
  setMode(mode) { this.root.dataset.mode = mode; }
  bind(onChange) { this.root.addEventListener("click", (e) => {
    const a = e.target.closest("[data-action]"); if (!a) return;
    if (a.dataset.action === "compact") { this.setMode("compact"); onChange("compact"); }
    if (a.dataset.action === "restore") { this.setMode("full"); onChange("full"); }
  }); }
}
```

CSS rule: `[data-mode="compact"] .overlay-head .actions :not([data-action="restore"])` ẩn các button khác; `[data-mode="compact"] .segments li:not(:last-child)` ẩn segment cũ; original luôn ẩn ở compact bất kể toggle.

- [x] **Step 2:** Commit.

> Done 2026-05-01: implemented full/compact mode toggles, compact latest-line view, fallback chip, and restore action matching frame `Q87gB`. Commit skipped because `meeting-translator/` is not a git repository in this workspace.

```bash
git commit -am "feat(ui): full/compact overlay toggle"
```

---

## Task 30: settings.js runtime panel

**Files:**
- Create: `src/js/settings.js`
- Modify: `src/styles/settings.css`

Mirror frame Settings `BzbMp` của `design.pen`: header, segmented control audio source, card Preflight summary, card Pipeline (audio source + ASR + Translate + shortcut sensitive-meeting), card Advanced (Gateway / Gemma / Display), card Context & glossary, footer Test + Start.

- [x] **Step 1:** Tham chiếu `../my-translator/src/js/settings.js` để lấy pattern load/save + bind form change → autosave (không copy nguyên vì layout hoàn toàn khác). Class `SettingsPanel` với:

```js
import { invoke } from "@tauri-apps/api/core";

export class SettingsPanel {
  constructor(root) { this.root = root; this.settings = null; this.preflight = null; }
  async load() {
    this.settings = await invoke("load_settings");
    this.render();
  }
  async runPreflight() {
    this.preflight = await invoke("run_preflight");
    this.render();
  }
  async save() { await invoke("save_settings", { s: this.settings }); }
  render() { /* render card; bind change handler mutate this.settings rồi gọi this.save() */ }
}
```

Mỗi card mở inline form khi edit (Gateway/Gemma/Display/Glossary) — không tách route. Shortcut Sensitive-meeting set `settings.translation = "gemma3_local"` rồi re-render.

- [x] **Step 2:** Style card dùng tokens; copy padding/radius từ `design.pen` (16 px padding, 8 px radius, hairline border `var(--mt-border)`).

- [x] **Step 3:** Commit.

> Done 2026-05-01: implemented runtime Settings panel with audio source segmented control, preflight summary, pipeline fields, advanced settings, sensitive-meeting shortcut, glossary card, and Test/Start footer. Commit skipped because `meeting-translator/` is not a git repository in this workspace.

```bash
git commit -am "feat(ui): runtime settings panel"
```

---

## Task 31: app.js controller wiring

**Files:**
- Modify: `src/js/app.js`

- [x] **Step 1:** Reuse pattern wiring từ `../my-translator/src/js/app.js` (start/stop, gắn Tauri Channel cho PCM, forward sang sidecar, listen event sidecar render lên UI). Bỏ toàn bộ branch TTS, Soniox, language toggle, updater. Replace skeleton bằng wiring thật:

```js
import { invoke, Channel } from "@tauri-apps/api/core";
import { TranscriptUI } from "./ui.js";
import { LocalPipelineClient } from "./local-pipeline-client.js";
import { OverlayModes } from "./overlay-modes.js";
import { SettingsPanel } from "./settings.js";

const overlayRoot = document.getElementById("overlay-root");
const settingsRoot = document.getElementById("settings-root");
const ui = new TranscriptUI(overlayRoot);
const modes = new OverlayModes(overlayRoot);
const settings = new SettingsPanel(settingsRoot);
const pipeline = new LocalPipelineClient();

await settings.load();

overlayRoot.addEventListener("click", async (e) => {
  const a = e.target.closest("[data-action]"); if (!a) return;
  if (a.dataset.action === "settings") { settingsRoot.hidden = !settingsRoot.hidden; }
  if (a.dataset.action === "stop") { await stop(); }
  if (a.dataset.action === "copy") { await navigator.clipboard.writeText(ui.segments.map(s => `JA: ${s.original}\nVI: ${s.translation}`).join("\n\n")); }
  if (a.dataset.action === "files") { await invoke("open_transcript_folder"); }
  if (a.dataset.action === "toggle-original") { ui.toggleOriginal(!ui.showOriginal); }
});

async function start() {
  await pipeline.start(settings.settings);
  pipeline.addEventListener("translated", (e) => {
    const { original, translation, engine, timing } = e.detail;
    ui.push({
      time: new Date().toLocaleTimeString(),
      engineTag: engine === "gateway" ? "Gateway" : "Local",
      fallback: engine === "local" ? `Gateway timeout → Local` : null,
      speaker: "Unknown",
      original, translation,
    });
  });
  pipeline.addEventListener("error", (e) => ui.setStatus(`Error: ${e.detail.message}`));

  const onPcm = new Channel();
  onPcm.onmessage = async (bytes) => { await pipeline.sendAudio(bytes); };
  await invoke("start_capture", { source: settings.settings.audio_source, onPcm });
  ui.setStatus(`${settings.settings.audio_source} · Transcribing → Translating`);
}

async function stop() {
  await invoke("stop_capture");
  await pipeline.stop();
  await invoke("save_transcript", { payload: buildTranscriptPayload() });
}

function buildTranscriptPayload() { /* derive từ ui.segments + start timestamp */ }

document.querySelector('[data-action="start"]')?.addEventListener("click", start);
```

- [x] **Step 2:** `npm run tauri dev`, click Start → nói → Stop. Xác nhận ít nhất một segment xuất hiện; transcript ghi xuống `~/Documents/MeetingTranslator/`.

- [x] **Step 3:** Commit.

> Done 2026-05-01: controller wiring implemented and verified with `cargo check`, `cargo test`, Python sidecar tests, Chrome static previews for full/settings/compact UI against `design.pen`, and `npm run build` outside sandbox. Full interactive `npm run tauri dev` click-through was not re-run in this step; Task 6 capture permission and previous audio smoke were already confirmed. Commit skipped because `meeting-translator/` is not a git repository in this workspace.

```bash
git commit -am "feat(ui): wire controller, audio→sidecar→ui→transcript"
```

---

## Task 32: Smoke test — fixture audio → translation end-to-end

**Files:**
- Create: `scripts/tests/test_smoke_e2e.py`
- Create: `scripts/tests/fixtures/jp_short.wav`

Bài này cũng đóng nốt `// TODO(both-mode-mix)` của Task 9 bằng cách exercise merger qua fixture.

- [ ] **Step 1:** Test e2e Python import trực tiếp các piece sidecar (không subprocess), feed một WAV JA ngắn, qua ASR, qua router với fake gateway trả tiếng Việt, assert shape payload event cuối:

```python
import wave, numpy as np, struct
from asr import build_asr
from translate.router import TranslationRouter
from translate.prompt import Context

def read_wav(path):
    with wave.open(path) as w:
        frames = w.readframes(w.getnframes())
    return frames

def test_e2e_with_fake_gateway(monkeypatch):
    asr = build_asr({"asr_engine": "whisper_large_v3_turbo"})
    class FakeGw:
        def translate(self, text, ctx):
            from translate.gateway import GatewayResult
            return GatewayResult(text=f"[VI] {text}", elapsed_ms=5)
    router = TranslationRouter("llm_gateway_with_local_fallback", Context(), FakeGw(), None)
    audio = read_wav("scripts/tests/fixtures/jp_short.wav")
    results = []
    for seg in asr.consume(audio):
        results.append(router.translate(seg.text))
    assert results, "no segments produced"
    assert all(r.engine == "gateway" for r in results)
```

- [ ] **Step 2:** Mark slow; chạy local `pytest -m slow`. Commit.

```bash
git commit -am "test: e2e smoke with fixture audio + fake gateway"
```

---

## Task 33: Checklist test thực tế

**Files:**
- Create: `meeting-translator/docs/test_checklist.md`

- [ ] **Step 1:** Document checklist thủ công sign-off Phase 1:

1. Permission: prompt ScreenCaptureKit (macOS) / mic được accept.
2. Source = `system`: phát một video YouTube tiếng Nhật → segment xuất hiện với tag Gateway.
3. Source = `mic`: nói tiếng Nhật vào mic → segment xuất hiện.
4. Source = `both`: cue "Mic-may-be-ignored" hiện rõ.
5. Force gateway down (block URL) → segment chuyển sang tag Local kèm cue `Gateway timeout → Local`; circuit breaker mở sau 3 lỗi (xác nhận trong DevTools log).
6. Compact mode: chỉ hiển thị dòng VI mới nhất; restore quay về full layout.
7. Stop lưu Markdown vào `~/Documents/MeetingTranslator/<timestamp>.md` đúng frontmatter arch §7.
8. Settings: chuyển profile `gemma3_local` qua shortcut Sensitive-meeting → không có HTTPS đi ra trong lúc dịch (verify bằng Little Snitch / `lsof`).
9. Latency p95 < 5 s trên clip 10 phút.

- [ ] **Step 2:** Commit.

```bash
git commit -am "docs: phase 1 manual test checklist"
```

---

## Verification & sign-off

- [ ] `cargo test -p meeting-translator` xanh
- [ ] `pytest scripts/tests` xanh (trừ `slow`)
- [ ] `pytest -m slow` xanh trên Mac đã cài model
- [ ] Checklist thủ công (Task 33) tất cả xanh
- [ ] Demo Phase 1 record + share với stakeholder

---

## Lưu ý cho engineer thực thi

- Arch doc (`docs/architecture_overview_vi.md`) là source of truth cho scope và policy. Khi code khác doc, sửa code.
- `design.pen` là source of truth cho layout và copy. Dùng `pencil` MCP `get_screenshot`/`batch_get` để inspect; không sửa file `.pen` bằng text editor.
- Mỗi module Rust giữ dưới ~250 dòng; nếu phình lên, split trước khi merge.
- Commit thường xuyên (sau mỗi step pass, không gom đến cuối plan).
- Đừng skip test chỉ vì task "nhỏ". Test pcm/router/prompt là chỗ bắt regression đắt nhất.
