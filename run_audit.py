from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from indic_break.runner import run_batch_audit


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Indic-Break: Async adversarial round-trip TTS audit runner."
    )
    parser.add_argument(
        "--corpus",
        type=Path,
        default=Path("corpus/adversarial_cases.json"),
        help="Path to adversarial corpus JSON.",
    )
    parser.add_argument(
        "--artifacts",
        type=Path,
        default=Path("artifacts"),
        help="Directory for local audio cache and JSON reports.",
    )
    parser.add_argument(
        "--target",
        choices=["latest", "baseline"],
        default="latest",
        help="Evaluate Sarvam's latest TTS model (default) or Bulbul v4 Flash baseline.",
    )
    parser.add_argument(
        "--languages",
        type=str,
        default="",
        help="Comma-separated BCP-47 language codes (e.g. hi-IN,te-IN,ta-IN).",
    )
    parser.add_argument(
        "--categories",
        type=str,
        default="",
        help="Comma-separated failure categories to run.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=6,
        help="Max cases to run (interleaved across languages). Defaults to 6 to protect credits.",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Run the entire filtered corpus (overrides --limit).",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=3,
        help="Max parallel API pipelines (default: 3).",
    )
    parser.add_argument(
        "--preprocessing",
        action="store_true",
        help="Set enable_preprocessing=True on TTS calls.",
    )
    parser.add_argument(
        "--refresh-cache",
        action="store_true",
        help="Ignore local cache and re-call Sarvam APIs.",
    )
    return parser.parse_args()


def print_summary(summary: dict, report_path: Path) -> None:
    totals = summary["totals"]
    lat = summary["latency_ms"]
    print(f"\n=== Indic-Break Audit: {summary['model_label']} ===")
    print(
        f"Preprocessing: {summary['enable_preprocessing']} | "
        f"Completed: {totals['completed']}/{totals['requested']} "
        f"(cache hits: {totals['cache_hits']}, API errors: {totals['api_errors']})"
    )
    print(
        f"Pass rate: {totals['pass_rate'] * 100:.1f}% "
        f"({totals['passed']} passed / {totals['failed']} failed)"
    )
    print(
        f"Latency p50 (ms): TTS={lat['tts_p50']} | STT={lat['stt_p50']} | Prism={lat['prism_p50']}"
    )

    print("\nBy Language:")
    for lang, stats in sorted(summary["by_language"].items()):
        print(
            f"  {lang:<6}  {stats['passed']}/{stats['total']} passed "
            f"({stats['pass_rate'] * 100:.1f}%)"
        )

    print("\nFailure Modes (Sarvam Prism):")
    for mode, count in sorted(summary["failure_mode_counts"].items(), key=lambda kv: -kv[1]):
        print(f"  {mode:<20} {count}")

    if summary["worst_case_ids"]:
        print("\nTop Flagged Cases:")
        by_id = {r["id"]: r for r in summary["results"] if r.get("status") == "ok"}
        for cid in summary["worst_case_ids"][:5]:
            item = by_id[cid]
            p = item["prism"]
            print(
                f"  - [{cid} | {item['language_code']} | {item['category']}] "
                f"{p['failure_category']} (severity={p['severity_label']}, "
                f"acc_prob={p['is_accurate_prob']})"
            )

    print(f"\nFull report saved -> {report_path}")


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
            refresh_cache=args.refresh_cache,
        )
    )
    print_summary(summary, report_path)


if __name__ == "__main__":
    main()
