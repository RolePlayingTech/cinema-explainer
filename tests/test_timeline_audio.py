import json
import tempfile
import unittest
from pathlib import Path

from tools import audio_pipeline, timeline


class TimelineAndAudioPipelineTests(unittest.TestCase):
    def test_chunk_script_and_slop_detection(self):
        md = """# Title
## Script

### Chunk 0: Opening
[dramatically] Pustynny lud walczy o wolność. [pause] To prawdziwa historia.

### Chunk 1: Bad section
Wyobraź sobie, że <break time="1s"/> ale to nie wszystko!
"""
        chunks, warnings = audio_pipeline.parse_script_chunks(md, lang="pl")
        self.assertEqual(len(chunks), 2)
        self.assertNotIn("[dramatically]", chunks[0]["clean_text"])
        self.assertIn("[dramatically]", chunks[0]["v4_prompt"])
        self.assertTrue(any("SSML" in w for w in warnings))
        self.assertTrue(any("wyobraź sobie" in w for w in warnings))
        self.assertTrue(any("ale to nie wszystko" in w for w in warnings))

    def test_align_clean_words_preserves_spelling(self):
        clean = "Imam Szamil walczył pod Achulgo i Gunibem."
        whisper = [
            {"word": "Imam", "start": 0.1, "end": 0.4},
            {"word": "Samil", "start": 0.45, "end": 0.9},
            {"word": "walczył", "start": 0.95, "end": 1.4},
            {"word": "pod", "start": 1.45, "end": 1.65},
            {"word": "Ahulgo", "start": 1.7, "end": 2.2},
            {"word": "i", "start": 2.25, "end": 2.35},
            {"word": "Gunib", "start": 2.4, "end": 3.0},
        ]
        aligned = audio_pipeline.align_clean_words_to_whisper(clean, whisper, 3.2)
        self.assertEqual([w["word"] for w in aligned], clean.split())
        self.assertLessEqual(aligned[0]["start"], 0.2)
        self.assertGreaterEqual(aligned[-1]["end"], 2.8)
        for a, b in zip(aligned[:-1], aligned[1:]):
            self.assertLessEqual(a["start"], b["start"])

    def test_validate_shotlist_catches_repeats_and_ratio(self):
        good_shots = [
            {"chunk_id": "c0", "kind": "stock_video", "file": "a.mp4", "start_s": 0.0, "end_s": 6.0, "shot_dur": 6.0},
            {"chunk_id": "c0", "kind": "archival_still", "file": "s1.jpg", "start_s": 0.0, "shot_dur": 2.0},
            {"chunk_id": "c0", "kind": "stock_video", "file": "b.mp4", "start_s": 10.0, "end_s": 16.0, "shot_dur": 6.0},
        ]
        res = timeline.validate_shotlist(good_shots, expected_chunks={"c0"}, min_shots=3, min_video_ratio=0.75, probe_files=False)
        self.assertTrue(res["valid"], res["errors"])

        bad_shots = [
            {"chunk_id": "c0", "kind": "stock_video", "file": "a.mp4", "start_s": 0.0, "end_s": 5.0, "shot_dur": 5.0},
            {"chunk_id": "c0", "kind": "stock_video", "file": "a.mp4", "start_s": 4.8, "end_s": 9.8, "shot_dur": 5.0},
            {"chunk_id": "c0", "kind": "archival_still", "file": "s1.jpg", "start_s": 0.0, "shot_dur": 6.0},
            {"chunk_id": "c0", "kind": "archival_still", "file": "s1.jpg", "start_s": 0.0, "shot_dur": 6.0},
        ]
        res_bad = timeline.validate_shotlist(bad_shots, expected_chunks={"c0"}, min_shots=3, min_video_ratio=0.75, probe_files=False)
        self.assertFalse(res_bad["valid"])
        joined = "\n".join(res_bad["errors"])
        self.assertIn("adjacent shot", joined)
        self.assertIn("overlaps/repeats", joined)
        self.assertIn("archival still repeated", joined)
        self.assertIn("Moving video/animation ratio", joined)

    def test_export_docs_generates_cc_and_chapters(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            inv = t / "inv.csv"
            inv.write_text(
                "asset_id,category,name,platform,url,license,attribution,duration_s,file,clean_ranges,act,legal_note\n"
                "s1,stock_video,Desert Drone,YouTube,https://youtu.be/abc,CC BY 4.0,Author A (https://youtu.be/abc),60,v1.mp4,0-30,Act I,ok\n",
                encoding="utf-8-sig",
            )
            shots = [
                {"shot_id": "shot_001", "kind": "stock_video", "file": "v1.mp4", "start_s": 0, "end_s": 10, "shot_dur": 10, "timeline_start_s": 0, "timeline_end_s": 10, "act_banner": "TITLE_CARD", "narration_cue": "Intro"},
                {"shot_id": "shot_002", "kind": "stock_video", "file": "v2.mp4", "start_s": 0, "end_s": 15, "shot_dur": 15, "timeline_start_s": 10, "timeline_end_s": 25, "act_banner": "Act I — Desert", "narration_cue": "Start"},
            ]
            out_md = t / "credits.md"
            out_ch = t / "chapters.txt"
            info = timeline.export_docs(shots, inv, out_md, out_ch)
            self.assertEqual(info["cc_attributions"], 1)
            self.assertEqual(info["chapters"], 2)
            self.assertIn("00:00 Intro", out_ch.read_text(encoding="utf-8"))
            self.assertIn("00:10 Act I — Desert", out_ch.read_text(encoding="utf-8"))
            self.assertIn("Author A", out_md.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
