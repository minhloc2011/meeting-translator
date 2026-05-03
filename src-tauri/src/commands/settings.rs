use crate::settings::{self, Settings, SettingsState};
use tauri::State;

#[tauri::command]
pub fn load_settings(state: State<'_, SettingsState>) -> Settings {
    let loaded = settings::load();
    if let Ok(mut settings) = state.0.lock() {
        *settings = loaded.clone();
    }
    loaded
}

#[tauri::command]
pub fn save_settings(settings: Settings, state: State<'_, SettingsState>) -> Result<(), String> {
    settings::save(&settings).map_err(|error| error.to_string())?;
    *state.0.lock().map_err(|error| error.to_string())? = settings;
    Ok(())
}
