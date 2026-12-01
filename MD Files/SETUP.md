# Radon C2 (Privacy Data Mapper) - Setup & Installation Guide

This guide describes how to configure the environment, external dependencies, and offline model assets required to run C2 folder scanning and the verification suite.

---

## 1. System Requirements & Architecture

- **Operating System:** Windows 10/11 x64, Windows Server 2022, or Linux (Ubuntu 22.04+).
- **Python:** Python 3.10 through 3.14 (64-bit).
- **System Binaries:** Tesseract OCR and FFmpeg.
- **Offline Invariant:** No remote cloud APIs, LLM calls, or telemetry. All OCR and Whisper speech-to-text inference runs locally in-process or via restricted child processes. The optional image VLM fallback (section 4B) talks only to a localhost Ollama server; non-local URLs are refused.

---

## 2. Python Environment Setup

Install all pinned dependencies from [`requirements.txt`](file:///c:/Users/sagar/OneDrive/Desktop/Test/requirements.txt):

```powershell
# Create and activate virtual environment (optional but recommended)
python -m venv .venv
.venv\Scripts\Activate.ps1

# Install pinned dependencies
pip install -r requirements.txt
```

---

## 3. External System Binaries

### A. Tesseract OCR
1. **Windows Installation:**
   Install via Windows Package Manager:
   ```powershell
   winget install --id UB-Mannheim.TesseractOCR
   ```
   *Default path:* `C:\Program Files\Tesseract-OCR\tesseract.exe`
2. **Language Packs:**
   Ensure `eng` (English) and `osd` (Orientation & Script Detection) traineddata files reside in the `tessdata` directory. Optional Indic language data (e.g. `hin` for Hindi) can be added to `tessdata/`.
3. **Configuration:**
   Set the binary location in `config/components/C2/settings.yaml` under `ocr.tesseract_cmd`, or via environment variable:
   ```powershell
   $env:C2_TESSERACT_CMD = "C:\Program Files\Tesseract-OCR\tesseract.exe"
   ```

### B. FFmpeg
1. **Windows Installation:**
   Install via Windows Package Manager:
   ```powershell
   winget install --id Gyan.FFmpeg.Essentials
   ```
2. **Configuration:**
   Add `ffmpeg.exe` directory to system `PATH`, configure `audio.ffmpeg_cmd` in `settings.yaml`, or export:
   ```powershell
   $env:C2_FFMPEG_CMD = "C:\Path\To\ffmpeg.exe"
   ```

---

## 4. Local Whisper Offline Model Weights

In accordance with the C2 Child-Process Security Contract, network access is disabled during scanning. Whisper weights must be pre-provisioned in local cache:

```powershell
# Pre-download and cache tiny weights locally
python -c "import whisper; whisper.load_model('tiny', download_root='~/.cache/whisper')"
```

The weights file `tiny.pt` (~75 MB) will reside at:
- Windows: `%USERPROFILE%\.cache\whisper\tiny.pt`
- Linux: `~/.cache/whisper/tiny.pt`

Override the weights location via `settings.yaml` (`audio.model_dir`) or `$env:C2_WHISPER_CACHE_DIR`.

### 4A. GLiNER Person-Name Model (images)

Finds unlabelled names (e.g. under "Best regards," in an email signature). Download once while online; scans then load it with `local_files_only` (no network):

```powershell
python -c "from gliner import GLiNER; GLiNER.from_pretrained('urchade/gliner_multi_pii-v1')"
```

About 1.2 GB on disk; ~25 s to load once per scan run, then ~0.5-1.5 s per image on a laptop CPU. Configure under `ner:` in `settings.yaml` (`enabled`, `model`, `threshold`). If the package or weights are missing, scanning continues with regex-only name detection and a warning is logged.

### 4B. Optional: Local Vision-Model OCR Fallback (Ollama)

When Tesseract extracts fewer than `vlm.min_ocr_chars` alphanumerics from an image (blurred, tilted, low-contrast photos), the image scanner asks a local vision model to transcribe the text. The transcription goes through the same regex + checksum engine, so the model never decides what is PII.

```powershell
winget install Ollama.Ollama        # requires Ollama >= 0.12.7
ollama pull qwen3-vl:2b-instruct    # ~1.9 GB; fits an 8 GB RAM laptop. Use -instruct: the plain tag is a thinking build that returns empty answers
```

Configure under `vlm:` in `settings.yaml` (`enabled`, `model`, `min_ocr_chars`, `max_side_px`, `timeout_s`). With 16 GB RAM, `qwen3-vl:4b-instruct` is more accurate. If Ollama is not running, the scan still completes and the failure is recorded in `failure_reason`. Findings from this path carry `extraction_method: VLM_OCR`.

**Disabled by default** (`vlm.enabled: false`). Measured on an i5-8250U / 8 GB RAM laptop: ~170-200 s per image. It transcribed a clean image perfectly, but on a heavily degraded image it invented an email and phone number that were not in the image (a false-positive risk). Enable it only on a 16 GB+ machine or for small targeted runs; close heavy apps and plug in power.

---

## 5. Running the Test Suite

Run all unit, integration, and remediation regression tests:

```powershell
python -m pytest -v
```

All 36 tests execute against the repository-relative test fixtures in `tests/fixtures/corpus`.
