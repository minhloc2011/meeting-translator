import { invoke } from "./tauri-api.js";

export class SettingsPanel extends EventTarget {
  constructor(root) {
    super();
    this.root = root;
    this.settings = null;
    this.preflight = null;
  }

  async load() {
    this.settings = await invoke("load_settings");
    this.render();
  }

  async runPreflight() {
    this.preflight = await invoke("run_preflight");
    this.render();
  }

  async save() {
    await invoke("save_settings", { settings: this.settings });
    this.dispatchEvent(new CustomEvent("settingschange", { detail: this.settings }));
  }

  bind() {
    this.root.addEventListener("click", async (event) => {
      const action = event.target.closest("[data-action]")?.dataset.action;
      if (!action) return;
      if (action === "close-settings") await invoke("close_current_window");
      if (action === "preflight") await this.runPreflight();
      if (action === "sensitive") {
        this.settings.translation = "gemma3_local";
        await this.save();
        this.render();
      }
    });

    this.root.addEventListener("change", async (event) => {
      const input = event.target;
      const path = input.dataset.setting;
      if (!path) return;
      setPath(this.settings, path, readValue(input));
      await this.save();
      this.render();
    });
  }

  render() {
    if (!this.settings) return;
    const s = this.settings;
    const checks = this.preflight ? Object.values(this.preflight) : [];
    const okCount = checks.filter((check) => check.ok).length;
    const checkLabel = this.preflight ? `${okCount} checks` : "4 checks";
    const gateway = s.gateway ?? {};
    const gemma = s.gemma ?? {};
    const display = s.display ?? {};
    const context = s.context ?? {};

    this.root.innerHTML = `
      <div class="settings-panel">
        <header class="settings-header">
          <div>
            <h1>Runtime Settings</h1>
            <p>Cấu hình capture, ASR và translation cho cuộc họp tiếng Nhật.</p>
          </div>
          <button data-action="close-settings" title="Close">×</button>
        </header>

        <section class="settings-card info-card">
          <div class="card-row">
            <h2>How to use this window</h2>
            <span class="spacer"></span>
            <span class="autosave-badge">Auto-save</span>
          </div>
          <p>${usageText(s)}</p>
        </section>

        <section class="settings-card">
          <h2>Audio source</h2>
          <div class="segmented">
            ${segment("System", "system", s.audio_source)}
            ${segment("Mic", "mic", s.audio_source)}
            ${segment("Both", "both", s.audio_source)}
          </div>
        </section>

        <section class="settings-card preflight-card">
          <div class="card-row">
            <span class="warn-dot"></span>
            <h2>Preflight required</h2>
            <span class="spacer"></span>
            <button data-action="preflight" class="check-badge">${checkLabel}</button>
          </div>
          <p>${preflightText(this.preflight)}</p>
        </section>

        <section class="settings-card">
          <h2>Pipeline</h2>
          <label class="field-row">
            <span>ASR</span>
            <select data-setting="asr_engine">
              ${option("kotoba_whisper", "Kotoba-Whisper", s.asr_engine)}
              ${option("whisper_large_v3_turbo", "Whisper large-v3-turbo", s.asr_engine)}
            </select>
          </label>
          <label class="field-row teal">
            <span>Translate</span>
            <select data-setting="translation">
              ${option("llm_gateway_with_local_fallback", "Gateway + local fallback", s.translation)}
              ${option("llm_gateway", "Gateway only", s.translation)}
              ${option("gemma3_local", "Gemma local", s.translation)}
            </select>
          </label>
          <button data-action="sensitive" class="privacy-btn">Sensitive meeting: switch to gemma3_local</button>
        </section>

        <section class="settings-card">
          <h2>Advanced</h2>
          ${textInput("Gateway URL", "gateway.base_url", gateway.base_url)}
          ${textInput("Gateway model", "gateway.model", gateway.model)}
          ${numberInput("Timeout ms", "gateway.timeout_ms", gateway.timeout_ms)}
          ${textInput("Gemma path", "gemma.model_path", gemma.model_path)}
          ${numberInput("Font size", "display.font_size_px", display.font_size_px)}
          ${numberInput("Max segments", "display.max_visible_segments", display.max_visible_segments)}
          <label class="checkbox-row"><input type="checkbox" data-setting="display.show_original" ${display.show_original ? "checked" : ""}> Show original</label>
        </section>

        <section class="settings-card glossary-card">
          <div class="card-row">
            <h2>Context & glossary</h2>
            <span class="spacer"></span>
            <strong>Edit</strong>
          </div>
          ${textInput("Project", "context.project_name", context.project_name)}
          ${textInput("Topic", "context.meeting_topic", context.meeting_topic)}
          <pre>domain_terms: ${(context.domain_terms ?? []).join(", ")}
translation_terms: ${(context.translation_terms ?? []).map((p) => `${p.source}→${p.target}`).join(", ")}</pre>
        </section>

        <footer class="settings-footer">
          <div class="settings-footer-note">Settings save ngay khi đổi. Đóng cửa sổ này rồi bấm Start ở màn hình chính để chạy capture.</div>
          <button data-action="preflight" class="secondary">Run checks</button>
          <button data-action="close-settings" class="primary">Close</button>
        </footer>
      </div>
    `;
  }
}

function segment(label, value, current) {
  return `<label class="${current === value ? "active" : ""}">
    <input type="radio" name="audio-source" data-setting="audio_source" value="${value}" ${current === value ? "checked" : ""}>
    ${label}
  </label>`;
}

function option(value, label, current) {
  return `<option value="${value}" ${current === value ? "selected" : ""}>${label}</option>`;
}

function textInput(label, path, value = "") {
  return `<label class="input-row"><span>${label}</span><input data-setting="${path}" value="${escapeHtml(value)}"></label>`;
}

function numberInput(label, path, value = 0) {
  return `<label class="input-row"><span>${label}</span><input type="number" data-setting="${path}" value="${Number(value) || 0}"></label>`;
}

function preflightText(report) {
  if (!report) return "Audio permission · ASR model · Gateway · Local fallback";
  return Object.entries(report)
    .map(([key, check]) => `${check.ok ? "✓" : "!"} ${key}: ${check.message}`)
    .join(" · ");
}

function usageText(settings) {
  const asr = settings.asr_engine === "whisper_large_v3_turbo"
    ? "Whisper large-v3-turbo"
    : "Kotoba-Whisper";
  const translation = {
    llm_gateway_with_local_fallback: "Gateway + Gemma fallback",
    llm_gateway: "Gateway only",
    gemma3_local: "Gemma local as primary",
  }[settings.translation] ?? settings.translation;

  return [
    `ASR hiện tại: ${asr}. Translation hiện tại: ${translation}.`,
    "Muốn test speech-to-text trước: chọn ASR, bấm Run checks, đóng cửa sổ này, rồi bấm Start ở overlay chính. Japanese transcript sẽ xuất hiện trước khi dòng dịch hiện ra.",
    "Muốn dùng Gemma 3 làm translator chính: đặt Translate = Gemma local.",
  ].join(" ");
}

function readValue(input) {
  if (input.type === "checkbox") return input.checked;
  if (input.type === "number") return Number(input.value);
  return input.value;
}

function setPath(target, path, value) {
  const keys = path.split(".");
  let cursor = target;
  for (const key of keys.slice(0, -1)) {
    cursor[key] ??= {};
    cursor = cursor[key];
  }
  cursor[keys.at(-1)] = value;
}

function escapeHtml(value = "") {
  return String(value).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
}
