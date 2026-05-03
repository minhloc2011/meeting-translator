use super::python::resolve_python;
use base64::Engine;
use serde_json::Value;
use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::Mutex;
use tauri::ipc::Channel;
use tauri::{AppHandle, Manager};

#[derive(Default)]
pub struct PipelineState(Mutex<Option<Pipeline>>);

struct Pipeline {
    child: Child,
    stdin: ChildStdin,
}

#[tauri::command]
pub fn start_sidecar(
    app: AppHandle,
    on_event: Channel<Value>,
    state: tauri::State<'_, PipelineState>,
) -> Result<(), String> {
    let mut guard = state.0.lock().map_err(|error| error.to_string())?;
    if guard.is_some() {
        return Ok(());
    }

    let script = resolve_sidecar_script(&app)?;
    let python = resolve_python();
    let mut child = Command::new(&python)
        .arg(&script)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|error| {
            format!(
                "failed to start sidecar {} with {}: {error}",
                script.display(),
                python
            )
        })?;

    let stdout = child
        .stdout
        .take()
        .ok_or_else(|| "sidecar stdout unavailable".to_string())?;
    std::thread::spawn(move || {
        for line in BufReader::new(stdout).lines().map_while(Result::ok) {
            if let Ok(value) = serde_json::from_str::<Value>(&line) {
                let _ = on_event.send(value);
            }
        }
    });

    if let Some(stderr) = child.stderr.take() {
        std::thread::spawn(move || {
            for line in BufReader::new(stderr).lines().map_while(Result::ok) {
                eprintln!("[sidecar] {line}");
            }
        });
    }

    let stdin = child
        .stdin
        .take()
        .ok_or_else(|| "sidecar stdin unavailable".to_string())?;
    *guard = Some(Pipeline { child, stdin });
    Ok(())
}

#[tauri::command]
pub fn stop_sidecar(state: tauri::State<'_, PipelineState>) -> Result<(), String> {
    if let Some(mut pipeline) = state.0.lock().map_err(|error| error.to_string())?.take() {
        let _ = writeln!(pipeline.stdin, r#"{{"type":"shutdown"}}"#);
        let _ = pipeline.stdin.flush();
        let _ = pipeline.child.wait();
    }

    Ok(())
}

#[tauri::command]
pub fn send_audio(pcm: Vec<u8>, state: tauri::State<'_, PipelineState>) -> Result<(), String> {
    let mut guard = state.0.lock().map_err(|error| error.to_string())?;
    let pipeline = guard
        .as_mut()
        .ok_or_else(|| "sidecar not running".to_string())?;
    let pcm_b64 = base64::engine::general_purpose::STANDARD.encode(pcm);
    let message = serde_json::json!({ "type": "audio", "pcm_b64": pcm_b64 });

    writeln!(pipeline.stdin, "{message}").map_err(|error| error.to_string())?;
    pipeline.stdin.flush().map_err(|error| error.to_string())
}

#[tauri::command]
pub fn send_translate(text: String, state: tauri::State<'_, PipelineState>) -> Result<(), String> {
    let mut guard = state.0.lock().map_err(|error| error.to_string())?;
    let pipeline = guard
        .as_mut()
        .ok_or_else(|| "sidecar not running".to_string())?;
    let message = serde_json::json!({ "type": "translate", "text": text });

    writeln!(pipeline.stdin, "{message}").map_err(|error| error.to_string())?;
    pipeline.stdin.flush().map_err(|error| error.to_string())
}

#[tauri::command]
pub fn configure_sidecar(
    settings: Value,
    state: tauri::State<'_, PipelineState>,
) -> Result<(), String> {
    let mut guard = state.0.lock().map_err(|error| error.to_string())?;
    let pipeline = guard
        .as_mut()
        .ok_or_else(|| "sidecar not running".to_string())?;
    let message = serde_json::json!({ "type": "configure", "settings": settings });

    writeln!(pipeline.stdin, "{message}").map_err(|error| error.to_string())?;
    pipeline.stdin.flush().map_err(|error| error.to_string())
}

fn resolve_sidecar_script(app: &AppHandle) -> Result<PathBuf, String> {
    if let Ok(path) = app.path().resolve(
        "scripts/local_pipeline.py",
        tauri::path::BaseDirectory::Resource,
    ) {
        if path.exists() {
            return Ok(path);
        }
    }

    let dev_path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("scripts")
        .join("local_pipeline.py");
    if dev_path.exists() {
        return Ok(dev_path);
    }

    Err("scripts/local_pipeline.py not found".into())
}
