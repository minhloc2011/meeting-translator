#[cfg(target_os = "macos")]
fn main() -> anyhow::Result<()> {
    use crossbeam_channel::unbounded;
    use meeting_translator_lib::audio::system_audio::SystemAudioCapture;
    use std::time::{Duration, Instant};

    let (tx, rx) = unbounded();
    let capture = SystemAudioCapture::start(tx)?;
    let started = Instant::now();
    let mut batches = 0usize;
    let mut bytes = 0usize;

    while started.elapsed() < Duration::from_secs(5) {
        if let Ok(batch) = rx.recv_timeout(Duration::from_millis(250)) {
            batches += 1;
            bytes += batch.len();
            println!("batch {batches}: {} bytes", batch.len());
        }
    }

    capture.stop();
    println!("received {batches} batches, {bytes} bytes");
    Ok(())
}

#[cfg(not(target_os = "macos"))]
fn main() {
    eprintln!("system_audio_smoke only runs on macOS");
}
