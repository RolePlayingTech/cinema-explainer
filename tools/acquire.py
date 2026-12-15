"""Deterministic legal media discovery, downloading, and visual contact-sheet generation."""

from __future__ import annotations

import argparse
import glob
import html
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote, urlencode

from tools.common import (
    DEFAULT_USER_AGENT,
    http_download,
    http_get_json,
    load_pil_font,
    probe_summary,
    ytdlp_base_cmd,
)

IA_SEARCH_URL = "https://archive.org/advancedsearch.php"
IA_META_URL = "https://archive.org/metadata/"
COMMONS_API_URL = "https://commons.wikimedia.org/w/api.php"

ALLOWED_COMMONS_LICENSES = ("public domain", "pd-", "cc0", "cc by", "cc-by")


def strip_html(raw: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", raw or ""))).strip()


def is_pd_ia_license(license_url: str, collection: list[str] | str | None = None) -> bool:
    lic = (license_url or "").lower()
    if any(tok in lic for tok in ("publicdomain", "/zero/", "creativecommons.org/publicdomain")):
        return True
    cols = [collection] if isinstance(collection, str) else list(collection or [])
    if any(c.lower() == "prelinger" for c in cols) and not lic:
        return True
    return False


def search_ia(query: str, limit: int = 10, collection: str | None = None) -> list[dict]:
    """Search Internet Archive movies filtered to Public Domain / CC0 licenses."""
    q_parts = [f"({query})", "mediatype:movies", "(licenseurl:*publicdomain* OR licenseurl:*zero* OR collection:prelinger)"]
    if collection:
        q_parts.append(f"collection:{collection}")
    params = {
        "q": " AND ".join(q_parts),
        "fl[]": ["identifier", "title", "year", "downloads", "licenseurl", "collection"],
        "sort[]": "downloads desc",
        "rows": str(limit),
        "page": "1",
        "output": "json",
    }
    url = f"{IA_SEARCH_URL}?{urlencode(params, doseq=True)}"
    data = http_get_json(url)
    docs = data.get("response", {}).get("docs", [])
    results = []
    for d in docs:
        lic = d.get("licenseurl", "")
        if isinstance(lic, list):
            lic = lic[0] if lic else ""
        results.append({
            "identifier": d.get("identifier", ""),
            "title": d.get("title", ""),
            "year": d.get("year", ""),
            "downloads": d.get("downloads", 0),
            "licenseurl": lic,
            "pd_verified": is_pd_ia_license(lic, d.get("collection")),
            "url": f"https://archive.org/details/{d.get('identifier', '')}",
        })
    return results


def fetch_ia(identifier: str, out_dir: Path, max_mb: float = 350.0, allow_unverified: bool = False) -> dict:
    """Inspect IA metadata, verify PD/CC0 license, and download best H.264 MP4 under max_mb."""
    meta = http_get_json(f"{IA_META_URL}{quote(identifier)}")
    md = meta.get("metadata", {})
    lic = md.get("licenseurl", "")
    if isinstance(lic, list):
        lic = lic[0] if lic else ""
    if not allow_unverified and not is_pd_ia_license(lic, md.get("collection")):
        raise ValueError(f"Refusing IA item '{identifier}': licenseurl '{lic}' is not verified Public Domain/CC0")

    mp4s = []
    for f in meta.get("files", []):
        name = f.get("name", "")
        if not name.lower().endswith(".mp4"):
            continue
        size_mb = int(f.get("size", 0)) / (1024 * 1024) if str(f.get("size", "")).isdigit() else 0.0
        if size_mb <= 0 or size_mb > max_mb:
            continue
        is_h264 = "h.264" in (f.get("format") or "").lower() or "mpeg4" in (f.get("format") or "").lower()
        mp4s.append((0 if is_h264 else 1, -size_mb, name, size_mb))

    if not mp4s:
        raise ValueError(f"No MP4 <= {max_mb} MB found for IA identifier '{identifier}'")
    mp4s.sort()
    _, _, chosen_name, chosen_mb = mp4s[0]
    dl_url = f"https://archive.org/download/{quote(identifier)}/{quote(chosen_name)}"
    dest = out_dir / f"{identifier}.mp4"
    http_download(dl_url, dest)
    info = probe_summary(dest)
    return {
        "identifier": identifier,
        "title": md.get("title", identifier),
        "url": f"https://archive.org/details/{identifier}",
        "download_url": dl_url,
        "license": lic or "Public Domain (Prelinger/IA)",
        "file": str(dest),
        "size_mb": round(chosen_mb, 2),
        "probe": info,
    }


def search_commons(query: str, media_type: str = "image", limit: int = 10) -> list[dict]:
    """Search Wikimedia Commons via imageinfo API with verified open-license filtering."""
    search_q = f"{query} filetype:video" if media_type == "video" else query
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrnamespace": "6",
        "gsrsearch": search_q,
        "gsrlimit": str(limit),
        "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata",
    }
    url = f"{COMMONS_API_URL}?{urlencode(params)}"
    data = http_get_json(url)
    pages = data.get("query", {}).get("pages", {})
    out = []
    for p in pages.values():
        ii_list = p.get("imageinfo") or []
        if not ii_list:
            continue
        ii = ii_list[0]
        ext = ii.get("extmetadata") or {}
        lic_short = strip_html((ext.get("LicenseShortName") or {}).get("value", ""))
        artist = strip_html((ext.get("Artist") or {}).get("value", ""))
        mime = ii.get("mime", "")
        if media_type == "image" and not mime.startswith("image/"):
            continue
        if media_type == "video" and not mime.startswith("video/"):
            continue
        lic_ok = any(tok in lic_short.lower() for tok in ALLOWED_COMMONS_LICENSES)
        out.append({
            "title": p.get("title", ""),
            "url": ii.get("descriptionurl", ""),
            "direct_url": ii.get("url", ""),
            "mime": mime,
            "width": ii.get("width", 0),
            "height": ii.get("height", 0),
            "size_bytes": ii.get("size", 0),
            "license": lic_short,
            "license_ok": lic_ok,
            "artist": artist,
        })
    return out


