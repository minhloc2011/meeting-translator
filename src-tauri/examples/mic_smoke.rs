use crossbeam_channel::unbounded;
use meeting_translator_lib::audio::microphone::MicCapture;
use std::time::{Duration, Instant};

fn main() -> anyhow::Result<()> {
    let (tx, rx) = unbounded();
    let _capture = MicCapture::start(tx)?;
    let started = Instant::now();
    let mut batches = 0usize;
    let mut bytes = 0usize;

    while started.elapsed() < Duration::from_secs(3) {
        if let Ok(batch) = rx.recv_timeout(Duration::from_millis(250)) {
            batches += 1;
            bytes += batch.len();
            println!("batch {batches}: {} bytes", batch.len());
        }
    }

    println!("received {batches} batches, {bytes} bytes");
    Ok(())
}
