"""v4 Off-YouTube Discovery Fetchers: TikTok Tag/Explore, Instagram Explore & Tag Reels, Reddit PullPush."""
from __future__ import annotations

import http.cookiejar
import os
import random
import statistics
import time
from typing import Dict, List, Optional

import requests

from scoring import VideoCandidate

REDDIT_HEADERS = {
    "User-Agent": "python:viral-shorts-radar:v4.0 (by /u/viral_radar_script)",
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


def _ig_session(cookies_path: Optional[str]) -> requests.Session:
    session = requests.Session()
    if cookies_path and os.path.exists(cookies_path):
        cj = http.cookiejar.MozillaCookieJar()
        try:
            cj.load(cookies_path, ignore_discard=True, ignore_expires=True)
            session.cookies = cj
        except Exception as exc:
            print(f"[instagram] Could not load cookies ({exc}).")
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        ),
        "x-ig-app-id": "936619743392459",
        "Accept": "*/*",
        "Referer": "https://www.instagram.com/explore/",
    })
    return session


def fetch_instagram_explore(
    max_items: int = 15,
    max_age_hours: float = 336.0,
    cookies_path: Optional[str] = None,
) -> List[VideoCandidate]:
    """Scan Instagram's Explore feed (discover/topical_explore) for random trending Reels."""
    session = _ig_session(cookies_path)
    url = "https://www.instagram.com/api/v1/discover/topical_explore/?is_prefetch=false&omit_cover_media=false"
    try:
        resp = session.get(url, timeout=20)
        if resp.status_code in (401, 403, 429):
            print(f"[ig-explore] {resp.status_code} (login/cookies required for Explore).")
            return []
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        print(f"[ig-explore] Error: {exc}")
        return []

    now = time.time()
    results: List[VideoCandidate] = []
    seen = set()

    for section in data.get("sectional_items", []):
        lc = section.get("layout_content") or {}
        medias = list(lc.get("medias") or [])
        for fill in (lc.get("fill_items") or []):
            medias.append(fill)
        one_by_two = lc.get("one_by_two_item") or {}
        if "clips" in one_by_two:
            for item in (one_by_two["clips"].get("items") or []):
                medias.append(item)

        for wrapper in medias:
            m = wrapper.get("media") if isinstance(wrapper, dict) else None
            if not isinstance(m, dict):
                continue
            if m.get("media_type") != 2:  # 2 = Video / Reel
                continue
            code = m.get("code")
            if not code or code in seen:
                continue
            ts = float(m.get("taken_at") or now)
            age_hours = max(0.5, (now - ts) / 3600.0)
            if age_hours > max_age_hours:
                continue

            seen.add(code)
            caption = ((m.get("caption") or {}).get("text") or "").strip()
            title = caption.splitlines()[0][:110] if caption else f"Explore Reel ({code})"
            user = (m.get("user") or {}).get("username") or "explore"
            views = int(m.get("play_count") or m.get("view_count") or m.get("like_count") or 0)
            comments = int(m.get("comment_count") or 0)
            dur = float(m["video_duration"]) if m.get("video_duration") else None
            thumbs = ((m.get("image_versions2") or {}).get("candidates") or [])
            thumb_url = thumbs[0].get("url", "") if thumbs else ""

            results.append(
                VideoCandidate(
                    video_id=f"ig_{code}",
                    platform="instagram",
                    niche="explore",
                    source_name=f"IG/Explore (@{user})",
                    title=title,
                    url=f"https://www.instagram.com/reel/{code}/",
                    media_url=f"https://www.instagram.com/reel/{code}/",
                    thumbnail_url=thumb_url,
                    duration_sec=dur,
                    views_or_upvotes=views,
                    comments=comments,
                    age_hours=round(age_hours, 2),
                )
            )
            if len(results) >= max_items:
                break
        if len(results) >= max_items:
            break

    print(f"[ig-explore] Found {len(results)} random Explore reels.")
    return results


