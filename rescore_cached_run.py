from __future__ import annotations

import argparse
import json
from pathlib import Path

from indic_break.checks import run_deterministic_checks
from indic_break.runner import summarize_results


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Re-score an existing report.json offline (0 credits) using Day-3 Decimal checks."
    )
    parser.add_argument("report", type=Path, help="Path to existing report.json")
    parser.add_argument("--corpus", type=Path, default=Path("corpus/adversarial_cases.json"))
    parser.add_argument("--out", type=Path, required=True, help="Output path for rescored report.json")
    args = parser.parse_args()

    report = json.loads(args.report.read_text(encoding="utf-8"))
    corpus_by_id = {c["id"]: c for c in json.loads(args.corpus.read_text(encoding="utf-8"))}

    rescored_results = []
    for item in report.get("results", []):
        if item.get("status") != "ok":
            rescored_results.append(item)
            continue
        case = corpus_by_id.get(item["id"], {})
        updated = dict(item)
        updated["deterministic_checks"] = run_deterministic_checks(
            item["expected_text"],
            item["transcript"],
            critical_tokens=case.get("critical_tokens"),
        )
        rescored_results.append(updated)

    summary = summarize_results(
        rescored_results,
        model_label=report.get("model_label", "Sarvam's latest TTS model"),
        target_slug=report.get("target_slug", "latest_tts"),
        enable_preprocessing=bool(report.get("enable_preprocessing", False)),
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"Rescored {summary['totals']['completed']} cases -> "
        f"{summary['totals']['passed']}/{summary['totals']['completed']} passed "
        f"({summary['totals']['pass_rate']*100:.1f}%), "
        f"paise quirks: {summary['totals']['paise_quirks']}"
    )
    print(f"Saved -> {args.out}")


if __name__ == "__main__":
    main()
