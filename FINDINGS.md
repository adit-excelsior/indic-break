# Indic-Break Findings Report — 11-Language Pilot Audit

**Model under test:** Sarvam's latest TTS model  
**Supporting pipeline:** Saaras v4 (`saaras:v4`) → Mayura (`mayura:v1`) → Sarvam Prism (`sarvam-prism`, independent judge)  
**Run timestamp (UTC):** `2026-12-26T18:54:37.830522+00:00`  
**Preprocessing enabled:** `False`  
**Live audio dashboard:** [https://adit-excelsior.github.io/indic-break/](https://adit-excelsior.github.io/indic-break/)

## Executive Summary

* **Reliability:** **11 / 11** official language codes (`hi-IN`, `bn-IN`, `ta-IN`, `te-IN`, `kn-IN`, `ml-IN`, `mr-IN`, `gu-IN`, `pa-IN`, `od-IN`, `en-IN`) completed with **0 API errors**, **0 silence anomalies**, and **0 truncation/rate anomalies**.
* **Automated harness score:** **10 / 11 (90.9%)** passed in the unanchored v2 run.
* **Verified audio/transcript accuracy:** **11 / 11** — manual inspection showed the single flagged case (`hi_curr_01`) was spoken and transcribed accurately by TTS + Saaras v4, then mis-translated by **Mayura (`mayura:v1`)**, which corrupted the verdict passed to **Sarvam Prism**.
* **Latency p50:** TTS **`2,028 ms`** (p95 **`3,959 ms`**, mean **`2,467 ms`**) | Saaras v4 **`1,462 ms`** | Mayura **`1,176 ms`** | Sarvam Prism **`283 ms`**.

## Per-Language Pilot Matrix (`currency_indian_numbering`)

| Code | Decimal Tested | Automated Verdict | Prism Acc | Prism Nat. Quirk | TTS (ms) | STT (ms) | `.50` Literal Phrasing |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `hi-IN` | `.50` | Flagged (`mayura_bt` poison) | `0.4965` | `0.4649` | 3,959 | 1,491 | Yes (`दशमलव पाँच रुपये`) |
| `te-IN` | `.75` | Pass (`decimal_equiv`) | `0.9473` | `0.1120` | 3,753 | 1,494 | Not tested (`.75`) |
| `ta-IN` | `.25` | Pass (`exact`) | `0.9725` | `0.0820` | 3,306 | 1,328 | Not tested (`.25`) |
| `kn-IN` | `.00` | Pass (`decimal_equiv`) | `0.8953` | `0.0542` | 1,952 | 1,462 | Not tested (`.00`) |
| `bn-IN` | `.50` | Pass (`with_paise_quirk`) | `0.9100` | `0.5207` | 2,140 | 1,482 | Yes (`₹1,85,400.5`) |
| `en-IN` | `.50` | Pass (`with_paise_quirk`) | `0.9634` | `0.4522` | 2,459 | 1,476 | Yes (`point five rupees`) |
| `ml-IN` | `.50` | Pass (`with_paise_quirk`) | `0.9235` | `0.4635` | 1,904 | 1,434 | Yes (`2,15,400.5 rupees`) |
| `mr-IN` | `.50` | Pass (`spelled_out_verified`) | `0.7274` | `0.3929` | 1,981 | 1,037 | Yes (`दशांश पाच rupees`)¹ |
| `gu-IN` | `.50` | Pass (`with_paise_quirk`) | `0.8177` | `0.4986` | 2,028 | 1,492 | Yes (`4,60,250.5 rupees`) |
| `pa-IN` | `.50` | Pass (`with_paise_quirk`) | `0.9354` | `0.6298` | 1,837 | 1,053 | Yes (`₹1,95,800.5`) |
| `od-IN` | `.50` | Pass (`with_paise_quirk`) | `0.9139` | `0.4246` | 1,821 | 1,434 | Yes (`₹1,65,300.5-ର`) |

*¹ Caught manually; regex patched in `indic_break/checks.py` to detect Marathi `दशांश` alongside Hindi `दशमलव`.*

## Three Reproducible Product Findings

### 1. Indian Lakh / Crore Grouping Works Across All 11 Codes
Across every language tested—including `od-IN`, `ml-IN`, `pa-IN`, and `en-IN`—Sarvam's latest TTS model preserved Indian numbering conventions (`₹12,45,890.50` rendered as *"twelve lakh forty five thousand..."* rather than Western millions, and `Cr` expanded cleanly to crore/करोड़/ਕਰੋੜ across regional languages).

### 2. Systematic Literal `.50` Paise Phrasing (8 / 8 `.50` Prompts)
In **all 8 prompts containing `.50`** (`hi-IN`, `bn-IN`, `en-IN`, `ml-IN`, `mr-IN`, `gu-IN`, `pa-IN`, `od-IN`), the model spoke the decimal fraction literally (e.g., *"point five rupees"*, *"दशमलव पाँच रुपये"*, *"दशांश पाच rupees"*, `₹1,85,400.5`) instead of natural Indian *"fifty paise"* phrasing.  
Independently, **Sarvam Prism's `naturalness_quirk` probability cleanly separated** the 8 `.50` cases (**`0.39 – 0.63`**) from the 3 non-`.50` cases (`.75`, `.25`, `.00` in `te`/`ta`/`kn`: **`0.05 – 0.11`**) with zero overlap.  
*Follow-up planned:* Test `.50` prompts on `te-IN`, `ta-IN`, and `kn-IN` in the next batch to confirm whether the quirk extends to those three codes too.

### 3. Cross-Product Eval Bug: Mayura Corrupted Spelled-Out Hindi & Marathi Numbers (Poisoning Prism)
Feeding `english_back_translation` from `mayura:v1` into Sarvam Prism created a false TTS failure in `hi_curr_01` and depressed `mr_curr_01`:

* **`hi_curr_01` (`hi-IN`):**
  * **Expected:** `₹1,25,000.50` · `₹4.75 Cr` · `-0.25%`
  * **Saaras v4 transcript (accurate):** `एक लाख पच्चीस हज़ार दशमलव पाँच रुपये` · `चार दशमलव सात पाँच करोड़ रुपये` · `minus शून्य दशमलव दो पाँच percent`
  * **Mayura back-translation (corrupted):** `Rs.1,25,05.00` · `Rs.475 crore` · `Rs.0.025%` (dropped the minus sign, mangled decimal places, and inserted `Rs.` before a percentage)
* **`mr_curr_01` (`mr-IN`):**
  * **Expected:** `₹3,40,750.50` · `₹2.80 Cr` · `0.30%`
  * **Saaras v4 transcript (accurate):** `तीन लाख चाळीस हजार सातशे पन्नास दशांश पाच rupees` · `दोन दशांश आठ crore rupees` · `शून्य दशांश तीन percent`
  * **Mayura back-translation (corrupted):** dropped `.50` and turned `0.30%` into `"zero point eighty crore rupees"`

*Fix shipped in `indic_break/runner.py`:* **Decoupled Mayura from Sarvam Prism.** Mayura remains strictly a human-review translation layer in the dashboard UI, not an input to `prism_state`.

## Recommended Engineering Checks for Sarvam Model Team

1. **Currency verbalization (TTS):** Add a `.XX` paise phrasing rule for `₹X.50` / `₹X.XX` so spoken output reads *"fifty paise"* instead of *"point five rupees"* (test `enable_preprocessing=True` vs `False` in the next Indic-Break A/B run).
2. **Spelled-out number translation (`mayura:v1`):** Add regression tests covering Hindi/Marathi spelled-out lakh/crore decimals and negative percentages (`-0.25%`, `0.30%`) to prevent decimal shifts and `Rs.` insertion before percentages.
3. **Evaluation pipeline hygiene:** Avoid passing machine-translated numeric strings into an automated accuracy judge—keep translation strictly as a reviewer aid alongside the native-script transcript.

---

*Note: During this pilot run, `indic_break/digest.py` hit its deterministic Markdown fallback (`findings_source: deterministic`) instead of live `sarvam-105b` text; error logging has been added in `digest.py` so the next Colab run surfaces the exact API/SDK response.*
