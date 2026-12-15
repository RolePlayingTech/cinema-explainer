"""Minimal agent CLI. Live network calls require explicit opt-in."""
import argparse
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

from tools.common import free_disk_gb

ROOT = Path(__file__).resolve().parents[1]
RIGHTS = {"original", "licensed", "public_domain", "exception_reviewed"}


def load_env(path=ROOT / '.env'):
    if path.exists():
        for line in path.read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            key, sep, val = line.partition('=')
            if sep and re.fullmatch(r'[A-Z_][A-Z0-9_]*', key.strip()):
                os.environ.setdefault(key.strip(), val.strip().strip('"\''))


def secret(name):
    value = os.environ.get(name, '').strip()
    if not value:
        raise ValueError(f'Missing configuration: {name}')
    return value


def request(url, headers=None, payload=None, binary=False):
    # Only fixed provider URLs are constructed by the CLI. Never log URL or body.
    data = None if payload is None else json.dumps(payload).encode('utf-8')
    req = Request(url, data=data, headers=headers or {})
    try:
        with urlopen(req, timeout=30) as response:
            limit = 20_000_000 if binary else 5_000_000
            raw = response.read(limit + 1)
            if not raw or len(raw) > limit:
                raise ValueError('Provider returned empty or oversized response')
            if binary:
                if not response.headers.get('Content-Type', '').lower().startswith('audio/'):
                    raise ValueError('Provider did not return audio')
                return raw
            return json.loads(raw)
    except HTTPError as exc:
        raise ValueError(f'Provider HTTP {exc.code}; inspect configuration, quota and permissions') from None
    except (URLError, TimeoutError, OSError):
        raise ValueError('Provider connection failed or timed out') from None
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError('Provider returned invalid JSON') from None


def tmdb(path, params):
    return request('https://api.themoviedb.org/3/' + path + '?' + urlencode(params),
                   {'Authorization': 'Bearer ' + secret('TMDB_READ_TOKEN'), 'Accept': 'application/json'})


def youtube(query):
    return request('https://youtube.googleapis.com/youtube/v3/search?' + urlencode({
        'key': secret('YOUTUBE_API_KEY'), 'part': 'snippet', 'type': 'video',
        'maxResults': 10, 'q': query}), {'Accept': 'application/json'})


