"""Read-only Telegram probes with FloodWait handling."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict, dataclass
from typing import Any, Awaitable, Callable

logger = logging.getLogger(__name__)

try:
    from telethon.errors import FloodWaitError as _TelethonFloodWait
    from telethon.errors import RPCError as _TelethonRPCError
except ImportError:
    class _TelethonFloodWait(Exception):
        seconds = 0

    class _TelethonRPCError(Exception):
        pass

try:
    from aiogram.exceptions import TelegramRetryAfter as _AiogramRetryAfter
    from aiogram.exceptions import TelegramBadRequest as _AiogramBadRequest
    from aiogram.exceptions import TelegramForbiddenError as _AiogramForbidden
except ImportError:
    class _AiogramRetryAfter(Exception):
        retry_after = 0

    class _AiogramBadRequest(Exception):
        pass

    class _AiogramForbidden(Exception):
        pass


_FLOOD_ERRORS: tuple[type[BaseException], ...] = (_TelethonFloodWait, _AiogramRetryAfter)


class RateLimitExceeded(RuntimeError):
    """Raised when a FloodWait exceeds the configured sleep threshold."""


@dataclass
class GroupProbeResult:
    source: str
    ok: bool
    title: str | None = None
    member_count: int | None = None
    is_megagroup: bool | None = None
    error: str | None = None
    attempts: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _wait_seconds(exc: BaseException) -> int:
    for attr in ("seconds", "retry_after"):
        value = getattr(exc, attr, None)
        if isinstance(value, (int, float)) and value > 0:
            return int(value)
    return 1


async def call_with_floodwait(
    factory: Callable[[], Awaitable[Any]],
    *,
    label: str,
    max_attempts: int = 3,
    sleep_threshold: int = 60,
) -> tuple[Any, int]:
    for attempt in range(1, max_attempts + 1):
        try:
            return await factory(), attempt
        except _FLOOD_ERRORS as exc:
            seconds = _wait_seconds(exc)
            if seconds > sleep_threshold:
                raise RateLimitExceeded(
                    f"{label}: rate limited for {seconds}s (> {sleep_threshold}s threshold)"
                ) from exc
            if attempt >= max_attempts:
                raise RateLimitExceeded(f"{label}: still rate limited after {max_attempts} attempts") from exc
            logger.warning("%s: FloodWait %ss — sleeping before attempt %d/%d", label, seconds, attempt + 1, max_attempts)
            await asyncio.sleep(seconds + 1)

    raise RateLimitExceeded(f"{label}: exhausted {max_attempts} attempts")


async def probe_via_telethon(settings, group_id: int) -> GroupProbeResult:
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    session_string = getattr(settings, "telegram_session_string", None)
    session = StringSession(session_string) if session_string else settings.session_name

    client = TelegramClient(
        session,
        settings.api_id,
        settings.api_hash,
        flood_sleep_threshold=settings.flood_sleep_threshold,
    )
    attempts = 0
    try:
        await client.connect()
        if not await client.is_user_authorized():
            return GroupProbeResult(
                source="telethon", ok=False,
                error="session is not authorized; run an interactive login once",
            )

        entity, attempts = await call_with_floodwait(
            lambda: client.get_entity(group_id),
            label="telethon.get_entity",
            sleep_threshold=settings.flood_sleep_threshold,
        )
        return GroupProbeResult(
            source="telethon",
            ok=True,
            title=getattr(entity, "title", None),
            member_count=getattr(entity, "participants_count", None),
            is_megagroup=bool(getattr(entity, "megagroup", False)),
            attempts=attempts,
        )
    except RateLimitExceeded as exc:
        return GroupProbeResult(source="telethon", ok=False, error=str(exc), attempts=attempts)
    except _TelethonRPCError as exc:
        return GroupProbeResult(source="telethon", ok=False, error=f"RPCError: {exc}", attempts=attempts)
    except Exception as exc:
        return GroupProbeResult(source="telethon", ok=False, error=f"{type(exc).__name__}: {exc}", attempts=attempts)
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass


async def probe_via_bot(settings, group_id: int) -> GroupProbeResult:
    from aiogram import Bot

    bot = Bot(token=settings.bot_token)
    try:
        chat, attempts = await call_with_floodwait(
            lambda: bot.get_chat(group_id),
            label="aiogram.get_chat",
            sleep_threshold=settings.flood_sleep_threshold,
        )
        return GroupProbeResult(
            source="aiogram",
            ok=True,
            title=getattr(chat, "title", None),
            member_count=getattr(chat, "member_count", None),
            is_megagroup=getattr(chat, "type", None) in ("group", "supergroup"),
            attempts=attempts,
        )
    except RateLimitExceeded as exc:
        return GroupProbeResult(source="aiogram", ok=False, error=str(exc))
    except (_AiogramBadRequest, _AiogramForbidden) as exc:
        return GroupProbeResult(source="aiogram", ok=False, error=f"{type(exc).__name__}: {exc}")
    except Exception as exc:
        return GroupProbeResult(source="aiogram", ok=False, error=f"{type(exc).__name__}: {exc}")
    finally:
        await bot.session.close()


async def probe_group(settings, target) -> GroupProbeResult:
    if target is None or target.group_id is None:
        return GroupProbeResult(source="none", ok=False, error="no valid group_id in config")

    telethon_result: GroupProbeResult | None = None

    if settings.enable_telethon and settings.api_id and settings.api_hash:
        telethon_result = await probe_via_telethon(settings, target.group_id)
        if telethon_result.ok:
            return telethon_result

    if settings.enable_bot_probe and settings.bot_token:
        bot_result = await probe_via_bot(settings, target.group_id)
        if bot_result.ok or telethon_result is None:
            return bot_result

    if telethon_result is not None:
        return telethon_result

    if settings.enable_telethon or settings.enable_bot_probe:
        return GroupProbeResult(
            source="none", ok=False,
            error="a probe is enabled but the required credentials are missing",
        )

    return GroupProbeResult(
        source="mock",
        ok=True,
        title=target.title or "Mock Group",
        member_count=None,
        is_megagroup=True,
        attempts=0,
    )
