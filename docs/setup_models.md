# Local Model Setup

`meeting-translator` is macOS-only in Phase 1. All local models must live under the current user's home directory:

```text
~/Models/meeting-translator/
```

Do not store model files in the app bundle or the source repo. This keeps app updates small and lets each installed user keep their own model cache.

## Download Command

From the `meeting-translator` project root:

```bash
python3 scripts/download_models.py
```

Download only one model group:

```bash
python3 scripts/download_models.py kotoba
python3 scripts/download_models.py whisper
python3 scripts/download_models.py gemma
```

If a gated Hugging Face repo is used, authenticate first:

```bash
huggingface-cli login
```

or set:

```bash
export HF_TOKEN=...
```

## Model References

| Purpose | Repo | Local path | Notes |
|---|---|---|---|
| Primary JA ASR, MLX | `kaiinui/kotoba-whisper-v2.0-mlx` | `~/Models/meeting-translator/kotoba-whisper-v2.0-mlx` | Public MLX-converted Kotoba Whisper v2.0 checkpoint. |
| ASR fallback | `mobiuslabsgmbh/faster-whisper-large-v3-turbo` | `~/Models/meeting-translator/whisper-large-v3-turbo` | Faster-Whisper compatible large-v3-turbo checkpoint. |
| Local translation fallback | `google/gemma-3-4b-it-qat-q4_0-gguf` | `~/Models/meeting-translator/gemma/gemma-3-local.gguf` | Official Google GGUF repo; gated and requires approved HF access. |
| Local translation fallback, current machine fallback | `gitogati/gemma-3-4b-it-Q4_K_M-GGUF` | `~/Models/meeting-translator/gemma/gemma-3-local.gguf` | Used when the official Google repo is not accessible. The download script creates a symlink from `gemma-3-local.gguf` to the downloaded GGUF file. |

Current expected disk usage is about 5.2 GB:

```text
Kotoba MLX:             ~1.4 GB
Whisper large-v3-turbo: ~1.5 GB
Gemma Q4_K_M GGUF:      ~2.3 GB
```

## Runtime Defaults

The sidecar injects these defaults during `configure` if the frontend does not provide explicit model paths:

```text
model_root:              ~/Models/meeting-translator
kotoba_mlx_model_dir:    ~/Models/meeting-translator/kotoba-whisper-v2.0-mlx
whisper_turbo_model_dir: ~/Models/meeting-translator/whisper-large-v3-turbo
gemma_model_path:        ~/Models/meeting-translator/gemma/gemma-3-local.gguf
```

The Rust settings default for `gemma.model_path` also resolves to:

```text
~/Models/meeting-translator/gemma/gemma-3-local.gguf
```

This path is resolved per installed user, not hardcoded to a developer machine.

## Verification

Check files:

```bash
find ~/Models/meeting-translator -maxdepth 2 -type f -o -type l
du -sh ~/Models/meeting-translator ~/Models/meeting-translator/*
```

Run lightweight tests:

```bash
python3 -m pytest scripts/tests/test_protocol.py scripts/tests/test_frame_buffer.py
cargo check
```
