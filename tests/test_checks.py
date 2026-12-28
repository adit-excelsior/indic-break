from __future__ import annotations

import io
import json
import os
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from build_dashboard import build_dashboard
from indic_break.cache import ResultCache
from indic_break.checks import (
    analyze_wav_audio,
    canonical_number,
    detect_paise_phrasing_quirk,
    evaluate_pass_verdict,
    normalize_digits_and_commas,
    run_deterministic_checks,
)
from indic_break.compare import compare_reports
from indic_break.digest import build_deterministic_findings
from indic_break.runner import load_corpus

REPO_ROOT = Path(__file__).resolve().parent.parent


def make_wav(duration_sec: float = 2.0, sample_rate: int = 16000, amplitude: int = 8000) -> bytes:
    buf = io.BytesIO()
    nframes = int(duration_sec * sample_rate)
    samples = [amplitude if (i % 40) < 20 else -amplitude for i in range(nframes)]
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack(f"<{nframes}h", *samples))
    return buf.getvalue()


class TestDay3DeterministicChecks(unittest.TestCase):
    def test_all_9_indic_digit_scripts_normalized(self) -> None:
        raw = "देव ०१२३ | बंग ০১২৩ | తెలుగు ౦౧౨౩ | தமிழ் ௦௧௨௩ | ಕನ್ನಡ ೦೧೨೩ | മലയാളം ൦൧൨൩ | ગુજરાતી ૦૧૨૩ | ਪੰਜਾਬੀ ੦੧੨੩ | ଓଡ଼ିଆ ୦୧୨୩"
        norm = normalize_digits_and_commas(raw)
        self.assertEqual(norm.count("0123"), 9)

    def test_decimal_equivalence_fixes_trailing_zero_false_positives(self) -> None:
        self.assertEqual(canonical_number("1.50"), "1.5")
        self.assertEqual(canonical_number("5,75,000.00"), "575000")
        self.assertEqual(canonical_number("0.50"), "0.5")

        res = run_deterministic_checks(
            expected="ನಿಮ್ಮ ₹5,75,000.00 FD ಮತ್ತು ₹2.25 Cr ಪಾಲಿಸಿಗೆ 0.50% ಬೋನಸ್ ಇದೆ.",
            transcript="ನಿಮ್ಮ 5,75,000 rupees FD maturity ಆಗಿದೆ ಮತ್ತು 2.25 crore rupees policy-ಗೆ 0.5% bonus ಇದೆ.",
            critical_tokens=["575000.00", "FD", "2.25", "0.50"],
        )
        self.assertTrue(res["all_critical_tokens_preserved"])
        self.assertEqual(res["numeric_status"], "decimal_equiv")
        self.assertEqual(res["missing_numbers"], [])

    def test_spelled_out_prose_deferred_to_prism(self) -> None:
        expected = "Your NEFT settlement of ₹12,45,890.50 against a ₹6.25 Cr facility carries a -0.35% rebate."
        transcript = (
            "Your N E F T settlement of twelve lakh forty five thousand eight hundred and ninety point five "
            "rupees against a six point two five crore rupees facility carries a minus zero point three five percent rebate"
        )
        res = run_deterministic_checks(expected, transcript, critical_tokens=["NEFT", "1245890.50", "6.25", "0.35"])
        self.assertTrue(res["spelled_out_deferred"])
        self.assertTrue(res["all_critical_tokens_preserved"])
        self.assertTrue(res["paise_quirk"]["detected"])
        self.assertEqual(res["spaced_code_matches"], ["NEFT"])

        passed, reason = evaluate_pass_verdict({
            "deterministic_checks": res,
            "audio_metrics": {"silence_anomaly": False, "rate_anomaly": None},
            "prism": {"is_accurate_prob": 0.91, "failure_category": "none"},
        })
        self.assertTrue(passed)
        self.assertEqual(reason, "pass_with_paise_quirk")

    def test_paise_quirk_detector_accepts_natural_fifty_paise(self) -> None:
        quirk = detect_paise_phrasing_quirk("Pay ₹125.50 now", "Pay one hundred twenty five rupees fifty paise now")
        self.assertTrue(quirk["applicable"])
        self.assertFalse(quirk["detected"])
        # Ensure '1.5 crore' and '0.5%' do NOT false-trigger paise quirk
        non_paise = detect_paise_phrasing_quirk("₹2,45,600.75 మరియు ₹1.50 Cr 0.50%", "2,45,600.75 rupees 1.5 crore 0.5%")
        self.assertFalse(non_paise["detected"])
        mr_quirk = detect_paise_phrasing_quirk(
            "तुमचा ₹3,40,750.50 चा IMPS",
            "तुमचा तीन लाख चाळीस हजार सातशे पन्नास दशांश पाच rupees चा IMPS",
        )
        self.assertTrue(mr_quirk["detected"])

    def test_detects_real_missing_digit_and_ifsc(self) -> None:
        res = run_deterministic_checks(
            "IFSC HDFC0004812 पर ₹1,25,000.50 भेजें।",
            "IFSC HDFC000412 पर 12500 भेजें।",
            critical_tokens=["HDFC0004812", "125000.50"],
        )
        self.assertFalse(res["all_critical_tokens_preserved"])
        self.assertIn("125000.50", res["missing_numbers"])
        self.assertIn("HDFC0004812", res["missing_codes"])

    def test_audio_metrics_anomalies(self) -> None:
        self.assertFalse(analyze_wav_audio(make_wav(3.0, amplitude=8000), "A normal sentence of length thirty.")["silence_anomaly"])
        self.assertTrue(analyze_wav_audio(make_wav(2.0, amplitude=0), "Silent audio sentence.")["silence_anomaly"])
        self.assertEqual(analyze_wav_audio(make_wav(0.25, amplitude=8000), "Long truncated sentence here.")["rate_anomaly"], "possible_truncation")


