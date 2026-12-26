from __future__ import annotations

import base64
import json
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError

from indic_break.checks import analyze_wav_audio, evaluate_pass_verdict, run_deterministic_checks


def require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value or value.startswith("your_"):
        raise SystemExit(
            f"Missing or placeholder environment variable: {name}. "
            "Copy .env.example to .env and fill in your values."
        )
    return value


def main() -> None:
    load_dotenv()
    api_key = require_env("SARVAM_API_KEY")
    tts_model = require_env("SARVAM_TTS_MODEL")
    tts_speaker = require_env("SARVAM_TTS_SPEAKER")

    client = SarvamAI(api_subscription_key=api_key)
    artifacts_dir = Path("artifacts")
    artifacts_dir.mkdir(exist_ok=True)

    prompt_text = (
        "आपका ₹1,25,000.50 का NEFT transfer IFSC code HDFC0004812 पर "
        "UPI autopay के लिए confirm हो गया है।"
    )
    language_code = "hi-IN"

    try:
        t0 = time.perf_counter()
        tts_resp = client.text_to_speech.convert(
            text=prompt_text,
            language_code=language_code,
            model=tts_model,
            speaker=tts_speaker,
            speech_sample_rate=16000,
            output_audio_codec="wav",
        )
        tts_latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        wav_bytes = base64.b64decode(tts_resp.audios[0])
        audio_path = artifacts_dir / "smoke_test.wav"
        audio_path.write_bytes(wav_bytes)
        audio_metrics = analyze_wav_audio(wav_bytes, prompt_text)

        t1 = time.perf_counter()
        with audio_path.open("rb") as audio_file:
            stt_resp = client.speech_to_text.transcribe(
                file=audio_file, model="saaras:v4", mode="codemix", language_code=language_code,
            )
        stt_latency_ms = round((time.perf_counter() - t1) * 1000, 1)
        transcript = stt_resp.transcript

        det_checks = run_deterministic_checks(
            prompt_text, transcript, critical_tokens=["125000.50", "NEFT", "IFSC", "HDFC0004812", "UPI"],
        )

        t2 = time.perf_counter()
        prism_resp = client.decisions.create(
            model="sarvam-prism",
            state={
                "language_code": language_code,
                "expected_text": prompt_text,
                "round_trip_transcript": transcript,
                "audio_metrics": {
                    "duration_sec": audio_metrics["duration_sec"],
                    "chars_per_sec": audio_metrics["chars_per_sec"],
                    "silence_anomaly": audio_metrics["silence_anomaly"],
                    "rate_anomaly": audio_metrics["rate_anomaly"],
                },
            },
            questions={
                "is_accurate": {
                    "type": "noul",
                    "instructions": (
                        "Independently verify whether numeric values, meaning, and alphanumeric codes match. "
                        "Treat spelled-out numbers and trailing zeros as mathematically equivalent."
                    ),
                },
                "failure_category": {
                    "type": "choice",
                    "instructions": "Classify any genuine synthesis failure (use 'none' if equivalent).",
                    "criteria": {
                        "none": "No genuine synthesis error.",
                        "digit_corruption": "A number or currency digit was genuinely wrong or dropped.",
                        "acronym_mangle": "IFSC/UPI/NEFT code was garbled.",
                        "code_mix_collapse": "Code-mixed transition broke down.",
                        "truncation_or_skip": "Words clipped or skipped.",
                        "hallucination": "Unrelated or repeated syllables appeared.",
                    },
                },
                "severity": {
                    "type": "score",
                    "instructions": "Rate user-facing severity in a production voice agent.",
                    "criteria": ["none", "minor", "moderate", "major", "critical"],
                },
            },
        )
        prism_latency_ms = round((time.perf_counter() - t2) * 1000, 1)
    except ApiError as exc:
        print(f"Sarvam API error ({exc.status_code}): {exc.body}", file=sys.stderr)
        raise SystemExit(1) from exc

    ans_acc = prism_resp.answers["is_accurate"]
    ans_cat = prism_resp.answers["failure_category"]
    ans_sev = prism_resp.answers["severity"]

    result = {
        "model_label": "Sarvam's latest TTS model",
        "language_code": language_code,
        "expected_text": prompt_text,
        "transcript": transcript,
        "audio_metrics": audio_metrics,
        "latency_ms": {"tts": tts_latency_ms, "stt": stt_latency_ms, "prism": prism_latency_ms},
        "deterministic_checks": det_checks,
        "prism": {
            "is_accurate_prob": round(ans_acc.noul, 4),
            "failure_category": ans_cat.choice,
            "failure_category_prob": round(ans_cat.probabilities[ans_cat.choice], 4),
            "severity_score": round(ans_sev.score, 3),
            "severity_label": ans_sev.legend[str(round(ans_sev.score))],
        },
    }
    passed, reason = evaluate_pass_verdict(result)
    result["passed"] = passed
    result["verdict_reason"] = reason
    (artifacts_dir / "smoke_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
