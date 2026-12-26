from __future__ import annotations

import asyncio
import base64
import json
import os
import statistics
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sarvamai import AsyncSarvamAI
from sarvamai.core.api_error import ApiError

from indic_break.cache import ResultCache
from indic_break.checks import analyze_wav_audio, run_deterministic_checks

PRISM_QUESTIONS: dict[str, Any] = {
    "is_accurate": {
        "type": "noul",
        "instructions": (
            "Does the round-trip transcript preserve the meaning, numbers, currency, "
            "and alphanumeric codes of the expected text without synthesis errors?"
        ),
    },
    "failure_category": {
        "type": "choice",
        "instructions": "Classify the primary TTS round-trip failure mode.",
        "criteria": {
            "none": "No meaningful synthesis or pronunciation failure detected.",
            "digit_corruption": "Currency, decimal, date, phone, or numeric digits were misspoken or dropped.",
            "acronym_mangle": "IFSC, GSTIN, PAN, UPI, or other English acronyms/codes were garbled.",
            "code_mix_collapse": "Transition between Indic script and English words broke down.",
            "truncation_or_skip": "Words, clauses, or sentence endings were clipped or skipped.",
            "hallucination": "Extra syllables, repeated phrases, or unrelated words appeared.",
        },
    },
    "severity": {
        "type": "score",
        "instructions": "Rate the user-facing impact of any error in a production Indian voice agent.",
        "criteria": ["none", "minor", "moderate", "major", "critical"],
    },
}


def require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value or value.startswith("your_"):
        raise SystemExit(
            f"Missing or placeholder environment variable: {name}. "
            "Copy .env.example to .env and fill in your values."
        )
    return value


