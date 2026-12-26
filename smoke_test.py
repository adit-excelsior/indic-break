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

from indic_break.checks import analyze_wav_audio, run_deterministic_checks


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

    # Day-1 adversarial prompt: Hinglish + Indian currency + IFSC alphanumeric + acronyms
    prompt_text = (
        "आपका ₹1,25,000.50 का NEFT transfer IFSC code HDFC0004812 पर "
        "UPI autopay के लिए confirm हो गया है।"
    )
    language_code = "hi-IN"

    try:
        # 1. Synthesize with Sarvam's latest TTS model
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

        if not getattr(tts_resp, "audios", None):
            raise RuntimeError("TTS response returned no audio payloads.")

        wav_bytes = base64.b64decode(tts_resp.audios[0])
        audio_path = artifacts_dir / "smoke_test.wav"
        audio_path.write_bytes(wav_bytes)
        audio_metrics = analyze_wav_audio(wav_bytes, prompt_text)

        # 2. Round-trip transcribe with Saaras v4
        t1 = time.perf_counter()
        with audio_path.open("rb") as audio_file:
            stt_resp = client.speech_to_text.transcribe(
                file=audio_file,
                model="saaras:v4",
                mode="codemix",
                language_code=language_code,
            )
        stt_latency_ms = round((time.perf_counter() - t1) * 1000, 1)
        transcript = stt_resp.transcript

        # 3. Deterministic checks
        det_checks = run_deterministic_checks(
            prompt_text,
            transcript,
            critical_tokens=["125000.50", "NEFT", "IFSC", "HDFC0004812", "UPI"],
        )

        # 4. Calibrated failure grading with Sarvam Prism
        prism_state = {
            "language_code": language_code,
            "expected_text": prompt_text,
            "round_trip_transcript": transcript,
            "audio_metrics": audio_metrics,
            "deterministic_checks": det_checks,
        }
        t2 = time.perf_counter()
        prism_resp = client.decisions.create(
            model="sarvam-prism",
            state=prism_state,
            questions={
                "is_accurate": {
                    "type": "noul",
                    "instructions": (
                        "Does the round-trip transcript preserve the meaning, numbers, "
                        "and alphanumeric codes of the expected text without synthesis errors?"
                    ),
                },
                "failure_category": {
                    "type": "choice",
                    "instructions": "Classify the primary TTS round-trip failure mode.",
                    "criteria": {
                        "none": "No meaningful synthesis or pronunciation failure detected.",
                        "digit_corruption": "Currency, decimal, or numeric digits were misspoken or dropped.",
                        "acronym_mangle": "IFSC, UPI, NEFT, or other English acronyms/codes were garbled.",
                        "code_mix_collapse": "Transition between Indic script and English words broke down.",
                        "truncation_or_skip": "Words or sentence endings were clipped or skipped.",
                        "hallucination": "Extra syllables, repeated phrases, or unrelated words appeared.",
                    },
                },
                "severity": {
                    "type": "score",
                    "instructions": "Rate the user-facing impact of any error in a production voice agent.",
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
        "latency_ms": {
            "tts": tts_latency_ms,
            "stt": stt_latency_ms,
            "prism": prism_latency_ms,
        },
        "deterministic_checks": det_checks,
        "prism": {
            "is_accurate_prob": round(ans_acc.noul, 4),
            "failure_category": ans_cat.choice,
            "failure_category_prob": round(ans_cat.probabilities[ans_cat.choice], 4),
            "severity_score": round(ans_sev.score, 3),
            "severity_label": ans_sev.legend[str(round(ans_sev.score))],
        },
    }

    out_json = artifacts_dir / "smoke_result.json"
    out_json.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"\nSaved audio -> {audio_path}")
    print(f"Saved report -> {out_json}")


if __name__ == "__main__":
    main()
