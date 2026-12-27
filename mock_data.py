"""Deterministic mock/safe data generator."""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from config_validation import normalize_name
from models import JoinFunnel, Profile, ProfileSeed, StoryItem

BURMESE_TEMPLATES: list[tuple[str, str]] = [
    ("နံနက်ခင်းနှုတ်ဆက်ခြင်း", "မင်္ဂလာနံနက်ခင်းပါ။ ဒီနေ့လည်း စိတ်ချမ်းသာစွာ ကုန်ဆုံးနိုင်ပါစေ။"),
    ("ရန်ကုန်ညနေခင်း", "ညနေရောင်နဲ့ ရန်ကုန်မြို့ရဲ့ လမ်းမတွေ။"),
    ("လက်ဖက်ရည်ဆိုင်", "ဆရာကြီးလက်ဖက်ရည်တစ်ခွက်နဲ့ မနက်ခင်းအစ။"),
    ("ရွှေတိဂုံဘုရား", "ရွှေတိဂုံစေတီတော်မြတ်ကို ဖူးမြော်ကြည်ညိုခြင်း။"),
    ("မိုးရေချိန်", "ရန်ကုန်မှာ မိုးသည်းထန်စွာ ရွာသွန်းနေတာကြောင့် သတိထားကြပါ။"),
    ("ဈေးဝယ်ခရီး", "ဈေးထဲမှာ လိုအပ်တာလေးတွေ ဝယ်ဖြစ်တယ်။"),
    ("အလုပ်ခွင်နေ့", "ရုံးမှာ တစ်နေ့တာ အလုပ်တွေ ပြီးမြောက်သွားပါပြီ။"),
]

ENGLISH_TEMPLATES: list[tuple[str, str]] = [
    ("Morning check-in", "Coffee, notes, and a slow start to the day."),
    ("City lights", "Evening walk through the old town quarter."),
    ("Weekend hike", "Six kilometres up — worth every step."),
    ("Desk refresh", "Cleaned the cables and added a plant."),
    ("Book of the month", "Halfway through and already recommending it."),
    ("Rainy afternoon", "Window seat, tea, and a very loud storm."),
]

OTHER_TEMPLATES: list[tuple[str, str]] = [
    ("Daily snapshot", "A quiet moment before the day begins."),
    ("Street view", "Backstreets of the district at dusk."),
    ("Local market", "Fresh produce and a lot of noise."),
    ("Study session", "Two hours, one chapter, zero distractions."),
    ("Evening commute", "Same train, different sky."),
]

_TEMPLATES: dict[str, list[tuple[str, str]]] = {
    "my": BURMESE_TEMPLATES,
    "en": ENGLISH_TEMPLATES,
    "other": OTHER_TEMPLATES,
}

SYNTHETIC_BURMESE = [
    "Ei Mon Aung", "Htet Naing Win", "May Thu Ko", "Zin Ko Latt", "Phyo Wai Yan",
]
SYNTHETIC_OTHER = [
    "Diego Fernández", "Hiroshi Tanaka", "Amara Okafor", "Lukas Müller", "Priya Nair",
]


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _profile_rng(base_seed: int, index: int) -> random.Random:
    return random.Random((base_seed * 1_000_003) ^ (index * 7_919))


def _build_stories(
    rng: random.Random, language_hint: str, count: int, now: datetime
) -> list[StoryItem]:
    templates = _TEMPLATES.get(language_hint) or ENGLISH_TEMPLATES
    order = list(range(len(templates)))
    rng.shuffle(order)
    chosen = [templates[order[i % len(order)]] for i in range(count)]

    max_hours = 14 * 24
    count = min(count, max_hours)
    hours_back = sorted(rng.sample(range(1, max_hours + 1), k=count), reverse=True)

    return [
        StoryItem(title=title, caption=caption, timestamp=_iso(now - timedelta(hours=hours)))
        for (title, caption), hours in zip(chosen, hours_back)
    ]


def _build_funnel(rng: random.Random) -> JoinFunnel:
    clicked = rng.random() < 0.95
    requested = clicked and rng.random() < 0.85
    joined = requested and rng.random() < 0.75
    return JoinFunnel(
        invite_link_clicked=clicked,
        join_request_sent=requested,
        joined_confirmed=joined,
        active_last_7d=joined and rng.random() < 0.60,
        retained_30d=joined and rng.random() < 0.80,
    )


def build_profiles(loaded, settings) -> list[Profile]:
    generation = loaded.generation
    base_seed = generation.get("seed") or settings.random_seed
    story_count = int(generation["stories_per_profile"])
    extra = int(generation["extra_synthetic_profiles"])

    now = datetime.now(timezone.utc)

    seeds: list[ProfileSeed] = list(loaded.seeds)
    taken = {normalize_name(s.display_name) for s in seeds}

    if extra > 0:
        pool_rng = random.Random(base_seed)
        pool = list(SYNTHETIC_BURMESE) + list(SYNTHETIC_OTHER)
        pool_rng.shuffle(pool)
        for name in pool:
            if extra <= 0:
                break
            key = normalize_name(name)
            if key in taken:
                continue
            taken.add(key)
            seeds.append(
                ProfileSeed(
                    display_name=name,
                    username=None,
                    language_hint="my" if name in SYNTHETIC_BURMESE else "other",
                    source_index=len(seeds),
                )
            )
            extra -= 1

    profiles: list[Profile] = []
    for index, seed in enumerate(seeds):
        rng = _profile_rng(base_seed, index)
        language = seed.language_hint or "en"
        profile = Profile(
            profile_id=f"P-{index + 1:04d}",
            display_name=seed.display_name,
            username=seed.username or f"profile_{index + 1:04d}",
            language_hint=language,
            stories=_build_stories(rng, language, story_count, now),
            join_funnel=_build_funnel(rng),
        )
        if seed.username is None:
            profile.notes.append("username synthesized (not present in config)")
        profiles.append(profile)

    return profiles
