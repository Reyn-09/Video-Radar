"""100% free off-YouTube fetchers: Reddit (OAuth / JSON / PullPush fallback), Instagram Web API, TikTok/FB via yt-dlp."""
from __future__ import annotations

import http.cookiejar
import os
import statistics
import time
from typing import Dict, List, Optional

import requests

from scoring import VideoCandidate

REDDIT_HEADERS = {
    "User-Agent": "python:viral-shorts-radar:v3.0 (by /u/viral_radar_script)",
    "Accept": "application/json",
}

VIDEO_DOMAINS = (
    "v.redd.it",
    "tiktok.com",
    "instagram.com",
    "facebook.com",
    "fb.watch",
    "streamable.com",
)

_REDDIT_OAUTH_TOKEN: Optional[str] = None


def _get_reddit_oauth_token() -> Optional[str]:
    """Optional 100% free Reddit OAuth token if REDDIT_CLIENT_ID & REDDIT_CLIENT_SECRET are set."""
    global _REDDIT_OAUTH_TOKEN
    if _REDDIT_OAUTH_TOKEN is not None:
        return _REDDIT_OAUTH_TOKEN or None

    cid = os.getenv("REDDIT_CLIENT_ID", "").strip()
    csec = os.getenv("REDDIT_CLIENT_SECRET", "").strip()
    if not cid or not csec:
        _REDDIT_OAUTH_TOKEN = ""
        return None
    try:
        resp = requests.post(
            "https://www.reddit.com/api/v1/access_token",
            auth=(cid, csec),
            data={"grant_type": "client_credentials"},
            headers={"User-Agent": REDDIT_HEADERS["User-Agent"]},
            timeout=15,
        )
        resp.raise_for_status()
        _REDDIT_OAUTH_TOKEN = resp.json().get("access_token", "")
        print("[reddit] Authenticated via free Reddit OAuth.")
    except Exception as exc:
        print(f"[reddit] OAuth failed ({exc}); falling back to public mirrors.")
        _REDDIT_OAUTH_TOKEN = ""
    return _REDDIT_OAUTH_TOKEN or None


def _fetch_reddit_pullpush(
    subreddit: str,
    niche: str,
    limit: int = 20,
    max_age_hours: float = 336.0,
) -> List[VideoCandidate]:
    """Zero-key public PullPush Reddit mirror (works from GitHub Actions IPs when Reddit returns 403)."""
    now = time.time()
    after_ts = int(now - max_age_hours * 3600)
    url = "https://api.pullpush.io/reddit/search/submission/"
    params = {
        "subreddit": subreddit,
        "after": after_ts,
        "sort": "desc",
        "sort_type": "score",
        "size": limit,
    }
    try:
        resp = requests.get(url, params=params, headers=REDDIT_HEADERS, timeout=20)
        resp.raise_for_status()
        items = resp.json().get("data", [])
    except Exception as exc:
        print(f"[pullpush] Failed on r/{subreddit}: {exc}")
        return []

    results: List[VideoCandidate] = []
    for d in items:
        post_id = d.get("id")
        if not post_id:
            continue
        is_vid = bool(d.get("is_video"))
        domain = (d.get("domain") or "").lower()
        post_url = str(d.get("url") or "")
        if "youtube.com" in domain or "youtu.be" in domain or "youtube.com" in post_url or "youtu.be" in post_url:
            continue
        if not is_vid and not any(vd in domain for vd in VIDEO_DOMAINS):
            continue

        created = float(d.get("created_utc") or now)
        age_hours = max(0.5, (now - created) / 3600.0)
        duration = None
        media_url = post_url
        reddit_video = (d.get("secure_media") or {}).get("reddit_video") or (
            (d.get("media") or {}).get("reddit_video")
        )
        if isinstance(reddit_video, dict):
            duration = reddit_video.get("duration")
            media_url = reddit_video.get("fallback_url") or media_url

        permalink = d.get("permalink") or f"/r/{subreddit}/comments/{post_id}/"
        results.append(
            VideoCandidate(
                video_id=f"reddit_{post_id}",
                platform="reddit",
                niche=niche,
                source_name=f"r/{subreddit}",
                title=d.get("title") or "(Untitled)",
                url=f"https://www.reddit.com{permalink}",
                media_url=media_url,
                duration_sec=float(duration) if duration else None,
                views_or_upvotes=int(d.get("score") or d.get("ups") or 0),
                comments=int(d.get("num_comments") or 0),
                upvote_ratio=float(d.get("upvote_ratio") or 0.88),
                age_hours=round(age_hours, 2),
            )
        )
    print(f"[pullpush] r/{subreddit}: found {len(results)} video posts.")
    return results


