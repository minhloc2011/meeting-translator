import { createChannel, invoke, tauriCore } from "./tauri-api.js";

export class LocalPipelineClient extends EventTarget {
  constructor() {
    super();
    this.started = false;
  }

  async start(settings) {
    const onEvent = createChannel();
    onEvent.onmessage = (msg) => {
      this.dispatchEvent(new CustomEvent(msg.type, { detail: msg }));
    };
    await invoke("start_sidecar", { onEvent });
    await invoke("configure_sidecar", { settings });
    this.started = true;

    if (!tauriCore()) {
      this.#emitPreviewEvents();
    }
  }

  async stop() {
    this.started = false;
    await invoke("stop_sidecar");
  }

  async sendAudio(bytes) {
    await invoke("send_audio", { pcm: Array.from(bytes) });
  }

  async translate(text) {
    await invoke("send_translate", { text });
  }

  #emitPreviewEvents() {
    setTimeout(() => {
      if (!this.started) return;
      this.dispatchEvent(
        new CustomEvent("partial", {
          detail: {
            original: "リリース前にAPI仕様をもう一度確認したいです…",
            speaker: "Sato",
            timing: { asr_ms: 420 },
          },
        }),
      );
    }, 450);

    setTimeout(() => {
      if (!this.started) return;
      this.dispatchEvent(
        new CustomEvent("result", {
          detail: {
            original: "リリース前にAPI仕様をもう一度確認したいです。ゲートウェイのタイムアウト対応案を今日中に送ってください。",
            speaker: "Sato",
            timing: { asr_ms: 960 },
          },
        }),
      );
    }, 900);

    setTimeout(() => {
      if (!this.started) return;
      this.dispatchEvent(
        new CustomEvent("translated", {
          detail: {
            original: "リリース前にAPI仕様をもう一度確認したいです。ゲートウェイのタイムアウト対応案を今日中に送ってください。",
            translation:
              "Khách hàng muốn xác nhận lại đặc tả API trước khi chốt lịch release. Họ đề nghị mình gửi phương án xử lý timeout gateway trong hôm nay.",
            engine: "gateway",
            timing: { translate_ms: 1240 },
          },
        }),
      );
    }, 1450);
  }
}
