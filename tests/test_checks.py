from __future__ import annotations

import io
import json
import os
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from indic_break.cache import ResultCache
from indic_break.checks import (
    analyze_wav_audio,
    normalize_digits_and_commas,
    run_deterministic_checks,
)
from indic_break.runner import load_corpus

REPO_ROOT = Path(__file__).resolve().parent.parent


def make_sine_like_wav(
    duration_sec: float = 2.0,
    sample_rate: int = 16000,
    amplitude: int = 8000,
) -> bytes:
    buf = io.BytesIO()
    nframes = int(duration_sec * sample_rate)
    samples = [amplitude if (i % 40) < 20 else -amplitude for i in range(nframes)]
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack(f"<{nframes}h", *samples))
    return buf.getvalue()


class TestDeterministicChecks(unittest.TestCase):
    def test_indic_digits_and_indian_commas_normalized(self) -> None:
        raw = "आपका ₹१,२५,०००.५० और ১২৩৪ transfer हुआ।"
        normalized = normalize_digits_and_commas(raw)
        self.assertIn("125000.50", normalized)
        self.assertIn("1234", normalized)

    def test_exact_and_spaced_alphanumeric_codes(self) -> None:
        expected = "IFSC code HDFC0004812 और ₹1,25,000.50 transfer UPI पर confirm हुआ।"
        transcript = "IFSC code HDFC 000 4812 और 125000.50 transfer UPI पर confirm हुआ।"
        res = run_deterministic_checks(
            expected,
            transcript,
            critical_tokens=["IFSC", "HDFC0004812", "125000.50", "UPI"],
        )
        self.assertEqual(res["missing_numbers"], [])
        self.assertEqual(res["missing_codes"], [])
        self.assertEqual(res["spaced_code_matches"], ["HDFC0004812"])
        self.assertTrue(res["all_critical_tokens_preserved"])

    def test_detects_dropped_digit_and_mangled_ifsc(self) -> None:
        expected = "IFSC HDFC0004812 पर ₹1,25,000.50 भेजें।"
        transcript = "IFSC HDFC000412 पर 12500 भेजें।"
        res = run_deterministic_checks(
            expected,
            transcript,
            critical_tokens=["HDFC0004812", "125000.50"],
        )
        self.assertFalse(res["all_critical_tokens_preserved"])
        self.assertIn("125000.50", res["missing_numbers"])
        self.assertIn("HDFC0004812", res["missing_codes"])

    def test_audio_metrics_normal_vs_silence_vs_truncated(self) -> None:
        normal_wav = make_sine_like_wav(duration_sec=3.0, amplitude=8000)
        normal = analyze_wav_audio(normal_wav, "A normal Indian sentence of forty chars.")
        self.assertFalse(normal["silence_anomaly"])
        self.assertIsNone(normal["rate_anomaly"])

        silent_wav = make_sine_like_wav(duration_sec=2.0, amplitude=0)
        silent = analyze_wav_audio(silent_wav, "Silent audio check sentence.")
        self.assertTrue(silent["silence_anomaly"])

        clipped_wav = make_sine_like_wav(duration_sec=0.25, amplitude=8000)
        clipped = analyze_wav_audio(clipped_wav, "This long sentence was clearly truncated.")
        self.assertEqual(clipped["rate_anomaly"], "possible_truncation")


class TestCorpusAndCache(unittest.TestCase):
    def test_corpus_schema_and_multilingual_coverage(self) -> None:
        corpus_path = REPO_ROOT / "corpus" / "adversarial_cases.json"
        cases = json.loads(corpus_path.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(cases), 42)

        langs = {c["language_code"] for c in cases}
        self.assertEqual(langs, {"hi-IN", "te-IN", "ta-IN", "kn-IN", "bn-IN", "en-IN"})

        seen_ids = set()
        for c in cases:
            self.assertNotIn(c["id"], seen_ids)
            seen_ids.add(c["id"])
            self.assertIn(c["stt_mode"], {"codemix", "verbatim"})
            self.assertTrue(c["text"].strip())
            self.assertIsInstance(c["critical_tokens"], list)
            self.assertGreaterEqual(len(c["critical_tokens"]), 1)

        # Verify --limit interleaves languages round-robin
        sampled = load_corpus(corpus_path, limit=6)
        self.assertEqual(len({c["language_code"] for c in sampled}), 6)

    def test_cache_round_trip_hides_raw_model_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = ResultCache(Path(tmp))
            secret_model = "secret-unreleased-model-xyz"
            key = cache.build_key(
                case_id="hi_curr_01",
                model_id=secret_model,
                speaker="test_speaker",
                language_code="hi-IN",
                text="test",
                enable_preprocessing=False,
                sample_rate=16000,
                stt_mode="codemix",
            )
            self.assertNotIn(secret_model, key)
            json_path, _ = cache.put(
                "latest_tts",
                key,
                {"id": "hi_curr_01", "status": "ok"},
                b"RIFF",
            )
            raw_json = json_path.read_text(encoding="utf-8")
            self.assertNotIn(secret_model, raw_json)
            loaded = cache.get("latest_tts", key)
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded["id"], "hi_curr_01")

    def test_env_secrets_and_beta_id_not_in_source(self) -> None:
        gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn(".env", gitignore.splitlines())

        sensitive_values = [
            os.getenv(k, "").strip()
            for k in ("SARVAM_API_KEY", "SARVAM_TTS_MODEL")
            if os.getenv(k, "").strip() and not os.getenv(k, "").strip().startswith("your_")
        ]
        if not sensitive_values:
            return

        for path in REPO_ROOT.rglob("*"):
            if not path.is_file():
                continue
            if any(part in {".git", ".venv", "__pycache__", "artifacts"} for part in path.parts):
                continue
            if path.name == ".env":
                continue
            content = path.read_text(encoding="utf-8", errors="ignore")
            for secret in sensitive_values:
                self.assertNotIn(secret, content, f"Sensitive env value leaked in {path}")


if __name__ == "__main__":
    unittest.main()
