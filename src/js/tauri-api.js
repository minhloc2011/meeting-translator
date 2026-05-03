export function tauriCore() {
  return window.__TAURI__?.core ?? null;
}

export async function invoke(command, args = {}) {
  const core = tauriCore();
  if (core?.invoke) {
    return core.invoke(command, args);
  }
  return mockInvoke(command, args);
}

export function createChannel() {
  const Channel = tauriCore()?.Channel;
  if (Channel) {
    return new Channel();
  }
  return { onmessage: null };
}

async function mockInvoke(command, args) {
  if (command === "load_settings") {
    return {
      audio_source: "system",
      asr_engine: "kotoba_whisper",
      translation: "llm_gateway_with_local_fallback",
      gateway: {
        base_url: "https://techtus-llm.mynavitechtus.vn/api/v1",
        model: "google/gemma-4-31B-it",
        api_key_keychain_ref: "meeting-translator-gateway",
        timeout_ms: 5000,
      },
      gemma: {
        model_path: "~/Models/meeting-translator/gemma/gemma-3-local.gguf",
        runtime: "mlx_auto",
        quantization: "q4",
      },
      display: {
        font_size_px: 19,
        max_visible_segments: 3,
        show_original: true,
        compact_mode: false,
        always_on_top: true,
      },
      context: {
        meeting_topic: "Customer Sync - Tokyo Team",
        project_name: "LLM Gateway migration",
        participants: ["Sato", "You"],
        domain_terms: ["API仕様", "タイムアウト", "UAT"],
        translation_terms: [
          { source: "ゲートウェイ", target: "gateway" },
          { source: "リリース", target: "release" },
        ],
      },
    };
  }
  if (command === "run_preflight") {
    return {
      audio_permission: { ok: true, message: "Verify on first capture" },
      asr_model: { ok: true, message: "ASR model files found" },
      gateway: { ok: false, message: "missing gateway env" },
      local_fallback: { ok: true, message: "Gemma model found" },
    };
  }
  if (command === "start_capture") {
    const channel = args.onPcm;
    setTimeout(() => channel?.onmessage?.(new Uint8Array([0, 0, 0, 0])), 500);
    return null;
  }
  if (command === "open_settings_window") {
    window.open("./?settings=1", "meeting-translator-settings", "popup,width=420,height=760");
    return null;
  }
  if (command === "close_current_window") {
    window.close();
    return null;
  }
  return null;
}