def fetch_commons(file_title: str, out_path: Path, max_width: int = 1920, sleep_s: float = 1.5, to_jpg: bool = False) -> dict:
    """Fetch a verified Wikimedia Commons file with polite rate limiting and license check."""
    if not file_title.startswith("File:"):
        file_title = f"File:{file_title}"
    params = {
        "action": "query",
        "format": "json",
        "titles": file_title,
        "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata",
        "iiurlwidth": str(max_width),
    }
    data = http_get_json(f"{COMMONS_API_URL}?{urlencode(params)}")
    pages = data.get("query", {}).get("pages", {})
    page = next(iter(pages.values()), {})
    ii = (page.get("imageinfo") or [None])[0]
    if not ii:
        raise ValueError(f"Wikimedia Commons file not found: {file_title}")
    ext = ii.get("extmetadata") or {}
    lic_short = strip_html((ext.get("LicenseShortName") or {}).get("value", ""))
    artist = strip_html((ext.get("Artist") or {}).get("value", ""))
    if not any(tok in lic_short.lower() for tok in ALLOWED_COMMONS_LICENSES):
        raise ValueError(f"Refusing Commons asset '{file_title}': license '{lic_short}' not in PD/CC0/CC-BY")

    dl_url = ii.get("thumburl") if (ii.get("mime", "").startswith("image/") and ii.get("thumburl")) else ii.get("url")
    if sleep_s > 0:
        time.sleep(sleep_s)

    raw_dest = out_path.with_suffix(".tmp_raw") if to_jpg else out_path
    http_download(dl_url, raw_dest, headers={"User-Agent": DEFAULT_USER_AGENT})
    if to_jpg:
        from PIL import Image

        with Image.open(raw_dest) as im:
            im.convert("RGB").save(out_path, format="JPEG", quality=93)
        raw_dest.unlink(missing_ok=True)
    return {
        "title": file_title,
        "url": ii.get("descriptionurl", ""),
        "direct_url": dl_url,
        "license": lic_short,
        "artist": artist,
        "width": ii.get("width", 0),
        "height": ii.get("height", 0),
        "file": str(out_path),
    }