def tts(text, output, live=False):
    text = text.strip()
    if not text or len(text) > 2500:
        raise ValueError('Narration must contain 1–2500 characters; split long scripts first')
    if not live:
        return {'dry_run': True, 'characters': len(text), 'output': str(output)}
    voice = secret('ELEVENLABS_VOICE_ID')
    if not re.fullmatch(r'[A-Za-z0-9_-]+', voice):
        raise ValueError('Invalid voice ID')
    output = Path(output)
    if output.suffix.lower() != '.mp3' or output.exists():
        raise ValueError('Use a new .mp3 output path; refusing overwrite')
    output.parent.mkdir(parents=True, exist_ok=True)
    audio = request('https://api.elevenlabs.io/v1/text-to-speech/' + voice + '?output_format=mp3_44100_128',
                    {'xi-api-key': secret('ELEVENLABS_API_KEY'), 'Content-Type': 'application/json', 'Accept': 'audio/mpeg'},
                    {'text': text, 'model_id': os.environ.get('ELEVENLABS_MODEL_ID') or 'eleven_multilingual_v2'}, binary=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as file:
            tmp = Path(file.name)
            file.write(audio)
        # Exclusive destination creation avoids replacing an existing output.
        os.link(tmp, output)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    return {'output': str(output), 'bytes': len(audio)}


def validate(doc):
    errors = []
    if not isinstance(doc, dict):
        return ['Manifest must be an object']
    def nonempty(v):
        return isinstance(v, str) and bool(v.strip())
    def positive(v):
        return type(v) in (int, float) and math.isfinite(v) and v > 0
    for k in ('id', 'language', 'region'):
        if not nonempty(doc.get(k)):
            errors.append(f'Missing {k}')
    lists = {}
    for key in ('sources', 'claims', 'assets', 'shots'):
        rows = doc.get(key)
        if not isinstance(rows, list) or any(not isinstance(x, dict) for x in rows):
            errors.append(f'{key} must be a list of objects')
            rows = []
        lists[key] = rows
    def ids(rows, label):
        seen = set()
        for row in rows:
            ident = row.get('id')
            if not nonempty(ident) or ident in seen:
                errors.append(f'{label}: missing or duplicate id')
            else:
                seen.add(ident)
        return seen
    source_ids = ids(lists['sources'], 'source')
    asset_ids = ids(lists['assets'], 'asset')
    ids(lists['claims'], 'claim')
    for row in lists['sources']:
        url = row.get('url')
        if not nonempty(url) or not url.startswith(('https://', 'http://')) or not urlsplit(url).netloc:
            errors.append('Source requires a web URL')
        for k in ('publisher', 'accessed_at'):
            if not nonempty(row.get(k)):
                errors.append(f'Source missing {k}')
    for row in lists['claims']:
        refs = row.get('source_ids')
        if not isinstance(refs, list) or not refs or any(not isinstance(r, str) or r not in source_ids for r in refs):
            errors.append('Claim requires valid source IDs')
        if row.get('status') not in ('verified', 'attributed', 'speculative') or not nonempty(row.get('text')):
            errors.append('Claim requires text and valid status')
    for row in lists['assets']:
        if row.get('rights') not in tuple(RIGHTS):
            errors.append('Asset has unknown or invalid rights')
        for k in ('title', 'evidence', 'credit'):
            if not nonempty(row.get(k)):
                errors.append(f'Asset missing {k}')
        if row.get('rights') != 'original' and not nonempty(row.get('source_url')):
            errors.append('Non-original asset requires source URL')
    if not lists['shots']:
        errors.append('At least one shot is required')
    for row in lists['shots']:
        asset = row.get('asset_id')
        if not isinstance(asset, str) or asset not in asset_ids:
            errors.append('Shot references missing asset')
        if not positive(row.get('duration_s')) or not nonempty(row.get('purpose')):
            errors.append('Shot needs positive finite duration and purpose')
        if 'source_start_s' in row or 'source_end_s' in row:
            a, b = row.get('source_start_s'), row.get('source_end_s')
            if not (type(a) in (int, float) and math.isfinite(a) and a >= 0 and positive(b) and b > a):
                errors.append('Invalid source time range')
    return errors


def init_episode(ep_dir: Path, language: str = 'pl', channel: str = 'Cinema Explainer', title: str = 'New Episode') -> dict:
    """Scaffold a standardized low-context episode workspace with config and template files."""
    subdirs = [
        'scripts',
        'subtitles',
        'work/sheets',
        'work/qc',
        'out',
        'assets/audio/vo',
        'assets/audio/music',
        'assets/audio/sfx',
        'assets/visuals/trailers',
        'assets/visuals/archival_video',
        'assets/visuals/stock_video',
        'assets/visuals/archival_stills',
        'assets/visuals/maps_gfx',
    ]
    for sd in subdirs:
        (ep_dir / sd).mkdir(parents=True, exist_ok=True)

    cfg_path = ep_dir / 'episode_config.json'
    if not cfg_path.exists():
        cfg = {
            'channel_name': channel,
            'language': language,
            'accent_hex': '#D9A441',
            'title': title,
            'subtitle': '',
            'elevenlabs': {'mode': 'mcp_first', 'mcp_server': 'elevenlabs', 'voice_id': '', 'model_id': 'eleven_v4', 'default_generations_count': 1},
        }
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    inv_path = ep_dir / 'scripts/media_inventory.csv'
    if not inv_path.exists():
        inv_path.write_text('asset_id,category,name,platform,url,license,attribution,duration_s,file,clean_ranges,act,legal_note\n', encoding='utf-8-sig')

    mix_path = ep_dir / 'scripts/mix_plan.json'
    if not mix_path.exists():
        mix_path.write_text(json.dumps({'music_duck_gain': 0.085, 'music_idle_gain': 0.28, 'music_segments': [], 'sfx_events': []}, indent=2) + '\n', encoding='utf-8')

    res_path = ep_dir / 'scripts/01_research_and_sources.md'
    if not res_path.exists():
        res_path.write_text(f'# Research & Sources: {title}\n\n## A. Direct Documented Inspirations\n\n## B. Structural Analogies (Do not present as 1:1)\n', encoding='utf-8')

    scr_path = ep_dir / 'scripts/02_script_final.md'
    if not scr_path.exists():
        scr_path.write_text(f'# Script: {title}\n\n## Script\n\n### Chunk 0: Opening\n[dramatically] Opening hook here.\n', encoding='utf-8')

    return {'episode_dir': str(ep_dir), 'created': True, 'config': str(cfg_path)}


def main(argv=None):
    load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('doctor')
    p = sub.add_parser('init-episode'); p.add_argument('episode_dir', type=Path); p.add_argument('--lang', default='pl'); p.add_argument('--channel', default='Cinema Explainer'); p.add_argument('--title', default='New Episode')
    p = sub.add_parser('validate'); p.add_argument('manifest', type=Path)
    p = sub.add_parser('tts'); p.add_argument('script', type=Path); p.add_argument('output', type=Path); p.add_argument('--live', action='store_true')
    p = sub.add_parser('upcoming'); p.add_argument('--region', default='US'); p.add_argument('--language', default='en-US'); p.add_argument('--live', action='store_true')
    p = sub.add_parser('videos'); p.add_argument('movie_id', type=int); p.add_argument('--live', action='store_true')
    p = sub.add_parser('youtube'); p.add_argument('query'); p.add_argument('--live', action='store_true')
    p = sub.add_parser('probe'); p.add_argument('file', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == 'doctor':
            result = {
                'python': sys.version.split()[0],
                'ffmpeg': bool(shutil.which('ffmpeg')),
                'ffprobe': bool(shutil.which('ffprobe')),
                'yt_dlp': bool(shutil.which('yt-dlp')),
                'node': bool(shutil.which('node')),
                'packages': {pkg: bool(importlib.util.find_spec(pkg)) for pkg in ('PIL', 'numpy', 'faster_whisper')},
                'free_disk_gb': free_disk_gb(ROOT),
                'configured': {k: bool(os.environ.get(k)) for k in ('ELEVENLABS_API_KEY', 'ELEVENLABS_VOICE_ID', 'TMDB_READ_TOKEN', 'YOUTUBE_API_KEY')},
            }
        elif args.command == 'init-episode':
            result = init_episode(args.episode_dir, args.lang, args.channel, args.title)
        elif args.command == 'validate':
            errors = validate(json.loads(args.manifest.read_text(encoding='utf-8')))
            result = {'valid': not errors, 'errors': errors, 'notice': 'Structural checks only; not factual or legal clearance.'}
            print(json.dumps(result, indent=2)); return 1 if errors else 0
        elif args.command == 'tts':
            result = tts(args.script.read_text(encoding='utf-8'), args.output, args.live)
        elif args.command == 'upcoming':
            if not re.fullmatch(r'[A-Z]{2}', args.region):
                raise ValueError('Region must be a two-letter uppercase country code')
            result = tmdb('movie/upcoming', {'region': args.region, 'language': args.language}) if args.live else {'dry_run': True, 'region': args.region}
        elif args.command == 'videos':
            if args.movie_id <= 0:
                raise ValueError('Movie ID must be positive')
            result = tmdb(f'movie/{args.movie_id}/videos', {}) if args.live else {'dry_run': True, 'movie_id': args.movie_id}
        elif args.command == 'youtube':
            result = youtube(args.query) if args.live else {'dry_run': True, 'query': args.query}
        else:
            executable = shutil.which('ffprobe')
            if not executable or not args.file.is_file():
                raise ValueError('ffprobe and an existing local media file are required')
            completed = subprocess.run([executable, '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(args.file.resolve())], capture_output=True, text=True, timeout=30)
            if completed.returncode:
                raise ValueError('ffprobe failed to inspect local file')
            result = json.loads(completed.stdout)
        print(json.dumps(result, indent=2, ensure_ascii=False)); return 0
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        # Avoid echoing raw OS errors, which may contain local paths or provider details.
        print(str(exc) if isinstance(exc, ValueError) and not isinstance(exc, (json.JSONDecodeError, UnicodeError)) else 'Invalid input or local operation failed', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
