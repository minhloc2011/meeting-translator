export class TranscriptUI {
  constructor(root) {
    this.root = root;
    this.segments = [];
    this.maxSegments = Infinity;
    this.showOriginal = true;
    this.status = "Ready";
    this.running = false;
    this.phase = "idle";
    this.followLatest = true;
    this.pendingScrollFrame = null;
    this.render();
  }

  applySettings(settings) {
    const limit = settings?.display?.max_visible_segments;
    this.maxSegments = !limit || limit <= 0 ? Infinity : limit;
    this.showOriginal = settings?.display?.show_original ?? true;
    this.render();
  }

  setStatus(text) {
    this.status = text;
    this.render();
  }

  setPhase(phase, status = this.status) {
    this.phase = phase;
    this.status = status;
    this.render();
  }

  setRunning(value) {
    this.running = value;
    this.render();
  }

  clear() {
    this.segments = [];
    this.followLatest = true;
    this.render();
  }

  applyUtteranceStarted({ utterance_id, started_at_ms }) {
    const existing = this.segments.find((segment) => segment.id === utterance_id);
    if (existing) return;

    const time = new Date(started_at_ms).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    });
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
    const segment = this.segments.find((item) => item.id === utterance_id);
    if (!segment) return;
    if (revision <= segment.revision) return;

    segment.revision = revision;
    segment.original = text;
    this.render();
  }

  applyTranslation({ utterance_id, revision, text, engine }) {
    const segment = this.segments.find((item) => item.id === utterance_id);
    if (!segment) return;
    if (revision <= segment.translation_revision) return;

    segment.translation_revision = revision;
    segment.translation = text;
    segment.engineTag = engine === "gateway" ? "Gateway" : "Local";
    segment.pending = false;
    this.render();
  }

  applyUtteranceFinalized({ utterance_id }) {
    const segment = this.segments.find((item) => item.id === utterance_id);
    if (!segment) return;

    segment.finalized = true;
    segment.live = false;
    this.render();
  }

  seedDesignState(state) {
    this.clear();
    if (state === "recording") {
      this.setRunning(true);
      const utteranceId = "u_seed_recording";
      this.applyUtteranceStarted({
        utterance_id: utteranceId,
        started_at_ms: Date.now(),
      });
      this.applyTranscript({
        utterance_id: utteranceId,
        revision: 1,
        text: "リリース前にAPI仕様をもう一度確認したいです…",
      });
      this.setPhase("transcribing", "Both · Capturing → Transcribing");
    }
    if (state === "active") {
      this.setRunning(true);
      designSegments().forEach((segment, index) => {
        const utteranceId = `u_seed_${index}`;
        this.applyUtteranceStarted({
          utterance_id: utteranceId,
          started_at_ms: Date.now(),
        });
        this.applyTranscript({
          utterance_id: utteranceId,
          revision: 1,
          text: segment.original,
        });
        this.applyTranslation({
          utterance_id: utteranceId,
          revision: 1,
          text: segment.translation,
          engine: "gateway",
        });
      });
      this.setPhase("translating", "Both · Transcribing → Translating");
    }
  }

  toggleOriginal(value) {
    this.showOriginal = value;
    this.render();
  }

  latestTranslation() {
    return this.segments.findLast((item) => item.translation)?.translation ?? "";
  }

  render() {
    const previousScroll = this.captureScrollState();
    const latest = this.segments.at(-1);
    const visible = this.segments.slice(-this.maxSegments);
    const latestText = latest?.translation || latest?.original || "";
    this.root.dataset.latest = latestText;
    this.root.dataset.phase = this.phase;

    this.root.innerHTML = `
      <section class="translator-overlay" data-latest="${escapeHtml(latestText)}">
        <header class="overlay-head">
          <span class="brand-dot"></span>
          <span class="brand">Meeting Translator</span>
          <span class="status-pill">${escapeHtml(this.status)}</span>
          <div class="head-spacer"></div>
          ${this.running ? renderButton("stop", "square", "Stop", "stop-btn") : renderButton("start", "play", "Start", "start-btn")}
          <button data-action="toggle-original" class="text-btn" aria-pressed="${this.showOriginal}"><span class="icon">${iconGlyph("eye")}</span><span>Original</span></button>
          ${renderIconButton("settings", "settings", "Settings", "settings-btn")}
        </header>
        ${visible.length ? renderSegments(visible, this.showOriginal) : renderEmptyState(this.phase)}
        <footer class="overlay-footer">
          <span>${footerLabel(visible.length, this.segments.length, this.phase)}</span>
          <span class="footer-spacer"></span>
          <strong>Auto-save transcript</strong>
          ${renderButton("copy-transcripts", "copy-transcripts", "Copy Transcripts", "footer-btn")}
          ${renderButton("open-files", "open-files", "Open Files", "footer-btn")}
        </footer>
      </section>
    `;

    this.bindScrollTracking();
    this.restoreScrollState(previousScroll);
  }

  captureScrollState() {
    const container = this.root.querySelector(".segments");
    if (!container) return null;
    return {
      top: container.scrollTop,
      atBottom: isNearBottom(container),
    };
  }

  bindScrollTracking() {
    const container = this.root.querySelector(".segments");
    if (!container) return;

    container.addEventListener("scroll", () => {
      this.followLatest = isNearBottom(container);
    });
  }

  restoreScrollState(previousScroll) {
    const container = this.root.querySelector(".segments");
    if (!container) return;

    const shouldFollowLatest = this.followLatest || previousScroll?.atBottom;
    if (this.pendingScrollFrame !== null) {
      cancelAnimationFrame(this.pendingScrollFrame);
    }

    this.pendingScrollFrame = requestAnimationFrame(() => {
      if (shouldFollowLatest) {
        container.scrollTop = container.scrollHeight;
      } else if (previousScroll) {
        container.scrollTop = previousScroll.top;
      }
      this.pendingScrollFrame = null;
    });
  }
}

