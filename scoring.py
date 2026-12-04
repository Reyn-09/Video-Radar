"""Viral Arbitrage Scoring Engine (0-100) calibrated to Shorts retention metrics."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional


@dataclass
class VideoCandidate:
    video_id: str
    platform: str          # reddit | tiktok | instagram | facebook | youtube
    niche: str
    source_name: str       # r/subreddit or @handle
    title: str
    url: str
    media_url: str = ""
    duration_sec: Optional[float] = None
    views_or_upvotes: int = 0
    comments: int = 0
    upvote_ratio: Optional[float] = None
    age_hours: float = 24.0
    creator_median: Optional[float] = None

    # Populated by scoring
    viral_score: float = 0.0
    velocity_per_hr: float = 0.0
    outlier_multiplier: Optional[float] = None
    matched_triggers: Optional[List[str]] = None
    recommended_format: str = ""
    hook_starter: str = ""

    def to_dict(self) -> Dict:
        return asdict(self)


def _velocity_score(item: VideoCandidate) -> tuple[float, float, Optional[float]]:
    """Compute 0-40 velocity score normalized by platform."""
    age = max(item.age_hours, 1.0)
    vel = item.views_or_upvotes / age
    outlier_mult: Optional[float] = None

    if item.platform == "reddit":
        # Reddit upvotes/hr: 20/hr ~ solid, 150/hr ~ viral, 500+/hr ~ mega
        pts = min(40.0, (math.log10(vel + 1.0) / math.log10(600.0)) * 40.0)
    else:
        # Views/hr on TikTok, IG, FB, YT: 1K/hr ~ solid, 25K/hr ~ viral, 100K+/hr ~ mega
        pts = min(34.0, (math.log10(vel + 1.0) / math.log10(120_000.0)) * 34.0)
        if item.creator_median and item.creator_median > 0:
            outlier_mult = round(item.views_or_upvotes / item.creator_median, 2)
            if outlier_mult >= 2.0:
                pts = min(40.0, pts + min(6.0, (outlier_mult - 1.0) * 2.0))
    return round(pts, 1), round(vel, 1), outlier_mult


def _engagement_score(item: VideoCandidate) -> float:
    """Compute 0-25 debate & engagement density score."""
    base = max(item.views_or_upvotes, 1)
    comment_rate = item.comments / base

    if item.platform == "reddit":
        # Comment-to-upvote ratio around 0.05-0.15 signals strong debate/reaction
        comment_pts = min(15.0, (comment_rate / 0.12) * 15.0)
        ratio = item.upvote_ratio if item.upvote_ratio is not None else 0.85
        ratio_pts = max(0.0, min(10.0, ((ratio - 0.70) / 0.28) * 10.0))
        return round(comment_pts + ratio_pts, 1)

    # Video platforms: comment-to-view ratio of 0.002+ (0.2%) is high engagement
    comment_pts = min(20.0, (comment_rate / 0.0025) * 20.0)
    # Volume bonus for proven social proof (>50K views)
    proof_pts = 5.0 if item.views_or_upvotes >= 50_000 else (2.5 if item.views_or_upvotes >= 10_000 else 0.0)
    return round(min(25.0, comment_pts + proof_pts), 1)


def _duration_score(duration_sec: Optional[float], target_range: List[int]) -> float:
    """Compute 0-20 duration sweet-spot fit score."""
    if duration_sec is None or duration_sec <= 0:
        return 10.0  # Unknown duration gets neutral midpoint
    lo, hi = target_range[0], target_range[1]
    if lo <= duration_sec <= hi:
        return 20.0
    if duration_sec < lo:
        gap = lo - duration_sec
        return round(max(4.0, 20.0 - gap * 1.5), 1)
    gap = duration_sec - hi
    return round(max(2.0, 20.0 - gap * 0.25), 1)


def _trigger_score(title: str, triggers: List[str]) -> tuple[float, List[str]]:
    """Compute 0-15 conflict/curiosity trigger score."""
    lower = title.lower()
    matched = [t for t in triggers if re.search(rf"\b{re.escape(t.lower())}", lower)]
    pts = min(15.0, len(matched) * 5.0)
    return pts, matched


def _build_hook_starter(item: VideoCandidate) -> str:
    clean_title = re.sub(r"\s+", " ", item.title).strip()
    short = clean_title[:72].rstrip(" .!?")
    if item.niche == "system_hack":
        return f"The UNTOLD Story Behind: {short}..."
    if item.niche == "marine_authority":
        return f"Nobody Expected This Moment: {short}..."
    if item.niche == "motovlogs":
        return f"Instant Regret Caught On Camera: {short}.."
    return f"Wait Until The End: {short}..."


def score_candidate(item: VideoCandidate, preset_cfg: Dict) -> VideoCandidate:
    """Populate viral_score (0-100) and strategic metadata on a VideoCandidate."""
    vel_pts, vel_hr, outlier_mult = _velocity_score(item)
    eng_pts = _engagement_score(item)
    dur_pts = _duration_score(item.duration_sec, preset_cfg.get("target_duration_sec", [15, 45]))
    trig_pts, matched = _trigger_score(item.title, preset_cfg.get("triggers", []))

    item.viral_score = round(min(100.0, vel_pts + eng_pts + dur_pts + trig_pts), 1)
    item.velocity_per_hr = vel_hr
    item.outlier_multiplier = outlier_mult
    item.matched_triggers = matched
    item.recommended_format = preset_cfg.get("recommended_format", "25s Voiceover-Hook Clip")
    item.hook_starter = _build_hook_starter(item)
    return item
