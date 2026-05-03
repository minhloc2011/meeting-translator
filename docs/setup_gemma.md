# Gemma Local Setup

Gemma is the local translation fallback for sensitive meetings and gateway outages.

Default runtime path:

```text
~/Models/meeting-translator/gemma/gemma-3-local.gguf
```

Recommended quantization for Phase 1 is Q4_K_M or an equivalent 4-bit GGUF that fits comfortably on a developer Mac. Current expected size is around 2-3 GB for the 4B model.

## Repositories

Preferred official repo:

```text
google/gemma-3-4b-it-qat-q4_0-gguf
```

This repo is gated on Hugging Face. If using it, accept the license and authenticate:

```bash
huggingface-cli login
```

Current fallback repo used on the development machine:

```text
gitogati/gemma-3-4b-it-Q4_K_M-GGUF
```

The download script creates:

```text
~/Models/meeting-translator/gemma/gemma-3-local.gguf -> gemma-3-4b-it-q4_k_m.gguf
```

## Download

```bash
python3 scripts/download_models.py gemma
```

## Python Runtime

Gemma local translation uses `llama-cpp-python`:

```bash
pip install -r scripts/requirements.txt
```

The adapter is intentionally lazy-loaded, so normal unit tests do not instantiate the GGUF model.
