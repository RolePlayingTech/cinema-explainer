# Pipeline Cookbook (Low-Context CLI Reference)

One-page command sequence for taking a documentary / cinema-explainer episode from zero to QC-verified 1080p30 master MP4 without writing throwaway scripts.

## 0. Preflight & Episode Scaffold
```sh
python -m tools.cinema doctor
python -m tools.cinema init-episode episodes/my-film --lang pl --channel "Świadek Dziejów" --title "My Episode Title"
```

## 1. Legal Media Discovery, Acquisition & Pre-Edit Visual Vetting
All commands run cleanly on Windows (auto `--js-runtimes node` for `yt-dlp`) and respect Wikimedia Commons User-Agent / 429 rate limits.
```sh
# Public Domain archival films (Internet Archive / Prelinger)
python -m tools.acquire search-ia "desert arabia oil" --limit 10 --out episodes/my-film/work/ia_hits.json
python -m tools.acquire fetch-ia DesertVe1958 --out-dir episodes/my-film/assets/visuals/archival_video --max-mb 300

# Public Domain / CC0 / CC-BY archival stills & videos (Wikimedia Commons)
python -m tools.acquire search-commons "Lawrence Arabia camel" --type image --limit 10
python -m tools.acquire fetch-commons "File:Lcamel.jpg" --out episodes/my-film/assets/visuals/archival_stills/still_01.jpg --to-jpg

# Creative Commons Attribution (CC-BY) HD stock video (verified license field)
python -m tools.acquire search-yt-cc "Wadi Rum desert 4k drone" --limit 8 --out episodes/my-film/work/yt_cc.json
python -m tools.acquire fetch-yt VIDEO_ID --out episodes/my-film/assets/visuals/stock_video/desert_01.mp4 --require-cc --no-audio

# Official trailer for muted fair-use / quotation analysis (explicitly review rights!)
python -m tools.acquire fetch-yt TRAILER_ID --out episodes/my-film/assets/visuals/trailers/trailer_01.mp4 --no-audio

# Generate compact contact sheets and inspect with read_file BEFORE selecting timecodes
python -m tools.acquire sheet episodes/my-film/assets/visuals/trailers/*.mp4 --out episodes/my-film/work/sheets/trailers
python -m tools.acquire sheet episodes/my-film/assets/visuals/archival_stills --mode stills --out episodes/my-film/work/sheets
```

## 2. Original Animated Maps & Infographics (1080p30)
```sh
# Render Natural Earth 50m PD maps, comparison tables (crisp Unicode arrows), and cycle diagrams + preview JPGs
python -m tools.graphics episodes/my-film/scripts/maps_spec.json \
  --out-dir episodes/my-film/assets/visuals/maps_gfx \
  --preview-dir episodes/my-film/work/sheets/maps_check
```

## 3. Script Chunking, ElevenLabs MCP Audio & Whisper Alignment
```sh
# Split markdown script into <2300-char chunks + run anti-AI-slop & eleven_v4 tag audit
python -m tools.audio_pipeline chunk-script episodes/my-film/scripts/02_script_final.md \
  --out episodes/my-film/scripts/vo_chunks.json --lang pl

# -> Run ElevenLabs MCP flow (estimate_only: true -> user approval -> creative_run_flow_nodes with generations_count: 1)
# -> Once creative_get_flow_run_status reports all_completed: true, download & probe all MP3s in one shot:
python -m tools.audio_pipeline download-mcp path/to/flow_status.json episodes/my-film/work/elevenlabs_runs.json \
  --out-probe episodes/my-film/work/audio_probe.json

# Verify VO completeness with faster-whisper, build vo_master.wav + word alignment JSON + clean spelling SRT
python -m tools.audio_pipeline align episodes/my-film/scripts/vo_chunks.json \
  --vo-dir episodes/my-film/assets/audio/vo \
  --out-wav episodes/my-film/work/vo_master.wav \
  --out-json episodes/my-film/work/vo_alignment.json \
  --out-srt episodes/my-film/subtitles/episode.srt --lang pl --whisper-model small
```

## 4. Timeline Validation, Anchor Sync Check & Audio Master Mix
```sh
# Validate zero repeats, ffprobe bounds, no adjacent source repeats, >=75% moving video+maps
python -m tools.timeline validate episodes/my-film/scripts/shotlist.json --vo episodes/my-film/scripts/vo_chunks.json

# Check visual anchors against spoken Whisper timestamps BEFORE rendering
python -m tools.timeline check-sync episodes/my-film/scripts/shotlist.json episodes/my-film/work/vo_alignment.json \
  --anchors episodes/my-film/scripts/sync_anchors.json

# Mix VO + non-looping music + voice-driven ducking + cue SFX -> 2-pass -14 LUFS + 4x oversampled AAC limiter (<= -1.0 dBTP)
python -m tools.audio_pipeline mix episodes/my-film/work/vo_master.wav \
  --plan episodes/my-film/scripts/mix_plan.json \
  --out episodes/my-film/work/audio_master.m4a
```

## 5. Zero-Drift 1080p30 Render & Targeted QC Fixes
```sh
# Render all shots (resumes automatically if interrupted; checks free disk space upfront)
python -m tools.render episodes/my-film/scripts/shotlist.json \
  --audio episodes/my-film/work/audio_master.m4a \
  --config episodes/my-film/episode_config.json \
  --work-dir episodes/my-film/work \
  --out episodes/my-film/out/episode.mp4

# If visual QC flags specific shots, edit shotlist.json and re-render ONLY those shots + fast 3s remux:
python -m tools.render episodes/my-film/scripts/shotlist.json \
  --audio episodes/my-film/work/audio_master.m4a \
  --config episodes/my-film/episode_config.json \
  --work-dir episodes/my-film/work \
  --out episodes/my-film/out/episode.mp4 \
  --shots shot_027 shot_052 shot_128
```

## 6. Full Technical + Visual QC & YouTube Delivery Export
```sh
python -m tools.qc probe episodes/my-film/out/episode.mp4
python -m tools.qc loudness episodes/my-film/out/episode.mp4
python -m tools.qc scan episodes/my-film/out/episode.mp4 --out-log episodes/my-film/work/qc/scan.json
python -m tools.qc sheets episodes/my-film/out/episode.mp4 episodes/my-film/scripts/shotlist.json \
  --srt episodes/my-film/subtitles/episode.srt --out-dir episodes/my-film/work/qc

# Export timecode table, YouTube CC-BY attribution block & exact MM:SS YouTube SEO chapters
python -m tools.timeline export-docs episodes/my-film/scripts/shotlist.json \
  --inventory episodes/my-film/scripts/media_inventory.csv \
  --out-md episodes/my-film/scripts/04_timecodes_and_credits.md \
  --out-chapters episodes/my-film/scripts/youtube_chapters.txt
```
