# Permissions

## macOS System Audio

`meeting-translator` captures meeting audio with ScreenCaptureKit. On first use macOS may ask for **Screen Recording** permission even though the app only needs audio from the screen capture session.

If capture fails or returns no batches:

1. Open **System Settings**.
2. Go to **Privacy & Security**.
3. Open **Screen & System Audio Recording** or **Screen Recording** depending on macOS version.
4. Enable permission for `Meeting Translator` or the dev binary launched by `cargo run`.
5. Restart the app after changing permission.

For manual verification, play audible system audio such as a YouTube video, then run:

```bash
cd meeting-translator/src-tauri
cargo run --example system_audio_smoke
```

Expected result: batches of `6400 bytes` every ~200 ms while system audio is playing.
