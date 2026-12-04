"""Viral Arbitrage Scoring Engine (0-100) with No-Text Clean-Clip Prioritization."""
from __future__ import annotations

import io
import math
import re
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional

import requests

TEXT_HEAVY_HINTS = (
    "#quote", "#quotes", "#motivation", "#redditstories", "#subtitles",
    "#lyrics", "#facts", "#meme", "#memes", "#povtext", "#storytime",
    "read caption", "read the caption", "swipe", "part 2",
)


@dataclass
class VideoCandidate:
    video_id: str
    platform: str          # reddit | tiktok | instagram | facebook
    niche: str
    source_name: str       # r/sub, #tag, IG/Explore, or @handle
    title: str
    url: str
    media_url: str = ""
    thumbnail_url: str = ""
    duration_sec: Optional[float] = None
    views_or_upvotes: int = 0
    comments: int = 0
    upvote_ratio: Optional[float] = None
    age_hours: float = 24.0
    creator_median: Optional[float] = None

    # Populated by scoring & OCR check
    viral_score: float = 0.0
    velocity_per_hr: float = 0.0
    outlier_multiplier: Optional[float] = None
    matched_triggers: Optional[List[str]] = None
    ocr_word_count: Optional[int] = None
    text_status: str = "Unknown"
    recommended_format: str = ""
    hook_starter: str = ""

    def to_dict(self) -> Dict:
        return asdict(self)


def detect_thumbnail_text_words(thumbnail_url: str) -> Optional[int]:
    """Run fast OCR on the center 80% of a video thumbnail to detect burned-in text."""
    if not thumbnail_url or not thumbnail_url.startswith("http"):
        return None
    try:
        from PIL import Image, ImageOps
        import pytesseract
    except ImportError:
        return None

    try:
        resp = requests.get(
            thumbnail_url,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=10,
        )
        resp.raise_for_status()
        img = Image.open(io.BytesIO(resp.content)).convert("RGB")
        w, h = img.size
        # Crop center 80% vertically to ignore top/bottom platform overlays
        cropped = img.crop((int(w * 0.05), int(h * 0.12), int(w * 0.95), int(h * 0.85)))
        gray = ImageOps.grayscale(cropped)
        raw_text = pytesseract.image_to_string(gray, config="--psm 6")
        words = [tok for tok in re.findall(r"[A-Za-z0-9]{2,}", raw_text)]
        return len(words)
    except Exception:
        return None


def _clean_text_bonus(item: VideoCandidate, run_ocr: bool = False) -> tuple[float, str, Optional[int]]:
    """Reward clips with NO burned-in on-screen text (+15) and penalize text-heavy clips (-15)."""
    lower = item.title.lower()
    has_text_hint = any(h in lower for h in TEXT_HEAVY_HINTS)

    words = item.ocr_word_count
    if words is None and run_ocr and item.thumbnail_url:
        words = detect_thumbnail_text_words(item.thumbnail_url)

    if words is not None:
        if words <= 2 and not has_text_hint:
            return 15.0, f"CLEAN ({words}w)", words
        if words <= 6:
            return 4.0, f"Light Text ({words}w)", words
        return -15.0, f"Heavy Text ({words}w)", words

    if has_text_hint:
        return -10.0, "Likely Text (caption hint)", None
    return 0.0, "Unchecked", None


def _velocity_score(item: VideoCandidate) -> tuple[float, float, Optional[float]]:
    age = max(item.age_hours, 1.0)
    vel = item.views_or_upvotes / age
    outlier_mult: Optional[float] = None

    if item.platform == "reddit":
        pts = min(35.0, (math.log10(vel + 1.0) / math.log10(600.0)) * 35.0)
    else:
        pts = min(30.0, (math.log10(vel + 1.0) / math.log10(120_000.0)) * 30.0)
        if item.creator_median and item.creator_median > 0:
            outlier_mult = round(item.views_or_upvotes / item.creator_median, 2)
            if outlier_mult >= 2.0:
                pts = min(35.0, pts + min(5.0, (outlier_mult - 1.0) * 1.8))
    return round(pts, 1), round(vel, 1), outlier_mult


def _engagement_score(item: VideoCandidate) -> float:
    base = max(item.views_or_upvotes, 1)
    comment_rate = item.comments / base

    if item.platform == "reddit":
        comment_pts = min(12.0, (comment_rate / 0.12) * 12.0)
        ratio = item.upvote_ratio if item.upvote_ratio is not None else 0.85
        ratio_pts = max(0.0, min(8.0, ((ratio - 0.70) / 0.28) * 8.0))
        return round(comment_pts + ratio_pts, 1)

    comment_pts = min(16.0, (comment_rate / 0.0025) * 16.0)
    proof_pts = 4.0 if item.views_or_upvotes >= 50_000 else (2.0 if item.views_or_upvotes >= 10_000 else 0.0)
    return round(min(20.0, comment_pts + proof_pts), 1)


def _duration_score(duration_sec: Optional[float], target_range: List[int]) -> float:
    if duration_sec is None or duration_sec <= 0:
        return 8.0
    lo, hi = target_range[0], target_range[1]
    if lo <= duration_sec <= hi:
        return 18.0
    if duration_sec < lo:
        return round(max(4.0, 18.0 - (lo - duration_sec) * 1.5), 1)
    return round(max(2.0, 18.0 - (duration_sec - hi) * 0.25), 1)


def _trigger_score(title: str, triggers: List[str]) -> tuple[float, List[str]]:
    lower = title.lower()
    matched = [t for t in triggers if re.search(rf"\b{re.escape(t.lower())}", lower)]
    return min(12.0, len(matched) * 4.0), matched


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


def score_candidate(item: VideoCandidate, preset_cfg: Dict, run_ocr: bool = False) -> VideoCandidate:
    """Compute 0-100 viral arbitrage score, prioritizing clean (no-text) clips."""
    vel_pts, vel_hr, outlier_mult = _velocity_score(item)
    eng_pts = _engagement_score(item)
    dur_pts = _duration_score(item.duration_sec, preset_cfg.get("target_duration_sec", [15, 45]))
    trig_pts, matched = _trigger_score(item.title, preset_cfg.get("triggers", []))
    clean_pts, text_status, word_count = _clean_text_bonus(item, run_ocr=run_ocr)

    raw_total = vel_pts + eng_pts + dur_pts + trig_pts + clean_pts
    item.viral_score = round(max(0.0, min(100.0, raw_total)), 1)
    item.velocity_per_hr = vel_hr
    item.outlier_multiplier = outlier_mult
    item.matched_triggers = matched
    item.ocr_word_count = word_count
    item.text_status = text_status
    item.recommended_format = preset_cfg.get("recommended_format", "25s Voiceover-Hook Clip")
    item.hook_starter = _build_hook_starter(item)
    return item
