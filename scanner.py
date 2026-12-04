"""Main CLI runner for v4 Random Discovery + No-Text Priority Viral Shorts Radar."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Dict, List, Set

import yaml

from fetchers import (
    fetch_instagram_explore,
    fetch_instagram_tag,
    fetch_reddit_subreddit,
    fetch_tiktok_tag,
    sample_tags,
)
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


def save_seen_ids(seen: Set[str], max_keep: int = 2500) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SEEN_PATH.write_text(json.dumps(sorted(seen)[-max_keep:], indent=2), encoding="utf-8")


def run_scan(
    config_path: Path,
    preset_arg: str = "all",
    top_n: int = 15,
    dry_run: bool = False,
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
    min_score = float(defaults.get("min_score", 30))
    max_age = float(defaults.get("max_age_hours", 336))
    reddit_limit = int(defaults.get("reddit_limit_per_sub", 18))
    items_per_tag = int(defaults.get("items_per_tag", 8))
    tags_per_run = int(defaults.get("random_tags_per_run", 3))
    enable_ig_explore = bool(defaults.get("enable_instagram_explore", True))
    enable_ocr = bool(defaults.get("enable_ocr_text_check", True))

    raw_pool: List[tuple[VideoCandidate, Dict]] = []

    # 1. Global Instagram Explore feed (random viral Reels across all creators)
    if enable_ig_explore:
        explore_cfg = presets.get("street_comedy", {})
        for item in fetch_instagram_explore(max_items=15, max_age_hours=max_age, cookies_path=cookies_path):
            raw_pool.append((item, explore_cfg))

    # 2. Per-niche randomized TikTok tags, Instagram tags, and Reddit subreddits
    for key in selected_keys:
        pcfg = presets[key]
        print(f"=== Discovering random clips for preset: {key} ===")

        for sub in pcfg.get("reddit_subreddits", []):
            for item in fetch_reddit_subreddit(sub, key, limit=reddit_limit, max_age_hours=max_age):
                raw_pool.append((item, pcfg))

        for tag in sample_tags(pcfg.get("tiktok_tags", []), tags_per_run):
            for item in fetch_tiktok_tag(tag, key, max_items=items_per_tag, max_age_hours=max_age, cookies_path=cookies_path):
                raw_pool.append((item, pcfg))

        for tag in sample_tags(pcfg.get("instagram_tags", []), tags_per_run):
            for item in fetch_instagram_tag(tag, key, max_items=items_per_tag, max_age_hours=max_age, cookies_path=cookies_path):
                raw_pool.append((item, pcfg))

    # First-pass fast score (without OCR) to pick top ~40 candidates, then run OCR on those 40
    deduped: List[tuple[VideoCandidate, Dict]] = []
    batch_seen = set()
    for item, pcfg in raw_pool:
        if item.video_id in seen_ids or item.video_id in batch_seen:
            continue
        batch_seen.add(item.video_id)
        score_candidate(item, pcfg, run_ocr=False)
        deduped.append((item, pcfg))

    deduped.sort(key=lambda pair: pair[0].viral_score, reverse=True)
    shortlist = deduped[: max(top_n * 3, 40)]

    final_scored: List[VideoCandidate] = []
    for item, pcfg in shortlist:
        score_candidate(item, pcfg, run_ocr=enable_ocr)
        if item.viral_score >= min_score:
            final_scored.append(item)

    final_scored.sort(key=lambda c: c.viral_score, reverse=True)
    top_clips = final_scored[:top_n]

    write_local_outputs(top_clips, DATA_DIR)
    print(f"Discovered {len(deduped)} unique clips -> kept top {len(top_clips)} (clean/no-text boosted).")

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
        print("[dry-run] Skipped external delivery and seen_ids update.")

    return top_clips


def main() -> None:
    parser = argparse.ArgumentParser(description="v4 Random Discovery Viral Shorts Radar")
    parser.add_argument("--preset", default="all")
    parser.add_argument("--top", type=int, default=15)
    parser.add_argument("--config", default=str(BASE_DIR / "presets.yaml"))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--cookies", default=os.getenv("YTDLP_COOKIES_PATH") or None)
    args = parser.parse_args()

    run_scan(
        config_path=Path(args.config),
        preset_arg=args.preset,
        top_n=args.top,
        dry_run=args.dry_run,
        cookies_path=args.cookies,
    )


if __name__ == "__main__":
    main()
