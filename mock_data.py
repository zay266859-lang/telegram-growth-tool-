"""Load and validate the JSON configuration file.

Design rule: validation never raises. Every problem is collected as a
`ValidationIssue`, so the caller can still emit a partial report for a
broken config instead of crashing.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from models import GroupTarget, ProfileSeed, ValidationIssue

# Telegram supergroup ids look like -1001234567890 (at least ~10 digits after -100).
GROUP_ID_RE = re.compile(r"^-100\d{7,}$")

# Invite links: t.me/+<hash> or t.me/joinchat/<hash> (also telegram.me variants).
INVITE_LINK_RE = re.compile(
    r"^https?://(?:t\.me|telegram\.me)/(?:joinchat/|\+)[A-Za-z0-9_-]{8,}$"
)

USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,31}$")
VALID_LANGUAGES = {"my", "en", "other"}

# Hard requirement from the spec: >= 5 story items per profile.
MIN_STORIES_PER_PROFILE = 5


@dataclass
class LoadedConfig:
    target: GroupTarget | None
    seeds: list[ProfileSeed]
    generation: dict[str, Any]
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return any(i.level == "error" for i in self.issues)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def normalize_name(name: str) -> str:
    """Canonical form used for duplicate detection (Unicode-safe for Burmese)."""
    text = unicodedata.normalize("NFKC", name).strip().casefold()
    return re.sub(r"\s+", " ", text)


def _infer_language(name: str) -> str:
    """Detect Burmese script (U+1000–U+109F); otherwise default to English."""
    if any("\u1000" <= ch <= "\u109f" for ch in name):
        return "my"
    return "en"


# --------------------------------------------------------------------------- #
# Field validators
# --------------------------------------------------------------------------- #

def validate_group_id(raw: Any) -> tuple[int | None, ValidationIssue | None]:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None, ValidationIssue("error", "group.group_id", "group_id is missing")

    if isinstance(raw, bool):
        return None, ValidationIssue("error", "group.group_id", "group_id must be an integer, got boolean")

    if isinstance(raw, str):
        text = raw.strip()
        if not re.fullmatch(r"-?\d+", text):
            return None, ValidationIssue("error", "group.group_id", f"group_id {raw!r} is not an integer")
        value = int(text)
    elif isinstance(raw, int):
        value = raw
    else:
        return None, ValidationIssue(
            "error", "group.group_id", f"group_id has unsupported type {type(raw).__name__}"
        )

    if value >= 0:
        return None, ValidationIssue(
            "error", "group.group_id",
            f"group_id {value} must be negative (supergroups look like -1001234567890)",
        )
    if not GROUP_ID_RE.fullmatch(str(value)):
        return None, ValidationIssue(
            "error", "group.group_id",
            f"group_id {value} does not match Telegram's -100xxxxxxxxxx format",
        )
    return value, None


def validate_invite_link(raw: Any) -> tuple[str | None, ValidationIssue | None]:
    if not isinstance(raw, str) or not raw.strip():
        return None, ValidationIssue("error", "group.invite_link", "invite_link is missing or not a string")
    link = raw.strip()
    if not INVITE_LINK_RE.fullmatch(link):
        return None, ValidationIssue(
            "error", "group.invite_link",
            f"invite_link {link!r} must be a t.me/+<hash> or t.me/joinchat/<hash> link",
        )
    return link, None


def validate_profile_entry(
    raw: Any, index: int
) -> tuple[ProfileSeed | None, list[ValidationIssue]]:
    """Validate one entry of `profiles`; returns a seed or None on hard failure."""
    issues: list[ValidationIssue] = []
    path = f"profiles[{index}]"

    if not isinstance(raw, dict):
        issues.append(ValidationIssue("error", path, "profile entry must be a JSON object"))
        return None, issues

    display_name = raw.get("display_name")
    if not isinstance(display_name, str) or not display_name.strip():
        issues.append(
            ValidationIssue("error", f"{path}.display_name", "display_name is required and must be a non-empty string")
        )
        return None, issues
    display_name = " ".join(display_name.split())  # collapse whitespace

    # --- username (optional) ---
    username_raw = raw.get("username")
    username: str | None = None
    if username_raw is None or (isinstance(username_raw, str) and not username_raw.strip()):
        issues.append(
            ValidationIssue(
                "warning", f"{path}.username",
                "username missing; a deterministic mock username will be synthesized",
                {"display_name": display_name},
            )
        )
    elif not isinstance(username_raw, str):
        issues.append(ValidationIssue("warning", f"{path}.username", "username must be a string; ignoring"))
    else:
        username = username_raw.strip().lstrip("@")
        if not USERNAME_RE.fullmatch(username):
            issues.append(
                ValidationIssue("warning", f"{path}.username", f"username {username!r} does not look like a Telegram handle; kept as-is")
            )

    # --- language_hint (optional) ---
    lang_raw = raw.get("language_hint")
    if isinstance(lang_raw, str) and lang_raw.strip().lower() in VALID_LANGUAGES:
        language_hint = lang_raw.strip().lower()
    else:
        language_hint = _infer_language(display_name)
        if lang_raw is not None:
            issues.append(
                ValidationIssue("warning", f"{path}.language_hint", f"language_hint {lang_raw!r} not in {sorted(VALID_LANGUAGES)}; inferred {language_hint!r}")
            )
        else:
            issues.append(
                ValidationIssue("warning", f"{path}.language_hint", f"language_hint missing; inferred {language_hint!r}")
            )

    return ProfileSeed(
        display_name=display_name,
        username=username,
        language_hint=language_hint,
        source_index=index,
    ), issues


def dedupe_profiles(
    seeds: list[ProfileSeed],
) -> tuple[list[ProfileSeed], list[ValidationIssue]]:
    """Drop duplicate display names, keeping the first occurrence."""
    seen: dict[str, ProfileSeed] = {}
    unique: list[ProfileSeed] = []
    issues: list[ValidationIssue] = []

    for seed in seeds:
        key = normalize_name(seed.display_name)
        if key in seen:
            kept = seen[key]
            issues.append(
                ValidationIssue(
                    "warning", "profiles",
                    f"duplicate display_name {seed.display_name!r} at index {seed.source_index} "
                    f"was dropped (already present at index {kept.source_index})",
                    {"kept_index": kept.source_index, "dropped_index": seed.source_index},
                )
            )
            continue
        seen[key] = seed
        unique.append(seed)

    return unique, issues


# --------------------------------------------------------------------------- #
# Generation block
# --------------------------------------------------------------------------- #

def _normalize_generation(raw: Any, issues: list[ValidationIssue]) -> dict[str, Any]:
    defaults = {
        "stories_per_profile": MIN_STORIES_PER_PROFILE,
        "extra_synthetic_profiles": 0,
        "seed": None,
    }
    if raw is None:
        return defaults
    if not isinstance(raw, dict):
        issues.append(ValidationIssue("warning", "generation", "generation must be an object; using defaults"))
        return defaults

    out = dict(defaults)

    spp = raw.get("stories_per_profile", MIN_STORIES_PER_PROFILE)
    if isinstance(spp, bool) or not isinstance(spp, int):
        issues.append(ValidationIssue("warning", "generation.stories_per_profile", "must be an integer; using 5"))
        spp = MIN_STORIES_PER_PROFILE
    if spp < MIN_STORIES_PER_PROFILE:
        issues.append(
            ValidationIssue(
                "warning", "generation.stories_per_profile",
                f"stories_per_profile={spp} is below the required minimum of {MIN_STORIES_PER_PROFILE}; clamped",
            )
        )
        spp = MIN_STORIES_PER_PROFILE
    out["stories_per_profile"] = spp

    extra = raw.get("extra_synthetic_profiles", 0)
    if isinstance(extra, bool) or not isinstance(extra, int) or extra < 0:
        issues.append(ValidationIssue("warning", "generation.extra_synthetic_profiles", "must be a non-negative integer; using 0"))
        extra = 0
    out["extra_synthetic_profiles"] = extra

    seed = raw.get("seed")
    if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int)):
        issues.append(ValidationIssue("warning", "generation.seed", "must be an integer; falling back to RANDOM_SEED"))
        seed = None
    out["seed"] = seed

    return out


# --------------------------------------------------------------------------- #
# Public entry points
# --------------------------------------------------------------------------- #

def load_config_file(path: Path) -> tuple[dict[str, Any] | None, ValidationIssue | None]:
    """Read + parse the JSON config file."""
    if not path.exists():
        return None, ValidationIssue("error", "config_path", f"config file not found: {path}")
    try:
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh), None
    except json.JSONDecodeError as exc:
        return None, ValidationIssue("error", "config_path", f"invalid JSON in {path}: {exc}")
    except OSError as exc:
        return None, ValidationIssue("error", "config_path", f"cannot read {path}: {exc}")


def validate_config(raw: Any) -> LoadedConfig:
    """Validate the whole config object and return normalized data + issues."""
    issues: list[ValidationIssue] = []

    if not isinstance(raw, dict):
        return LoadedConfig(
            target=None,
            seeds=[],
            generation=_normalize_generation(None, issues),
            issues=[ValidationIssue("error", "config", "top-level config must be a JSON object")],
        )

    # --- group block ---
    group_raw = raw.get("group")
    if not isinstance(group_raw, dict):
        issues.append(ValidationIssue("error", "group", "missing or invalid 'group' object"))
        group_raw = {}

    group_id, gid_issue = validate_group_id(group_raw.get("group_id"))
    if gid_issue:
        issues.append(gid_issue)

    invite_link, link_issue = validate_invite_link(group_raw.get("invite_link"))
    if link_issue:
        issues.append(link_issue)

    title = group_raw.get("title")
    if title is not None and not isinstance(title, str):
        issues.append(ValidationIssue("warning", "group.title", "title must be a string; ignoring"))
        title = None

    target = GroupTarget(group_id=group_id, invite_link=invite_link, title=title)

    # --- profiles block ---
    profiles_raw = raw.get("profiles")
    if not isinstance(profiles_raw, list) or not profiles_raw:
        issues.append(ValidationIssue("error", "profiles", "profiles must be a non-empty list"))
        profiles_raw = []

    seeds: list[ProfileSeed] = []
    for idx, entry in enumerate(profiles_raw):
        seed, entry_issues = validate_profile_entry(entry, idx)
        issues.extend(entry_issues)
        if seed is not None:
            seeds.append(seed)

    seeds, dedupe_issues = dedupe_profiles(seeds)
    issues.extend(dedupe_issues)

    if not seeds:
        issues.append(ValidationIssue("error", "profiles", "no usable profile entries remain after validation"))

    generation = _normalize_generation(raw.get("generation"), issues)

    return LoadedConfig(target=target, seeds=seeds, generation=generation, issues=issues)
