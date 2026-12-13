# Cinema Explainer

An agent-first toolkit for producing original, timely video essays about cinema, new releases, film history, filmmaking, adaptations and fan theories. The repository is in English; episodes may be produced in any configured language, starting with English or Polish. It is not a movie downloader or a fully automated publishing system.

## Quick start

Requires Python 3.10+ and optionally FFmpeg/ffprobe on PATH. The baseline uses only the Python standard library. Run from the repository root:

```sh
python -m unittest discover -s tests -v
python -m tools.cinema doctor
python -m tools.cinema validate examples/episode.json
python -m tools.cinema tts examples/narration.txt work/narration.mp3
```

The TTS command is a dry run unless `--live` is added. Copy `.env.example` to `.env` if necessary, populate `ELEVENLABS_API_KEY` and `ELEVENLABS_VOICE_ID` with your own credentials and an authorized voice. Never paste secrets into an agent prompt, commit them or print them. Set an appropriate paid plan/usage budget before live generation.

```sh
python -m tools.cinema tts examples/narration.txt work/narration.mp3 --live
# Optional discovery (requires credentials, authorization and applicable licenses):
python -m tools.cinema upcoming --region PL --language pl-PL --live
python -m tools.cinema videos 12345 --live  # replace with a verified TMDB ID
python -m tools.cinema youtube 'film title official trailer' --live
python -m tools.cinema probe work/narration.mp3
```

## Agent entry points

- `AGENTS.md` — operating contract and autonomy boundaries.
- `skills/cinema-explainer/SKILL.md` — portable Agent Skills workflow; load explicitly or install the skill directory using your agent's supported mechanism.
- `skills/cinema-explainer/references/sources.md` — research and footage sources, documented vs proposed integrations.
- `docs/production.md` — editorial, visual, legal and QA workflow.
- `docs/agent-audit.md` — first assignment for a coding/research agent.
- `examples/episode.json` — offline manifest example; fictional, not publishable factual research.
- `tools/cinema.py` — discovery, narration, manifest checks and media probing.

## Architecture

Release discovery → topic selection → evidence ledger → script → shot list and media rights ledger → voiceover → visual composition → render → technical/editorial/rights QA → publication handoff.

The agent owns the creative and research decisions. Use deterministic tools for network access, metadata, media inspection and validation. Keep dependencies small. Prefer a simple modular FFmpeg pipeline plus original HTML/CSS/SVG/Canvas animations or Remotion when justified. The starter does not yet include a renderer, automatic clip acquisition, live trend ranking, VLM integration or publishing connector. Build those only after measuring the value in an actual episode.

## GitHub setup

Create a private repository (recommended until branding and media rights are settled). With Git and GitHub CLI installed and authenticated, run from this directory:

```sh
git init -b main
git add .
git diff --cached --stat
git status --short
git commit -m "Initialize Cinema Explainer agent toolkit"
gh repo create cinema-explainer --private --source=. --remote=origin --push
```

Do not proceed if `.env` or media is staged. If you already created an empty remote, add its remote URL and push instead. No license for third-party film assets is implied by this repository.
