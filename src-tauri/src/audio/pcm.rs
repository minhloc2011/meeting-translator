use crate::audio::{BATCH_SAMPLES, TARGET_SAMPLE_RATE};

pub fn to_mono(samples: &[f32], channels: u16) -> Vec<f32> {
    if channels <= 1 {
        return samples.to_vec();
    }

    let channel_count = channels as usize;
    samples
        .chunks_exact(channel_count)
        .map(|frame| frame.iter().sum::<f32>() / channel_count as f32)
        .collect()
}

pub fn resample_linear(input: &[f32], src_rate: u32) -> Vec<f32> {
    if input.is_empty() || src_rate == 0 {
        return Vec::new();
    }

    if src_rate == TARGET_SAMPLE_RATE {
        return input.to_vec();
    }

    let ratio = TARGET_SAMPLE_RATE as f64 / src_rate as f64;
    let out_len = (input.len() as f64 * ratio).floor() as usize;
    let mut out = Vec::with_capacity(out_len);

    for i in 0..out_len {
        let src = i as f64 / ratio;
        let lo = src.floor() as usize;
        let hi = (lo + 1).min(input.len() - 1);
        let frac = (src - lo as f64) as f32;
        out.push(input[lo] * (1.0 - frac) + input[hi] * frac);
    }

    out
}

pub fn f32_to_s16le_bytes(samples: &[f32]) -> Vec<u8> {
    let mut out = Vec::with_capacity(samples.len() * 2);

    for &sample in samples {
        let value = (sample.clamp(-1.0, 1.0) * 32767.0) as i16;
        out.extend_from_slice(&value.to_le_bytes());
    }

    out
}

pub struct BatchBuffer {
    buf: Vec<f32>,
}

impl BatchBuffer {
    pub fn new() -> Self {
        Self {
            buf: Vec::with_capacity(BATCH_SAMPLES * 4),
        }
    }

    pub fn push(&mut self, samples: &[f32]) -> Vec<Vec<u8>> {
        self.buf.extend_from_slice(samples);
        let mut batches = Vec::new();

        while self.buf.len() >= BATCH_SAMPLES {
            let chunk: Vec<f32> = self.buf.drain(..BATCH_SAMPLES).collect();
            batches.push(f32_to_s16le_bytes(&chunk));
        }

        batches
    }
}

impl Default for BatchBuffer {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mono_passthrough() {
        assert_eq!(to_mono(&[0.1, 0.2, 0.3], 1), vec![0.1, 0.2, 0.3]);
    }

    #[test]
    fn stereo_downmix_averages() {
        assert_eq!(to_mono(&[1.0, -1.0, 0.5, 0.5], 2), vec![0.0, 0.5]);
    }

    #[test]
    fn resample_48k_to_16k_thirds_length() {
        let input = vec![0.0; 480];
        let out = resample_linear(&input, 48_000);
        assert_eq!(out.len(), 160);
    }

    #[test]
    fn s16le_endianness_and_clipping() {
        let bytes = f32_to_s16le_bytes(&[0.0, 1.0, -2.0]);
        assert_eq!(bytes, vec![0, 0, 0xFF, 0x7F, 0x01, 0x80]);
    }

    #[test]
    fn batch_emits_when_full_and_holds_remainder() {
        let mut buffer = BatchBuffer::new();
        let big = vec![0.0; BATCH_SAMPLES + 10];
        let out = buffer.push(&big);
        assert_eq!(out.len(), 1);
        assert_eq!(out[0].len(), BATCH_SAMPLES * 2);
    }
}
