import { invoke, createChannel } from "./tauri-api.js";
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

let startedAt = null;
let currentState = "idle";

const params = new URLSearchParams(location.search);
const previewState = params.get("state");
const isSettingsWindow = params.get("settings") === "1";

if (isSettingsWindow) {
  document.documentElement.dataset.preview = "settings";
  document.body.dataset.preview = "settings";
  overlayRoot.hidden = true;
  settingsRoot.hidden = false;
}

await settings.load();
settings.bind();
ui.applySettings(settings.settings);
if (!isSettingsWindow) {
  settingsRoot.hidden = true;
}

setState("idle");

if (params.get("mode") === "compact") {
  modes.setMode("compact");
}
if (previewState) {
  ui.seedDesignState(previewState);
}

modes.bind((mode) => {
  settings.settings.display.compact_mode = mode === "compact";
});

settings.addEventListener("settingschange", (event) => {
  ui.applySettings(event.detail);
});

overlayRoot.addEventListener("click", async (event) => {
  const action = event.target.closest("[data-action]")?.dataset.action;
  if (!action) return;
  if (action === "settings") await invoke("open_settings_window");
  if (action === "start") await start();
  if (action === "stop") await stop();
  if (action === "copy") await copyTranscript();
  if (action === "files") await invoke("open_transcript_folder");
  if (action === "toggle-original") ui.toggleOriginal(!ui.showOriginal);
});

pipeline.addEventListener("ready", () => setState("preflight"));
pipeline.addEventListener("status", (event) => ui.setStatus(event.detail.message ?? currentState));
pipeline.addEventListener("utterance_started", (event) => {
  ui.applyUtteranceStarted({
    utterance_id: event.detail.utterance_id,
    started_at_ms: event.detail.started_at_ms,
  });
  setState("transcribing");
});
pipeline.addEventListener("transcript_updated", (event) => {
  ui.applyTranscript({
    utterance_id: event.detail.utterance_id,
    revision: event.detail.revision,
    text: event.detail.text,
  });
});
pipeline.addEventListener("translation_updated", (event) => {
  ui.applyTranslation({
    utterance_id: event.detail.utterance_id,
    revision: event.detail.revision,
    text: event.detail.text,
    engine: event.detail.engine,
  });
  setState(event.detail.engine === "gateway" ? "translating" : "fallback");
});
pipeline.addEventListener("utterance_finalized", (event) => {
  ui.applyUtteranceFinalized({ utterance_id: event.detail.utterance_id });
});
pipeline.addEventListener("error", (event) => {
  ui.setStatus(`Error: ${event.detail.message}`);
});

async function start() {
  if (currentState !== "idle") return;
  await settings.load();
  ui.applySettings(settings.settings);
  startedAt = new Date();
  ui.clear();
  setState("preflight");
  await pipeline.start(settings.settings);

  const onPcm = createChannel();
  onPcm.onmessage = async (bytes) => {
    await pipeline.sendAudio(bytes);
  };
  await invoke("start_capture", { source: settings.settings.audio_source, onPcm });
  ui.setRunning(true);
  setState("listening");
  settingsRoot.hidden = true;
}

async function stop() {
  if (currentState === "idle") return;
  await invoke("stop_capture");
  await pipeline.stop();
  ui.setRunning(false);
  await invoke("save_transcript", { payload: buildTranscriptPayload() });
  setState("idle");
}

async function copyTranscript() {
  const text = ui.segments
    .map((segment) => `JA: ${segment.original}\nVI: ${segment.translation}`)
    .join("\n\n");
  await navigator.clipboard?.writeText(text || ui.latestTranslation());
}

function buildTranscriptPayload() {
  const started = startedAt ?? new Date();
  return {
    started_at: started.toISOString(),
    duration_seconds: Math.max(0, Math.round((Date.now() - started.getTime()) / 1000)),
    audio_source: settings.settings.audio_source,
    asr_engine: settings.settings.asr_engine,
    translation_engine: settings.settings.translation,
    segments: ui.segments.map((segment) => ({
      time: segment.time,
      original: segment.original,
      translation: segment.translation,
    })),
  };
}

function setState(state) {
  currentState = state;
  overlayRoot.dataset.state = state;
  ui.setPhase(state, statusLabel(state));
}

function statusLabel(state) {
  const source = settings.settings?.audio_source ?? "both";
  const sourceLabel = source[0]?.toUpperCase() + source.slice(1);
  return {
    idle: "Ready",
    preflight: "Preflight checks",
    listening: `${sourceLabel} · Listening`,
    transcribing: `${sourceLabel} · Capturing → Transcribing`,
    translating: `${sourceLabel} · Transcribing → Translating`,
    fallback: "Local fallback · Translating",
  }[state] ?? state;
}
