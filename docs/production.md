# Production and editorial guide

Battle-tested engineering and editorial standards distilled from full-length 1080p30 documentary production.

## Programming strategy
- **Before premiere:** historical inspirations, source material deep-dives, filmmaking/director craft, verified production background, spoiler-free context useful even to viewers who have never seen the franchise.
- **Release week / after premiere:** deeper structural analysis, verified comparisons, cultural and geopolitical context. Never fabricate reviews from synopses; separate documented primary inspirations from structural analogies explicitly in the narration.
- **Narration quality:** Write for spoken listening—varied sentence length, concrete human stories, causal transitions without artificial signposting ("in the next part we will see..."), zero AI-slop clichés. Run `tools.audio_pipeline chunk-script` to catch banned phrases and unsupported `<break>` SSML tags.

## Visual direction & zero-repeat discipline
- **Zero-repeat rule:** Never repeat the same video interval, archival still, or short clip (`<30s`) across the episode; never put the same source file on two adjacent shots; never loop short clips or re-crop/zoom to simulate new footage. Target **`>= 75%` moving video & animated maps/graphics** (`<= 25%` archival stills). Enforce automatically via `python -m tools.timeline validate`.
- **Framing safety (`tools.render`):**
  - **4:3 archival video:** render inside a dark, softly blurred pillarbox (`gblur`) instead of aggressive 16:9 cropping so faces and archival headlines are never sliced off.
  - **Portrait/square archival stills:** render smooth PIL/NumPy Ken Burns inside a subtle accented frame over a dark blurred canvas with top-biased framing (`top_bias=0.35`) so heads and hats are never cut off.
  - **Unicode & Polish/multilingual text:** render captions, chapter banners, and title cards as RGBA PNG overlays via Pillow (`segoeui.ttf` / `georgia.ttf` on Windows, `DejaVu` on Linux) rather than FFmpeg `drawtext`; use sans-serif fonts for Unicode arrows (`→`) in tables because `georgia.ttf` lacks that glyph.
  - **Honest labeling:** label original maps/infographics clearly (e.g., *Cartography | Channel Name*) and attribute archival clips/stills subtly in the lower-left corner without covering map footers.

## Audio architecture & broadcast loudness
- **ElevenLabs MCP-first:** generate narration (`eleven_v4`), instrumental music (`eleven_music_v2_5`), and SFX (`eleven_text_to_sound_v3`) through hosted MCP with `generations_count: 1` after `estimate_only: true` approval.
- **Word alignment (`tools.audio_pipeline align`):** always align every chunk with local `faster-whisper` (`word_timestamps=True`) mapped onto authoritative script spelling—never assume provider status responses populate word arrays for every chunk in a batch.
- **Non-looping music:** never loop music tracks harshly. If narration runs slightly longer than total generated music, pair unused track tails with deliberate 15–20s quiet analytical/archival breaths supported by subtle SFX (wind, 16mm projector, relays).
- **Broadcast mastering (`tools.audio_pipeline mix`):** run 2-pass EBU R128 `loudnorm` (`-14.0 LUFS`) **followed by 4× oversampled true-peak limiting (`aresample=192000,alimiter=limit=0.72,...,aresample=48000`) before AAC encoding** so inter-sample AAC peaks remain `<= -1.0 dBTP` (plain AAC after `-1.5 dBTP` WAV often overshoots to `+1.5 dBTP`!).

## Zero-drift rendering & full visual QC
- **Zero cumulative A/V drift:** compute exact integer frames per shot (`round(timeline_end_s * 30) - round(timeline_start_s * 30)`) with `-video_track_timescale 30000`, crisp cuts within scenes, and subtle `0.30s` fade-out/fade-in across inter-act pauses. Avoid giant uncompensated `xfade` filtergraphs.
- **Pre-render sync check:** run `tools.timeline check-sync` before rendering to catch phrase-to-shot drift while adjustments are free.
- **Mandatory post-render QC (`tools.qc`):**
  1. `qc probe`: verify 1080p30 H.264/AAC and audio-vs-video duration delta `<= 0.25s`.
  2. `qc loudness`: verify `-14.0 ± 1.0 LUFS` and True Peak `<= -1.0 dBTP`.
  3. `qc scan`: review `blackdetect`, `freezedetect`, and `silencedetect` events.
  4. `qc sheets`: inspect the midpoint frame of **EVERY SINGLE SHOT** overlaid with its live SRT subtitle line. Re-render only defective shots with `tools.render --shots ...` and re-verify.

## Rights & publication handoff
Record source URL, owner, license, source trim range, timeline placement, and credit for every asset (`tools.timeline export-docs`). Keep unknown-rights assets out of publishable renders. Paste the generated CC-BY attribution block and `MM:SS` YouTube SEO chapters into the final upload description after human legal and editorial approval.
