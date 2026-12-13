# Bootstrap verification

- Environment: Linux, Python 3.13.5, FFmpeg and ffprobe present.
- `python -m unittest discover -s tests -v`: 11 tests passed, including mocked provider requests, invalid manifest entries, dry-run behavior, output overwrite prevention and environment handling.
- `python -m tools.cinema doctor`: available tools detected, no API credentials configured.
- `python -m tools.cinema validate examples/episode.json`: passed structural checks.
- `python -m tools.cinema tts examples/narration.txt work/narration.mp3`: dry run; 164 characters, no network request and no audio generated.
- `ffmpeg -f lavfi -i color=c=black:s=320x180:d=1 ...` then `python -m tools.cinema probe work/smoke.mp4`: verified local 320x180 one-second synthetic MP4 metadata. This is a probe test, not a production renderer.
- `git check-ignore .env`: confirmed. The provided `.env` contains blank credential fields only; real credentials are not included.

No live API requests, paid calls, external footage acquisition, or publishing were performed. Network integrations, provider licensing, cross-platform behavior, long-script narration, real episode rendering and editorial quality need independent verification. See `agent-audit.md` for the next assignment.