def search_yt_cc(query: str, limit: int = 8, min_dur: int = 8, max_dur: int = 420) -> list[dict]:
    """Search YouTube via yt-dlp and retain strictly verified Creative Commons Attribution HD clips."""
    cmd = ytdlp_base_cmd() + [
        "--dump-json",
        "--no-download",
        "--ignore-errors",
        "--no-warnings",
        f"ytsearch{limit}:{query}",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    hits = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            info = json.loads(line)
        except json.JSONDecodeError:
            continue
        lic = (info.get("license") or "").strip()
        dur = float(info.get("duration") or 0)
        h = int(info.get("height") or 0)
        is_cc = "creative commons" in lic.lower()
        if is_cc and min_dur <= dur <= max_dur and (h == 0 or h >= 720):
            hits.append({
                "id": info.get("id", ""),
                "title": info.get("title", ""),
                "uploader": info.get("uploader", ""),
                "url": info.get("webpage_url") or f"https://www.youtube.com/watch?v={info.get('id', '')}",
                "duration_s": dur,
                "height": h,
                "license": lic,
            })
    return hits


def fetch_yt(url_or_id: str, out_path: Path, max_height: int = 1080, require_cc: bool = False, no_audio: bool = False) -> dict:
    """Download a verified YouTube video (CC-BY stock or authorized quote trailer) via yt-dlp."""
    url = url_or_id if url_or_id.startswith("http") else f"https://www.youtube.com/watch?v={url_or_id}"
    meta_cmd = ytdlp_base_cmd() + ["--dump-json", "--no-download", "--no-warnings", url]
    meta_proc = subprocess.run(meta_cmd, capture_output=True, text=True, timeout=60)
    if meta_proc.returncode != 0:
        raise RuntimeError(f"yt-dlp metadata fetch failed: {meta_proc.stderr.strip()[:300]}")
    info = json.loads(meta_proc.stdout.splitlines()[0])
    lic = (info.get("license") or "Standard YouTube License").strip()
    if require_cc and "creative commons" not in lic.lower():
        raise ValueError(f"Refusing non-CC video '{url}': license='{lic}' (--require-cc enabled)")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fmt = (
        f"bestvideo[height<={max_height}][ext=mp4]/bestvideo[height<={max_height}]/best[height<={max_height}]"
        if no_audio
        else f"bestvideo[height<={max_height}][ext=mp4]+bestaudio[ext=m4a]/best[height<={max_height}][ext=mp4]/best[height<={max_height}]"
    )
    dl_cmd = ytdlp_base_cmd() + [
        "-f", fmt,
        "--merge-output-format", "mp4",
        "--no-playlist",
        "--no-warnings",
        "-o", str(out_path),
        url,
    ]
    dl_proc = subprocess.run(dl_cmd, capture_output=True, text=True, timeout=300)
    if dl_proc.returncode != 0 or not out_path.is_file():
        raise RuntimeError(f"yt-dlp download failed: {dl_proc.stderr.strip()[:300]}")
    return {
        "id": info.get("id", ""),
        "title": info.get("title", ""),
        "uploader": info.get("uploader", ""),
        "url": info.get("webpage_url", url),
        "license": lic,
        "file": str(out_path),
        "probe": probe_summary(out_path),
    }


def _fmt_ts(sec: float) -> str:
    m = int(sec // 60)
    s = sec % 60
    return f"{m:02d}:{s:05.2f}"


def make_video_sheets(video_path: Path, out_dir: Path, step_sec: float | None = None, cols: int = 4, rows_per_sheet: int = 6) -> list[Path]:
    """Generate timestamped contact sheets (default 4x6 = 24 frames/page) for rapid visual vetting."""
    from PIL import Image, ImageDraw

    info = probe_summary(video_path)
    dur = info["duration_s"]
    v = info.get("video") or {}
    w, h = v.get("width", 1920), v.get("height", 1080)
    if step_sec is None:
        step_sec = 2.0 if dur <= 45 else (3.0 if dur <= 120 else (4.0 if dur <= 240 else max(5.0, dur / 36.0)))

    timestamps: list[float] = []
    t = 0.5
    while t < max(dur - 0.2, 0.6):
        timestamps.append(t)
        t += step_sec
    if not timestamps:
        timestamps = [0.0]

    tmp_dir = out_dir / "_tmp" / video_path.stem
    tmp_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    thumb_w = 400
    thumb_h = max(120, int(round(thumb_w * h / max(w, 1))))
    thumbs: list[tuple[float, Image.Image]] = []
    for idx, ts in enumerate(timestamps):
        frame_file = tmp_dir / f"f_{idx:03d}.jpg"
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{ts:.2f}", "-i", str(video_path),
                "-frames:v", "1", "-vf", f"scale={thumb_w}:{thumb_h}",
                str(frame_file),
            ],
            check=True,
        )
        if frame_file.exists():
            with Image.open(frame_file) as im:
                thumbs.append((ts, im.convert("RGB")))
            frame_file.unlink(missing_ok=True)

    font = load_pil_font(18, "mono")
    max_per_sheet = cols * rows_per_sheet
    created: list[Path] = []
    for sheet_idx in range(0, len(thumbs), max_per_sheet):
        batch = thumbs[sheet_idx : sheet_idx + max_per_sheet]
        rows = math.ceil(len(batch) / cols)
        pad, header = 8, 34
        canvas = Image.new("RGB", (cols * thumb_w + (cols + 1) * pad, header + rows * thumb_h + (rows + 1) * pad), (18, 18, 22))
        draw = ImageDraw.Draw(canvas)
        part = sheet_idx // max_per_sheet + 1
        draw.text((12, 8), f"{video_path.name} | {dur:.1f}s | {w}x{h} | part {part}", fill=(240, 220, 170), font=font)
        for i, (ts, im) in enumerate(batch):
            r, c = divmod(i, cols)
            x = pad + c * (thumb_w + pad)
            y = header + pad + r * (thumb_h + pad)
            canvas.paste(im, (x, y))
            draw.rectangle([x + 4, y + 4, x + 106, y + 28], fill=(0, 0, 0))
            draw.text((x + 8, y + 6), _fmt_ts(ts), fill=(255, 255, 120), font=font)
        suffix = f"_p{part}" if len(thumbs) > max_per_sheet else ""
        out_path = out_dir / f"{video_path.stem}{suffix}.jpg"
        canvas.save(out_path, quality=88)
        created.append(out_path)
    return created


