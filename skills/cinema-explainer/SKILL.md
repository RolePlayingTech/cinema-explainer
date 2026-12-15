---
name: cinema-explainer
description: Research and produce original cinema video essays, new movie premiere coverage, historical background documentaries, trailer breakdowns, adaptations and film history. Use for topic discovery, source verification, scripts, legal media acquisition, ElevenLabs MCP audio, Whisper alignment, 1080p30 rendering, visual/technical QC and YouTube SEO handoff.
compatibility: Python 3.10+, FFmpeg/ffprobe, optional Pillow/NumPy/faster-whisper/yt-dlp, ElevenLabs MCP or API credentials. Run tools from repository root.
---
# Cinema Explainer

Use this skill to take an episode from concept to a QC-verified 1080p30 YouTube master while minimizing context burn. Follow `AGENTS.md`, `docs/pipeline-cookbook.md`, `docs/production.md`, and `references/sources.md`.

## Low-Context End-to-End Workflow
1. **Preflight & scaffold:** Run `python -m tools.cinema doctor` and `python -m tools.cinema init-episode episodes/<slug> --lang <lang> --channel "<name>" --title "<title>"`. Establish audience, duration, spoiler policy, and budget.
2. **Research & evidence ledger (`scripts/01_research_and_sources.md`):** Use primary sources and independent corroboration. Explicitly separate documented creator inspirations from structural analogies. Record dates, URLs, and verified citations.
3. **Narration script (`scripts/02_script_final.md`):** Write for the ear (varied sentence length, concrete stories, causal transitions, zero AI-slop clichés, self-contained even for viewers unfamiliar with the film). Run 6-pass QA (facts, dramaturgy, anti-AI-slop, listenability, pacing, first-minute hook test) and validate with `python -m tools.audio_pipeline chunk-script`.
4. **Legal visual library & pre-vetting (`tools.acquire` + `tools.graphics`):**
   - Gather Public Domain films (`search-ia` / `fetch-ia`), Wikimedia Commons PD/CC0/CC stills & videos (`search-commons` / `fetch-commons`), verified HD YouTube CC-BY b-roll (`search-yt-cc` / `fetch-yt --require-cc`), and short muted official trailer quotes (`fetch-yt --no-audio` only with documented quotation/fair-use rationale).
   - Render custom 1080p30 animated maps (Natural Earth 50m PD), comparison tables, and cycle diagrams with `python -m tools.graphics`.
   - **Always generate contact sheets** (`python -m tools.acquire sheet`) and inspect them visually before picking timecodes—reject watermarks, modern distractions, logos, or trailer title cards upfront.
5. **ElevenLabs MCP audio (mandatory cost gate):**
   - Check `account_get_usage` and run `estimate_only: true` on all VO (`eleven_v4`), music (`eleven_music_v2_5`, instrumental), and SFX (`eleven_text_to_sound_v3`) nodes with **`generations_count: 1`**.
   - Get explicit user approval on credit spend before running `creative_run_flow_nodes(..., generations_count=1, estimate_only=false)`. Never retry paid runs automatically.
   - Download & verify all files in one command via `python -m tools.audio_pipeline download-mcp`.
6. **Whisper alignment, SRT & locked timeline (`tools.audio_pipeline align` + `tools.timeline`):**
   - Run `audio_pipeline align` (`faster-whisper` across ALL chunks—never rely on partial provider word metadata) to verify spoken completeness, assemble `vo_master.wav`, and emit properly spelled `.srt` subtitles.
   - Build `scripts/shotlist.json` anchored to spoken cues, verify 0 repeats / valid bounds / `>=75%` moving video with `tools.timeline validate`, and check phrase-to-shot offsets with `tools.timeline check-sync`.
7. **Audio master mix (`tools.audio_pipeline mix`):**
   - Lay out unique music segments (0 looping; use short 15–20s intentional analytical/archival quiet breaths if VO exceeds total music duration!) with voice-driven ducking and cue-synced SFX.
   - `audio_pipeline mix` automatically applies 2-pass EBU R128 `loudnorm` (`-14 LUFS`) + 4× oversampled true-peak ceiling before AAC (`<= -1.0 dBTP`) and outputs compact `.m4a` to save disk space.
8. **Zero-drift 1080p30 render (`tools.render`):**
   - Render exact-frame-count clips (`--resume` enabled by default, protective 4:3 blurred pillarbox, top-biased portrait Ken Burns, crisp UTF-8 captions/banners/title card) and fast lossless mux into `out/<slug>.mp4`.
9. **Rigorous QC & targeted fixes (`tools.qc`):**
   - Run `qc probe`, `qc loudness` (`-14 ± 1 LUFS`, `<= -1.0 dBTP`), `qc scan` (`blackdetect`/`freezedetect`/`silencedetect`), and `qc sheets` (midpoint frame of EVERY shot overlaid with live SRT text).
   - Inspect EVERY QC sheet visually. Fix any spotted defect in `shotlist.json` and re-render only affected shots (`python -m tools.render ... --shots shot_XXX`), then re-verify `probe`, `loudness`, and refreshed QC sheets.
10. **YouTube SEO & delivery handoff (`tools.timeline export-docs`):**
    - Export the complete timecode/license ledger, ready-to-paste CC-BY attribution block, exact `MM:SS` YouTube SEO chapters, and QC report. Do not publish externally without human review and approval.

## Deliverables
Research ledger (`01_research_and_sources.md`), audited script (`02_script_final.md`), rights/timecode ledger (`media_inventory.csv`, `04_media_inventory_and_licenses.md`), locked `shotlist.json`, `.srt` subtitles, 1080p30 master `.mp4`, YouTube SEO description & chapters, and `05_qc_report.md`. Keep heavy media and `.env` out of Git.