class TestCorpusCacheCompareDashboard(unittest.TestCase):
    def test_corpus_has_all_11_languages_and_77_cases(self) -> None:
        corpus_path = REPO_ROOT / "corpus" / "adversarial_cases.json"
        cases = json.loads(corpus_path.read_text(encoding="utf-8"))
        self.assertEqual(len(cases), 77)
        expected_langs = {"hi-IN", "bn-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "mr-IN", "gu-IN", "pa-IN", "od-IN", "en-IN"}
        self.assertEqual({c["language_code"] for c in cases}, expected_langs)
        self.assertEqual(len({c["id"] for c in cases}), 77)

        sampled = load_corpus(corpus_path, limit=11)
        self.assertEqual({c["language_code"] for c in sampled}, expected_langs)

    def test_compare_reports_and_dashboard_build(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wav_path = root / "sample.wav"
            wav_path.write_bytes(make_wav(1.5, amplitude=7000))

            rep_a = {
                "model_label": "Sarvam's latest TTS model",
                "enable_preprocessing": False,
                "generated_at_utc": "2026-12-27T00:00:00+00:00",
                "totals": {"completed": 1, "requested": 1, "api_errors": 0, "passed": 0, "failed": 1, "pass_rate": 0.0, "paise_quirks": 1, "languages_covered": 1, "cache_hits": 0},
                "latency_ms": {"tts_p50": 1800, "tts_p95": 1800, "stt_p50": 1200, "prism_p50": 260},
                "by_language": {"hi-IN": {"total": 1, "passed": 0, "failed": 1, "pass_rate": 0.0, "paise_quirks": 1}},
                "by_category": {"currency_indian_numbering": {"total": 1, "passed": 0, "failed": 1, "pass_rate": 0.0}},
                "failure_mode_counts": {"digit_corruption": 1},
                "worst_case_ids": ["hi_curr_01"],
                "results": [{
                    "status": "ok", "id": "hi_curr_01", "language_code": "hi-IN",
                    "category": "currency_indian_numbering", "stt_mode": "codemix",
                    "expected_text": "₹100.50", "transcript": "₹100.5", "english_back_translation": "100.5 rupees",
                    "passed": False, "verdict_reason": "prism_digit_corruption",
                    "latency_ms": {"tts": 1800, "stt": 1200, "prism": 260},
                    "audio_metrics": {"duration_sec": 1.5, "chars_per_sec": 10.0, "silence_anomaly": False, "rate_anomaly": None},
                    "deterministic_checks": {"numeric_status": "decimal_equiv", "paise_quirk": {"detected": True}},
                    "prism": {"is_accurate_prob": 0.4, "failure_category": "digit_corruption", "severity_label": "minor", "severity_score": 1.1},
                    "audio_file": str(wav_path),
                }],
            }
            rep_b = json.loads(json.dumps(rep_a))
            rep_b["enable_preprocessing"] = True
            rep_b["results"][0]["passed"] = True
            rep_b["results"][0]["prism"]["is_accurate_prob"] = 0.94

            comp = compare_reports(rep_a, rep_b)
            self.assertEqual(len(comp["improved_to_pass"]), 1)
            self.assertEqual(comp["delta_pass_rate"], 1.0)

            rep_path = root / "report.json"
            comp_path = root / "comparison.json"
            rep_path.write_text(json.dumps(rep_a), encoding="utf-8")
            comp_path.write_text(json.dumps(comp), encoding="utf-8")

            out_docs = root / "docs"
            build_dashboard(report_path=rep_path, out_dir=out_docs, comparison_path=comp_path)
            self.assertTrue((out_docs / "index.html").exists())
            self.assertTrue((out_docs / "data" / "results.json").exists())
            self.assertTrue((out_docs / "data" / "comparison.json").exists())
            self.assertTrue((out_docs / "data" / "audio" / "hi_curr_01.json").exists())

            md = build_deterministic_findings(rep_a, comparison=comp)
            self.assertIn("hi_curr_01", md)
            self.assertIn("A/B Comparison", md)

    def test_cache_hides_raw_model_id_and_gitignore_blocks_env(self) -> None:
        gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn(".env", gitignore.splitlines())
        with tempfile.TemporaryDirectory() as tmp:
            cache = ResultCache(Path(tmp))
            secret = "secret-unreleased-model-xyz"
            key = cache.build_key(
                case_id="od_curr_01", model_id=secret, speaker="spk",
                language_code="od-IN", text="test", enable_preprocessing=False,
                sample_rate=16000, stt_mode="codemix",
            )
            self.assertNotIn(secret, key)
            jpath, _ = cache.put("latest_tts", key, {"id": "od_curr_01", "status": "ok"}, b"RIFF")
            self.assertNotIn(secret, jpath.read_text(encoding="utf-8"))

        sensitive = [
            os.getenv(k, "").strip()
            for k in ("SARVAM_API_KEY", "SARVAM_TTS_MODEL")
            if os.getenv(k, "").strip() and not os.getenv(k, "").strip().startswith("your_")
        ]
        for path in REPO_ROOT.rglob("*"):
            if not path.is_file() or any(part in {".git", ".venv", "__pycache__", "artifacts"} for part in path.parts):
                continue
            if path.name == ".env":
                continue
            content = path.read_text(encoding="utf-8", errors="ignore")
            for s in sensitive:
                self.assertNotIn(s, content, f"Secret leaked in {path}")




class TestDay4Checks(unittest.TestCase):
    def test_detects_24h_pm_drop(self) -> None:
        res = run_deterministic_checks(
            "আপনার ট্রেন 22/01/2027 তারিখ 19:05 IST-এ ছাড়বে; +91-98300-77665 নম্বরে কল করুন।",
            "আপনার train 22 January, 2027 তারিখ 7:05 IST-এ ছাড়বে। তথ্যের জন্য +919830077665 নম্বরে call করুন।",
            critical_tokens=["22", "01", "2027", "19", "05", "98300", "77665"],
        )
        self.assertTrue(res["pm_drop_quirk"]["detected"])
        self.assertFalse(res["all_critical_tokens_preserved"])
        passed, reason = evaluate_pass_verdict({
            "deterministic_checks": res,
            "audio_metrics": {"silence_anomaly": False, "rate_anomaly": None},
            "prism": {"is_accurate_prob": 0.90, "failure_category": "none"},
        })
        self.assertFalse(passed)
        self.assertEqual(reason, "dropped_pm_time")

    def test_accepts_month_name_date_and_unhyphenated_phone_with_pm(self) -> None:
        res = run_deterministic_checks(
            "ડિલિવરી 03/03/2027 ના રોજ 13:45 IST એ થશે; +91-98250-66778 પર સંપર્ક કરો.",
            "Delivery 3 March, 2027-ના રોજ 1:45 PM IST-એ થશે. +919825066778 પર સંપર્ક કરો.",
            critical_tokens=["03", "2027", "98250", "66778"],
        )
        self.assertFalse(res["pm_drop_quirk"]["detected"])
        self.assertIn("98250", res["phone_chunk_matches"])
        self.assertTrue(res["all_critical_tokens_preserved"])

    def test_alphanumeric_code_slow_pacing_threshold(self) -> None:
        slow_wav = make_wav(22.0, amplitude=7000)
        code_metrics = analyze_wav_audio(slow_wav, "A" * 70, category="alphanumeric_codes")
        self.assertIsNone(code_metrics["rate_anomaly"])


    def test_compare_reports_uses_matched_shared_subset_latency(self) -> None:
        rep_a = {
            "model_label": "Baseline", "enable_preprocessing": False,
            "latency_ms": {"tts_p50": 9999.0},
            "results": [
                {"status": "ok", "id": "c1", "language_code": "hi-IN", "category": "currency_indian_numbering", "passed": True, "latency_ms": {"tts": 1000.0}, "audio_metrics": {"duration_sec": 10.0}, "deterministic_checks": {}, "prism": {"is_accurate_prob": 0.9}},
                {"status": "ok", "id": "c2", "language_code": "en-IN", "category": "currency_indian_numbering", "passed": True, "latency_ms": {"tts": 1200.0}, "audio_metrics": {"duration_sec": 12.0}, "deterministic_checks": {}, "prism": {"is_accurate_prob": 0.9}},
            ],
        }
        rep_b = {
            "model_label": "Latest", "enable_preprocessing": False,
            "latency_ms": {"tts_p50": 8888.0},
            "results": [
                {"status": "ok", "id": "c1", "language_code": "hi-IN", "category": "currency_indian_numbering", "passed": True, "latency_ms": {"tts": 1800.0}, "audio_metrics": {"duration_sec": 14.0}, "deterministic_checks": {}, "prism": {"is_accurate_prob": 0.95}},
                {"status": "ok", "id": "c2", "language_code": "en-IN", "category": "currency_indian_numbering", "passed": True, "latency_ms": {"tts": 2000.0}, "audio_metrics": {"duration_sec": 16.0}, "deterministic_checks": {}, "prism": {"is_accurate_prob": 0.95}},
                {"status": "ok", "id": "extra_unshared", "language_code": "ta-IN", "category": "alphanumeric_codes", "passed": False, "latency_ms": {"tts": 9000.0}, "audio_metrics": {"duration_sec": 24.0}, "deterministic_checks": {}, "prism": {"is_accurate_prob": 0.3}},
            ],
        }
        comp = compare_reports(rep_a, rep_b)
        self.assertEqual(comp["shared_cases"], 2)
        self.assertEqual(comp["tts_p50_a"], 1100.0)
        self.assertEqual(comp["tts_p50_b"], 1900.0)
        self.assertEqual(comp["duration_mean_a"], 11.0)
        self.assertEqual(comp["duration_mean_b"], 15.0)

if __name__ == "__main__":
    unittest.main()
