pub mod audio;
mod commands;
mod settings;

pub fn run() {
    dotenvy::dotenv().ok();

    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_process::init())
        .manage(settings::SettingsState::default())
        .manage(commands::audio::AudioState::default())
        .manage(commands::local_pipeline::PipelineState::default())
        .invoke_handler(tauri::generate_handler![
            commands::audio::start_capture,
            commands::audio::stop_capture,
            commands::local_pipeline::start_sidecar,
            commands::local_pipeline::stop_sidecar,
            commands::local_pipeline::configure_sidecar,
            commands::local_pipeline::send_audio,
            commands::local_pipeline::send_translate,
            commands::settings::load_settings,
            commands::settings::save_settings,
            commands::transcript::save_transcript,
            commands::transcript::open_transcript_folder,
            commands::preflight::run_preflight,
            commands::window::open_settings_window,
            commands::window::close_current_window,
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
