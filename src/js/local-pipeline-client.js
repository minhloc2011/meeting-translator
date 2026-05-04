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
    const uid = "u_preview";
    setTimeout(() => {
      if (!this.started) return;
      this.dispatchEvent(
        new CustomEvent("utterance_started", {
          detail: {
            utterance_id: uid,
            started_at_ms: Date.now(),
          },
        }),
      );
    }, 200);

    setTimeout(() => {
      if (!this.started) return;
      this.dispatchEvent(
        new CustomEvent("transcript_updated", {
          detail: {
            utterance_id: uid,
            revision: 1,
            text: "リリース前にAPI仕様を",
          },
        }),
      );
    }, 500);

    setTimeout(() => {
      if (!this.started) return;
      this.dispatchEvent(
        new CustomEvent("transcript_updated", {
          detail: {
            utterance_id: uid,
            revision: 2,
            text: "リリース前にAPI仕様をもう一度確認したいです。ゲートウェイのタイムアウト対応案を今日中に送ってください。",
          },
        }),
      );
    }, 1000);

    setTimeout(() => {
      if (!this.started) return;
      this.dispatchEvent(
        new CustomEvent("translation_updated", {
          detail: {
            utterance_id: uid,
            revision: 1,
            text: "Khách hàng muốn xác nhận lại đặc tả API trước khi chốt lịch release.",
            engine: "gateway",
          },
        }),
      );
    }, 1450);

    setTimeout(() => {
      if (!this.started) return;
      this.dispatchEvent(
        new CustomEvent("utterance_finalized", {
          detail: { utterance_id: uid },
        }),
      );
    }, 1700);
  }
}