def fetch_reddit_subreddit(
    subreddit: str,
    niche: str,
    limit: int = 20,
    max_age_hours: float = 336.0,
) -> List[VideoCandidate]:
    """Fetch video posts from Reddit via OAuth (if set), direct JSON, or PullPush fallback."""
    candidates: List[VideoCandidate] = []
    seen_local = set()
    now = time.time()

    token = _get_reddit_oauth_token()
    base_host = "https://oauth.reddit.com" if token else "https://old.reddit.com"
    headers = dict(REDDIT_HEADERS)
    if token:
        headers["Authorization"] = f"bearer {token}"

    blocked = False
    for sort in ("hot", "rising"):
        url = f"{base_host}/r/{subreddit}/{sort}.json?limit={limit}"
        try:
            resp = requests.get(url, headers=headers, timeout=15)
            if resp.status_code in (403, 429):
                blocked = True
                break
            resp.raise_for_status()
            children = resp.json().get("data", {}).get("children", [])
        except Exception as exc:
            print(f"[reddit] Error fetching r/{subreddit}/{sort}: {exc}")
            blocked = True
            break

        for child in children:
            d = child.get("data", {})
            post_id = d.get("id")
            if not post_id or post_id in seen_local or d.get("stickied"):
                continue

            is_vid = bool(d.get("is_video"))
            domain = (d.get("domain") or "").lower()
            post_url = str(d.get("url_overridden_by_dest") or d.get("url") or "")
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
        time.sleep(0.8)

    if blocked and not candidates:
        print(f"[reddit] Direct JSON blocked on r/{subreddit}; using PullPush mirror...")
        candidates = _fetch_reddit_pullpush(subreddit, niche, limit=limit, max_age_hours=max_age_hours)
        time.sleep(0.6)

    return candidates


def fetch_instagram_profile(
    handle: str,
    niche: str,
    max_items: int = 8,
    max_age_hours: float = 336.0,
    cookies_path: Optional[str] = None,
) -> List[VideoCandidate]:
    """Fetch recent video/Reel posts from a public Instagram profile using web_profile_info API + optional cookies."""
    username = handle.lstrip("@").strip("/")
    session = requests.Session()
    if cookies_path and os.path.exists(cookies_path):
        cj = http.cookiejar.MozillaCookieJar()
        try:
            cj.load(cookies_path, ignore_discard=True, ignore_expires=True)
            session.cookies = cj
        except Exception as exc:
            print(f"[instagram] Could not parse cookies file ({exc}); trying without cookies.")

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        ),
        "x-ig-app-id": "936619743392459",
        "Accept": "*/*",
        "Referer": f"https://www.instagram.com/{username}/",
    }
    url = f"https://www.instagram.com/api/v1/users/web_profile_info/?username={username}"
    try:
        resp = session.get(url, headers=headers, timeout=20)
        if resp.status_code in (401, 403, 429):
            print(f"[instagram] {resp.status_code} on @{username} (session/IP limited).")
            return []
        resp.raise_for_status()
        user_data = resp.json().get("data", {}).get("user") or {}
    except Exception as exc:
        print(f"[instagram] Error fetching @{username}: {exc}")
        return []

    edges = (user_data.get("edge_owner_to_timeline_media") or {}).get("edges") or []
    videos = [e.get("node", {}) for e in edges if e.get("node", {}).get("is_video")][:max_items]
    if not videos:
        print(f"[instagram] @{username}: 0 recent videos found.")
        return []

    now = time.time()
    view_samples = [
        int(n.get("video_view_count") or n.get("video_play_count") or 0)
        for n in videos
        if (n.get("video_view_count") or n.get("video_play_count"))
    ]
    creator_median = statistics.median(view_samples) if len(view_samples) >= 3 else None

    results: List[VideoCandidate] = []
    for n in videos:
        shortcode = n.get("shortcode")
        if not shortcode:
            continue
        ts = float(n.get("taken_at_timestamp") or now)
        age_hours = max(0.5, (now - ts) / 3600.0)
        if age_hours > max_age_hours:
            continue

        cap_edges = (n.get("edge_media_to_caption") or {}).get("edges") or []
        caption = cap_edges[0]["node"]["text"] if cap_edges else f"@{username} reel"
        title = caption.splitlines()[0][:110].strip() or f"@{username} reel"
        views = int(n.get("video_play_count") or n.get("video_view_count") or (n.get("edge_liked_by") or {}).get("count") or 0)
        comments = int((n.get("edge_media_to_comment") or {}).get("count") or 0)
        reel_url = f"https://www.instagram.com/reel/{shortcode}/"

        results.append(
            VideoCandidate(
                video_id=f"instagram_{shortcode}",
                platform="instagram",
                niche=niche,
                source_name=f"IG/{username}",
                title=title,
                url=reel_url,
                media_url=reel_url,
                duration_sec=float(n["video_duration"]) if n.get("video_duration") else None,
                views_or_upvotes=views,
                comments=comments,
                age_hours=round(age_hours, 2),
                creator_median=creator_median,
            )
        )
    print(f"[instagram] @{username}: found {len(results)} recent reels.")
    return results


def fetch_ytdlp_source(
    source_cfg: Dict,
    niche: str,
    max_items: int = 8,
    max_age_hours: float = 336.0,
    cookies_path: Optional[str] = None,
) -> List[VideoCandidate]:
    """Dispatch Instagram to web API and TikTok/Facebook to yt-dlp (strictly excludes YouTube)."""
    url = source_cfg["url"]
    platform = source_cfg["platform"].lower()
    if platform == "youtube" or "youtube.com" in url or "youtu.be" in url:
        return []

    handle = source_cfg["handle"]
    if platform == "instagram":
        return fetch_instagram_profile(
            handle=handle,
            niche=niche,
            max_items=max_items,
            max_age_hours=max_age_hours,
            cookies_path=cookies_path,
        )

    try:
        import yt_dlp
    except ImportError:
        print("[yt-dlp] yt-dlp is not installed; skipping non-Reddit sources.")
        return []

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
        print(f"[{platform}] Could not fetch {handle} ({exc}).")
        return []

    if not info:
        return []

    entries = [e for e in (info.get("entries") or []) if isinstance(e, dict)]
    if not entries:
        print(f"[{platform}] {handle}: 0 entries returned.")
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
    print(f"[{platform}] {handle}: found {len(candidates)} recent clips.")
    return candidates
