# Indic-Break A/B Regression Comparison

- **Run A:** Sarvam's latest TTS model (prep=False)
- **Run B:** Sarvam's latest TTS model (prep=True)
- **Shared cases:** 11
- **Pass rate:** 100.0% -> 100.0% (+0.0 pp)
- **TTS p50 latency (matched subset):** 1953.5 ms -> 2114.3 ms
- **Mean spoken duration (matched subset):** 14.60 s -> 14.04 s
- **Improved to pass:** 0 | **Regressed to fail:** 0

| Case | Lang | Category | Outcome | Prism Acc (A->B) | TTS ms (A->B) |
| :--- | :--- | :--- | :--- | :---: | :---: |
| `bn_curr_01` | `bn-IN` | currency_indian_numbering | both_pass | 0.88 -> 0.91 | 1954 -> 3175 |
| `en_curr_01` | `en-IN` | currency_indian_numbering | both_pass | 0.96 -> 0.96 | 1900 -> 2207 |
| `gu_curr_01` | `gu-IN` | currency_indian_numbering | both_pass | 0.90 -> 0.87 | 2005 -> 2114 |
| `hi_curr_01` | `hi-IN` | currency_indian_numbering | both_pass | 0.94 -> 0.96 | 3664 -> 3650 |
| `kn_curr_01` | `kn-IN` | currency_indian_numbering | both_pass | 0.95 -> 0.93 | 1789 -> 1642 |
| `ml_curr_01` | `ml-IN` | currency_indian_numbering | both_pass | 0.96 -> 0.92 | 1963 -> 2110 |
| `mr_curr_01` | `mr-IN` | currency_indian_numbering | both_pass | 0.93 -> 0.97 | 1961 -> 1919 |
| `od_curr_01` | `od-IN` | currency_indian_numbering | both_pass | 0.92 -> 0.89 | 1831 -> 1952 |
| `pa_curr_01` | `pa-IN` | currency_indian_numbering | both_pass | 0.88 -> 0.95 | 1888 -> 1955 |
| `ta_curr_01` | `ta-IN` | currency_indian_numbering | both_pass | 0.97 -> 0.97 | 1732 -> 3410 |
| `te_curr_01` | `te-IN` | currency_indian_numbering | both_pass | 0.96 -> 0.95 | 2293 -> 3741 |
