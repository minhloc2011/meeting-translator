use chrono::{DateTime, Local};
use serde::{Deserialize, Serialize};
use std::path::PathBuf;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Segment {
    pub time: String,
    pub original: String,
    pub translation: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TranscriptPayload {
    pub started_at: DateTime<Local>,
    pub duration_seconds: u64,
    pub audio_source: String,
    pub asr_engine: String,
    pub translation_engine: String,
    pub segments: Vec<Segment>,
}

fn transcripts_dir() -> PathBuf {
    dirs::document_dir()
        .unwrap_or_else(|| PathBuf::from("."))
        .join("MeetingTranslator")
}

#[tauri::command]
pub fn save_transcript(payload: TranscriptPayload) -> Result<String, String> {
    let dir = transcripts_dir();
    std::fs::create_dir_all(&dir).map_err(|error| error.to_string())?;

    let filename = format!("{}.md", payload.started_at.format("%Y%m%d-%H%M%S"));
    let path = dir.join(filename);
    std::fs::write(&path, render_markdown(&payload)).map_err(|error| error.to_string())?;

    Ok(path.to_string_lossy().into_owned())
}

#[tauri::command]
pub fn open_transcript_folder() -> Result<(), String> {
    let dir = transcripts_dir();
    std::fs::create_dir_all(&dir).map_err(|error| error.to_string())?;
    tauri_plugin_opener::open_path(dir, None::<&str>).map_err(|error| error.to_string())
}

fn render_markdown(payload: &TranscriptPayload) -> String {
    let mut body = String::new();
    body.push_str("---\n");
    body.push_str(&format!(
        "date: {}\n",
        payload.started_at.format("%Y-%m-%d")
    ));
    body.push_str(&format!(
        "started_at: {}\n",
        payload.started_at.to_rfc3339()
    ));
    body.push_str(&format!(
        "duration: {}\n",
        format_duration(payload.duration_seconds)
    ));
    body.push_str("source_lang: ja\n");
    body.push_str("target_lang: vi\n");
    body.push_str(&format!("audio_source: {}\n", payload.audio_source));
    body.push_str(&format!("asr_engine: {}\n", payload.asr_engine));
    body.push_str(&format!(
        "translation_engine: {}\n",
        payload.translation_engine
    ));
    body.push_str(&format!("segments: {}\n", payload.segments.len()));
    body.push_str("---\n\n");
    body.push_str("# Meeting Transcript\n\n");

    for segment in &payload.segments {
        body.push_str(&format!("## {}\n\n", segment.time));
        body.push_str(&format!("**JA:** {}\n\n", segment.original));
        body.push_str(&format!("**VI:** {}\n\n", segment.translation));
    }

    body
}

fn format_duration(seconds: u64) -> String {
    format!(
        "{:02}:{:02}:{:02}",
        seconds / 3600,
        (seconds / 60) % 60,
        seconds % 60
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use chrono::TimeZone;

    #[test]
    fn duration_formats_as_hh_mm_ss() {
        assert_eq!(format_duration(0), "00:00:00");
        assert_eq!(format_duration(65), "00:01:05");
        assert_eq!(format_duration(3_661), "01:01:01");
    }

    #[test]
    fn markdown_contains_frontmatter_and_segments() {
        let payload = TranscriptPayload {
            started_at: Local.with_ymd_and_hms(2026, 5, 1, 9, 30, 0).unwrap(),
            duration_seconds: 65,
            audio_source: "system".into(),
            asr_engine: "kotoba_whisper".into(),
            translation_engine: "llm_gateway_with_local_fallback".into(),
            segments: vec![Segment {
                time: "00:00:01".into(),
                original: "こんにちは".into(),
                translation: "xin chào".into(),
            }],
        };

        let markdown = render_markdown(&payload);

        assert!(markdown.contains("duration: 00:01:05"));
        assert!(markdown.contains("audio_source: system"));
        assert!(markdown.contains("segments: 1"));
        assert!(markdown.contains("**JA:** こんにちは"));
        assert!(markdown.contains("**VI:** xin chào"));
    }
}