def make_stills_sheets(image_paths: list[Path], out_dir: Path, prefix: str = "stills", cols: int = 4, rows_per_sheet: int = 4) -> list[Path]:
    """Generate labeled 4x4 contact sheets for a folder of archival stills."""
    from PIL import Image, ImageDraw, ImageOps

    out_dir.mkdir(parents=True, exist_ok=True)
    font = load_pil_font(15, "mono")
    tile_w, tile_h, lbl_h, pad = 420, 260, 28, 10
    per_sheet = cols * rows_per_sheet
    created: list[Path] = []
    for p_idx in range(0, len(image_paths), per_sheet):
        batch = image_paths[p_idx : p_idx + per_sheet]
        rows = math.ceil(len(batch) / cols)
        canvas = Image.new("RGB", (cols * tile_w + (cols + 1) * pad, rows * (tile_h + lbl_h) + (rows + 1) * pad + 32), (16, 16, 20))
        draw = ImageDraw.Draw(canvas)
        page = p_idx // per_sheet + 1
        draw.text((pad, 8), f"Stills sheet {page} ({len(batch)} images)", fill=(240, 220, 170), font=font)
        for i, ip in enumerate(batch):
            r, c = divmod(i, cols)
            x = pad + c * (tile_w + pad)
            y = 32 + pad + r * (tile_h + lbl_h + pad)
            with Image.open(ip) as im:
                iw, ih = im.size
                fit = ImageOps.contain(im.convert("RGB"), (tile_w, tile_h))
                bg = Image.new("RGB", (tile_w, tile_h), (26, 26, 32))
                bg.paste(fit, ((tile_w - fit.width) // 2, (tile_h - fit.height) // 2))
                canvas.paste(bg, (x, y))
            name = ip.name if len(ip.name) <= 34 else ip.name[:31] + "..."
            draw.text((x + 4, y + tile_h + 4), f"{name} ({iw}x{ih})", fill=(225, 225, 225), font=font)
        out_path = out_dir / f"{prefix}_p{page}.jpg"
        canvas.save(out_path, quality=88)
        created.append(out_path)
    return created


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("search-ia", help="Search Public Domain Internet Archive movies")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--collection", default=None)
    p.add_argument("--out", type=Path, default=None)

    p = sub.add_parser("fetch-ia", help="Download a PD/CC0 Internet Archive MP4")
    p.add_argument("identifier")
    p.add_argument("--out-dir", type=Path, default=Path("assets/visuals/archival_video"))
    p.add_argument("--max-mb", type=float, default=350.0)
    p.add_argument("--allow-unverified", action="store_true")

    p = sub.add_parser("search-commons", help="Search Wikimedia Commons images or videos")
    p.add_argument("query")
    p.add_argument("--type", choices=("image", "video"), default="image")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--out", type=Path, default=None)

    p = sub.add_parser("fetch-commons", help="Download a verified Wikimedia Commons file")
    p.add_argument("file_title")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--max-width", type=int, default=1920)
    p.add_argument("--sleep", type=float, default=1.5)
    p.add_argument("--to-jpg", action="store_true")

    p = sub.add_parser("search-yt-cc", help="Search YouTube CC-BY HD clips via yt-dlp")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=8)
    p.add_argument("--min-dur", type=int, default=8)
    p.add_argument("--max-dur", type=int, default=420)
    p.add_argument("--out", type=Path, default=None)

    p = sub.add_parser("fetch-yt", help="Download YouTube video via yt-dlp (auto --js-runtimes node on Windows)")
    p.add_argument("url_or_id")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--max-height", type=int, default=1080)
    p.add_argument("--require-cc", action="store_true")
    p.add_argument("--no-audio", action="store_true")

    p = sub.add_parser("sheet", help="Generate timestamped visual contact sheets for videos or stills")
    p.add_argument("inputs", nargs="+")
    p.add_argument("--out", type=Path, default=Path("work/sheets"))
    p.add_argument("--mode", choices=("video", "stills"), default="video")
    p.add_argument("--step", type=float, default=None)
    p.add_argument("--prefix", default="stills")

    args = ap.parse_args(argv)
    try:
        if args.cmd == "search-ia":
            res = search_ia(args.query, args.limit, args.collection)
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
            for r in res:
                print(f"{r['identifier']:30s} | {str(r['year']):6s} | dl={r['downloads']:6} | pd={r['pd_verified']} | {r['title'][:60]}")
        elif args.cmd == "fetch-ia":
            res = fetch_ia(args.identifier, args.out_dir, args.max_mb, args.allow_unverified)
            print(json.dumps(res, ensure_ascii=False, indent=2))
        elif args.cmd == "search-commons":
            res = search_commons(args.query, args.type, args.limit)
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
            for r in res:
                print(f"ok={str(r['license_ok']):5s} | {r['license']:18s} | {r['width']}x{r['height']:4d} | {r['title'][:65]}")
        elif args.cmd == "fetch-commons":
            res = fetch_commons(args.file_title, args.out, args.max_width, args.sleep, args.to_jpg)
            print(json.dumps(res, ensure_ascii=False, indent=2))
        elif args.cmd == "search-yt-cc":
            res = search_yt_cc(args.query, args.limit, args.min_dur, args.max_dur)
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
            for r in res:
                print(f"{r['id']} | {r['duration_s']:5.0f}s | {r['height']:4d}p | {r['uploader'][:22]:22s} | {r['title'][:55]}")
        elif args.cmd == "fetch-yt":
            res = fetch_yt(args.url_or_id, args.out, args.max_height, args.require_cc, args.no_audio)
            print(json.dumps(res, ensure_ascii=False, indent=2))
        elif args.cmd == "sheet":
            paths: list[Path] = []
            for inp in args.inputs:
                matched = glob.glob(inp)
                if matched:
                    paths.extend(Path(m) for m in sorted(matched))
                else:
                    p_inp = Path(inp)
                    if p_inp.is_dir():
                        paths.extend(sorted(x for x in p_inp.iterdir() if x.is_file()))
                    else:
                        paths.append(p_inp)
            if args.mode == "stills":
                imgs = [p for p in paths if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff")]
                for s in make_stills_sheets(imgs, args.out, prefix=args.prefix):
                    print(s)
            else:
                for vp in paths:
                    for s in make_video_sheets(vp, args.out, step_sec=args.step):
                        print(s)
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
