"""Compact, context-efficient technical and visual QC suite: probe, loudness, FFmpeg anomaly scan, and per-shot SRT contact sheets."""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path

from tools.common import load_pil_font, probe_summary


def measure_loudness(path: Path) -> dict:
    null_sink = "NUL" if sys.platform == "win32" else "/dev/null"
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", null_sink],
        capture_output=True, text=True, check=True,
    )
    m = re.search(r"\{[\s\S]*?\}", proc.stderr)
    if not m:
        raise RuntimeError(f"Could not parse loudnorm JSON from FFmpeg output for {path}")
    d = json.loads(m.group(0))
    return {
        "file": str(path),
        "integrated_lufs": float(d["input_i"]),
        "true_peak_dbtp": float(d["input_tp"]),
        "lra_lu": float(d["input_lra"]),
        "threshold_lufs": float(d["input_thresh"]),
    }


def scan_anomalies(path: Path, black_d: float = 0.4, freeze_d: float = 2.0, silence_d: float = 2.5) -> dict:
    null_sink = "NUL" if sys.platform == "win32" else "/dev/null"
    pv = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-i", str(path),
            "-vf", f"blackdetect=d={black_d}:pix_th=0.10,freezedetect=n=0.002:d={freeze_d}",
            "-an", "-f", "null", null_sink,
        ],
        capture_output=True, text=True, check=True,
    )
    blacks = [l.strip() for l in pv.stderr.splitlines() if "blackdetect" in l]
    freezes = [l.strip() for l in pv.stderr.splitlines() if "freezedetect" in l]

    pa = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-af", f"silencedetect=n=-45dB:d={silence_d}", "-vn", "-f", "null", null_sink],
        capture_output=True, text=True, check=True,
    )
    silences = [l.strip() for l in pa.stderr.splitlines() if "silencedetect" in l]
    return {"black_events": blacks, "freeze_events": freezes, "silence_events": silences}


def _parse_srt_ts(ts: str) -> float:
    h, m, rest = ts.strip().split(":")
    s, ms = rest.split(",")
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def load_srt(path: Path) -> list[tuple[float, float, str]]:
    if not path or not path.is_file():
        return []
    text = path.read_text(encoding="utf-8")
    cues = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [l.strip() for l in block.splitlines() if l.strip()]
        if len(lines) >= 3 and "-->" in lines[1]:
            a, b = lines[1].split("-->")
            cues.append((_parse_srt_ts(a), _parse_srt_ts(b), " ".join(lines[2:])))
    return cues


def find_srt_at(cues: list[tuple[float, float, str]], t: float) -> str:
    if not cues:
        return ""
    hits = [txt for st, en, txt in cues if st - 0.5 <= t <= en + 0.5]
    if hits:
        return hits[0]
    nearest = min(cues, key=lambda c: abs((c[0] + c[1]) / 2 - t))
    return f"(pause) {nearest[2]}"


