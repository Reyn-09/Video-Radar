import unittest
from pathlib import Path
import sys, yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scoring import VideoCandidate, score_candidate
from notifiers import format_telegram_chunks


class TestViralScoringV4(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg_path = Path(__file__).resolve().parents[1] / "presets.yaml"
        cls.cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))

    def test_clean_no_text_beats_heavy_text(self):
        clean = VideoCandidate(
            video_id="tt_1", platform="tiktok", niche="marine_authority",
            source_name="TT/#fishing", title="Orca swims right under kayak",
            url="https://www.tiktok.com/@a/video/1", duration_sec=22.0,
            views_or_upvotes=150000, comments=400, age_hours=10.0, ocr_word_count=0,
        )
        heavy = VideoCandidate(
            video_id="tt_2", platform="tiktok", niche="marine_authority",
            source_name="TT/#fishing", title="Orca swims right under kayak",
            url="https://www.tiktok.com/@a/video/2", duration_sec=22.0,
            views_or_upvotes=150000, comments=400, age_hours=10.0, ocr_word_count=14,
        )
        s_clean = score_candidate(clean, self.cfg["presets"]["marine_authority"])
        s_heavy = score_candidate(heavy, self.cfg["presets"]["marine_authority"])
        self.assertGreaterEqual(s_clean.viral_score - s_heavy.viral_score, 25.0)
        self.assertTrue(s_clean.text_status.startswith("CLEAN"))
        self.assertTrue(s_heavy.text_status.startswith("Heavy Text"))

    def test_telegram_chunking(self):
        clips = [
            score_candidate(
                VideoCandidate(
                    video_id=f"r_{i}", platform="reddit", niche="street_comedy",
                    source_name="r/Unexpected", title=f"Funny magic prank {i}",
                    url=f"https://www.reddit.com/r/Unexpected/comments/{i}/",
                    duration_sec=18.0, views_or_upvotes=1200, comments=100,
                    upvote_ratio=0.92, age_hours=4.0, ocr_word_count=1,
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
