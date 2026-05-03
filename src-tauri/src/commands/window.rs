use tauri::{AppHandle, Manager, WebviewUrl, WebviewWindowBuilder, Window};

#[tauri::command]
pub async fn open_settings_window(app: AppHandle) -> Result<(), String> {
    if let Some(window) = app.get_webview_window("settings") {
        window.set_focus().map_err(|err| err.to_string())?;
        return Ok(());
    }

    WebviewWindowBuilder::new(
        &app,
        "settings",
        WebviewUrl::App("index.html?settings=1".into()),
    )
    .title("Runtime Settings")
    .inner_size(420.0, 760.0)
    .resizable(true)
    .decorations(true)
    .always_on_top(true)
    .center()
    .build()
    .map_err(|err| err.to_string())?;

    Ok(())
}

#[tauri::command]
pub fn close_current_window(window: Window) -> Result<(), String> {
    window.close().map_err(|err| err.to_string())
}
