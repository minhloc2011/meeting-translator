use super::python::resolve_python;
use crate::settings::AsrEngine;
use serde::{Deserialize, Serialize};
use std::path::PathBuf;
use std::process::Command;
use tauri::{AppHandle, Manager};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PreflightReport {
    pub audio_permission: Check,
    pub asr_model: Check,
    pub gateway: Check,
    pub local_fallback: Check,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Check {
    pub ok: bool,
    pub message: String,
}

#[tauri::command]
pub fn run_preflight(app: AppHandle) -> PreflightReport {
    let settings = crate::settings::load();
    PreflightReport {
        audio_permission: check_audio_permission(),
        asr_model: check_python_health(&app, "asr", &[asr_engine_name(&settings.asr_engine)]),
        gateway: check_python_health(&app, "gateway", &[]),
        local_fallback: check_python_health(&app, "gemma", &[]),
    }
}

#[cfg(target_os = "macos")]
fn check_audio_permission() -> Check {
    #[link(name = "CoreGraphics", kind = "framework")]
    extern "C" {
        fn CGPreflightScreenCaptureAccess() -> bool;
    }
    if unsafe { CGPreflightScreenCaptureAccess() } {
        Check {
            ok: true,
            message: "Screen recording permission granted".into(),
        }
    } else {
        Check {
            ok: false,
            message: "Screen recording permission required: open System Settings > Privacy & Security > Screen & System Audio Recording and enable Meeting Translator, then relaunch the app".into(),
        }
    }
}

#[cfg(not(target_os = "macos"))]
fn check_audio_permission() -> Check {
    Check {
        ok: true,
        message: "Verify on first capture".into(),
    }
}

fn check_python_health(app: &AppHandle, component: &str, extra_args: &[&str]) -> Check {
    let script = match resolve_preflight_script(app) {
        Ok(path) => path,
        Err(error) => {
            return Check {
                ok: false,
                message: error,
            };
        }
    };

    let python = resolve_python();
    let output = Command::new(&python)
        .arg(script)
        .arg(component)
        .args(extra_args)
        .output();
    match output {
        Ok(output) if output.status.success() => serde_json::from_slice::<Check>(&output.stdout)
            .unwrap_or_else(|error| Check {
                ok: false,
                message: format!("invalid preflight output: {error}"),
            }),
        Ok(output) => Check {
            ok: false,
            message: String::from_utf8_lossy(&output.stderr).into_owned(),
        },
        Err(error) => Check {
            ok: false,
            message: error.to_string(),
        },
    }
}

fn asr_engine_name(engine: &AsrEngine) -> &'static str {
    match engine {
        AsrEngine::KotobaWhisper => "kotoba_whisper",
        AsrEngine::WhisperLargeV3Turbo => "whisper_large_v3_turbo",
    }
}

fn resolve_preflight_script(app: &AppHandle) -> Result<PathBuf, String> {
    if let Ok(path) = app
        .path()
        .resolve("scripts/preflight.py", tauri::path::BaseDirectory::Resource)
    {
        if path.exists() {
            return Ok(path);
        }
    }

    let dev_path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("scripts")
        .join("preflight.py");
    if dev_path.exists() {
        return Ok(dev_path);
    }

    Err("scripts/preflight.py not found".into())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn audio_permission_check_returns_valid_check() {
        let check = check_audio_permission();
        // Result depends on whether screen recording permission is granted in CI/dev.
        // Just assert the struct is well-formed.
        assert!(!check.message.is_empty());
    }
}
