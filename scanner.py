"""Main CLI runner for the 100% free Viral Shorts Radar scanner."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Dict, List, Set

import yaml

from fetchers import fetch_reddit_subreddit, fetch_ytdlp_source
from notifiers import send_google_sheets, send_telegram, write_local_outputs
from scoring import VideoCandidate, score_candidate

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
SEEN_PATH = DATA_DIR / "seen_ids.json"


def load_seen_ids() -> Set[str]:
    if not SEEN_PATH.exists():
        return set()
    try:
        return set(json.loads(SEEN_PATH.read_text(encoding="utf-8")))
    except Exception:
        return set()


def save_seen_ids(seen: Set[str], max_keep: int = 2000) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    trimmed = sorted(seen)[-max_keep:]
    SEEN_PATH.write_text(json.dumps(trimmed, indent=2), encoding="utf-8")


def run_scan(
    config_path: Path,
    preset_arg: str = "all",
    top_n: int = 15,
    dry_run: bool = False,
    skip_ytdlp: bool = False,
    cookies_path: str | None = None,
) -> List[VideoCandidate]:
    cfg: Dict = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    defaults = cfg.get("defaults", {})
    presets = cfg.get("presets", {})

    selected_keys = list(presets.keys()) if preset_arg == "all" else [preset_arg]
    for k in selected_keys:
        if k not in presets:
            raise ValueError(f"Unknown preset '{k}'. Choose from: {', '.join(presets.keys())}, all")

    seen_ids = load_seen_ids()
    min_score = float(defaults.get("min_score", 42))
    max_age = float(defaults.get("max_age_hours", 168))
    reddit_limit = int(defaults.get("reddit_limit_per_sub", 20))
    ytdlp_limit = int(defaults.get("ytdlp_items_per_source", 6))

    all_scored: List[VideoCandidate] = []
    batch_seen = set()

    for key in selected_keys:
        pcfg = presets[key]
        print(f"=== Scanning preset: {key} ({pcfg.get('label', '')}) ===")
        raw_items: List[VideoCandidate] = []

        for sub in pcfg.get("reddit_subreddits", []):
            raw_items.extend(fetch_reddit_subreddit(sub, key, limit=reddit_limit, max_age_hours=max_age))

        if not skip_ytdlp:
            for src in pcfg.get("ytdlp_sources", []):
                raw_items.extend(
                    fetch_ytdlp_source(
                        src,
                        key,
                        max_items=ytdlp_limit,
                        max_age_hours=max_age,
                        cookies_path=cookies_path,
                    )
                )

        for item in raw_items:
            if item.video_id in seen_ids or item.video_id in batch_seen:
                continue
            scored = score_candidate(item, pcfg)
            if scored.viral_score >= min_score:
                batch_seen.add(item.video_id)
                all_scored.append(scored)

    all_scored.sort(key=lambda c: c.viral_score, reverse=True)
    top_clips = all_scored[:top_n]

    write_local_outputs(top_clips, DATA_DIR)
    print(f"Found {len(all_scored)} qualifying new clips; kept top {len(top_clips)}.")

    if not dry_run:
        send_telegram(
            top_clips,
            os.getenv("TELEGRAM_BOT_TOKEN", ""),
            os.getenv("TELEGRAM_CHAT_ID", ""),
            preset_arg,
        )
        send_google_sheets(top_clips, os.getenv("GSHEET_WEBHOOK_URL", ""))
        seen_ids.update(c.video_id for c in top_clips)
        save_seen_ids(seen_ids)
    else:
        print("[dry-run] Skipped Telegram/Google Sheets delivery and seen_ids update.")

    return top_clips


def main() -> None:
    parser = argparse.ArgumentParser(description="100% Free Multi-Platform Viral Shorts Radar")
    parser.add_argument("--preset", default="all", help="Preset name or 'all'")
    parser.add_argument("--top", type=int, default=15, help="Number of top clips to deliver")
    parser.add_argument("--config", default=str(BASE_DIR / "presets.yaml"))
    parser.add_argument("--dry-run", action="store_true", help="Score and save CSV/HTML without sending alerts")
    parser.add_argument("--skip-ytdlp", action="store_true", help="Scan Reddit only")
    parser.add_argument("--cookies", default=os.getenv("YTDLP_COOKIES_PATH") or None)
    args = parser.parse_args()

    run_scan(
        config_path=Path(args.config),
        preset_arg=args.preset,
        top_n=args.top,
        dry_run=args.dry_run,
        skip_ytdlp=args.skip_ytdlp,
        cookies_path=args.cookies,
    )


if __name__ == "__main__":
    main()
