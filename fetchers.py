"""100% free multi-platform fetchers: Reddit public JSON + yt-dlp public handle scanner."""
from __future__ import annotations

import statistics
import time
from typing import Dict, List, Optional

import requests

from scoring import VideoCandidate

REDDIT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; ViralShortsRadar/1.0; +https://github.com/)"
}

VIDEO_DOMAINS = (
    "v.redd.it",
    "tiktok.com",
    "instagram.com",
    "facebook.com",
    "fb.watch",
    "streamable.com",
)


def fetch_reddit_subreddit(
    subreddit: str,
    niche: str,
    limit: int = 20,
    max_age_hours: float = 168.0,
) -> List[VideoCandidate]:
    """Fetch video posts from a subreddit's public hot/rising JSON feeds (no API key)."""
    candidates: List[VideoCandidate] = []
    seen_local = set()
    now = time.time()

    for sort in ("hot", "rising"):
        url = f"https://www.reddit.com/r/{subreddit}/{sort}.json?limit={limit}"
        try:
            resp = requests.get(url, headers=REDDIT_HEADERS, timeout=15)
            if resp.status_code == 429:
                print(f"[reddit] Rate-limited on r/{subreddit}/{sort}; skipping.")
                continue
            resp.raise_for_status()
            children = resp.json().get("data", {}).get("children", [])
        except Exception as exc:
            print(f"[reddit] Error fetching r/{subreddit}/{sort}: {exc}")
            continue

        for child in children:
            d = child.get("data", {})
            post_id = d.get("id")
            if not post_id or post_id in seen_local or d.get("stickied"):
                continue

            is_vid = bool(d.get("is_video"))
            domain = (d.get("domain") or "").lower()
            post_url = d.get("url_overridden_by_dest") or d.get("url") or ""
            if not is_vid and not any(vd in domain for vd in VIDEO_DOMAINS):
                continue

            created = float(d.get("created_utc") or now)
            age_hours = max(0.5, (now - created) / 3600.0)
            if age_hours > max_age_hours:
                continue

            duration = None
            media_url = post_url
            reddit_video = (d.get("secure_media") or {}).get("reddit_video") or (
                (d.get("media") or {}).get("reddit_video")
            )
            if isinstance(reddit_video, dict):
                duration = reddit_video.get("duration")
                media_url = reddit_video.get("fallback_url") or media_url

            seen_local.add(post_id)
            candidates.append(
                VideoCandidate(
                    video_id=f"reddit_{post_id}",
                    platform="reddit",
                    niche=niche,
                    source_name=f"r/{subreddit}",
                    title=d.get("title") or "(Untitled)",
                    url=f"https://www.reddit.com{d.get('permalink', '')}",
                    media_url=media_url,
                    duration_sec=float(duration) if duration else None,
                    views_or_upvotes=int(d.get("ups") or 0),
                    comments=int(d.get("num_comments") or 0),
                    upvote_ratio=float(d.get("upvote_ratio") or 0.85),
                    age_hours=round(age_hours, 2),
                )
            )
        time.sleep(1.0)  # Polite pacing for Reddit public JSON

    return candidates


def fetch_ytdlp_source(
    source_cfg: Dict,
    niche: str,
    max_items: int = 6,
    max_age_hours: float = 168.0,
    cookies_path: Optional[str] = None,
) -> List[VideoCandidate]:
    """Fetch recent public videos from TikTok, Instagram, Facebook, or YouTube via yt-dlp."""
    try:
        import yt_dlp  # Lazy import so unit tests run even without yt-dlp installed
    except ImportError:
        print("[yt-dlp] yt-dlp is not installed; skipping non-Reddit sources.")
        return []

    url = source_cfg["url"]
    platform = source_cfg["platform"].lower()
    if platform == "youtube" or "youtube.com" in url or "youtu.be" in url:
        return []
    handle = source_cfg["handle"]
    now = time.time()

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "ignoreerrors": True,
        "extract_flat": "in_playlist",
        "playlistend": max_items,
        "socket_timeout": 20,
    }
    if cookies_path:
        ydl_opts["cookiefile"] = cookies_path

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:
        print(f"[{platform}] Could not fetch {handle} ({exc}). Tip: add COOKIES_TXT if blocked.")
        return []

    if not info:
        return []

    entries = [e for e in (info.get("entries") or []) if isinstance(e, dict)]
    if not entries:
        return []

    # Compute creator rolling median views for outlier detection
    view_samples = [int(e.get("view_count") or 0) for e in entries if e.get("view_count")]
    creator_median = statistics.median(view_samples) if len(view_samples) >= 3 else None

    candidates: List[VideoCandidate] = []
    for e in entries:
        vid_id = e.get("id")
        if not vid_id:
            continue
        ts = e.get("timestamp")
        if ts:
            age_hours = max(0.5, (now - float(ts)) / 3600.0)
            if age_hours > max_age_hours:
                continue
        else:
            age_hours = 48.0  # Default when flat playlist omits upload timestamp

        webpage_url = e.get("webpage_url") or e.get("url") or url
        if platform == "youtube" and not str(webpage_url).startswith("http"):
            webpage_url = f"https://www.youtube.com/shorts/{vid_id}"

        candidates.append(
            VideoCandidate(
                video_id=f"{platform}_{vid_id}",
                platform=platform,
                niche=niche,
                source_name=handle,
                title=e.get("title") or f"{handle} clip",
                url=str(webpage_url),
                media_url=str(webpage_url),
                duration_sec=float(e["duration"]) if e.get("duration") else None,
                views_or_upvotes=int(e.get("view_count") or e.get("like_count") or 0),
                comments=int(e.get("comment_count") or 0),
                age_hours=round(age_hours, 2),
                creator_median=creator_median,
            )
        )
    return candidates
