"""Entry point: load config, generate dataset, optionally probe Telegram, emit report."""
from __future__ import annotations

import asyncio
import logging
import sys

from analytics import compute_summary
from config_validation import load_config_file, validate_config
from mock_data import build_profiles
from report import assemble_report, print_report, write_report
from settings import load_settings
from telegram_service import probe_group

EXIT_OK = 0
EXIT_CONFIG_ERROR = 2


async def run() -> int:
    settings = load_settings()
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    log = logging.getLogger("main")

    raw_config, load_issue = load_config_file(settings.config_path)
    if raw_config is None:
        log.error("Cannot load config: %s", load_issue.message if load_issue else "unknown error")
        print(f"ERROR: {load_issue.message if load_issue else 'unknown error'}")
        print("Hint: copy config.sample.json to config.json and edit it.")
        return EXIT_CONFIG_ERROR

    loaded = validate_config(raw_config)
    profiles = build_profiles(loaded, settings)
    log.info("Generated %d profile record(s)", len(profiles))

    probe = await probe_group(settings, loaded.target)
    if not probe.ok:
        log.warning("Telegram probe failed (%s): %s", probe.source, probe.error)

    summary = compute_summary(profiles)
    report = assemble_report(settings, loaded, profiles, probe, summary)
    output_path = write_report(report, settings.output_dir)
    print_report(report, output_path)

    return EXIT_CONFIG_ERROR if loaded.has_errors else EXIT_OK


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
