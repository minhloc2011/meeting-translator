use crate::audio::pcm::BatchBuffer;
use crossbeam_channel::Sender;
use screencapturekit::prelude::*;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};

struct AudioHandler {
    tx: Sender<Vec<u8>>,
    buffer: Mutex<BatchBuffer>,
}

impl AudioHandler {
    fn new(tx: Sender<Vec<u8>>) -> Self {
        Self {
            tx,
            buffer: Mutex::new(BatchBuffer::new()),
        }
    }
}

impl SCStreamOutputTrait for AudioHandler {
    fn did_output_sample_buffer(&self, sample: CMSampleBuffer, output_type: SCStreamOutputType) {
        if output_type != SCStreamOutputType::Audio {
            return;
        }

        let Some(audio_buffer_list) = sample.audio_buffer_list() else {
            return;
        };

        let mut iter = audio_buffer_list.into_iter();
        let Some(audio_buffer) = iter.next() else {
            return;
        };

        let raw_data = audio_buffer.data();
        if raw_data.is_empty() {
            return;
        }

        // ScreenCaptureKit is configured for 48 kHz f32 audio. The config may deliver either
        // deinterleaved stereo buffers or one interleaved buffer; taking the first buffer is the
        // same speech-focused behavior used in my-translator.
        let samples: &[f32] = unsafe {
            std::slice::from_raw_parts(raw_data.as_ptr() as *const f32, raw_data.len() / 4)
        };

        // 48 kHz -> 16 kHz. ScreenCaptureKit honors the configured 48 kHz sample rate on macOS,
        // so this direct 3:1 decimation keeps parity with the proven my-translator path.
        let downsampled: Vec<f32> = samples.iter().step_by(3).copied().collect();

        let Ok(mut buffer) = self.buffer.lock() else {
            return;
        };

        for batch in buffer.push(&downsampled) {
            let _ = self.tx.send(batch);
        }
    }
}

pub struct SystemAudioCapture {
    stop_flag: Arc<AtomicBool>,
}

impl SystemAudioCapture {
    pub fn start(tx: Sender<Vec<u8>>) -> anyhow::Result<Self> {
        #[link(name = "CoreGraphics", kind = "framework")]
        extern "C" {
            fn CGPreflightScreenCaptureAccess() -> bool;
        }
        if !unsafe { CGPreflightScreenCaptureAccess() } {
            return Err(anyhow::anyhow!(
                "screen recording permission not granted: open System Settings > Privacy & Security > Screen & System Audio Recording and enable Meeting Translator, then relaunch the app"
            ));
        }

        let content = SCShareableContent::get()
            .map_err(|error| anyhow::anyhow!("screen recording permission needed: {error}"))?;

        let display = content
            .displays()
            .into_iter()
            .next()
            .ok_or_else(|| anyhow::anyhow!("no displays found"))?;

        let filter = SCContentFilter::create()
            .with_display(&display)
            .with_excluding_windows(&[])
            .build();

        let config = SCStreamConfiguration::new()
            .with_width(2)
            .with_height(2)
            .with_captures_audio(true)
            .with_excludes_current_process_audio(true)
            .with_sample_rate(48_000)
            .with_channel_count(2);

        let handler = AudioHandler::new(tx);
        let mut stream = SCStream::new(&filter, &config);
        stream.add_output_handler(handler, SCStreamOutputType::Audio);
        stream
            .start_capture()
            .map_err(|error| anyhow::anyhow!("failed to start system audio capture: {error}"))?;

        let stop_flag = Arc::new(AtomicBool::new(false));
        let thread_stop_flag = Arc::clone(&stop_flag);

        std::thread::spawn(move || {
            while !thread_stop_flag.load(Ordering::SeqCst) {
                std::thread::sleep(std::time::Duration::from_millis(100));
            }
            let _ = stream.stop_capture();
        });

        Ok(Self { stop_flag })
    }

    pub fn stop(self) {
        self.stop_flag.store(true, Ordering::SeqCst);
    }
}

impl Drop for SystemAudioCapture {
    fn drop(&mut self) {
        self.stop_flag.store(true, Ordering::SeqCst);
    }
}
