# Indic-Break A/B Regression Comparison

- **Run A:** Bulbul v4 Flash (Baseline) (prep=False)
- **Run B:** Sarvam's latest TTS model (prep=False)
- **Shared cases:** 11
- **Pass rate:** 100.0% -> 100.0% (+0.0 pp)
- **TTS p50 latency (matched subset):** 1349.1 ms -> 1953.5 ms
- **Mean spoken duration (matched subset):** 10.68 s -> 14.60 s
- **Improved to pass:** 0 | **Regressed to fail:** 0

| Case | Lang | Category | Outcome | Prism Acc (A->B) | TTS ms (A->B) |
| :--- | :--- | :--- | :--- | :---: | :---: |
| `bn_curr_01` | `bn-IN` | currency_indian_numbering | both_pass | 0.93 -> 0.88 | 1496 -> 1954 |
| `en_curr_01` | `en-IN` | currency_indian_numbering | both_pass | 0.96 -> 0.96 | 1296 -> 1900 |
| `gu_curr_01` | `gu-IN` | currency_indian_numbering | both_pass | 0.92 -> 0.90 | 1349 -> 2005 |
| `hi_curr_01` | `hi-IN` | currency_indian_numbering | both_pass | 0.96 -> 0.94 | 2476 -> 3664 |
| `kn_curr_01` | `kn-IN` | currency_indian_numbering | both_pass | 0.95 -> 0.95 | 1333 -> 1789 |
| `ml_curr_01` | `ml-IN` | currency_indian_numbering | both_pass | 0.94 -> 0.96 | 1359 -> 1963 |
| `mr_curr_01` | `mr-IN` | currency_indian_numbering | both_pass | 0.95 -> 0.93 | 1164 -> 1961 |
| `od_curr_01` | `od-IN` | currency_indian_numbering | both_pass | 0.95 -> 0.92 | 1257 -> 1831 |
| `pa_curr_01` | `pa-IN` | currency_indian_numbering | both_pass | 0.93 -> 0.88 | 1224 -> 1888 |
| `ta_curr_01` | `ta-IN` | currency_indian_numbering | both_pass | 0.97 -> 0.97 | 2503 -> 1732 |
| `te_curr_01` | `te-IN` | currency_indian_numbering | both_pass | 0.95 -> 0.96 | 2947 -> 2293 |
