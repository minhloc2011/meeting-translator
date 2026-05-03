use cpal::traits::{DeviceTrait, HostTrait, StreamTrait};
use crossbeam_channel::Sender;

use crate::audio::pcm::{resample_linear, to_mono, BatchBuffer};

pub struct MicCapture {
    _stream: cpal::Stream,
}

impl MicCapture {
    pub fn start(tx: Sender<Vec<u8>>) -> anyhow::Result<Self> {
        let host = cpal::default_host();
        let device = host
            .default_input_device()
            .ok_or_else(|| anyhow::anyhow!("no input device"))?;
        let cfg = device.default_input_config()?;
        let channels = cfg.channels();
        let sample_rate = cfg.sample_rate().0;
        let stream_config = cfg.config();
        let mut buffer = BatchBuffer::new();

        let stream = match cfg.sample_format() {
            cpal::SampleFormat::F32 => device.build_input_stream(
                &stream_config,
                move |data: &[f32], _| {
                    let mono = to_mono(data, channels);
                    let resampled = resample_linear(&mono, sample_rate);
                    for batch in buffer.push(&resampled) {
                        let _ = tx.send(batch);
                    }
                },
                |err| eprintln!("[mic] {err}"),
                None,
            )?,
            cpal::SampleFormat::I16 => device.build_input_stream(
                &stream_config,
                move |data: &[i16], _| {
                    let samples: Vec<f32> =
                        data.iter().map(|sample| *sample as f32 / 32768.0).collect();
                    let mono = to_mono(&samples, channels);
                    let resampled = resample_linear(&mono, sample_rate);
                    for batch in buffer.push(&resampled) {
                        let _ = tx.send(batch);
                    }
                },
                |err| eprintln!("[mic] {err}"),
                None,
            )?,
            other => anyhow::bail!("unsupported microphone sample format: {other:?}"),
        };

        stream.play()?;
        Ok(Self { _stream: stream })
    }
}
