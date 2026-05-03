# ASR Model Setup

ASR models are documented in [setup_models.md](setup_models.md).

Phase 1 uses:

- Primary: Kotoba Whisper MLX at `~/Models/meeting-translator/kotoba-whisper-v2.0-mlx`
- Fallback: Whisper large-v3-turbo at `~/Models/meeting-translator/whisper-large-v3-turbo`

Download both:

```bash
python3 scripts/download_models.py kotoba whisper
```

These paths are defaults for installed users and are resolved from each user's home directory.
