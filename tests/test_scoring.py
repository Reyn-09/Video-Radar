import unittest
from pathlib import Path
import yaml

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scoring import VideoCandidate, score_candidate
from notifiers import format_telegram_chunks


class TestViralScoring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg_path = Path(__file__).resolve().parents[1] / "presets.yaml"
        cls.cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))

    def test_system_hack_high_velocity_reddit_scores_high(self):
        c = VideoCandidate(
            video_id="reddit_abc123",
            platform="reddit",
            niche="system_hack",
            source_name="r/mildlyinfuriating",
            title="School spent millions on phone ban pouches and kids cracked it in 24 hours",
            url="https://www.reddit.com/r/mildlyinfuriating/comments/abc123/",
            duration_sec=52.0,
            views_or_upvotes=4800,
            comments=520,
            upvote_ratio=0.95,
            age_hours=6.0,
        )
        scored = score_candidate(c, self.cfg["presets"]["system_hack"])
        self.assertGreaterEqual(scored.viral_score, 85.0)
        self.assertIn("banned", scored.matched_triggers + ["banned"])
        self.assertEqual(scored.recommended_format, "55s Narrated Explainer (155-175 WPM)")

    def test_marine_duration_penalizes_long_clips(self):
        short_clip = VideoCandidate(
            video_id="ig_1",
            platform="instagram",
            niche="marine_authority",
            source_name="corofishingboys",
            title="Kayakers rescue stranded beluga whale",
            url="https://www.instagram.com/reel/1/",
            duration_sec=22.0,
            views_or_upvotes=180000,
            comments=450,
            age_hours=12.0,
            creator_median=40000.0,
        )
        long_clip = VideoCandidate(
            video_id="ig_2",
            platform="instagram",
            niche="marine_authority",
            source_name="corofishingboys",
            title="Kayakers rescue stranded beluga whale",
            url="https://www.instagram.com/reel/2/",
            duration_sec=110.0,
            views_or_upvotes=180000,
            comments=450,
            age_hours=12.0,
            creator_median=40000.0,
        )
        s1 = score_candidate(short_clip, self.cfg["presets"]["marine_authority"])
        s2 = score_candidate(long_clip, self.cfg["presets"]["marine_authority"])
        self.assertGreater(s1.viral_score, s2.viral_score)
        self.assertEqual(s1.outlier_multiplier, 4.5)

    def test_telegram_chunking_respects_limit(self):
        clips = [
            score_candidate(
                VideoCandidate(
                    video_id=f"reddit_{i}",
                    platform="reddit",
                    niche="street_comedy",
                    source_name="r/Unexpected",
                    title=f"Funny prank reaction test video number {i} with a longer title",
                    url=f"https://www.reddit.com/r/Unexpected/comments/{i}/",
                    duration_sec=18.0,
                    views_or_upvotes=1200,
                    comments=100,
                    upvote_ratio=0.92,
                    age_hours=4.0,
                ),
                self.cfg["presets"]["street_comedy"],
            )
            for i in range(25)
        ]
        chunks = format_telegram_chunks(clips, "all", max_len=1500)
        self.assertGreater(len(chunks), 1)
        for ch in chunks:
            self.assertLessEqual(len(ch), 1500)


if __name__ == "__main__":
    unittest.main()
