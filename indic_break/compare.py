from __future__ import annotations

from typing import Any


def compare_reports(report_a: dict[str, Any], report_b: dict[str, Any]) -> dict[str, Any]:
    """Compare two Indic-Break report.json payloads (e.g. prep_off vs prep_on, or baseline vs latest)."""
    res_a = {r["id"]: r for r in report_a.get("results", []) if r.get("status") == "ok"}
    res_b = {r["id"]: r for r in report_b.get("results", []) if r.get("status") == "ok"}
    shared_ids = sorted(set(res_a.keys()) & set(res_b.keys()))

    fixed: list[dict[str, Any]] = []
    regressed: list[dict[str, Any]] = []
    both_pass: list[str] = []
    both_fail: list[str] = []
    per_case: list[dict[str, Any]] = []

    for cid in shared_ids:
        a = res_a[cid]
        b = res_b[cid]
        pa = bool(a.get("passed", False))
        pb = bool(b.get("passed", False))
        delta_acc = round(b["prism"]["is_accurate_prob"] - a["prism"]["is_accurate_prob"], 4)
        delta_tts_ms = round(b["latency_ms"]["tts"] - a["latency_ms"]["tts"], 1)

        if not pa and pb:
            outcome = "improved_to_pass"
            fixed.append({"id": cid, "language_code": a["language_code"], "category": a["category"]})
        elif pa and not pb:
            outcome = "regressed_to_fail"
            regressed.append({"id": cid, "language_code": a["language_code"], "category": a["category"]})
        elif pa and pb:
            outcome = "both_pass"
            both_pass.append(cid)
        else:
            outcome = "both_fail"
            both_fail.append(cid)

        per_case.append({
            "id": cid,
            "language_code": a["language_code"],
            "category": a["category"],
            "outcome": outcome,
            "a_passed": pa,
            "b_passed": pb,
            "a_acc_prob": a["prism"]["is_accurate_prob"],
            "b_acc_prob": b["prism"]["is_accurate_prob"],
            "delta_acc_prob": delta_acc,
            "a_tts_ms": a["latency_ms"]["tts"],
            "b_tts_ms": b["latency_ms"]["tts"],
            "delta_tts_ms": delta_tts_ms,
            "a_paise_quirk": bool(a.get("deterministic_checks", {}).get("paise_quirk", {}).get("detected")),
            "b_paise_quirk": bool(b.get("deterministic_checks", {}).get("paise_quirk", {}).get("detected")),
        })

    n = len(shared_ids)
    pass_rate_a = round(sum(1 for cid in shared_ids if res_a[cid].get("passed")) / n, 4) if n else 0.0
    pass_rate_b = round(sum(1 for cid in shared_ids if res_b[cid].get("passed")) / n, 4) if n else 0.0

    label_a = f"{report_a.get('model_label', 'Run A')} (prep={report_a.get('enable_preprocessing', False)})"
    label_b = f"{report_b.get('model_label', 'Run B')} (prep={report_b.get('enable_preprocessing', False)})"

    return {
        "label_a": label_a,
        "label_b": label_b,
        "shared_cases": n,
        "pass_rate_a": pass_rate_a,
        "pass_rate_b": pass_rate_b,
        "delta_pass_rate": round(pass_rate_b - pass_rate_a, 4),
        "tts_p50_a": report_a.get("latency_ms", {}).get("tts_p50"),
        "tts_p50_b": report_b.get("latency_ms", {}).get("tts_p50"),
        "improved_to_pass": fixed,
        "regressed_to_fail": regressed,
        "both_pass_count": len(both_pass),
        "both_fail_count": len(both_fail),
        "per_case": per_case,
    }


def format_comparison_markdown(comp: dict[str, Any]) -> str:
    lines = [
        "# Indic-Break A/B Regression Comparison",
        "",
        f"- **Run A:** {comp['label_a']}",
        f"- **Run B:** {comp['label_b']}",
        f"- **Shared cases:** {comp['shared_cases']}",
        f"- **Pass rate:** {comp['pass_rate_a']*100:.1f}% -> {comp['pass_rate_b']*100:.1f}% "
        f"({comp['delta_pass_rate']*100:+.1f} pp)",
        f"- **TTS p50 latency:** {comp['tts_p50_a']} ms -> {comp['tts_p50_b']} ms",
        f"- **Improved to pass:** {len(comp['improved_to_pass'])} | **Regressed to fail:** {len(comp['regressed_to_fail'])}",
        "",
        "| Case | Lang | Category | Outcome | Prism Acc (A->B) | TTS ms (A->B) |",
        "| :--- | :--- | :--- | :--- | :---: | :---: |",
    ]
    for row in comp["per_case"]:
        lines.append(
            f"| `{row['id']}` | `{row['language_code']}` | {row['category']} | {row['outcome']} | "
            f"{row['a_acc_prob']:.2f} -> {row['b_acc_prob']:.2f} | {row['a_tts_ms']:.0f} -> {row['b_tts_ms']:.0f} |"
        )
    return "\n".join(lines) + "\n"
