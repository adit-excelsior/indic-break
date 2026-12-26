# Indic-Break

Automated round-trip adversarial test harness and failure audit suite for **Sarvam's latest TTS model**.

Built for the Sarvam AI Year-End Hackathon (**Beta Testers** track), Indic-Break stress-tests the exact failure modes that break production Indian voice agents—Indian lakh/crore currency formats (`₹1,25,000.50`), spelled alphanumerics (`HDFC0004812`, GSTIN, PAN, UPI handles), DD/MM/YYYY dates, mid-clause code-switching, and punctuation traps—across **6 Indian languages** (`hi-IN`, `te-IN`, `ta-IN`, `kn-IN`, `bn-IN`, `en-IN`).

## Architecture (3 Sarvam AI Products)

1. **Text-to-Speech (Sarvam's latest TTS model):** Synthesizes a curated 42-case adversarial corpus via `SARVAM_TTS_MODEL` (with optional `bulbul:v4-flash` baseline comparison and `enable_preprocessing` A/B toggle).
2. **Speech-to-Text (`saaras:v4`):** Runs automated round-trip transcription (`mode="codemix"` / `"verbatim"`, deliberately without `keyterms` so ASR does not mask TTS mispronunciations).
3. **Decisions API (`sarvam-prism`):** Evaluates each `(expected, transcript, deterministic_diff, audio_metrics)` tuple with calibrated probabilities across intelligibility (`noul`), failure category (`choice`), and production severity (`score`).

## Project Layout

```text
indic-break/
├── corpus/
│   └── adversarial_cases.json   # 42 adversarial prompts (6 languages x 7 categories)
├── indic_break/
│   ├── cache.py                 # Content-addressed local disk cache (saves credits, hides model IDs)
│   ├── checks.py                # Unicode Indic-digit normalization, token checks, WAV anomaly metrics
│   └── runner.py                # AsyncSarvamAI batch runner with semaphore throttling
├── tests/
│   └── test_checks.py           # Unit tests + corpus schema + zero-leak verification
├── run_audit.py                 # Main CLI entrypoint
└── smoke_test.py                # Single-prompt Day-1 sanity check
```

## Quickstart

```bash
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env       # Fill in SARVAM_API_KEY, SARVAM_TTS_MODEL, SARVAM_TTS_SPEAKER

# 1. Run offline unit & zero-leak tests (0 credits)
python -m unittest discover -s tests -v

# 2. Credit-safe 6-case sample (1 per language, cached locally)
python run_audit.py --limit 6

# 3. Full 42-case audit across all 6 languages
python run_audit.py --all

# 4. Optional: compare against bulbul:v4-flash or test enable_preprocessing=True
python run_audit.py --target baseline --limit 12
python run_audit.py --preprocessing --limit 12
```

All audio files, caches, and run reports are written locally under `artifacts/` (gitignored).
