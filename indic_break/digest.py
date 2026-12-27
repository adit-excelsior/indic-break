from __future__ import annotations

import json
import os
from typing import Any


def build_deterministic_findings(summary: dict[str, Any], comparison: dict[str, Any] | None = None) -> str:
    """Create a reproducible Markdown bug digest directly from report.json (0 LLM credits)."""
    totals = summary["totals"]
    lat = summary["latency_ms"]
    model_label = summary.get("model_label", "Sarvam's latest TTS model")
    lines = [
        "# Indic-Break Findings Report",
        "",
        f"**Model under test:** {model_label}",
        f"**Run timestamp (UTC):** `{summary.get('generated_at_utc', 'n/a')}`",
        f"**Preprocessing enabled:** `{summary.get('enable_preprocessing', False)}`",
        "",
        "## Executive Summary",
        "",
        f"- **Cases completed:** {totals['completed']} / {totals['requested']} "
        f"({totals['api_errors']} API errors, {totals['cache_hits']} cache hits)",
        f"- **Verified pass rate:** {totals['pass_rate'] * 100:.1f}% "
        f"({totals['passed']} passed / {totals['failed']} failed)",
        f"- **Paise phrasing quirks detected:** {totals.get('paise_quirks', 0)}",
        f"- **Latency p50:** TTS `{lat['tts_p50']} ms` (p95 `{lat['tts_p95']} ms`) | "
        f"Saaras v4 `{lat['stt_p50']} ms` | Sarvam Prism `{lat['prism_p50']} ms`",
        "",
        "## Pass Rate by Indian Language",
        "",
        "| Language | Passed / Total | Pass Rate | Paise Quirks |",
        "| :--- | :---: | :---: | :---: |",
    ]
    for lang, bucket in sorted(summary.get("by_language", {}).items()):
        lines.append(
            f"| `{lang}` | {bucket['passed']}/{bucket['total']} | "
            f"{bucket['pass_rate'] * 100:.1f}% | {bucket.get('paise_quirks', 0)} |"
        )

    lines.extend([
        "",
        "## Pass Rate by Adversarial Category",
        "",
        "| Category | Passed / Total | Pass Rate |",
        "| :--- | :---: | :---: |",
    ])
    for cat, bucket in sorted(summary.get("by_category", {}).items()):
        lines.append(f"| `{cat}` | {bucket['passed']}/{bucket['total']} | {bucket['pass_rate'] * 100:.1f}% |")

    lines.extend(["", "## Failure Modes (Independent Sarvam Prism)", ""])
    for mode, count in sorted(summary.get("failure_mode_counts", {}).items(), key=lambda kv: -kv[1]):
        lines.append(f"- **`{mode}`:** {count}")

    by_id = {r["id"]: r for r in summary.get("results", []) if r.get("status") == "ok"}
    worst_ids = summary.get("worst_case_ids", [])
    if worst_ids:
        lines.extend(["", "## Top Flagged Cases for Model Team", ""])
        for cid in worst_ids[:10]:
            r = by_id[cid]
            lines.extend([
                f"### `{cid}` ({r['language_code']} · {r['category']})",
                f"- **Expected:** {r['expected_text']}",
                f"- **Transcript (Saaras v4):** {r['transcript']}",
                f"- **English back-translation (Mayura):** {r.get('english_back_translation') or 'n/a'}",
                f"- **Verdict:** `{r.get('verdict_reason', 'n/a')}` | Prism `acc={r['prism']['is_accurate_prob']}`, "
                f"`mode={r['prism']['failure_category']}`, `severity={r['prism']['severity_label']}`",
                "",
            ])

    if comparison:
        lines.extend([
            "## A/B Comparison Highlight",
            "",
            f"- **{comparison['label_a']}** vs **{comparison['label_b']}** "
            f"across {comparison['shared_cases']} shared cases: "
            f"{comparison['pass_rate_a']*100:.1f}% -> {comparison['pass_rate_b']*100:.1f}% "
            f"({comparison['delta_pass_rate']*100:+.1f} pp).",
            "",
        ])

    return "\n".join(lines).strip() + "\n"


async def generate_findings_markdown(
    summary: dict[str, Any],
    *,
    api_key: str | None = None,
    comparison: dict[str, Any] | None = None,
    use_llm: bool = True,
) -> tuple[str, str]:
    """Generate FINDINGS.md via Sarvam 105B with safe deterministic fallback."""
    baseline_md = build_deterministic_findings(summary, comparison=comparison)
    if not use_llm or not api_key:
        return baseline_md, "deterministic"

    llm_model = os.getenv("SARVAM_LLM_MODEL", "sarvam-105b").strip() or "sarvam-105b"
    payload = {
        "model_label": "Sarvam's latest TTS model",
        "totals": summary["totals"],
        "latency_ms": summary["latency_ms"],
        "by_language": summary["by_language"],
        "by_category": summary["by_category"],
        "failure_mode_counts": summary["failure_mode_counts"],
        "sample_flagged": [
            {
                "id": r["id"],
                "language_code": r["language_code"],
                "category": r["category"],
                "expected_text": r["expected_text"],
                "transcript": r["transcript"],
                "verdict_reason": r.get("verdict_reason"),
                "paise_quirk": r.get("deterministic_checks", {}).get("paise_quirk"),
                "prism": r["prism"],
            }
            for r in summary.get("results", [])
            if r.get("status") == "ok" and (
                not r.get("passed") or r.get("deterministic_checks", {}).get("paise_quirk", {}).get("detected")
            )
        ][:12],
        "comparison": comparison,
    }

    try:
        from sarvamai import AsyncSarvamAI

        client = AsyncSarvamAI(api_subscription_key=api_key)
        messages = [
            {
                "role": "system",
                "content": (
                    "You are a speech-evaluation engineer writing a crisp, factual Markdown bug report "
                    "for the Sarvam AI model team. Use ONLY numbers from the provided JSON. "
                    "Refer to the TTS model strictly as 'Sarvam's latest TTS model'—never invent a "
                    "version number or model slug. Include: Executive Summary, Concrete Strengths, "
                    "Reproducible Bugs & Naturalness Quirks, and Recommended Engineering Checks."
                ),
            },
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ]

        chat_attr = getattr(client.chat, "completions")
        kwargs = {"messages": messages, "model": llm_model, "temperature": 0.2, "max_tokens": 4000}
        if "105b" in llm_model and "conversations" not in llm_model:
            kwargs["reasoning_effort"] = None
        if callable(chat_attr):
            resp = await chat_attr(**kwargs)
        else:
            resp = await chat_attr.create(**kwargs)

        content = resp.choices[0].message.content
        if isinstance(content, str) and content.strip():
            return content.strip() + "\n\n---\n\n" + baseline_md, llm_model
    except Exception as exc:
        print(f"[digest] {llm_model} unavailable ({type(exc).__name__}: {exc}); using deterministic report.", flush=True)
        return baseline_md, f"deterministic (fallback:{type(exc).__name__})"

    return baseline_md, "deterministic"