function renderSegments(rows, showOriginal) {
  return `
    <div class="scroll-wrap">
      <ul class="segments">
        ${rows.map((segment) => renderSegment(segment, showOriginal)).join("")}
      </ul>
    </div>
  `;
}

function renderSegment(segment, showOriginal) {
  const engine = segment.pending ? "ASR" : (segment.engineTag ?? "Gateway");
  const tagClass = engine.toLowerCase();
  return `
    <li class="${segment.pending ? "pending" : ""}">
      <div class="segment-meta">
        <time>${escapeHtml(segment.time)}</time>
        <span class="engine-tag ${tagClass}">${escapeHtml(engine)}</span>
        <span class="speaker">Speaker: ${escapeHtml(segment.speaker ?? "Unknown")}</span>
        ${segment.fallback ? `<span class="fallback-cue">${escapeHtml(segment.fallback)}</span>` : ""}
        ${segment.pending ? `<span class="fallback-cue neutral">${segment.live ? "Capturing voice" : "Translating"}</span>` : ""}
      </div>
      <p class="vi">${escapeHtml(segment.translation || "Đang dịch sang tiếng Việt...")}</p>
      ${showOriginal ? `<p class="ja">${escapeHtml(segment.original)}</p>` : ""}
    </li>
  `;
}

function renderEmptyState(phase) {
  const copy = {
    idle: ["Ready for Japanese meeting translation", "Chọn nguồn audio, kiểm tra preflight, rồi bấm Start để bắt đầu capture."],
    preflight: ["Checking runtime", "Đang kiểm tra quyền audio, ASR model, gateway và local fallback."],
    listening: ["Listening for speech", "Audio đang được capture. Timeline sẽ hiện Japanese transcript trước, rồi Vietnamese translation sau."],
    transcribing: ["Capturing Japanese speech", "Đang nhận giọng nói và tạo transcript tiếng Nhật."],
  }[phase] ?? ["Waiting for meeting audio", "Transcript timeline sẽ xuất hiện tại đây khi có giọng nói."];

  return `
    <div class="empty-state">
      <div class="pulse-ring"><span></span></div>
      <div>
        <h2>${escapeHtml(copy[0])}</h2>
        <p>${escapeHtml(copy[1])}</p>
      </div>
    </div>
  `;
}

function renderIconButton(action, icon, label, extra = "") {
  return `<button data-action="${action}" class="icon-btn ${extra}" title="${label}" aria-label="${label}"><span class="icon">${iconGlyph(icon)}</span></button>`;
}

function renderButton(action, icon, label, className) {
  return `<button data-action="${action}" class="${className}" title="${label}"><span class="icon">${iconGlyph(icon)}</span><span>${label}</span></button>`;
}

function iconGlyph(icon) {
  return {
    play: "▶",
    square: "■",
    "copy-transcripts": "⎘",
    "open-files": "📂",
    settings: "⚙",
    eye: "◉",
  }[icon] ?? icon;
}

function footerLabel(visible, total, phase) {
  if (!total) return phase === "idle" ? "No segments yet" : "Waiting for first segment";
  if (visible === total) return `${total} segment${total === 1 ? "" : "s"}`;
  return `Showing latest ${visible} of ${total} segments`;
}

function isNearBottom(container, threshold = 24) {
  return container.scrollTop + container.clientHeight >= container.scrollHeight - threshold;
}

function designSegments() {
  return [
    {
      time: "10:41",
      engineTag: "Local",
      fallback: "Gateway timeout → Local",
      speaker: "Unknown",
      original: "今日のビルドが安定していれば、明日の朝にUATの日程を確認します。",
      translation: "Nếu bản build hôm nay ổn định, phía Nhật sẽ xác nhận lịch UAT vào sáng mai.",
    },
    {
      time: "10:42",
      engineTag: "Gateway",
      speaker: "Tanaka",
      original: "認証部分は変更しません。タイムアウト時に運用チームが確認できるログだけ追加してください。",
      translation:
        "Phần xác thực không thay đổi. Chỉ cần bổ sung log để team vận hành có thể kiểm tra khi request bị timeout.",
    },
    {
      time: "10:43",
      engineTag: "Gateway",
      speaker: "Sato",
      original: "リリース前にAPI仕様をもう一度確認したいです。ゲートウェイのタイムアウト対応案を今日中に送ってください。",
      translation:
        "Khách hàng muốn xác nhận lại đặc tả API trước khi chốt lịch release. Họ đề nghị mình gửi phương án xử lý timeout gateway trong hôm nay.",
    },
  ];
}

function escapeHtml(value = "") {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}
