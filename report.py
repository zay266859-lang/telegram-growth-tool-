"""Report assembly, persistence and console rendering."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def assemble_report(settings, loaded, profiles, probe, summary) -> dict[str, Any]:
    target = loaded.target
    return {
        "generated_at": _now_iso(),
        "tool": "telegram-growth-analytics",
        "environment": settings.redacted(),
        "config": {
            "target": {
                "group_id": getattr(target, "group_id", None),
                "invite_link": getattr(target, "invite_link", None),
                "title": getattr(target, "title", None),
            },
            "generation": loaded.generation,
        },
        "validation": {
            "errors": [i.to_dict() for i in loaded.issues if i.level == "error"],
            "warnings": [i.to_dict() for i in loaded.issues if i.level == "warning"],
        },
        "telegram_context": probe.to_dict(),
        "summary": summary,
        "profiles": [p.to_dict() for p in profiles],
    }


def write_report(report: dict[str, Any], output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    path = output_dir / f"growth-report-{stamp}.json"
    with path.open("w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    return path


def print_report(report: dict[str, Any], path: Path) -> None:
    summary = report["summary"]
    ctx = report["telegram_context"]
    errors = report["validation"]["errors"]
    warnings = report["validation"]["warnings"]

    print("=" * 68)
    print("Telegram growth-analytics report")
    print("=" * 68)
    print(f"report file     : {path}")
    suffix = f" — {ctx['error']}" if ctx.get("error") else ""
    print(f"telegram probe  : {ctx['source']} (ok={ctx['ok']}){suffix}")
    print(f"profiles        : {summary['total_profiles']}")
    print(
        f"stories         : {summary['story_stats']['total_stories']} "
        f"(avg {summary['story_stats']['avg_stories_per_profile']}/profile, "
        f"min {summary['story_stats']['min_stories_per_profile']})"
    )
    print("-" * 68)

    print("join funnel (counts)")
    counts = summary["funnel_stage_counts"]
    for stage in (
        "invite_link_clicked",
        "join_request_sent",
        "joined_confirmed",
        "active_last_7d",
        "retained_30d",
    ):
        print(f"  {stage:<20} {counts[stage]:>5}")

    print("conversion rates")
    rates = summary["funnel_conversion_rates"]
    for name in (
        "click_to_request",
        "request_to_join",
        "click_to_join",
        "join_to_active_7d",
        "join_to_retained_30d",
    ):
        print(f"  {name:<20} {rates[name]:>7.2%}")

    print("-" * 68)
    print(f"validation      : {len(errors)} error(s), {len(warnings)} warning(s)")
    for issue in errors:
        print(f"  ERROR   {issue['field']}: {issue['message']}")
    for issue in warnings[:10]:
        print(f"  WARN    {issue['field']}: {issue['message']}")
    if len(warnings) > 10:
        print(f"  ... and {len(warnings) - 10} more warning(s)")
    print("=" * 68)
