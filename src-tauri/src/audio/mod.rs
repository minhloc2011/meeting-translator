pub mod merger;
pub mod microphone;
pub mod pcm;
#[cfg(target_os = "macos")]
pub mod system_audio;

pub const TARGET_SAMPLE_RATE: u32 = 16_000;
pub const TARGET_CHANNELS: u16 = 1;
pub const BATCH_SAMPLES: usize = 3_200;
