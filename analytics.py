"""Join-funnel and story analytics computed over the generated dataset."""
from __future__ import annotations

from collections import Counter
from typing import Any

from models import Profile

FUNNEL_STAGES = (
    "invite_link_clicked",
    "join_request_sent",
    "joined_confirmed",
    "active_last_7d",
    "retained_30d",
)


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0


def compute_summary(profiles: list[Profile]) -> dict[str, Any]:
    total = len(profiles)
    counts = {stage: 0 for stage in FUNNEL_STAGES}
    for profile in profiles:
        for stage in FUNNEL_STAGES:
            if getattr(profile.join_funnel, stage):
                counts[stage] += 1

    story_counts = [len(p.stories) for p in profiles]
    language_breakdown = Counter(p.language_hint for p in profiles)

    return {
        "total_profiles": total,
        "funnel_stage_counts": counts,
        "funnel_conversion_rates": {
            "click_to_request": _rate(counts["join_request_sent"], counts["invite_link_clicked"]),
            "request_to_join": _rate(counts["joined_confirmed"], counts["join_request_sent"]),
            "click_to_join": _rate(counts["joined_confirmed"], counts["invite_link_clicked"]),
            "join_to_active_7d": _rate(counts["active_last_7d"], counts["joined_confirmed"]),
            "join_to_retained_30d": _rate(counts["retained_30d"], counts["joined_confirmed"]),
            "join_rate_of_total": _rate(counts["joined_confirmed"], total),
        },
        "story_stats": {
            "total_stories": sum(story_counts),
            "avg_stories_per_profile": round(sum(story_counts) / total, 2) if total else 0.0,
            "min_stories_per_profile": min(story_counts, default=0),
            "max_stories_per_profile": max(story_counts, default=0),
            "language_breakdown": dict(sorted(language_breakdown.items())),
        },
    }
