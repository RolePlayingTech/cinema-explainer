import importlib.util
import json
import math
import shutil
import tempfile
import unittest
import wave
from pathlib import Path

from tools import acquire, audio_pipeline, graphics, qc, render, timeline

HAS_MEDIA_STACK = bool(
    shutil.which("ffmpeg")
    and shutil.which("ffprobe")
    and importlib.util.find_spec("PIL")
    and importlib.util.find_spec("numpy")
)


@unittest.skipUnless(HAS_MEDIA_STACK, "Requires ffmpeg, ffprobe, Pillow and NumPy")
class OfflineRenderAndQCSmokeTest(unittest.TestCase):
    def test_end_to_end_offline_pipeline(self):
        import numpy as np
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Generate original animated comparison graphic via tools.graphics (2s)
            gfx_spec = root / "gfx_spec.json"
            gfx_spec.write_text(
                json.dumps(
                    {
                        "graphics": [
                            {
                                "id": "gfx_smoke",
                                "type": "comparison_table",
                                "duration_s": 3.0,
                                "title": "SMOKE TEST GRAPHIC",
                                "subtitle": "Original fixture — no external media",
                                "columns": ["SOURCE", "SCREEN"],
                                "rows": [{"left_title": "Term A", "left_sub": "Origin", "right_title": "Term B", "right_sub": "Adaptation"}],
                                "footer": "Infographic | Smoke Test",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            gfx_dir = root / "gfx"
            prev_dir = root / "previews"
            created_gfx = graphics.render_graphics_spec(gfx_spec, gfx_dir, root / "geo", prev_dir)
            self.assertEqual(len(created_gfx), 1)
            self.assertTrue((prev_dir / "gfx_smoke_preview.jpg").is_file())

            # 2. Generate synthetic portrait archival still (tests portrait blurred-canvas framing)
            still_path = root / "portrait.jpg"
            im = Image.new("RGB", (600, 900), (90, 75, 60))
            d = ImageDraw.Draw(im)
            d.ellipse([200, 120, 400, 320], fill=(220, 190, 150))
            im.save(still_path, quality=90)

            # Contact sheet test
            sheets = acquire.make_video_sheets(created_gfx[0], root / "sheets", step_sec=1.0)
            self.assertTrue(sheets and sheets[0].is_file())

            # 3. Generate synthetic 4.0s test tone WAV & master through audio_pipeline.mix
            sr = 48000
            t = np.linspace(0, 4.0, sr * 4, endpoint=False, dtype=np.float32)
            tone = (0.15 * np.sin(2 * math.pi * 440.0 * t)).astype(np.float32)
            stereo = np.stack([tone, tone], axis=1)
            vo_wav = root / "vo_smoke.wav"
            with wave.open(str(vo_wav), "wb") as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(sr)
                w.writeframes((stereo * 32767.0).astype(np.int16).tobytes())

            audio_m4a = root / "audio_master.m4a"
            audio_pipeline.mix_audio(vo_wav, None, audio_m4a)
            self.assertTrue(audio_m4a.is_file())

            # 4. Build and validate 2-shot shotlist (3.0s graphic + 1.0s portrait still = 75% moving!)
            shots = [
                {
                    "shot_id": "shot_001",
                    "chunk_id": "chunk_00",
                    "kind": "maps_gfx",
                    "file": str(created_gfx[0]),
                    "start_s": 0.0,
                    "end_s": 3.0,
                    "shot_dur": 3.0,
                    "timeline_start_s": 0.0,
                    "timeline_end_s": 3.0,
                    "caption": "",
                    "act_banner": "Act I — Smoke Test",
                    "narration_cue": "Original graphic intro",
                },
                {
                    "shot_id": "shot_002",
                    "chunk_id": "chunk_00",
                    "kind": "archival_still",
                    "file": str(still_path),
                    "start_s": 0.0,
                    "end_s": None,
                    "shot_dur": 1.0,
                    "timeline_start_s": 3.0,
                    "timeline_end_s": 4.0,
                    "caption": "Synthetic portrait fixture (Original)",
                    "act_banner": "",
                    "narration_cue": "Portrait framing test",
                },
            ]
            val = timeline.validate_shotlist(shots, expected_chunks={"chunk_00"}, min_shots=2, min_video_ratio=0.75, probe_files=True)
            self.assertTrue(val["valid"], val["errors"])

            shotlist_path = root / "shotlist.json"
            shotlist_path.write_text(json.dumps(shots, indent=2), encoding="utf-8")
            srt_path = root / "smoke.srt"
            srt_path.write_text("1\n00:00:00,200 --> 00:00:03,800\nSynthetic offline smoke test narration.\n", encoding="utf-8")

            # 5. Render final 1080p30 MP4 and run full QC suite
            out_mp4 = root / "smoke_final.mp4"
            render.render_episode(shotlist_path, audio_m4a, out_mp4, work_dir=root / "work", min_free_gb=0.2)
            self.assertTrue(out_mp4.is_file())

            info = qc.probe_summary(out_mp4)
            self.assertEqual(info["video"]["width"], 1920)
            self.assertEqual(info["video"]["height"], 1080)
            self.assertLessEqual(abs(info["video"]["duration_s"] - info["audio"]["duration_s"]), 0.25)

            loud = qc.measure_loudness(out_mp4)
            self.assertLessEqual(loud["true_peak_dbtp"], -1.0)
            self.assertTrue(-16.0 <= loud["integrated_lufs"] <= -12.5, loud)

            scan = qc.scan_anomalies(out_mp4)
            self.assertEqual(scan["silence_events"], [])

            qc_sheets = qc.build_qc_sheets(out_mp4, shotlist_path, srt_path, root / "qc")
            self.assertEqual(len(qc_sheets), 1)
            self.assertTrue(qc_sheets[0].is_file())


if __name__ == "__main__":
    unittest.main()
