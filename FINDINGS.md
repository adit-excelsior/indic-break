# Indic-Break Findings Report — Core-33 + Dual A/B Audit (11 Languages)

**Model under test:** Sarvam's latest TTS model (`enable_preprocessing=False` and `True`)  
**Baseline comparison:** Bulbul v4 Flash (`bulbul:v4-flash`)  
**Supporting pipeline:** Saaras v4 (`saaras:v4`) → Mayura (`mayura:v1`, UI-only) → Sarvam Prism (`sarvam-prism`, unanchored)  
**Run timestamp (UTC):** `2026-12-27T15:48:53.352973+00:00`  
**Live audio dashboard:** [https://adit-excelsior.github.io/indic-break/](https://adit-excelsior.github.io/indic-break/)

## Executive Summary

* **Coverage:** **33** high-impact fintech prompts across **all 11 supported language codes** (`currency_indian_numbering`, `alphanumeric_codes`, `phone_and_dates`). **32 / 33** completed; `1` (`en_code_01`) hit Saaras v4's 30-second sync limit (`30.56s` audio).
* **Currency (`11 / 11` passed):** After decoupling Mayura from Sarvam Prism, `hi_curr_01` recovered from `0.50 → 0.94` and `mr_curr_01` from `0.73 → 0.93`.
* **Real production breaks found:** `4 / 5` afternoon 24-hour IST times (`≥ 13:00`) dropped `PM`, `6` regional `IFSC`/`PAN`/`UPI` prompts showed character or handle corruptions, and Sarvam's latest TTS model spoke **~37% slower** than `bulbul:v4-flash` (`14.60s` vs `10.68s` mean on the same 11 currency prompts).
* **Latency p50 (matched 11 currency prompts):** `bulbul:v4-flash` **`1,349 ms`** vs Sarvam's latest TTS model **`1,954 ms`** (`prep=off`) and **`2,114 ms`** (`prep=on`). Across all 32 completed cases: TTS **`2,359 ms`** (p95 `3,664 ms`) | Saaras v4 **`1,568 ms`** | Mayura **`1,118 ms`** | Sarvam Prism **`305 ms`**.

## Real Product Findings (Actionable for Sarvam Engineering)

### 1. Afternoon 24-Hour IST Times Drop `PM` (4 / 5 Afternoon Prompts)

| Case | Lang | Input Time | Saaras v4 Transcript | Mayura Back-Translation | Impact |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `gu_date_01` | `gu-IN` | `13:45 IST` | `1:45 PM IST` | `1:45 PM IST` | OK (preserved `PM`) |
| `hi_date_01` | `hi-IN` | `14:35 IST` | `2:35 IST` | `2:35 PM IST` | Dropped `PM` |
| `mr_date_01` | `mr-IN` | `15:10 IST` | `3:10 IST` | `3:10 PM IST` | Dropped `PM` (`Prism 0.04`) |
| `te_date_01` | `te-IN` | `16:45 IST` | `04:45 IST` | `04:45 IST` | Dropped `PM` (`Prism 0.06`) |
| `bn_date_01` | `bn-IN` | `19:05 IST` | `7:05 IST` | **`7:05 AM IST`** | **12-hour shift** (`Prism 0.04`, major) |

*Bonus quirk:* `od_date_01` rendered `12:30 IST` as `12:30 minute IST`.

### 2. Alphanumeric Codes & UPI Handle Corruptions (`alphanumeric_codes`)

* **Clean exact matches (3 / 10 completed):** `hi_code_01` (`HDFC0004812`, `ABCDE1234F`, `849201`), `ml_code_01` (`FDRL0001428`, `anu.26@okicici`, `618429`), and `mr_code_01` (`MAHB0000112`, `27AAACM1234F1Z2`, `482910`).
* **Corruptions observed:**
  * `ta_code_01` (`ta-IN`): `ICIC0000419` → **`ICICI0000419`** (extra `I` breaks 11-char IFSC format) and `33AABCU9603R1ZM` → `33AABCU9603R1Z-M`.
  * `gu_code_01` (`gu-IN`): `BARB0AHMEDA` → **`BARB0AHMED`** (dropped trailing `A`) and `AAACG1234K` → **`AACCG1234K`**.
  * `pa_code_01` (`pa-IN`): `IFSC` → **`IFSK`**, `harpreet.26@okhdfcbank` → **`HARPREEET.26@OKHDFC Bank`** (`Prism: acronym_mangle`).
  * `kn_code_01` (`kn-IN`): `deepa.k@okhdfcbank` → **`DDEEPA.KHDFC Bank`** (dropped `@ok`, doubled `D`; `Prism: hallucination`).
  * `te_code_01` (`te-IN`): `kiran.88@okaxis` → **`KIRAN.88@OKAccess`** (`SBIN0001928` → `SBI N0001928`).
  * `bn_code_01` (`bn-IN`): `IFSC` → `IFS` (`UTIB0000104` → `UTI B0000104`); `od_code_01` (`od-IN`): `SBIN0000041` → `SBI N0000041`.

### 3. `en_code_01` Hit Saaras v4's 30-Second Sync Limit (`HTTP 400`)
A 96-character English prompt (`IFSC + GSTIN + UPI + OTP`) synthesized to **`30.56 seconds`**, exceeding Saaras v4 REST's 30-second synchronous limit.

### 4. Dual A/B Results (`enable_preprocessing` & `bulbul:v4-flash` Baseline)

* **`enable_preprocessing=False` vs `True` (11 currency prompts):** Pass rate stayed `11/11 → 11/11` (`+0.0 pp`). **All 8 `.50` prompts** showed literal decimal phrasing under *both* `prep=off` and `prep=on`.
* **`bulbul:v4-flash` vs Sarvam's latest TTS model (matched 11 currency prompts):**
  * **Paise phrasing:** `bulbul:v4-flash` also showed literal `.5` / *"point five"* phrasing on **7 / 8** `.50` prompts (`od_curr_01` transcribed as `₹1,65,300.50` — needs human listening check), suggesting the `.50` phrasing quirk likely sits in the **shared text-normalization layer**.
  * **Pacing & latency:** `bulbul:v4-flash` averaged **`10.68s`** (`1,349 ms` p50 latency) vs **`14.60s`** (`1,954 ms` p50 latency) for Sarvam's latest TTS model — **`~37% slower speech`** on identical inputs.

### 5. Additional Mayura (`mayura:v1`) Back-Translation Bugs Found
* **`kn_date_01` (`kn-IN`):** translated `11:20 IST` into **`"eleven twenty-second century"`**.
* **`od_date_01` (`od-IN`):** returned **Romanized Hindi** (`"Aapko 19th April 2027 ko..."`) instead of English.
* **`bn_date_01` (`bn-IN`):** hallucinated **`AM`** onto `7:05 IST` (input was `19:05 IST`, PM).

## Eval Harness Fixes Shipped in Day 4

1. **Hyphen-insensitive phone, month-name date & 24h→12h PM checks (`indic_break/checks.py`):** Fixes false misses on `+91-98480-12345 → +919848012345`, `12/04/2026 → 12 April, 2026`, and `13:45 → 1:45 PM`, while explicitly failing dropped-`PM` times (`dropped_pm_time`).
2. **Category-aware speaking-rate threshold:** Lowered `possible_loop_or_dead_air` to `2.0 chars/sec` for `alphanumeric_codes`, removing false anomaly flags on slow spelled-out codes (`mr_code_01`, `gu_code_01`, `kn_code_01`).
3. **Sarvam 105B digest parameters (`indic_break/digest.py`):** Added `max_tokens=4000` and `reasoning_effort=None` for `sarvam-105b` so reasoning tokens do not consume the default output budget.