def load_corpus(
    corpus_path: Path,
    *,
    languages: list[str] | None = None,
    categories: list[str] | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = json.loads(corpus_path.read_text(encoding="utf-8"))
    if languages:
        lang_set = {lang.strip() for lang in languages if lang.strip()}
        cases = [c for c in cases if c["language_code"] in lang_set]
    if categories:
        cat_set = {cat.strip() for cat in categories if cat.strip()}
        cases = [c for c in cases if c["category"] in cat_set]

    if limit is not None and limit > 0:
        # Interleave languages round-robin when slicing with --limit so small
        # credit-safe runs still cover every selected Indian language.
        by_lang: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for case in cases:
            by_lang[case["language_code"]].append(case)
        interleaved: list[dict[str, Any]] = []
        while len(interleaved) < limit and any(by_lang.values()):
            for lang in list(by_lang.keys()):
                if by_lang[lang] and len(interleaved) < limit:
                    interleaved.append(by_lang[lang].pop(0))
        cases = interleaved

    return cases


def _percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((p / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 1)


def summarize_results(
    results: list[dict[str, Any]],
    *,
    model_label: str,
    target_slug: str,
    enable_preprocessing: bool,
) -> dict[str, Any]:
    completed = [r for r in results if r.get("status") == "ok"]
    failed_api = [r for r in results if r.get("status") != "ok"]

    def is_pass(r: dict[str, Any]) -> bool:
        det_ok = r["deterministic_checks"]["all_critical_tokens_preserved"]
        prism_ok = r["prism"]["is_accurate_prob"] >= 0.65 and r["prism"]["failure_category"] == "none"
        audio_ok = not r["audio_metrics"]["silence_anomaly"] and r["audio_metrics"]["rate_anomaly"] is None
        return det_ok and prism_ok and audio_ok

    passed_count = sum(1 for r in completed if is_pass(r))
    by_lang: dict[str, dict[str, Any]] = {}
    by_cat: dict[str, dict[str, Any]] = {}
    failure_modes = Counter()

    for r in completed:
        passed = is_pass(r)
        r["passed"] = passed
        failure_modes[r["prism"]["failure_category"]] += 1

        lang = r["language_code"]
        lang_bucket = by_lang.setdefault(lang, {"total": 0, "passed": 0, "failed": 0})
        lang_bucket["total"] += 1
        lang_bucket["passed" if passed else "failed"] += 1

        cat = r["category"]
        cat_bucket = by_cat.setdefault(cat, {"total": 0, "passed": 0, "failed": 0})
        cat_bucket["total"] += 1
        cat_bucket["passed" if passed else "failed"] += 1

    for bucket in (*by_lang.values(), *by_cat.values()):
        bucket["pass_rate"] = round(bucket["passed"] / bucket["total"], 4) if bucket["total"] else 0.0

    tts_latencies = [r["latency_ms"]["tts"] for r in completed]
    stt_latencies = [r["latency_ms"]["stt"] for r in completed]
    prism_latencies = [r["latency_ms"]["prism"] for r in completed]

    worst_cases = sorted(
        [r for r in completed if not r.get("passed", False)],
        key=lambda r: (-r["prism"]["severity_score"], r["prism"]["is_accurate_prob"]),
    )[:10]

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "model_label": model_label,
        "target_slug": target_slug,
        "enable_preprocessing": enable_preprocessing,
        "totals": {
            "requested": len(results),
            "completed": len(completed),
            "api_errors": len(failed_api),
            "passed": passed_count,
            "failed": len(completed) - passed_count,
            "pass_rate": round(passed_count / len(completed), 4) if completed else 0.0,
            "cache_hits": sum(1 for r in completed if r.get("from_cache")),
        },
        "latency_ms": {
            "tts_p50": _percentile(tts_latencies, 50),
            "tts_p95": _percentile(tts_latencies, 95),
            "stt_p50": _percentile(stt_latencies, 50),
            "prism_p50": _percentile(prism_latencies, 50),
            "tts_mean": round(statistics.mean(tts_latencies), 1) if tts_latencies else None,
        },
        "failure_mode_counts": dict(failure_modes),
        "by_language": by_lang,
        "by_category": by_cat,
        "worst_case_ids": [r["id"] for r in worst_cases],
        "results": results,
    }


async def evaluate_case(
    client: AsyncSarvamAI,
    semaphore: asyncio.Semaphore,
    cache: ResultCache,
    case: dict[str, Any],
    *,
    tts_model: str,
    tts_speaker: str,
    model_label: str,
    target_slug: str,
    enable_preprocessing: bool,
    sample_rate: int,
    refresh_cache: bool,
) -> dict[str, Any]:
    cache_key = cache.build_key(
        case_id=case["id"],
        model_id=tts_model,
        speaker=tts_speaker,
        language_code=case["language_code"],
        text=case["text"],
        enable_preprocessing=enable_preprocessing,
        sample_rate=sample_rate,
        stt_mode=case["stt_mode"],
    )

    if not refresh_cache:
        cached = cache.get(target_slug, cache_key)
        if cached is not None:
            cached["from_cache"] = True
            return cached

    async with semaphore:
        try:
            # 1. Synthesize audio via TTS
            t0 = time.perf_counter()
            tts_resp = await client.text_to_speech.convert(
                text=case["text"],
                language_code=case["language_code"],
                model=tts_model,
                speaker=tts_speaker,
                speech_sample_rate=sample_rate,
                output_audio_codec="wav",
                enable_preprocessing=enable_preprocessing,
            )
            tts_latency_ms = round((time.perf_counter() - t0) * 1000, 1)

            if not getattr(tts_resp, "audios", None):
                raise RuntimeError("TTS response returned no audio payloads.")

            wav_bytes = base64.b64decode(tts_resp.audios[0])
            audio_metrics = analyze_wav_audio(wav_bytes, case["text"])

            # Write WAV into cache path so multipart file upload uses an open binary handle
            _, wav_path = cache.paths(target_slug, cache_key)
            wav_path.write_bytes(wav_bytes)

            # 2. Round-trip transcription via Saaras v4 (no keyterms so TTS glitches are not masked)
            t1 = time.perf_counter()
            with wav_path.open("rb") as audio_file:
                stt_resp = await client.speech_to_text.transcribe(
                    file=audio_file,
                    model="saaras:v4",
                    mode=case["stt_mode"],
                    language_code=case["language_code"],
                )
            stt_latency_ms = round((time.perf_counter() - t1) * 1000, 1)
            transcript = stt_resp.transcript

            # 3. Deterministic checks
            det_checks = run_deterministic_checks(
                case["text"],
                transcript,
                critical_tokens=case.get("critical_tokens"),
            )

            # 4. Calibrated grading via Sarvam Prism
            prism_state = {
                "case_id": case["id"],
                "language_code": case["language_code"],
                "category": case["category"],
                "expected_text": case["text"],
                "round_trip_transcript": transcript,
                "audio_metrics": audio_metrics,
                "deterministic_checks": det_checks,
            }
            t2 = time.perf_counter()
            prism_resp = await client.decisions.create(
                model="sarvam-prism",
                state=prism_state,
                questions=PRISM_QUESTIONS,
            )
            prism_latency_ms = round((time.perf_counter() - t2) * 1000, 1)

            ans_acc = prism_resp.answers["is_accurate"]
            ans_cat = prism_resp.answers["failure_category"]
            ans_sev = prism_resp.answers["severity"]

            result: dict[str, Any] = {
                "status": "ok",
                "from_cache": False,
                "id": case["id"],
                "model_label": model_label,
                "language_code": case["language_code"],
                "category": case["category"],
                "stt_mode": case["stt_mode"],
                "enable_preprocessing": enable_preprocessing,
                "expected_text": case["text"],
                "transcript": transcript,
                "notes": case.get("notes", ""),
                "latency_ms": {
                    "tts": tts_latency_ms,
                    "stt": stt_latency_ms,
                    "prism": prism_latency_ms,
                },
                "audio_metrics": audio_metrics,
                "deterministic_checks": det_checks,
                "prism": {
                    "is_accurate_prob": round(ans_acc.noul, 4),
                    "failure_category": ans_cat.choice,
                    "failure_category_prob": round(ans_cat.probabilities[ans_cat.choice], 4),
                    "severity_score": round(ans_sev.score, 3),
                    "severity_label": ans_sev.legend[str(round(ans_sev.score))],
                },
            }
            cache.put(target_slug, cache_key, result, wav_bytes)
            result["audio_file"] = str(wav_path.as_posix())
            return result

        except ApiError as exc:
            return {
                "status": "api_error",
                "id": case["id"],
                "language_code": case["language_code"],
                "category": case["category"],
                "error_status_code": exc.status_code,
                "error_body": str(exc.body),
            }
        except Exception as exc:  # pragma: no cover - defensive runtime catch
            return {
                "status": "error",
                "id": case["id"],
                "language_code": case["language_code"],
                "category": case["category"],
                "error": str(exc),
            }


async def run_batch_audit(
    *,
    corpus_path: Path,
    artifacts_dir: Path,
    target: str = "latest",
    languages: list[str] | None = None,
    categories: list[str] | None = None,
    limit: int | None = None,
    concurrency: int = 3,
    enable_preprocessing: bool = False,
    sample_rate: int = 16000,
    refresh_cache: bool = False,
) -> tuple[dict[str, Any], Path]:
    load_dotenv()
    api_key = require_env("SARVAM_API_KEY")

    if target == "baseline":
        tts_model = os.getenv("SARVAM_BASELINE_TTS_MODEL", "bulbul:v4-flash").strip()
        tts_speaker = os.getenv("SARVAM_BASELINE_TTS_SPEAKER", "shubh_enhi_ads").strip()
        model_label = "Bulbul v4 Flash (Baseline)"
        target_slug = "baseline_v4_flash"
    else:
        tts_model = require_env("SARVAM_TTS_MODEL")
        tts_speaker = require_env("SARVAM_TTS_SPEAKER")
        model_label = "Sarvam's latest TTS model"
        target_slug = "latest_tts"

    cases = load_corpus(
        corpus_path,
        languages=languages,
        categories=categories,
        limit=limit,
    )
    if not cases:
        raise SystemExit("No test cases matched your filters.")

    cache = ResultCache(artifacts_dir / "cache")
    semaphore = asyncio.Semaphore(max(1, concurrency))
    client = AsyncSarvamAI(api_subscription_key=api_key)

    tasks = [
        evaluate_case(
            client,
            semaphore,
            cache,
            case,
            tts_model=tts_model,
            tts_speaker=tts_speaker,
            model_label=model_label,
            target_slug=target_slug,
            enable_preprocessing=enable_preprocessing,
            sample_rate=sample_rate,
            refresh_cache=refresh_cache,
        )
        for case in cases
    ]
    results = await asyncio.gather(*tasks)

    summary = summarize_results(
        results,
        model_label=model_label,
        target_slug=target_slug,
        enable_preprocessing=enable_preprocessing,
    )

    run_stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    prep_tag = "prep_on" if enable_preprocessing else "prep_off"
    run_dir = artifacts_dir / "runs" / f"{run_stamp}_{target_slug}_{prep_tag}"
    run_dir.mkdir(parents=True, exist_ok=True)
    report_path = run_dir / "report.json"
    report_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary, report_path
