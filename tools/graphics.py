"""Declarative 1080p30 animated documentary graphics: Natural Earth 50m PD maps, comparison/etymology tables, and cycle diagrams."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

from tools.common import http_download, load_pil_font

W, H, FPS = 1920, 1080, 30
NE_LAND_URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_land.geojson"
NE_BORDERS_URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_boundary_lines_land.geojson"


def ensure_natural_earth(cache_dir: Path) -> tuple[Path, Path]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    land = cache_dir / "ne_50m_land.geojson"
    borders = cache_dir / "ne_50m_borders.geojson"
    if not land.is_file():
        http_download(NE_LAND_URL, land)
    if not borders.is_file():
        http_download(NE_BORDERS_URL, borders)
    return land, borders


def _hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _start_ffmpeg_encoder(dst_mp4: Path) -> subprocess.Popen:
    dst_mp4.parent.mkdir(parents=True, exist_ok=True)
    return subprocess.Popen(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0",
            "-c:v", "libx264", "-crf", "17", "-preset", "fast",
            "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-video_track_timescale", "30000",
            str(dst_mp4),
        ],
        stdin=subprocess.PIPE,
    )


def render_comparison_table(spec: dict, dst_mp4: Path, preview_jpg: Path | None = None) -> Path:
    """Render an animated 2-column comparison/etymology table using sans-serif Unicode arrows (never missing glyphs)."""
    from PIL import Image, ImageDraw

    dur_s = float(spec.get("duration_s", 10.0))
    n_frames = int(round(dur_s * FPS))
    accent = _hex_rgb(spec.get("accent_hex", "#D9A441"))
    bg_col = (18, 17, 15)
    ivory = (242, 236, 224)
    muted = (176, 168, 152)

    f_title = load_pil_font(44, "serif_bold")
    f_sub = load_pil_font(22, "regular")
    f_col = load_pil_font(24, "bold")
    f_term = load_pil_font(34, "bold")
    f_desc = load_pil_font(20, "regular")
    f_arrow = load_pil_font(40, "bold")  # sans-serif guarantees crisp Unicode '→'
    f_foot = load_pil_font(18, "regular")

    rows = spec.get("rows", [])
    headers = spec.get("columns", ["SOURCE", "ADAPTATION"])
    proc = _start_ffmpeg_encoder(dst_mp4)
    assert proc.stdin is not None

    mid_frame = n_frames // 2
    for fi in range(n_frames):
        t = fi / FPS
        img = Image.new("RGB", (W, H), bg_col)
        d = ImageDraw.Draw(img)
        d.rectangle([90, 68, W - 90, 71], fill=accent)
        d.text((90, 88), spec.get("title", ""), font=f_title, fill=ivory)
        d.text((90, 144), spec.get("subtitle", ""), font=f_sub, fill=muted)

        d.text((130, 212), headers[0], font=f_col, fill=accent)
        d.text((1080, 212), headers[1], font=f_col, fill=accent)
        d.rectangle([130, 248, 860, 250], fill=(70, 65, 56))
        d.rectangle([1080, 248, 1790, 250], fill=(70, 65, 56))

        n_rows = max(1, len(rows))
        step_y = min(155, int(680 / n_rows))
        for r_idx, row in enumerate(rows):
            appear_t = 0.6 + r_idx * ((dur_s * 0.52) / n_rows)
            if t < appear_t:
                continue
            alpha = min(1.0, (t - appear_t) / 0.5)
            y = 280 + r_idx * step_y
            c_main = tuple(int(bg_col[k] + (ivory[k] - bg_col[k]) * alpha) for k in range(3))
            c_sub = tuple(int(bg_col[k] + (muted[k] - bg_col[k]) * alpha) for k in range(3))
            c_acc = tuple(int(bg_col[k] + (accent[k] - bg_col[k]) * alpha) for k in range(3))

            d.rectangle([120, y - 8, 870, y + step_y - 26], fill=(28, 26, 23))
            d.rectangle([1070, y - 8, 1800, y + step_y - 26], fill=(28, 26, 23))
            d.text((144, y + 6), row["left_title"], font=f_term, fill=c_acc)
            d.text((144, y + 52), row.get("left_sub", ""), font=f_desc, fill=c_sub)
            d.text((948, y + 18), "→", font=f_arrow, fill=c_acc)
            d.text((1094, y + 6), row["right_title"], font=f_term, fill=c_main)
            d.text((1094, y + 52), row.get("right_sub", ""), font=f_desc, fill=c_sub)

        if spec.get("footer"):
            d.text((90, H - 46), spec["footer"], font=f_foot, fill=(135, 130, 120))
        if preview_jpg and fi == mid_frame:
            img.save(preview_jpg, quality=90)
        proc.stdin.write(img.tobytes())

    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"FFmpeg comparison_table render failed: {dst_mp4}")
    return dst_mp4


def render_cycle_diagram(spec: dict, dst_mp4: Path, preview_jpg: Path | None = None) -> Path:
    """Render an animated 4-stage cyclic diagram (top, right, bottom, left) with central hub."""
    from PIL import Image, ImageDraw

    dur_s = float(spec.get("duration_s", 9.0))
    n_frames = int(round(dur_s * FPS))
    accent = _hex_rgb(spec.get("accent_hex", "#D9A441"))
    bg_col = (16, 16, 18)
    ivory = (242, 236, 224)
    muted = (176, 168, 152)

    f_title = load_pil_font(42, "serif_bold")
    f_sub = load_pil_font(22, "regular")
    f_node = load_pil_font(26, "bold")
    f_desc = load_pil_font(19, "regular")
    f_hub = load_pil_font(28, "serif_bold")
    f_foot = load_pil_font(18, "regular")

    nodes = spec.get("nodes", [])[:4]
    cx, cy = W // 2, H // 2 + 45
    positions = [(cx, cy - 260), (cx + 460, cy), (cx, cy + 260), (cx - 460, cy)]

    proc = _start_ffmpeg_encoder(dst_mp4)
    assert proc.stdin is not None
    mid_frame = int(n_frames * 0.75)

    for fi in range(n_frames):
        t = fi / FPS
        img = Image.new("RGB", (W, H), bg_col)
        d = ImageDraw.Draw(img)
        d.text((90, 62), spec.get("title", ""), font=f_title, fill=ivory)
        d.text((90, 114), spec.get("subtitle", ""), font=f_sub, fill=muted)

        # Cycle ellipse ring
        d.ellipse([cx - 420, cy - 245, cx + 420, cy + 245], outline=(62, 56, 46), width=3)

        # Central hub
        hub_t = spec.get("center_title", "")
        hub_s = spec.get("center_sub", "")
        bb = d.textbbox((0, 0), hub_t, font=f_hub)
        d.text((cx - (bb[2] - bb[0]) // 2, cy - 24), hub_t, font=f_hub, fill=accent)
        if hub_s:
            bb2 = d.textbbox((0, 0), hub_s, font=f_desc)
            d.text((cx - (bb2[2] - bb2[0]) // 2, cy + 14), hub_s, font=f_desc, fill=muted)

        for idx, (node, (nx, ny)) in enumerate(zip(nodes, positions)):
            appear_t = 0.5 + idx * ((dur_s * 0.55) / max(1, len(nodes)))
            if t < appear_t:
                continue
            alpha = min(1.0, (t - appear_t) / 0.45)
            bw, bh = 360, 116
            x0, y0 = nx - bw // 2, ny - bh // 2
            c_acc = tuple(int(bg_col[k] + (accent[k] - bg_col[k]) * alpha) for k in range(3))
            c_txt = tuple(int(bg_col[k] + (ivory[k] - bg_col[k]) * alpha) for k in range(3))
            d.rectangle([x0, y0, x0 + bw, y0 + bh], fill=(28, 26, 23), outline=c_acc, width=2)
            d.text((x0 + 20, y0 + 18), node["title"], font=f_node, fill=c_acc)
            d.text((x0 + 20, y0 + 56), node.get("subtitle", ""), font=f_desc, fill=c_txt)

        if spec.get("footer"):
            d.text((90, H - 46), spec["footer"], font=f_foot, fill=(135, 130, 120))
        if preview_jpg and fi == mid_frame:
            img.save(preview_jpg, quality=90)
        proc.stdin.write(img.tobytes())

    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"FFmpeg cycle_diagram render failed: {dst_mp4}")
    return dst_mp4


def render_animated_map(spec: dict, dst_mp4: Path, geo_cache: Path, preview_jpg: Path | None = None) -> Path:
    """Render an animated regional map from Natural Earth 50m PD GeoJSON with progressive routes & markers."""
    import numpy as np
    from PIL import Image, ImageDraw

    land_path, borders_path = ensure_natural_earth(geo_cache)
    land_gj = json.loads(land_path.read_text(encoding="utf-8"))
    borders_gj = json.loads(borders_path.read_text(encoding="utf-8"))

    lon0, lon1, lat0, lat1 = spec["bounds"]
    dur_s = float(spec.get("duration_s", 9.0))
    n_frames = int(round(dur_s * FPS))
    accent = _hex_rgb(spec.get("accent_hex", "#D9A441"))
    sea_col = (18, 24, 30)
    land_col = (38, 36, 31)
    border_col = (74, 70, 62)

    def proj(lon: float, lat: float) -> tuple[float, float]:
        x = (lon - lon0) / (lon1 - lon0) * W
        y = (1.0 - (lat - lat0) / (lat1 - lat0)) * H
        return x, y

    # Pre-render static Natural Earth basemap once (ultra-fast per-frame animation!)
    base = Image.new("RGB", (W, H), sea_col)
    bd = ImageDraw.Draw(base)
    for feat in land_gj.get("features", []):
        geom = feat.get("geometry") or {}
        gtype = geom.get("type")
        polys = [geom["coordinates"]] if gtype == "Polygon" else (geom.get("coordinates") or [] if gtype == "MultiPolygon" else [])
        for poly in polys:
            if not poly:
                continue
            pts = [proj(p[0], p[1]) for p in poly[0]]
            if len(pts) >= 3:
                bd.polygon(pts, fill=land_col, outline=(62, 58, 50))
    for feat in borders_gj.get("features", []):
        geom = feat.get("geometry") or {}
        gtype = geom.get("type")
        lines = [geom["coordinates"]] if gtype == "LineString" else (geom.get("coordinates") or [] if gtype == "MultiLineString" else [])
        for ln in lines:
            pts = [proj(p[0], p[1]) for p in ln]
            if len(pts) >= 2:
                bd.line(pts, fill=border_col, width=2)

    # Subtle header band
    bd.rectangle([0, 0, W, 118], fill=(12, 13, 17))
    bd.rectangle([0, 118, W, 121], fill=accent)
    f_title = load_pil_font(36, "serif_bold")
    f_sub = load_pil_font(20, "regular")
    f_lbl = load_pil_font(22, "bold")
    f_lbl_s = load_pil_font(17, "regular")
    f_foot = load_pil_font(17, "regular")

    bd.text((54, 22), spec.get("title", ""), font=f_title, fill=(242, 236, 224))
    bd.text((54, 72), spec.get("subtitle", ""), font=f_sub, fill=(185, 178, 165))
    if spec.get("footer"):
        bd.text((54, H - 38), spec["footer"], font=f_foot, fill=(140, 136, 128))

    routes = spec.get("routes", [])
    markers = spec.get("markers", [])
    proc = _start_ffmpeg_encoder(dst_mp4)
    assert proc.stdin is not None
    preview_fi = int(n_frames * 0.78)

    for fi in range(n_frames):
        t = fi / FPS
        frame = base.copy()
        d = ImageDraw.Draw(frame)

        # Progressive animated routes
        for route in routes:
            r_col = _hex_rgb(route.get("color", spec.get("accent_hex", "#D9A441")))
            pts = [proj(p[0], p[1]) for p in route["points"]]
            st_t = float(route.get("start_s", 0.6))
            en_t = float(route.get("end_s", dur_s * 0.65))
            prog = max(0.0, min(1.0, (t - st_t) / max(0.1, en_t - st_t)))
            if prog <= 0.0 or len(pts) < 2:
                continue
            segs = []
            tot_len = 0.0
            for a, b in zip(pts[:-1], pts[1:]):
                dist = math.hypot(b[0] - a[0], b[1] - a[1])
                segs.append((a, b, dist))
                tot_len += dist
            target_d = tot_len * prog
            drawn = 0.0
            for a, b, dist in segs:
                if drawn + dist <= target_d:
                    d.line([a, b], fill=r_col, width=5)
                    drawn += dist
                else:
                    frac = max(0.0, (target_d - drawn) / max(1e-6, dist))
                    mid = (a[0] + (b[0] - a[0]) * frac, a[1] + (b[1] - a[1]) * frac)
                    d.line([a, mid], fill=r_col, width=5)
                    break

        # Progressive markers with pulsing ring
        for idx, mk in enumerate(markers):
            appear_t = float(mk.get("appear_s", 0.5 + idx * 0.8))
            if t < appear_t:
                continue
            mx, my = proj(mk["lon"], mk["lat"])
            m_col = _hex_rgb(mk.get("color", spec.get("accent_hex", "#D9A441")))
            pulse = 10 + 4 * math.sin((t - appear_t) * 4.0)
            d.ellipse([mx - pulse, my - pulse, mx + pulse, my + pulse], outline=m_col, width=2)
            d.ellipse([mx - 6, my - 6, mx + 6, my + 6], fill=m_col, outline=(18, 18, 22), width=2)
            dx = int(mk.get("dx", 16))
            dy = int(mk.get("dy", -18))
            lbl = mk["label"]
            bb = d.textbbox((0, 0), lbl, font=f_lbl)
            lw, lh = bb[2] - bb[0], bb[3] - bb[1]
            bx, by = int(mx + dx), int(my + dy)
            d.rectangle([bx - 8, by - 4, bx + lw + 10, by + lh + 6], fill=(14, 15, 20))
            d.text((bx, by), lbl, font=f_lbl, fill=(242, 236, 224))
            if mk.get("sublabel"):
                d.text((bx, by + lh + 8), mk["sublabel"], font=f_lbl_s, fill=(195, 188, 174))

        if preview_jpg and fi == preview_fi:
            frame.save(preview_jpg, quality=90)
        proc.stdin.write(frame.tobytes())

    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"FFmpeg map render failed: {dst_mp4}")
    return dst_mp4


def render_graphics_spec(spec_path: Path, out_dir: Path, geo_cache: Path = Path("work/geo"), preview_dir: Path | None = None) -> list[Path]:
    specs = json.loads(spec_path.read_text(encoding="utf-8"))
    if isinstance(specs, dict):
        specs = specs.get("graphics", [specs])
    out_dir.mkdir(parents=True, exist_ok=True)
    if preview_dir:
        preview_dir.mkdir(parents=True, exist_ok=True)
    created = []
    for sp in specs:
        gid = sp["id"]
        gtype = sp["type"]
        dst = out_dir / f"{gid}.mp4"
        prev = (preview_dir / f"{gid}_preview.jpg") if preview_dir else None
        if gtype == "map":
            render_animated_map(sp, dst, geo_cache, prev)
        elif gtype == "comparison_table":
            render_comparison_table(sp, dst, prev)
        elif gtype == "cycle_diagram":
            render_cycle_diagram(sp, dst, prev)
        else:
            raise ValueError(f"Unsupported graphics type '{gtype}' in {gid}")
        print(f"OK {gid} ({gtype}) -> {dst}", flush=True)
        created.append(dst)
    return created


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("spec", type=Path, help="Declarative graphics spec JSON")
    ap.add_argument("--out-dir", type=Path, default=Path("assets/visuals/maps_gfx"))
    ap.add_argument("--geo-cache", type=Path, default=Path("work/geo"))
    ap.add_argument("--preview-dir", type=Path, default=Path("work/sheets/maps_check"))
    args = ap.parse_args(argv)
    try:
        render_graphics_spec(args.spec, args.out_dir, args.geo_cache, args.preview_dir)
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
