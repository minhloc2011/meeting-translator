use crate::audio::microphone::MicCapture;
#[cfg(target_os = "macos")]
use crate::audio::system_audio::SystemAudioCapture;
use serde::Deserialize;
use std::sync::Mutex;
use std::thread::JoinHandle;
use tauri::{ipc::Channel, State};

#[derive(Default)]
pub struct AudioState(Mutex<Option<RunningCapture>>);

struct RunningCapture {
    stop_tx: crossbeam_channel::Sender<()>,
    capture_join: Option<JoinHandle<()>>,
    forward_join: Option<JoinHandle<()>>,
}

impl Drop for RunningCapture {
    fn drop(&mut self) {
        let _ = self.stop_tx.send(());

        if let Some(join) = self.capture_join.take() {
            let _ = join.join();
        }

        if let Some(join) = self.forward_join.take() {
            let _ = join.join();
        }
    }
}

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Source {
    System,
    Mic,
    Both,
}

#[tauri::command]
pub fn start_capture(
    source: Source,
    on_pcm: Channel<Vec<u8>>,
    state: State<'_, AudioState>,
) -> Result<(), String> {
    let mut guard = state
        .0
        .lock()
        .map_err(|_| "audio state lock poisoned".to_string())?;
    if guard.is_some() {
        return Err("capture already running".into());
    }

    let (tx, rx) = crossbeam_channel::unbounded::<Vec<u8>>();
    let forward_join = std::thread::spawn(move || {
        for batch in rx {
            let _ = on_pcm.send(batch);
        }
    });

    let (stop_tx, stop_rx) = crossbeam_channel::bounded::<()>(1);
    let (ready_tx, ready_rx) = crossbeam_channel::bounded::<Result<(), String>>(1);

    // TODO(both-mode-mix): Task 32 should route sys/mic through Merger instead of interleaving.
    let capture_join = std::thread::spawn(move || {
        run_capture_worker(source, tx, stop_rx, ready_tx);
    });

    match ready_rx.recv().map_err(|error| error.to_string())? {
        Ok(()) => {}
        Err(error) => {
            let _ = stop_tx.send(());
            let _ = capture_join.join();
            let _ = forward_join.join();
            return Err(error);
        }
    }

    *guard = Some(RunningCapture {
        stop_tx,
        capture_join: Some(capture_join),
        forward_join: Some(forward_join),
    });

    Ok(())
}

#[tauri::command]
pub fn stop_capture(state: State<'_, AudioState>) -> Result<(), String> {
    *state
        .0
        .lock()
        .map_err(|_| "audio state lock poisoned".to_string())? = None;
    Ok(())
}

fn run_capture_worker(
    source: Source,
    tx: crossbeam_channel::Sender<Vec<u8>>,
    stop_rx: crossbeam_channel::Receiver<()>,
    ready_tx: crossbeam_channel::Sender<Result<(), String>>,
) {
    let _mic = matches!(source, Source::Mic | Source::Both)
        .then(|| MicCapture::start(tx.clone()).map_err(|error| error.to_string()))
        .transpose();
    let _mic = match _mic {
        Ok(capture) => capture,
        Err(error) => {
            let _ = ready_tx.send(Err(error));
            return;
        }
    };

    #[cfg(target_os = "macos")]
    let _sys = matches!(source, Source::System | Source::Both)
        .then(|| SystemAudioCapture::start(tx).map_err(|error| error.to_string()))
        .transpose();
    #[cfg(target_os = "macos")]
    let _sys = match _sys {
        Ok(capture) => capture,
        Err(error) => {
            let _ = ready_tx.send(Err(error));
            return;
        }
    };

    #[cfg(not(target_os = "macos"))]
    if matches!(source, Source::System | Source::Both) {
        let _ = ready_tx.send(Err("system audio capture is only supported on macOS".into()));
        return;
    }

    if ready_tx.send(Ok(())).is_err() {
        return;
    }

    let _ = stop_rx.recv();
}
