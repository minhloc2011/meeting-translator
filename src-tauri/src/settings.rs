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
pub enum AudioSource {
    #[default]
    System,
    Mic,
    Both,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum AsrEngine {
    #[default]
    KotobaWhisper,
    WhisperLargeV3Turbo,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum TranslationProfile {
    #[default]
    LlmGatewayWithLocalFallback,
    LlmGateway,
    Gemma3Local,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(default)]
pub struct GatewayCfg {
    pub base_url: String,
    pub model: String,
    pub api_key_keychain_ref: Option<String>,
    #[serde(default = "default_timeout_ms")]
    pub timeout_ms: u32,
}

impl Default for GatewayCfg {
    fn default() -> Self {
        Self {
            base_url: std::env::var("MT_GATEWAY_BASE_URL").unwrap_or_default(),
            model: std::env::var("MT_GATEWAY_CHAT_MODEL").unwrap_or_default(),
            api_key_keychain_ref: std::env::var("MT_GATEWAY_API_KEY_KEYCHAIN_REF").ok(),
            timeout_ms: std::env::var("MT_GATEWAY_TIMEOUT_MS")
                .ok()
                .and_then(|value| value.parse().ok())
                .unwrap_or_else(default_timeout_ms),
        }
    }
}

fn default_timeout_ms() -> u32 {
    5_000
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(default)]
pub struct GemmaCfg {
    pub model_path: String,
    pub runtime: String,
    pub quantization: String,
}

impl Default for GemmaCfg {
    fn default() -> Self {
        Self {
            model_path: default_gemma_model_path(),
            runtime: "mlx_auto".into(),
            quantization: "q4".into(),
        }
    }
}

fn default_gemma_model_path() -> String {
    if let Ok(path) = std::env::var("MT_GEMMA_MODEL_PATH") {
        return expand_home(&path);
    }

    dirs::home_dir()
        .unwrap_or_else(|| PathBuf::from("~"))
        .join("Models")
        .join("meeting-translator")
        .join("gemma")
        .join("gemma-3-local.gguf")
        .to_string_lossy()
        .into_owned()
}

fn expand_home(path: &str) -> String {
    if let Some(rest) = path.strip_prefix("~/") {
        if let Some(home) = dirs::home_dir() {
            return home.join(rest).to_string_lossy().into_owned();
        }
    }

    path.to_string()
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(default)]
pub struct DisplayCfg {
    pub font_size_px: u32,
    pub max_visible_segments: u32,
    pub show_original: bool,
    pub compact_mode: bool,
    pub always_on_top: bool,
}

impl Default for DisplayCfg {
    fn default() -> Self {
        Self {
            font_size_px: 19,
            max_visible_segments: 3,
            show_original: true,
            compact_mode: false,
            always_on_top: true,
        }
    }
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct ContextCfg {
    pub meeting_topic: String,
    pub project_name: String,
    pub participants: Vec<String>,
    pub domain_terms: Vec<String>,
    pub translation_terms: Vec<TermPair>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct TermPair {
    pub source: String,
    pub target: String,
}

#[derive(Default)]
pub struct SettingsState(pub Mutex<Settings>);

pub fn settings_path() -> PathBuf {
    dirs::config_dir()
        .unwrap_or_else(|| PathBuf::from("."))
        .join("meeting-translator")
        .join("settings.json")
}

pub fn load() -> Settings {
    let mut settings = std::fs::read_to_string(settings_path())
        .ok()
        .and_then(|value| serde_json::from_str::<Settings>(&value).ok())
        .unwrap_or_default();

    hydrate_gateway_from_env_if_missing(&mut settings);
    settings
}

pub fn save(settings: &Settings) -> std::io::Result<()> {
    let path = settings_path();
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent)?;
    }

    let bytes = serde_json::to_vec_pretty(settings)?;
    std::fs::write(path, bytes)
}

fn hydrate_gateway_from_env_if_missing(settings: &mut Settings) {
    if settings.gateway.base_url.is_empty() {
        if let Ok(value) = std::env::var("MT_GATEWAY_BASE_URL") {
            settings.gateway.base_url = value;
        }
    }

    if settings.gateway.model.is_empty() {
        if let Ok(value) = std::env::var("MT_GATEWAY_CHAT_MODEL") {
            settings.gateway.model = value;
        }
    }

    if settings.gateway.api_key_keychain_ref.is_none() {
        settings.gateway.api_key_keychain_ref =
            std::env::var("MT_GATEWAY_API_KEY_KEYCHAIN_REF").ok();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn defaults_round_trip_through_json() {
        let settings = Settings::default();
        let bytes = serde_json::to_vec(&settings).unwrap();
        let back: Settings = serde_json::from_slice(&bytes).unwrap();

        assert!(matches!(back.audio_source, AudioSource::System));
        assert_eq!(back.gateway.timeout_ms, 5_000);
        assert!(back.display.show_original);
    }
}
