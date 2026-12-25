# Indic-Break

Automated round-trip adversarial test harness and failure dashboard for **Sarvam's latest TTS model**.

Built for the Sarvam AI Year-End Hackathon (**Beta Testers** track), Indic-Break targets production failure modes in Indian voice agents—Indian currency formats (`₹1,25,000.50`), spelled alphanumerics (IFSC/UPI/PAN), mid-clause code-switching, and punctuation traps—combining deterministic token checks with calibrated failure classification.

## Architecture (3 Sarvam AI Products)

1. **Text-to-Speech (Sarvam's latest TTS model):** Synthesizes adversarial Indian-language and code-mixed prompts via `SARVAM_TTS_MODEL`.
2. **Speech-to-Text (`saaras:v4`):** Runs automated round-trip transcription (`mode="codemix"` / `verbatim`) to expose dropped digits, mangled acronyms, and script collapse.
3. **Decisions API (`sarvam-prism`):** Classifies each `(expected, transcript, deterministic_diff)` tuple with calibrated probabilities across intelligibility, failure category, and severity.

## Quickstart

```bash
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env       # Fill in SARVAM_API_KEY, SARVAM_TTS_MODEL, SARVAM_TTS_SPEAKER
python smoke_test.py
```

Outputs are written locally to `artifacts/` (gitignored).
