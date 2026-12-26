# Indic-Break

Automated round-trip adversarial test harness, A/B regression runner, and live audio audit dashboard for **Sarvam's latest TTS model**.

Built for the Sarvam AI Year-End Hackathon (**Beta Testers** track), Indic-Break stress-tests the real failure modes that break Indian voice agents—Indian lakh/crore currency formats (`₹12,45,890.50`), spelled alphanumeric codes (`HDFC0004812`, GSTIN, PAN, UPI IDs), DD/MM/YYYY dates, ambiguous abbreviations (`Dr.`, `St.`, `Sec. 80C`), mid-clause code-switching, and punctuation traps—across **all 11 supported language codes** (`10` native Indian languages + `en-IN`).

**Live Interactive Audio Dashboard:** [https://adit-excelsior.github.io/indic-break/](https://adit-excelsior.github.io/indic-break/)

## Architecture (5 Sarvam AI Products)

| Product | Role in Indic-Break |
| :--- | :--- |
| **Bulbul (Sarvam's latest TTS model)** | Synthesizes adversarial prompts (`SARVAM_TTS_MODEL`), plus optional `bulbul:v4-flash` baseline & `enable_preprocessing` A/B runs |
| **Saaras (`saaras:v4`)** | Round-trip ASR transcription (`codemix` / `verbatim`, deliberately without `keyterms` so TTS errors are not masked) |
| **Sarvam Prism (`sarvam-prism`)** | **Independent, unanchored** calibrated semantic judge (`is_accurate`, `failure_category`, `severity`, `naturalness_quirk`) |
| **Mayura / Sarvam Translate (`mayura:v1`)** | Back-translates regional transcripts into English inside the dashboard so reviewers can inspect any Indian language |
| **Sarvam 105B (`sarvam-105b`)** | Auto-drafts reproducible executive bug summaries (`FINDINGS.md`) from aggregated audit telemetry |

## Supported Indian Languages (77 Adversarial Cases)

| Code | Language | Script Digit Normalization | Cases | Categories |
| :--- | :--- | :--- | :---: | :--- |
| `hi-IN` | Hindi | Devanagari (`०-९`) | 7 | Currency, Codes, Dates/Phone, Code-Mix, Abbr., Prosody, Nouns |
| `bn-IN` | Bengali | Bengali (`০-৯`) | 7 | Currency, Codes, Dates/Phone, Code-Mix, Abbr., Prosody, Nouns |
| `ta-IN` | Tamil | Tamil (`௦-௯`) | 7 | Currency, Codes, Dates/Phone, Code-Mix, Abbr., Prosody, Nouns |
| `te-IN` | Telugu | Telugu (`౦-౯`) | 7 | Currency, Codes, Dates/Phone, Code-Mix, Abbr., Prosody, Nouns |
| `kn-IN` | Kannada | Kannada (`೦-೯`) | 7 | Currency, Codes, Dates/Phone, Code-Mix, Abbr., Prosody, Nouns |
| `ml-IN` | Malayalam | Malayalam (`൦-൯`) | 7 | Currency, Codes, Dates/Phone, Code-Mix, Abbr., Prosody, Nouns |
| `mr-IN` | Marathi | Devanagari (`०-९`) | 7 | Currency, Codes, Dates/Phone, Code-Mix, Abbr., Prosody, Nouns |
| `gu-IN` | Gujarati | Gujarati (`૦-૯`) | 7 | Currency, Codes, Dates/Phone, Code-Mix, Abbr., Prosody, Nouns |
| `pa-IN` | Punjabi | Gurmukhi (`੦-੯`) | 7 | Currency, Codes, Dates/Phone, Code-Mix, Abbr., Prosody, Nouns |
| `od-IN` | Odia | Odia (`୦-୯`) | 7 | Currency, Codes, Dates/Phone, Code-Mix, Abbr., Prosody, Nouns |
| `en-IN` | Indian English | ASCII (`0-9`) | 7 | Currency, Codes, Dates/Phone, Code-Mix, Abbr., Prosody, Nouns |

## Key Findings (Live 11-Language Pilot Audit)

See full reproducible report in [`FINDINGS.md`](FINDINGS.md).

* **All 11 official codes live (`0` API errors):** Completed `hi-IN`, `bn-IN`, `ta-IN`, `te-IN`, `kn-IN`, `ml-IN`, `mr-IN`, `gu-IN`, `pa-IN`, `od-IN`, and `en-IN` with `0` silence or truncation anomalies (`TTS p50: 2,028 ms`, `Saaras v4 p50: 1,462 ms`, `Mayura p50: 1,176 ms`, `Sarvam Prism p50: 283 ms`). Automated score: **10 / 11 (90.9%)**; verified audio accuracy: **11 / 11**.
* **Systematic `.50` paise phrasing quirk (8 / 8 `.50` prompts):** Every `.50` prompt (`hi`, `bn`, `en`, `ml`, `mr`, `gu`, `pa`, `od`) spoke `.50` literally (*"point five rupees"*, *"दशमलव पाँच रुपये"*, *"दशांश पाच rupees"*) rather than *"fifty paise"*. Prism's `naturalness_quirk` probability separated `.50` (`0.39–0.63`) from non-`.50` (`0.05–0.11`) prompts cleanly.
* **Cross-product discovery (`mayura:v1` -> `sarvam-prism`):** In `hi_curr_01` and `mr_curr_01`, Mayura corrupted spelled-out Indic decimals/percentages (`₹1,25,000.50` -> `Rs.1,25,05.00`, `-0.25%` -> `Rs.0.025%`, Marathi `0.30%` -> *"zero point eighty crore rupees"*), poisoning Prism's `hi_curr_01` verdict. Mayura is now decoupled from `prism_state` and kept strictly for UI review.

## Project Structure

```text
indic-break/
├── corpus/adversarial_cases.json   # 77 cases (11 languages x 7 categories)
├── indic_break/
│   ├── cache.py                    # SHA-256 disk cache (never persists raw SARVAM_TTS_MODEL)
│   ├── checks.py                   # 9-script Indic digit norm, Decimal matching, paise quirk, WAV metrics
│   ├── compare.py                  # A/B regression delta analyzer (prep on/off or baseline vs latest)
│   ├── digest.py                   # Sarvam 105B FINDINGS.md generator (with deterministic fallback)
│   └── runner.py                   # AsyncSarvamAI runner (TTS -> Saaras -> Mayura -> Prism)
├── tests/test_checks.py            # Offline unit tests + corpus + compare + zero-leak checks
├── build_dashboard.py              # Compiles report.json + WAVs -> GitHub Pages docs/ bundle
├── compare_runs.py                 # CLI for A/B comparison JSON + Markdown delta table
├── rescore_cached_run.py           # 0-credit offline re-scorer using Day-3 Decimal logic
├── run_audit.py                    # Main CLI entrypoint
├── smoke_test.py                   # Single-prompt sanity check
└── docs/                           # Live GitHub Pages site (JSON data-URI audio bundles)
```

## Quickstart

```bash
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env       # Fill in SARVAM_API_KEY, SARVAM_TTS_MODEL, SARVAM_TTS_SPEAKER

# 1. Offline unit & zero-leak tests (0 credits)
python -m unittest discover -s tests -v

# 2. Credit-safe 11-language pilot (1 case per language, cached locally)
python run_audit.py --limit 11 --translate

# 3. Core 33-case fintech audit (currency + alphanumeric codes + dates/phones)
python run_audit.py --categories currency_indian_numbering,alphanumeric_codes,phone_and_dates --all --translate

# 4. Full 77-case audit + Sarvam 105B FINDINGS.md digest
python run_audit.py --all --translate --digest

# 5. A/B regression checks (preprocessing on vs off, or baseline vs latest)
python run_audit.py --preprocessing --limit 11
python run_audit.py --target baseline --limit 11
python compare_runs.py artifacts/runs/<run_a>/report.json artifacts/runs/<run_b>/report.json

# 6. Rebuild GitHub Pages dashboard (lossless JSON data-URI audio bundles)
python build_dashboard.py --report artifacts/runs/<latest>/report.json --comparison artifacts/comparison.json --out docs
```

All raw audio caches and `.env` credentials remain strictly local and gitignored.
