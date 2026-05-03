export class TranscriptUI {
  constructor(root) {
    this.root = root;
    this.segments = [];
    this.maxSegments = 3;
    this.showOriginal = true;
    this.status = "Ready";
    this.running = false;
    this.phase = "idle";
    this.render();
  }

  applySettings(settings) {
    this.maxSegments = settings?.display?.max_visible_segments ?? 3;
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
    this.render();
  }

  pushPartial(segment) {
    const live = this.segments.findLast((item) => item.live);
    if (live) {
      Object.assign(live, normalizeSegment(segment, { stage: "asr", live: true, pending: true }));
    } else {
      this.segments.push(normalizeSegment(segment, { stage: "asr", live: true, pending: true }));
    }
    this.render();
  }

  pushResult(segment) {
    const normalized = normalizeSegment(segment, { stage: "translation", live: false, pending: true });
    const liveIndex = this.segments.findLastIndex((item) => item.live);
    if (liveIndex >= 0) {
      this.segments[liveIndex] = normalized;
    } else {
      this.segments.push(normalized);
    }
    this.render();
  }

  pushTranslation(segment) {
    const normalized = normalizeSegment(segment, { stage: "done", live: false, pending: false });
    const pendingIndex = this.segments.findLastIndex((item) => item.pending && originalsMatch(item.original, segment.original));
    if (pendingIndex >= 0) {
      this.segments[pendingIndex] = { ...this.segments[pendingIndex], ...normalized };
    } else {
      this.segments.push(normalized);
    }
    this.render();
  }

  seedDesignState(state) {
    this.clear();
    if (state === "recording") {
      this.setRunning(true);
      this.pushPartial({
        time: "10:43",
        speaker: "Sato",
        original: "リリース前にAPI仕様をもう一度確認したいです…",
      });
      this.setPhase("transcribing", "Both · Capturing → Transcribing");
    }
    if (state === "active") {
      this.setRunning(true);
      designSegments().forEach((segment) => this.pushTranslation(segment));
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
    const latest = this.segments.at(-1);
    const visible = this.segments.slice(-this.maxSegments).reverse();
    const fallbackActive = latest?.engineTag === "Local" || Boolean(latest?.fallback);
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
          ${renderIconButton("copy", "copy", "Copy")}
          ${renderIconButton("files", "folder-open", "Files")}
          ${renderIconButton("pin", "pin", "Pin")}
          ${renderIconButton("settings", "settings", "Settings")}
          <button data-action="toggle-original" class="text-btn" aria-pressed="${this.showOriginal}"><span class="icon">${iconGlyph("eye")}</span><span>Original</span></button>
          <button data-action="compact" class="text-btn"><span class="icon">${iconGlyph("minimize-2")}</span><span>Compact</span></button>
          ${renderIconButton("restore", "maximize-2", "Restore", "restore-btn")}
        </header>
        <div class="compact-line">
          <span class="mini-dot"></span>
          <span class="mini-title">JA → VI</span>
          <span class="mini-state">${fallbackActive ? "Local fallback · 2.8s" : compactState(this.phase)}</span>
          <span class="mini-spacer"></span>
          <span class="icon mini-icon">${iconGlyph("audio-lines")}</span>
          <span class="icon mini-icon">${iconGlyph("pin")}</span>
          ${fallbackActive ? `<span class="fallback-chip"><span></span>Fallback</span>` : ""}
        </div>
        ${visible.length ? renderSegments(visible, this.showOriginal) : renderEmptyState(this.phase)}
        <footer class="overlay-footer">
          <span>${footerLabel(visible.length, this.segments.length, this.phase)}</span>
          <span class="footer-spacer"></span>
          <strong>Auto-save transcript</strong>
          ${renderButton("copy", "copy", "Copy", "footer-btn")}
          ${renderButton("files", "folder-open", "Files", "footer-btn")}
        </footer>
      </section>
    `;
  }
}

function renderSegments(rows, showOriginal) {
  return `
    <div class="scroll-wrap">
      <ul class="segments">
        ${rows.map((segment) => renderSegment(segment, showOriginal)).join("")}
      </ul>
      <div class="scrollbar" aria-hidden="true"><span></span></div>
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
    copy: "⧉",
    "folder-open": "▣",
    pin: "⌖",
    settings: "⚙",
    eye: "◉",
    "minimize-2": "↘",
    "maximize-2": "↗",
    "audio-lines": "≋",
  }[icon] ?? icon;
}

function normalizeSegment(segment, fallback) {
  return {
    id: segment.id ?? crypto.randomUUID?.() ?? `${Date.now()}-${Math.random()}`,
    time: segment.time ?? new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
    engineTag: segment.engineTag ?? engineLabel(segment.engine),
    fallback: segment.fallback ?? (segment.engine && segment.engine !== "gateway" ? "Gateway timeout → Local" : null),
    speaker: segment.speaker ?? "Unknown",
    original: segment.original ?? "",
    translation: segment.translation ?? "",
    timing: segment.timing ?? {},
    ...fallback,
  };
}

function engineLabel(engine) {
  if (!engine) return "Gateway";
  return engine === "gateway" ? "Gateway" : "Local";
}

function originalsMatch(a = "", b = "") {
  return a && b && (a === b || a.includes(b) || b.includes(a));
}

function compactState(phase) {
  if (phase === "idle") return "Ready";
  if (phase === "listening") return "Listening";
  if (phase === "transcribing") return "Capturing voice";
  return "Gateway · Translating";
}

function footerLabel(visible, total, phase) {
  if (!total) return phase === "idle" ? "No segments yet" : "Waiting for first segment";
  return `Showing latest ${visible} of ${total} segments`;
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
