use crate::audio::pcm::f32_to_s16le_bytes;
use crate::audio::BATCH_SAMPLES;
use std::collections::VecDeque;

pub struct Merger {
    sys: VecDeque<f32>,
    mic: VecDeque<f32>,
}

impl Merger {
    pub fn new() -> Self {
        Self {
            sys: VecDeque::new(),
            mic: VecDeque::new(),
        }
    }

    pub fn push_sys(&mut self, samples: &[f32]) -> Vec<Vec<u8>> {
        self.sys.extend(samples.iter().copied());
        self.flush()
    }

    pub fn push_mic(&mut self, samples: &[f32]) -> Vec<Vec<u8>> {
        self.mic.extend(samples.iter().copied());
        self.flush()
    }

    fn flush(&mut self) -> Vec<Vec<u8>> {
        let mut out = Vec::new();

        while self.sys.len() >= BATCH_SAMPLES && self.mic.len() >= BATCH_SAMPLES {
            let mixed: Vec<f32> = (0..BATCH_SAMPLES)
                .map(|_| {
                    let sys = self.sys.pop_front().expect("sys buffer length checked");
                    let mic = self.mic.pop_front().expect("mic buffer length checked");
                    ((sys + mic) * 0.5).clamp(-1.0, 1.0)
                })
                .collect();
            out.push(f32_to_s16le_bytes(&mixed));
        }

        out
    }
}

impl Default for Merger {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn no_emit_until_both_filled() {
        let mut merger = Merger::new();

        assert!(merger.push_sys(&vec![0.0; BATCH_SAMPLES]).is_empty());

        let out = merger.push_mic(&vec![0.0; BATCH_SAMPLES]);
        assert_eq!(out.len(), 1);
        assert_eq!(out[0].len(), BATCH_SAMPLES * 2);
    }

    #[test]
    fn emits_multiple_batches_and_holds_remainder() {
        let mut merger = Merger::new();

        assert!(merger
            .push_sys(&vec![0.2; BATCH_SAMPLES * 2 + 10])
            .is_empty());

        let out = merger
            .push_mic(&vec![0.4; BATCH_SAMPLES * 2])
            .into_iter()
            .collect::<Vec<_>>();
        assert_eq!(out.len(), 2);
        assert_eq!(out[0].len(), BATCH_SAMPLES * 2);
        assert!(merger.push_mic(&vec![0.4; 10]).is_empty());
    }
}
