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
from indic_break.checks import (
    analyze_wav_audio,
    evaluate_pass_verdict,
    run_deterministic_checks,
)
from indic_break.digest import generate_findings_markdown

PRISM_QUESTIONS: dict[str, Any] = {
    "is_accurate": {
        "type": "noul",
        "instructions": (
            "Judge independently whether the round-trip transcript preserves the meaning, "
            "numerical values, currency, dates, and alphanumeric codes of the expected text. "
            "Treat mathematically equivalent formats as ACCURATE: '1.5' equals '1.50', "
            "'575000' equals '5,75,000.00', spelled-out words like 'twelve lakh forty five thousand' "
            "or 'एक लाख पच्चीस हज़ार' equal digits, and spaced letters like 'N E F T' equal 'NEFT'. "
            "Ignore minor punctuation differences. Do NOT fail literal '.50' phrasing such as "
            "'point five rupees' as an accuracy error; mark that in naturalness_quirk instead."
        ),
    },
    "failure_category": {
        "type": "choice",
        "instructions": "Classify any GENUINE TTS round-trip error (use 'none' if values and words are preserved).",
        "criteria": {
            "none": "No genuine synthesis or pronunciation failure; formatting or spelled-out differences are equivalent.",
            "digit_corruption": "A number, currency amount, date, or phone digit was genuinely wrong, altered, or dropped.",
            "acronym_mangle": "IFSC, GSTIN, PAN, UPI, NEFT, or other English acronyms/codes were garbled or unreadable.",
            "code_mix_collapse": "Transition between Indic script and English words broke down or became gibberish.",
            "truncation_or_skip": "Words, clauses, or sentence endings were clipped or omitted.",
            "hallucination": "Extra syllables, repeated phrases, or unrelated words appeared.",
        },
    },
    "severity": {
        "type": "score",
        "instructions": "Rate the user-facing impact of any genuine error in a production Indian voice agent.",
        "criteria": ["none", "minor", "moderate", "major", "critical"],
    },
    "naturalness_quirk": {
        "type": "noul",
        "instructions": (
            "Even if accurate, does the transcript reveal an awkward literal reading for Indian users "
            "(for example reading '.50' as 'point five rupees' instead of 'fifty paise')?"
        ),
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

    passed_count = 0
    paise_quirks_total = 0
    by_lang: dict[str, dict[str, Any]] = {}
    by_cat: dict[str, dict[str, Any]] = {}
    failure_modes = Counter()

    for r in completed:
        passed, reason = evaluate_pass_verdict(r)
        r["passed"] = passed
        r["verdict_reason"] = reason
        if passed:
            passed_count += 1
        has_paise_quirk = bool(r.get("deterministic_checks", {}).get("paise_quirk", {}).get("detected"))
        if has_paise_quirk:
            paise_quirks_total += 1
        failure_modes[r["prism"]["failure_category"]] += 1

        lang = r["language_code"]
        lang_bucket = by_lang.setdefault(lang, {"total": 0, "passed": 0, "failed": 0, "paise_quirks": 0})
        lang_bucket["total"] += 1
        lang_bucket["passed" if passed else "failed"] += 1
        if has_paise_quirk:
            lang_bucket["paise_quirks"] += 1

        cat = r["category"]
        cat_bucket = by_cat.setdefault(cat, {"total": 0, "passed": 0, "failed": 0})
        cat_bucket["total"] += 1
        cat_bucket["passed" if passed else "failed"] += 1

    for bucket in (*by_lang.values(), *by_cat.values()):
        bucket["pass_rate"] = round(bucket["passed"] / bucket["total"], 4) if bucket["total"] else 0.0

    tts_latencies = [r["latency_ms"]["tts"] for r in completed]
    stt_latencies = [r["latency_ms"]["stt"] for r in completed]
    prism_latencies = [r["latency_ms"]["prism"] for r in completed]
    tr_latencies = [r["latency_ms"]["translate"] for r in completed if r["latency_ms"].get("translate") is not None]

    worst_cases = sorted(
        [r for r in completed if not r.get("passed", False)],
        key=lambda r: (-r["prism"]["severity_score"], r["prism"]["is_accurate_prob"]),
    )[:15]

    return {
        "schema_version": "day3-unanchored-v2",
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
            "paise_quirks": paise_quirks_total,
            "languages_covered": len(by_lang),
            "cache_hits": sum(1 for r in completed if r.get("from_cache")),
        },
        "latency_ms": {
            "tts_p50": _percentile(tts_latencies, 50),
            "tts_p95": _percentile(tts_latencies, 95),
            "stt_p50": _percentile(stt_latencies, 50),
            "prism_p50": _percentile(prism_latencies, 50),
            "translate_p50": _percentile(tr_latencies, 50),
            "tts_mean": round(statistics.mean(tts_latencies), 1) if tts_latencies else None,
        },
        "failure_mode_counts": dict(failure_modes),
        "by_language": by_lang,
        "by_category": by_cat,
        "worst_case_ids": [r["id"] for r in worst_cases],
        "results": results,
    }


async def _translate_to_english(
    client: AsyncSarvamAI,
    text: str,
    source_lang: str,
    translate_model: str,
) -> tuple[str | None, float | None, str]:
    if source_lang == "en-IN" or not text.strip():
        return text if source_lang == "en-IN" else None, None, "skipped_english"

    t0 = time.perf_counter()
    try:
        resp = await client.text.translate(
            input=text[:950],
            source_language_code=source_lang,
            target_language_code="en-IN",
            model=translate_model,
            mode="formal",
        )
        translated = getattr(resp, "translated_text", None) or (
            resp.get("translated_text") if isinstance(resp, dict) else None
        )
        return translated, round((time.perf_counter() - t0) * 1000, 1), "ok"
    except Exception as exc:
        return None, round((time.perf_counter() - t0) * 1000, 1), f"error:{type(exc).__name__}"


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
    enable_translate: bool,
    translate_model: str,
    sample_rate: int,
    refresh_cache: bool,
    regrade_cached: bool,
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

    cached = None if refresh_cache else cache.get(target_slug, cache_key)
    _, wav_path = cache.paths(target_slug, cache_key)

    async with semaphore:
        try:
            if cached is not None and not regrade_cached and cached.get("prism_schema") == "day3-unanchored-v2":
                cached["from_cache"] = True
                if enable_translate and not cached.get("english_back_translation") and case["language_code"] != "en-IN":
                    en_bt, tr_ms, tr_status = await _translate_to_english(
                        client, cached["transcript"], case["language_code"], translate_model
                    )
                    cached["english_back_translation"] = en_bt
                    cached["translation_status"] = tr_status
                    cached["latency_ms"]["translate"] = tr_ms
                    cache.put(target_slug, cache_key, cached, wav_path.read_bytes())
                return cached

            if cached is not None and wav_path.exists():
                wav_bytes = wav_path.read_bytes()
                audio_metrics = cached.get("audio_metrics") or analyze_wav_audio(wav_bytes, case["text"])
                transcript = cached["transcript"]
                tts_latency_ms = cached["latency_ms"]["tts"]
                stt_latency_ms = cached["latency_ms"]["stt"]
                from_cache = True
            else:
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
                audio_metrics = analyze_wav_audio(wav_bytes, case["text"], category=case["category"])
                wav_path.write_bytes(wav_bytes)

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
                from_cache = False

            det_checks = run_deterministic_checks(
                case["text"],
                transcript,
                critical_tokens=case.get("critical_tokens"),
            )

            if enable_translate:
                en_bt, tr_latency_ms, tr_status = await _translate_to_english(
                    client, transcript, case["language_code"], translate_model
                )
            else:
                en_bt = transcript if case["language_code"] == "en-IN" else None
                tr_latency_ms, tr_status = None, "disabled"

            prism_state: dict[str, Any] = {
                "language_code": case["language_code"],
                "category": case["category"],
                "expected_text": case["text"],
                "round_trip_transcript": transcript,
                "audio_metrics": {
                    "duration_sec": audio_metrics["duration_sec"],
                    "chars_per_sec": audio_metrics["chars_per_sec"],
                    "silence_anomaly": audio_metrics["silence_anomaly"],
                    "rate_anomaly": audio_metrics["rate_anomaly"],
                },
            }
            # Keep Mayura back-translation strictly for UI/human review; do NOT pass it
            # into Prism because Mayura can corrupt spelled-out Indic decimals/percentages.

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
            ans_nat = prism_resp.answers.get("naturalness_quirk")

            result: dict[str, Any] = {
                "status": "ok",
                "prism_schema": "day3-unanchored-v2",
                "from_cache": from_cache,
                "id": case["id"],
                "model_label": model_label,
                "language_code": case["language_code"],
                "category": case["category"],
                "stt_mode": case["stt_mode"],
                "enable_preprocessing": enable_preprocessing,
                "expected_text": case["text"],
                "transcript": transcript,
                "english_back_translation": en_bt,
                "translation_status": tr_status,
                "notes": case.get("notes", ""),
                "latency_ms": {
                    "tts": tts_latency_ms,
                    "stt": stt_latency_ms,
                    "prism": prism_latency_ms,
                    "translate": tr_latency_ms,
                },
                "audio_metrics": audio_metrics,
                "deterministic_checks": det_checks,
                "prism": {
                    "is_accurate_prob": round(ans_acc.noul, 4),
                    "failure_category": ans_cat.choice,
                    "failure_category_prob": round(ans_cat.probabilities[ans_cat.choice], 4),
                    "severity_score": round(ans_sev.score, 3),
                    "severity_label": ans_sev.legend[str(round(ans_sev.score))],
                    "naturalness_quirk_prob": round(ans_nat.noul, 4) if ans_nat is not None else None,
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
        except Exception as exc:  # pragma: no cover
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
    enable_translate: bool = False,
    generate_digest: bool = False,
    sample_rate: int = 16000,
    refresh_cache: bool = False,
    regrade_cached: bool = False,
) -> tuple[dict[str, Any], Path]:
    load_dotenv()
    api_key = require_env("SARVAM_API_KEY")
    translate_model = os.getenv("SARVAM_TRANSLATE_MODEL", "mayura:v1").strip() or "mayura:v1"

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

    cases = load_corpus(corpus_path, languages=languages, categories=categories, limit=limit)
    if not cases:
        raise SystemExit("No test cases matched your filters.")

    cache = ResultCache(artifacts_dir / "cache")
    semaphore = asyncio.Semaphore(max(1, concurrency))
    client = AsyncSarvamAI(api_subscription_key=api_key)

    tasks = [
        evaluate_case(
            client, semaphore, cache, case,
            tts_model=tts_model, tts_speaker=tts_speaker,
            model_label=model_label, target_slug=target_slug,
            enable_preprocessing=enable_preprocessing,
            enable_translate=enable_translate,
            translate_model=translate_model,
            sample_rate=sample_rate,
            refresh_cache=refresh_cache,
            regrade_cached=regrade_cached,
        )
        for case in cases
    ]
    results = await asyncio.gather(*tasks)

    summary = summarize_results(
        results, model_label=model_label, target_slug=target_slug,
        enable_preprocessing=enable_preprocessing,
    )

    run_stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    prep_tag = "prep_on" if enable_preprocessing else "prep_off"
    run_dir = artifacts_dir / "runs" / f"{run_stamp}_{target_slug}_{prep_tag}"
    run_dir.mkdir(parents=True, exist_ok=True)
    report_path = run_dir / "report.json"
    report_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    if generate_digest:
        md_text, source = await generate_findings_markdown(summary, api_key=api_key, use_llm=True)
        (run_dir / "FINDINGS.md").write_text(md_text, encoding="utf-8")
        summary["findings_source"] = source
        report_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    return summary, report_path
