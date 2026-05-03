use std::path::{Path, PathBuf};

pub fn resolve_python() -> String {
    let venv_python = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("scripts")
        .join(".venv")
        .join("bin")
        .join("python3");
    if venv_python.exists() {
        return venv_python.to_string_lossy().into_owned();
    }

    let candidates = [
        "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3",
        "/Library/Frameworks/Python.framework/Versions/3.11/bin/python3",
        "/Library/Frameworks/Python.framework/Versions/3.10/bin/python3",
        "/usr/local/bin/python3",
        "/opt/homebrew/bin/python3",
    ];
    for candidate in candidates {
        if Path::new(candidate).exists() {
            return candidate.to_string();
        }
    }

    "python3".to_string()
}
