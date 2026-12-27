"""Plain data containers shared across the tool."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class StoryItem:
    """A single mock story/status entry."""

    title: str
    caption: str
    timestamp: str  # ISO-8601 UTC, e.g. "2025-01-15T08:30:00Z"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class JoinFunnel:
    """Per-profile join funnel flags. Later stages imply earlier ones."""

    invite_link_clicked: bool
    join_request_sent: bool
    joined_confirmed: bool
    active_last_7d: bool
    retained_30d: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Profile:
    """A fully enriched profile record."""

    profile_id: str
    display_name: str
    username: str | None
    language_hint: str  # "my" | "en" | "other"
    stories: list[StoryItem]
    join_funnel: JoinFunnel
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        # dataclasses.asdict recursively converts nested dataclasses and lists
        return asdict(self)


@dataclass
class GroupTarget:
    """Validated target group descriptor (fields may be None if invalid)."""

    group_id: int | None = None
    invite_link: str | None = None
    title: str | None = None


@dataclass
class ProfileSeed:
    """Validated but not yet enriched profile input."""

    display_name: str
    username: str | None = None
    language_hint: str | None = None
    source_index: int = 0


@dataclass
class ValidationIssue:
    """Non-fatal validation problem collected during config parsing."""

    level: str  # "error" | "warning"
    field: str
    message: str
    context: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
