from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from indic_break.runner import run_batch_audit


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Indic-Break: 11-language async adversarial round-trip TTS audit runner."
    )
    parser.add_argument("--corpus", type=Path, default=Path("corpus/adversarial_cases.json"))
    parser.add_argument("--artifacts", type=Path, default=Path("artifacts"))
    parser.add_argument("--target", choices=["latest", "baseline"], default="latest")
    parser.add_argument("--languages", type=str, default="", help="Comma-separated BCP-47 codes.")
    parser.add_argument("--categories", type=str, default="", help="Comma-separated failure categories.")
    parser.add_argument("--limit", type=int, default=11, help="Max cases interleaved across languages (default: 11).")
    parser.add_argument("--all", action="store_true", help="Run all matching cases (overrides --limit).")
    parser.add_argument("--concurrency", type=int, default=3)
    parser.add_argument("--preprocessing", action="store_true", help="Set enable_preprocessing=True on TTS.")
    parser.add_argument("--translate", action="store_true", help="Back-translate regional transcripts via Mayura.")
    parser.add_argument("--digest", action="store_true", help="Generate FINDINGS.md via Sarvam 105B (safe fallback).")
    parser.add_argument("--regrade-cached", action="store_true", help="Reuse cached WAV/STT, re-run Prism v2.")
    parser.add_argument("--refresh-cache", action="store_true", help="Ignore cache and re-call all APIs.")
    return parser.parse_args()


def print_summary(summary: dict, report_path: Path) -> None:
    totals = summary["totals"]
    lat = summary["latency_ms"]
    print(f"\n=== Indic-Break Day-3 Audit: {summary['model_label']} ===", flush=True)
    print(
        f"Preprocessing: {summary['enable_preprocessing']} | Languages: {totals['languages_covered']} | "
        f"Completed: {totals['completed']}/{totals['requested']} "
        f"(cache hits: {totals['cache_hits']}, API errors: {totals['api_errors']})",
        flush=True,
    )
    print(
        f"Verified pass rate: {totals['pass_rate'] * 100:.1f}% "
        f"({totals['passed']} passed / {totals['failed']} failed) | "
        f"Paise quirks: {totals.get('paise_quirks', 0)}",
        flush=True,
    )
    print(
        f"Latency p50 (ms): TTS={lat['tts_p50']} (p95={lat['tts_p95']}) | "
        f"STT={lat['stt_p50']} | Prism={lat['prism_p50']} | Translate={lat.get('translate_p50')}",
        flush=True,
    )

    print("\nBy Language:", flush=True)
    for lang, stats in sorted(summary["by_language"].items()):
        print(
            f"  {lang:<6}  {stats['passed']}/{stats['total']} passed "
            f"({stats['pass_rate'] * 100:.1f}%) | paise_quirks={stats.get('paise_quirks', 0)}",
            flush=True,
        )

    print("\nBy Category:", flush=True)
    for cat, stats in sorted(summary["by_category"].items()):
        print(f"  {cat:<26} {stats['passed']}/{stats['total']} ({stats['pass_rate'] * 100:.1f}%)", flush=True)

    print("\nFailure Modes (Unanchored Sarvam Prism):", flush=True)
    for mode, count in sorted(summary["failure_mode_counts"].items(), key=lambda kv: -kv[1]):
        print(f"  {mode:<20} {count}", flush=True)

    api_errors = [r for r in summary["results"] if r.get("status") != "ok"]
    if api_errors:
        print("\nAPI Errors:", flush=True)
        for err in api_errors[:10]:
            print(
                f"  - [{err['id']} | {err['language_code']}] "
                f"{err.get('error_status_code', err.get('status'))}: {err.get('error_body', err.get('error'))}",
                flush=True,
            )

    if summary["worst_case_ids"]:
        print("\nTop Flagged Cases:", flush=True)
        by_id = {r["id"]: r for r in summary["results"] if r.get("status") == "ok"}
        for cid in summary["worst_case_ids"][:8]:
            item = by_id[cid]
            p = item["prism"]
            print(
                f"  - [{cid} | {item['language_code']} | {item['category']}] "
                f"{item.get('verdict_reason')} | acc={p['is_accurate_prob']} sev={p['severity_label']}",
                flush=True,
            )

    print(f"\nFull report saved -> {report_path}", flush=True)


def main() -> None:
    args = parse_args()
    languages = [x.strip() for x in args.languages.split(",") if x.strip()] or None
    categories = [x.strip() for x in args.categories.split(",") if x.strip()] or None
    limit = None if args.all else args.limit

    summary, report_path = asyncio.run(
        run_batch_audit(
            corpus_path=args.corpus,
            artifacts_dir=args.artifacts,
            target=args.target,
            languages=languages,
            categories=categories,
            limit=limit,
            concurrency=args.concurrency,
            enable_preprocessing=args.preprocessing,
            enable_translate=args.translate,
            generate_digest=args.digest,
            refresh_cache=args.refresh_cache,
            regrade_cached=args.regrade_cached,
        )
    )
    print_summary(summary, report_path)


if __name__ == "__main__":
    main()
