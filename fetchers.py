"""100% free off-YouTube fetchers: Reddit (JSON + RSS fallback) & yt-dlp (TikTok/IG/FB)."""
from __future__ import annotations

import os
import re
import statistics
import time
import xml.etree.ElementTree as ET
from typing import Dict, List, Optional

import requests

from scoring import VideoCandidate

# Reddit blocks generic Mozilla/compatible bot UAs from cloud IPs; use app-style UA
REDDIT_HEADERS = {
    "User-Agent": "python:viral-shorts-radar:v2.0 (by /u/viral_radar_script)",
    "Accept": "application/json, application/atom+xml;q=0.9, */*;q=0.8",
}

VIDEO_DOMAINS = (
    "v.redd.it",
    "tiktok.com",
    "instagram.com",
    "facebook.com",
    "fb.watch",
    "streamable.com",
)


def _fetch_reddit_rss(subreddit: str, sort: str, niche: str, limit: int) -> List[VideoCandidate]:
    """Fallback parser using Reddit's public Atom/RSS feed when .json returns 403."""
    url = f"https://www.reddit.com/r/{subreddit}/{sort}/.rss?limit={limit}"
    try:
        resp = requests.get(url, headers=REDDIT_HEADERS, timeout=15)
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
    except Exception as exc:
        print(f"[reddit-rss] Fallback failed on r/{subreddit}/{sort}: {exc}")
        return []

    ns = {"atom": "http://www.w3.org/2005/Atom"}
    results: List[VideoCandidate] = []
    for entry in root.findall("atom:entry", ns)[:limit]:
        eid = (entry.findtext("atom:id", "", ns) or "").split("_")[-1]
        title = entry.findtext("atom:title", "", ns) or "(Untitled)"
        link_el = entry.find("atom:link", ns)
        link = link_el.attrib.get("href", "") if link_el is not None else ""
        content = entry.findtext("atom:content", "", ns) or ""

        # Skip YouTube links and keep posts referencing native video or off-YT video hosts
        lower_c = content.lower()
        if "youtube.com" in lower_c or "youtu.be" in lower_c:
            continue
        if not any(d in lower_c for d in ("v.redd.it", "tiktok.com", "instagram.com", "streamable.com", "video")):
            continue

        results.append(
            VideoCandidate(
                video_id=f"reddit_{eid or abs(hash(link))}",
                platform="reddit",
                niche=niche,
                source_name=f"r/{subreddit}",
                title=re.sub(r"\s+", " ", title).strip(),
                url=link,
                media_url=link,
                duration_sec=None,
                views_or_upvotes=250,  # RSS omits live score; assigned baseline hot-feed weight
                comments=25,
                upvote_ratio=0.90,
                age_hours=6.0,
            )
        )
    return results


def fetch_reddit_subreddit(
    subreddit: str,
    niche: str,
    limit: int = 20,
    max_age_hours: float = 168.0,
) -> List[VideoCandidate]:
    """Fetch video posts from Reddit (tries old.reddit.com JSON, then public RSS fallback)."""
    candidates: List[VideoCandidate] = []
    seen_local = set()
    now = time.time()

    for sort in ("hot", "rising"):
        url = f"https://old.reddit.com/r/{subreddit}/{sort}.json?limit={limit}"
        try:
            resp = requests.get(url, headers=REDDIT_HEADERS, timeout=15)
            if resp.status_code in (403, 429):
                print(f"[reddit] {resp.status_code} on r/{subreddit}/{sort} JSON; trying RSS fallback...")
                rss_items = _fetch_reddit_rss(subreddit, sort, niche, limit)
                for item in rss_items:
                    if item.video_id not in seen_local:
                        seen_local.add(item.video_id)
                        candidates.append(item)
                time.sleep(1.0)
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
            if "youtube.com" in domain or "youtu.be" in domain or "youtube.com" in post_url or "youtu.be" in post_url:
                continue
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
        time.sleep(1.0)

    return candidates


def fetch_ytdlp_source(
    source_cfg: Dict,
    niche: str,
    max_items: int = 6,
    max_age_hours: float = 168.0,
    cookies_path: Optional[str] = None,
) -> List[VideoCandidate]:
    """Fetch recent public videos from TikTok, Instagram, or Facebook via yt-dlp (excludes YouTube)."""
    try:
        import yt_dlp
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
            age_hours = 48.0

        webpage_url = str(e.get("webpage_url") or e.get("url") or url)
        candidates.append(
            VideoCandidate(
                video_id=f"{platform}_{vid_id}",
                platform=platform,
                niche=niche,
                source_name=handle,
                title=e.get("title") or f"{handle} clip",
                url=webpage_url,
                media_url=webpage_url,
                duration_sec=float(e["duration"]) if e.get("duration") else None,
                views_or_upvotes=int(e.get("view_count") or e.get("like_count") or 0),
                comments=int(e.get("comment_count") or 0),
                age_hours=round(age_hours, 2),
                creator_median=creator_median,
            )
        )
    return candidates
