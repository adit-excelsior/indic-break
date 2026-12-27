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

## Key Findings (Core-33 + Dual A/B Across All 11 Codes)

See full reproducible reports in [`FINDINGS.md`](FINDINGS.md), [`COMPARISON_PREP.md`](COMPARISON_PREP.md), and [`COMPARISON_BASELINE.md`](COMPARISON_BASELINE.md).

* **Currency (`11 / 11` passed):** Decoupling Mayura from Sarvam Prism lifted `hi_curr_01` (`0.50 → 0.94`) and `mr_curr_01` (`0.73 → 0.93`).
* **24-hour IST times drop `PM` (`4 / 5` afternoon prompts):** `hi_date_01`, `mr_date_01`, `te_date_01`, and `bn_date_01` dropped `PM` (only `gu_date_01` kept `1:45 PM IST`); Mayura guessed `7:05 AM IST` on `bn_date_01` (`19:05 IST`).
* **IFSC / PAN / UPI handle corruptions:** `ICIC0000419 → ICICI0000419` (`ta`), `BARB0AHMEDA → BARB0AHMED` & `AAACG1234K → AACCG1234K` (`gu`), `@okhdfcbank → @OKHDFC Bank` (`pa`) / `KHDFC Bank` (`kn`), `@okaxis → @OKAccess` (`te`). Exact wins: `hi`, `ml`, `mr`.
* **Shared `.50` paise quirk & pacing delta vs `bulbul:v4-flash`:** `enable_preprocessing=True` kept `8/8` literal `.50` readings, and `bulbul:v4-flash` showed `7/8`. On matched currency prompts, Sarvam's latest TTS model spoke **~37% slower** (`14.60s` vs `10.68s` mean) and ran at **`1,954 ms` vs `1,349 ms`** median latency—explaining why 96-char `en_code_01` reached **`30.56s`** (Saaras v4 30s sync cap).
* **Mayura glitches caught:** `kn_date_01` turned `11:20 IST` into `"eleven twenty-second century"`, and `od_date_01` output Romanized Hindi instead of English.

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