def build_qc_sheets(mp4: Path, shotlist_path: Path, srt_path: Path | None, out_dir: Path, cols: int = 4, rows: int = 5) -> list[Path]:
    """Sample midpoint frame of every shot in final MP4 and overlay shot_id, timecode, source, and live SRT subtitle."""
    from PIL import Image, ImageDraw

    raw = json.loads(shotlist_path.read_text(encoding="utf-8"))
    shots = raw.get("shots", raw) if isinstance(raw, dict) else raw
    cues = load_srt(srt_path) if srt_path else []

    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    f_hdr = load_pil_font(16, "bold")
    f_sub = load_pil_font(14, "regular")

    tile_w, tile_h, label_h, pad = 480, 270, 62, 10
    cell_w, cell_h = tile_w, tile_h + label_h
    per_page = cols * rows
    n_pages = max(1, math.ceil(len(shots) / per_page))

    tiles = []
    cursor_s = 0.0
    for i, s in enumerate(shots):
        sid = s.get("shot_id", f"shot_{i+1:03d}")
        tl_s = float(s.get("timeline_start_s", cursor_s))
        tl_e = float(s.get("timeline_end_s", tl_s + float(s["shot_dur"])))
        cursor_s = tl_e
        mid_t = round((tl_s + tl_e) / 2.0, 2)
        jpg = frames_dir / f"{sid}.jpg"
        subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{mid_t:.2f}", "-i", str(mp4), "-frames:v", "1", "-vf", f"scale={tile_w}:{tile_h}", str(jpg)],
            check=True,
        )
        with Image.open(jpg) as im:
            tile_im = im.convert("RGB")
        cell = Image.new("RGB", (cell_w, cell_h), (18, 20, 26))
        cell.paste(tile_im, (0, 0))
        d = ImageDraw.Draw(cell)
        src_name = Path(s["file"]).name
        if len(src_name) > 28:
            src_name = src_name[:25] + "..."
        d.text((6, tile_h + 4), f"{sid} @ {mid_t:.1f}s ({tl_s:.1f}-{tl_e:.1f}) | {src_name}", font=f_hdr, fill=(217, 164, 65))
        srt_txt = find_srt_at(cues, mid_t)
        if len(srt_txt) > 58:
            srt_txt = srt_txt[:55] + "..."
        d.text((6, tile_h + 24), srt_txt, font=f_sub, fill=(235, 235, 235))
        cap_info = f"cap: {s['caption']}" if s.get("caption") else f"cue: {s.get('narration_cue', '')}"
        if len(cap_info) > 58:
            cap_info = cap_info[:55] + "..."
        d.text((6, tile_h + 42), cap_info, font=f_sub, fill=(160, 185, 210))
        tiles.append(cell)

    sheet_w = cols * cell_w + (cols + 1) * pad
    sheet_h = rows * cell_h + (rows + 1) * pad + 36
    created = []
    for p in range(n_pages):
        sheet = Image.new("RGB", (sheet_w, sheet_h), (10, 11, 14))
        d = ImageDraw.Draw(sheet)
        chunk_tiles = tiles[p * per_page : (p + 1) * per_page]
        if not chunk_tiles:
            continue
        s0 = shots[p * per_page].get("shot_id", f"shot_{p*per_page+1:03d}")
        s1 = shots[min(len(shots), (p + 1) * per_page) - 1].get("shot_id", f"shot_{min(len(shots),(p+1)*per_page):03d}")
        d.text((pad, 8), f"Final QC Contact Sheet {p+1}/{n_pages} ({s0} .. {s1}) — {mp4.name}", font=f_hdr, fill=(242, 238, 228))
        for idx, cell in enumerate(chunk_tiles):
            r, c = divmod(idx, cols)
            sheet.paste(cell, (pad + c * (cell_w + pad), 36 + pad + r * (cell_h + pad)))
        out_jpg = out_dir / f"final_qc_p{p+1}.jpg"
        sheet.save(out_jpg, quality=90)
        created.append(out_jpg)
        print(f"Saved {out_jpg}", flush=True)
    return created


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("probe", help="Compact media summary + A/V stream duration delta check")
    p.add_argument("file", type=Path)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("loudness", help="Measure EBU R128 LUFS and True Peak against broadcast targets")
    p.add_argument("file", type=Path)
    p.add_argument("--target-lufs", type=float, default=-14.0)
    p.add_argument("--lufs-tol", type=float, default=1.0)
    p.add_argument("--max-tp", type=float, default=-1.0)

    p = sub.add_parser("scan", help="Run FFmpeg blackdetect, freezedetect and silencedetect")
    p.add_argument("file", type=Path)
    p.add_argument("--black-d", type=float, default=0.4)
    p.add_argument("--freeze-d", type=float, default=2.0)
    p.add_argument("--silence-d", type=float, default=2.5)
    p.add_argument("--out-log", type=Path, default=None)

    p = sub.add_parser("sheets", help="Generate per-shot QC contact sheets with overlaid SRT lines")
    p.add_argument("video", type=Path)
    p.add_argument("shotlist", type=Path)
    p.add_argument("--srt", type=Path, default=None)
    p.add_argument("--out-dir", type=Path, default=Path("work/qc"))

    args = ap.parse_args(argv)
    try:
        if args.cmd == "probe":
            s = probe_summary(args.file)
            if args.json:
                print(json.dumps(s, indent=2))
            else:
                print(f"File:   {s['file']} ({s['size_mb']} MB, {s['duration_s']}s)")
                if "video" in s:
                    v = s["video"]
                    print(f"Video:  {v['codec']} | {v['width']}x{v['height']} | {v['fps']} fps | {v['pix_fmt']} | {v['duration_s']}s")
                if "audio" in s:
                    a = s["audio"]
                    print(f"Audio:  {a['codec']} | {a['sample_rate']} Hz | ch={a['channels']} | {a['bit_rate']} bps | {a['duration_s']}s")
                if "video" in s and "audio" in s:
                    delta = abs(s["video"]["duration_s"] - s["audio"]["duration_s"])
                    print(f"A/V Δ:  {delta:.3f}s ({'PASS' if delta <= 0.25 else 'WARN >0.25s'})")
        elif args.cmd == "loudness":
            r = measure_loudness(args.file)
            lufs_ok = abs(r["integrated_lufs"] - args.target_lufs) <= args.lufs_tol
            tp_ok = r["true_peak_dbtp"] <= args.max_tp
            status = "PASS" if (lufs_ok and tp_ok) else "FAIL"
            print(f"File:                 {r['file']}")
            print(f"Integrated Loudness:  {r['integrated_lufs']:.2f} LUFS (target {args.target_lufs:.1f} ± {args.lufs_tol:.1f})")
            print(f"True Peak:            {r['true_peak_dbtp']:.2f} dBTP (max {args.max_tp:.1f})")
            print(f"Loudness Range (LRA): {r['lra_lu']:.2f} LU | Verdict: {status}")
            return 0 if status == "PASS" else 1
        elif args.cmd == "scan":
            res = scan_anomalies(args.file, args.black_d, args.freeze_d, args.silence_d)
            print(f"blackdetect (>={args.black_d}s): {len(res['black_events'])} events")
            for b in res["black_events"]:
                print(" ", b)
            print(f"freezedetect (>={args.freeze_d}s): {len(res['freeze_events'])} lines")
            print(f"silencedetect (>={args.silence_d}s): {len(res['silence_events'])} events")
            for s_ev in res["silence_events"]:
                print(" ", s_ev)
            if args.out_log:
                args.out_log.parent.mkdir(parents=True, exist_ok=True)
                args.out_log.write_text(json.dumps(res, indent=2), encoding="utf-8")
        elif args.cmd == "sheets":
            build_qc_sheets(args.video, args.shotlist, args.srt, args.out_dir)
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
