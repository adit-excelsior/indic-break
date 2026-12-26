
from __future__ import annotations

import argparse
import json
from pathlib import Path

from indic_break.compare import compare_reports, format_comparison_markdown


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare two Indic-Break report.json files.")
    parser.add_argument("run_a", type=Path, help="Baseline or prep_off report.json")
    parser.add_argument("run_b", type=Path, help="Candidate or prep_on report.json")
    parser.add_argument("--out-json", type=Path, default=Path("artifacts/comparison.json"))
    parser.add_argument("--out-md", type=Path, default=Path("artifacts/COMPARISON.md"))
    args = parser.parse_args()

    rep_a = json.loads(args.run_a.read_text(encoding="utf-8"))
    rep_b = json.loads(args.run_b.read_text(encoding="utf-8"))
    comp = compare_reports(rep_a, rep_b)

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(comp, ensure_ascii=False, indent=2), encoding="utf-8")
    md = format_comparison_markdown(comp)
    args.out_md.write_text(md, encoding="utf-8")
    print(md)
    print(f"Saved -> {args.out_json} and {args.out_md}")


if __name__ == "__main__":
    main()
