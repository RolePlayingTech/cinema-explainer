# Cinema Explainer

An agent-first, low-context production toolkit for researching, acquiring legal media, narrating, rendering, and quality-checking original 1080p30 cinema essays and historical documentaries (English, Polish, or any configured language).

## Why this toolkit exists
Producing a 10–15 minute documentary with an AI agent burns massive context if the agent rewrites downloaders, contact-sheet builders, Whisper aligners, audio mixers, map generators, FFmpeg renderers, and QC scripts on every episode. **Cinema Explainer** turns the entire battle-tested workflow into compact, deterministic CLI modules (`python -m tools.*`) with strict rights, zero-repeat, loudness, and visual-QC guardrails.

## Quick start

Core manifest/discovery tests run on Python 3.10+ stdlib. For full documentary production (contact sheets, Whisper alignment, mixing, maps, 1080p30 rendering, YouTube CC-BY), install FFmpeg/ffprobe, Node.js (recommended for `yt-dlp` on Windows), and `requirements.txt`:

```sh
pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m tools.cinema doctor
python -m tools.cinema init-episode episodes/pilot --lang pl --channel "Świadek Dziejów" --title "My Documentary"
```

## Toolkit modules (`python -m tools.<module>`)

| Module | Purpose |
|---|---|
| `tools.cinema` | Environment `doctor` (FFmpeg, yt-dlp, Node, packages, disk space), `init-episode` scaffolder, manifest `validate`, optional TMDB/YouTube API & dry-run REST `tts`. |
| `tools.acquire` | Legal acquisition & visual vetting: Internet Archive PD (`search-ia`, `fetch-ia`), Wikimedia Commons PD/CC (`search-commons`, `fetch-commons` with polite User-Agent & 429 retry), YouTube CC-BY (`search-yt-cc`, `fetch-yt` with Windows `--js-runtimes node`), and timestamped contact sheets (`sheet`). |
| `tools.graphics` | Declarative 1080p30 animated Natural Earth 50m PD maps, comparison/etymology tables (crisp Unicode arrows), and cycle diagrams + preview JPGs. |
| `tools.audio_pipeline` | Markdown `chunk-script` (+ anti-AI-slop & `eleven_v4` check), ElevenLabs MCP `download-mcp`, `faster-whisper` word `align` + clean `.srt`, and broadcast `mix` (non-looping music, voice ducking, SFX, 2-pass `-14 LUFS`, 4× oversampled true-peak limiter `<= -1.0 dBTP`). |
| `tools.timeline` | Zero-repeat & bounds `validate` (`>=75%` moving video, 0 overlaps/reused stills/adjacent duplicates), Whisper anchor `check-sync`, and `export-docs` (timecode ledger, YouTube CC-BY credit block, exact `MM:SS` SEO chapters). |
| `tools.render` | Zero-drift exact-frame-count 1080p30 renderer (`--resume`, single-shot `--shots` QC fixes, blurred 4:3 pillarbox, top-biased portrait Ken Burns, UTF-8 captions/banners/title card, disk-space preflight). |
| `tools.qc` | Compact `probe` (with A/V duration delta), `loudness` PASS/FAIL, FFmpeg `scan` (`blackdetect`/`freezedetect`/`silencedetect`), and per-shot midpoint `sheets` overlaid with live SRT lines. |

## Agent entry points
- `AGENTS.md` — operating contract, MCP-first ElevenLabs cost controls, zero-repeat & QC gates.
- `docs/pipeline-cookbook.md` — compact 1-page CLI cookbook for low-context execution.
- `docs/production.md` — editorial, visual framing, audio mastering, and legal standards.
- `skills/cinema-explainer/SKILL.md` — portable Agent Skill workflow.
- `skills/cinema-explainer/references/sources.md` — verified archival & stock source catalog.
- `config/channel.example.json` & `examples/maps_spec.example.json` — channel branding and declarative graphics templates.

## Architecture
`init-episode` → primary research & claim ledger → audited script (`chunk-script`) → legal acquisition (`acquire`) + original animated graphics (`graphics`) + contact-sheet vetting (`acquire sheet`) → ElevenLabs MCP audio (cost-gated, `generations_count: 1`, `download-mcp`) → Whisper word alignment & SRT (`audio_pipeline align`) → zero-repeat & sync validation (`timeline validate` / `check-sync`) → broadcast mix (`audio_pipeline mix`) → zero-drift 1080p30 render (`render`) → technical & 100%-shot visual QC (`qc`) → targeted `--shots` fixes → YouTube credits & SEO chapter export (`timeline export-docs`).

No license for third-party film assets is implied by this repository. Never commit `.env`, downloaded media, or rendered outputs.