def fetch_instagram_tag(
    tag: str,
    niche: str,
    max_items: int = 8,
    max_age_hours: float = 336.0,
    cookies_path: Optional[str] = None,
) -> List[VideoCandidate]:
    """Scan random Instagram hashtag discovery feed for trending Reels."""
    clean_tag = tag.lstrip("#").strip()
    session = _ig_session(cookies_path)
    url = f"https://www.instagram.com/api/v1/tags/web_info/?tag_name={clean_tag}"
    try:
        resp = session.get(url, timeout=20)
        if resp.status_code in (401, 403, 429):
            print(f"[ig-tag] {resp.status_code} on #{clean_tag}.")
            return []
        resp.raise_for_status()
        sections = (resp.json().get("data") or {}).get("top", {}).get("sections") or []
    except Exception as exc:
        print(f"[ig-tag] Error on #{clean_tag}: {exc}")
        return []

    now = time.time()
    results: List[VideoCandidate] = []
    for sec in sections:
        for wrapper in ((sec.get("layout_content") or {}).get("medias") or []):
            m = wrapper.get("media") if isinstance(wrapper, dict) else None
            if not isinstance(m, dict) or m.get("media_type") != 2:
                continue
            code = m.get("code")
            if not code:
                continue
            ts = float(m.get("taken_at") or now)
            age_hours = max(0.5, (now - ts) / 3600.0)
            if age_hours > max_age_hours:
                continue
            caption = ((m.get("caption") or {}).get("text") or "").strip()
            title = caption.splitlines()[0][:110] if caption else f"#{clean_tag} reel"
            views = int(m.get("play_count") or m.get("view_count") or m.get("like_count") or 0)
            comments = int(m.get("comment_count") or 0)
            dur = float(m["video_duration"]) if m.get("video_duration") else None
            thumbs = ((m.get("image_versions2") or {}).get("candidates") or [])
            thumb_url = thumbs[0].get("url", "") if thumbs else ""

            results.append(
                VideoCandidate(
                    video_id=f"ig_{code}",
                    platform="instagram",
                    niche=niche,
                    source_name=f"IG/#{clean_tag}",
                    title=title,
                    url=f"https://www.instagram.com/reel/{code}/",
                    media_url=f"https://www.instagram.com/reel/{code}/",
                    thumbnail_url=thumb_url,
                    duration_sec=dur,
                    views_or_upvotes=views,
                    comments=comments,
                    age_hours=round(age_hours, 2),
                )
            )
            if len(results) >= max_items:
                break
        if len(results) >= max_items:
            break
    print(f"[ig-tag] #{clean_tag}: found {len(results)} reels.")
    return results


def fetch_tiktok_tag(
    tag: str,
    niche: str,
    max_items: int = 8,
    max_age_hours: float = 336.0,
    cookies_path: Optional[str] = None,
) -> List[VideoCandidate]:
    """Scan TikTok hashtag discovery feed (random creators, not fixed channels) via yt-dlp."""
    try:
        import yt_dlp
    except ImportError:
        return []

    clean_tag = tag.lstrip("#").strip()
    url = f"https://www.tiktok.com/tag/{clean_tag}"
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
        print(f"[tiktok-tag] Could not fetch #{clean_tag}: {exc}")
        return []

    entries = [e for e in ((info or {}).get("entries") or []) if isinstance(e, dict)]
    if not entries:
        print(f"[tiktok-tag] #{clean_tag}: 0 entries returned.")
        return []

    now = time.time()
    view_samples = [int(e.get("view_count") or 0) for e in entries if e.get("view_count")]
    med = statistics.median(view_samples) if len(view_samples) >= 3 else None

    results: List[VideoCandidate] = []
    for e in entries:
        vid_id = e.get("id")
        if not vid_id:
            continue
        ts = e.get("timestamp")
        age_hours = max(0.5, (now - float(ts)) / 3600.0) if ts else 36.0
        if age_hours > max_age_hours:
            continue
        webpage_url = str(e.get("webpage_url") or e.get("url") or url)
        thumbs = e.get("thumbnails") or []
        thumb_url = str(e.get("thumbnail") or (thumbs[-1].get("url", "") if thumbs else ""))
        results.append(
            VideoCandidate(
                video_id=f"tiktok_{vid_id}",
                platform="tiktok",
                niche=niche,
                source_name=f"TT/#{clean_tag}",
                title=e.get("title") or f"TikTok #{clean_tag}",
                url=webpage_url,
                media_url=webpage_url,
                thumbnail_url=thumb_url,
                duration_sec=float(e["duration"]) if e.get("duration") else None,
                views_or_upvotes=int(e.get("view_count") or e.get("like_count") or 0),
                comments=int(e.get("comment_count") or 0),
                age_hours=round(age_hours, 2),
                creator_median=med,
            )
        )
    print(f"[tiktok-tag] #{clean_tag}: found {len(results)} clips.")
    return results


def fetch_reddit_subreddit(
    subreddit: str,
    niche: str,
    limit: int = 18,
    max_age_hours: float = 336.0,
) -> List[VideoCandidate]:
    """Scan random viral Reddit video posts via PullPush public mirror (works on GitHub Actions IPs)."""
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
        print(f"[reddit-pullpush] Failed on r/{subreddit}: {exc}")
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

        thumb = str(d.get("thumbnail") or "")
        if not thumb.startswith("http"):
            thumb = ""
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
                thumbnail_url=thumb,
                duration_sec=float(duration) if duration else None,
                views_or_upvotes=int(d.get("score") or d.get("ups") or 0),
                comments=int(d.get("num_comments") or 0),
                upvote_ratio=float(d.get("upvote_ratio") or 0.88),
                age_hours=round(age_hours, 2),
            )
        )
    print(f"[reddit] r/{subreddit}: found {len(results)} video posts.")
    time.sleep(0.5)
    return results


def sample_tags(tags: List[str], count: int) -> List[str]:
    """Randomly sample tags each run so discovery stays fresh and varied."""
    if len(tags) <= count:
        return list(tags)
    return random.sample(tags, count)
