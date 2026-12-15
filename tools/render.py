"""Zero-drift 1080p30 documentary renderer with resume, targeted shot re-renders, protective 4:3/portrait framing, and UTF-8 PIL overlays."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from tools.common import free_disk_gb, load_pil_font, probe_summary

W, H, FPS = 1920, 1080, 30
DEFAULT_CONFIG = {
    "channel_name": "Cinema Explainer",
    "accent_hex": "#D9A441",
    "title": "",
    "subtitle": "",
}


def hex_to_rgba(hex_str: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = hex_str.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def make_caption_png(caption: str, out_png: Path, accent_rgba: tuple[int, int, int, int]) -> Path:
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    f = load_pil_font(22, "regular")
    bb = draw.textbbox((0, 0), caption, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    px, py = 16, 10
    x0, y0 = 54, H - 52 - th - 2 * py
    x1, y1 = x0 + tw + 2 * px + 6, y0 + th + 2 * py
    draw.rectangle([x0, y0, x1, y1], fill=(14, 15, 20, 195))
    draw.rectangle([x0, y0, x0 + 4, y1], fill=accent_rgba)
    draw.text((x0 + px + 4, y0 + py - 2), caption, font=f, fill=(242, 238, 228, 255))
    img.save(out_png)
    return out_png


def make_banner_png(banner_text: str, out_png: Path, cfg: dict) -> Path:
    from PIL import Image, ImageDraw

    accent = hex_to_rgba(cfg.get("accent_hex", "#D9A441"))
    ivory = (242, 238, 228, 255)
    muted = (205, 198, 185, 230)
    channel = cfg.get("channel_name", "Cinema Explainer").upper()

    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    if banner_text == "TITLE_CARD":
        f_eye = load_pil_font(24, "bold")
        f_main = load_pil_font(64, "serif_bold")
        f_sub = load_pil_font(28, "regular")
        eye = " ".join(list(channel))
        main_t = (cfg.get("title") or channel).upper()
        sub_t = cfg.get("subtitle") or ""

        draw.rectangle([0, H // 2 - 140, W, H // 2 + 140], fill=(10, 11, 16, 150))
        for txt, font, y_pos, col in [
            (eye, f_eye, H // 2 - 102, accent),
            (main_t, f_main, H // 2 - 52, ivory),
            (sub_t, f_sub, H // 2 + 52, muted),
        ]:
            if not txt:
                continue
            bb = draw.textbbox((0, 0), txt, font=font)
            tw = bb[2] - bb[0]
            draw.text(((W - tw) // 2, y_pos), txt, font=font, fill=col)
        draw.rectangle([W // 2 - 180, H // 2 + 32, W // 2 + 180, H // 2 + 35], fill=accent)
    else:
        f_eye = load_pil_font(18, "bold")
        f_title = load_pil_font(34, "serif_bold")
        bb1 = draw.textbbox((0, 0), channel, font=f_eye)
        bb2 = draw.textbbox((0, 0), banner_text, font=f_title)
        box_w = max(bb1[2] - bb1[0], bb2[2] - bb2[0]) + 54
        box_h = 84
        x0, y0 = 60, 58
        draw.rectangle([x0, y0, x0 + box_w, y0 + box_h], fill=(14, 15, 20, 212))
        draw.rectangle([x0, y0, x0 + 6, y0 + box_h], fill=accent)
        draw.text((x0 + 24, y0 + 12), channel, font=f_eye, fill=accent)
        draw.text((x0 + 24, y0 + 36), banner_text, font=f_title, fill=ivory)

    img.save(out_png)
    return out_png


def render_still_ken_burns(
    src_img: Path,
    dst_clip: Path,
    n_frames: int,
    shot_idx: int,
    caption_png: Path | None,
    banner_png: Path | None,
    fade_in_s: float,
    fade_out_s: float,
    accent_rgb: tuple[int, int, int],
) -> None:
    """Jitter-free PIL/NumPy Ken Burns; portrait/square stills use dark blurred canvas + top-biased crop to protect faces."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter

    im = Image.open(src_img).convert("RGB")
    iw, ih = im.size
    aspect = iw / max(ih, 1)
    dur_s = n_frames / FPS
    is_portrait = aspect < 1.32

    if is_portrait:
        bg_scale = max(W / iw, H / ih)
        bg = im.resize((int(iw * bg_scale), int(ih * bg_scale)), Image.Resampling.LANCZOS)
        bx0, by0 = (bg.width - W) // 2, (bg.height - H) // 2
        bg = bg.crop((bx0, by0, bx0 + W, by0 + H)).filter(ImageFilter.GaussianBlur(28))
        bg_pil = Image.fromarray((np.asarray(bg, dtype=np.float32) * 0.24).astype(np.uint8))

        inner_scale = min(1480 / iw, 910 / ih)
        fw, fh = int(round(iw * inner_scale)), int(round(ih * inner_scale))
        px0, py0 = (W - fw) // 2, (H - fh) // 2 - 10
        hi_w, hi_h = int(round(fw * 1.10)), int(round(fh * 1.10))
        hi_im = im.resize((hi_w, hi_h), Image.Resampling.LANCZOS)
    else:
        base_scale = max(W / iw, H / ih) * 1.08
        hi_w, hi_h = int(round(iw * base_scale)), int(round(ih * base_scale))
        hi_im = im.resize((hi_w, hi_h), Image.Resampling.LANCZOS)

    cap_ov = Image.open(caption_png).convert("RGBA") if caption_png else None
    ban_ov = Image.open(banner_png).convert("RGBA") if banner_png else None

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0",
        "-c:v", "libx264", "-crf", "18", "-preset", "fast",
        "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-video_track_timescale", "30000",
        str(dst_clip),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None

    direction = 1 if (shot_idx % 2 == 0) else -1
    for fi in range(n_frames):
        t = fi / FPS
        p = fi / max(1, n_frames - 1)
        pe = 0.5 - 0.5 * float(np.cos(np.pi * p))

        if is_portrait:
            zoom = 1.00 + 0.055 * (pe if direction > 0 else (1.0 - pe))
            cw, ch = fw / zoom, fh / zoom
            cx = (hi_w - cw) * 0.5
            cy = (hi_h - ch) * 0.35
            inner = hi_im.transform((fw, fh), Image.Transform.EXTENT, (cx, cy, cx + cw, cy + ch), resample=Image.Resampling.BICUBIC)
            frame = bg_pil.copy()
            draw = ImageDraw.Draw(frame)
            draw.rectangle([px0 - 3, py0 - 3, px0 + fw + 3, py0 + fh + 3], outline=accent_rgb, width=2)
            frame.paste(inner, (px0, py0))
        else:
            zoom = 1.00 + 0.06 * (pe if direction > 0 else (1.0 - pe))
            max_z = min(hi_w / W, hi_h / H)
            cur_z = max_z / zoom
            crop_w, crop_h = W * cur_z, H * cur_z
            pan_x = (hi_w - crop_w) * (0.35 + 0.30 * (pe if direction > 0 else 1.0 - pe))
            pan_y = (hi_h - crop_h) * 0.38
            frame = hi_im.transform((W, H), Image.Transform.EXTENT, (pan_x, pan_y, pan_x + crop_w, pan_y + crop_h), resample=Image.Resampling.BICUBIC)

        if cap_ov is not None or ban_ov is not None:
            fr_rgba = frame.convert("RGBA")
            if cap_ov is not None:
                ak = min(1.0, t / 0.25, max(0.0, (dur_s - t) / 0.25))
                if ak > 0.01:
                    ov = cap_ov
                    if ak < 0.999:
                        r, g, b, a = ov.split()
                        ov = Image.merge("RGBA", (r, g, b, a.point(lambda v: int(v * ak))))
                    fr_rgba = Image.alpha_composite(fr_rgba, ov)
            if ban_ov is not None and 0.15 <= t <= 3.9:
                ak = min(1.0, (t - 0.15) / 0.3, max(0.0, (3.9 - t) / 0.35))
                if ak > 0.01:
                    ov = ban_ov
                    if ak < 0.999:
                        r, g, b, a = ov.split()
                        ov = Image.merge("RGBA", (r, g, b, a.point(lambda v: int(v * ak))))
                    fr_rgba = Image.alpha_composite(fr_rgba, ov)
            frame = fr_rgba.convert("RGB")

        mult = 1.0
        if fade_in_s > 0 and t < fade_in_s:
            mult = min(mult, t / fade_in_s)
        if fade_out_s > 0 and (dur_s - t) < fade_out_s:
            mult = min(mult, max(0.0, (dur_s - t) / fade_out_s))
        if mult < 0.999:
            proc.stdin.write((np.asarray(frame, dtype=np.float32) * mult).astype(np.uint8).tobytes())
        else:
            proc.stdin.write(frame.tobytes())

    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"FFmpeg still render failed: {dst_clip}")


def render_video_shot(
    shot: dict,
    dst_clip: Path,
    n_frames: int,
    caption_png: Path | None,
    banner_png: Path | None,
    fade_in_s: float,
    fade_out_s: float,
) -> None:
    src = Path(shot["file"])
    vinfo = (probe_summary(src).get("video") or {})
    sw, sh = vinfo.get("width", W), vinfo.get("height", H)
    aspect = sw / max(sh, 1)
    dur_s = n_frames / FPS
    src_start = float(shot.get("start_s", 0.0))

    inputs = ["-ss", f"{src_start:.3f}", "-i", str(src)]
    idx_cap = idx_ban = None
    nxt = 1
    if caption_png:
        inputs += ["-loop", "1", "-t", f"{dur_s:.3f}", "-i", str(caption_png)]
        idx_cap = nxt
        nxt += 1
    if banner_png:
        inputs += ["-loop", "1", "-t", f"{dur_s:.3f}", "-i", str(banner_png)]
        idx_ban = nxt
        nxt += 1

    if aspect < 1.55 and shot.get("kind") == "archival_video":
        fc = (
            f"[0:v]fps={FPS},trim=end_frame={n_frames},setpts=PTS-STARTPTS,split=2[bg][fg];"
            f"[bg]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},gblur=sigma=28,eq=brightness=-0.20:saturation=0.55[bgb];"
            f"[fg]scale={W}:{H}:force_original_aspect_ratio=decrease[fgb];"
            f"[bgb][fgb]overlay=(W-w)/2:(H-h)/2,setsar=1[base]"
        )
    else:
        fc = (
            f"[0:v]fps={FPS},trim=end_frame={n_frames},setpts=PTS-STARTPTS,"
            f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1[base]"
        )

    cur = "base"
    if idx_cap is not None:
        fo = max(0.0, dur_s - 0.25)
        fc += f";[{idx_cap}:v]format=rgba,fade=t=in:st=0:d=0.25:alpha=1,fade=t=out:st={fo:.3f}:d=0.25:alpha=1[capov];[{cur}][capov]overlay=0:0:shortest=1[vcap]"
        cur = "vcap"
    if idx_ban is not None:
        is_title = shot.get("act_banner") == "TITLE_CARD"
        st_b = 1.0 if is_title else 0.15
        en_b = min(dur_s - 0.5, 6.2) if is_title else min(dur_s - 0.35, 3.8)
        d_b = max(0.3, en_b - st_b)
        fc += f";[{idx_ban}:v]format=rgba,fade=t=in:st={st_b:.3f}:d=0.35:alpha=1,fade=t=out:st={st_b+d_b:.3f}:d=0.35:alpha=1[banov];[{cur}][banov]overlay=0:0:shortest=1[vban]"
        cur = "vban"

    fades = []
    if fade_in_s > 0:
        fades.append(f"fade=t=in:st=0:d={fade_in_s:.3f}")
    if fade_out_s > 0:
        fades.append(f"fade=t=out:st={max(0.0, dur_s - fade_out_s):.3f}:d={fade_out_s:.3f}")
    if fades:
        fc += f";[{cur}]{','.join(fades)}[vout]"
        cur = "vout"

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        *inputs,
        "-filter_complex", fc,
        "-map", f"[{cur}]",
        "-an", "-frames:v", str(n_frames),
        "-c:v", "libx264", "-crf", "18", "-preset", "fast",
        "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-video_track_timescale", "30000",
        str(dst_clip),
    ]
    subprocess.run(cmd, check=True)


def render_episode(
    shotlist_path: Path,
    audio_path: Path | None,
    out_mp4: Path,
    work_dir: Path = Path("work"),
    config_path: Path | None = None,
    only_shots: set[str] | None = None,
    force: bool = False,
    min_free_gb: float = 1.5,
) -> Path:
    free_gb = free_disk_gb(out_mp4.parent)
    if free_gb < min_free_gb:
        raise RuntimeError(f"Insufficient free disk space: {free_gb:.2f} GB < required {min_free_gb:.2f} GB")

    cfg = dict(DEFAULT_CONFIG)
    if config_path and config_path.is_file():
        cfg.update(json.loads(config_path.read_text(encoding="utf-8")))
    accent_rgba = hex_to_rgba(cfg["accent_hex"])
    accent_rgb = accent_rgba[:3]

    raw = json.loads(shotlist_path.read_text(encoding="utf-8"))
    shots = raw.get("shots", raw) if isinstance(raw, dict) else raw

    clips_dir = work_dir / "clips"
    ov_dir = work_dir / "overlays"
    clips_dir.mkdir(parents=True, exist_ok=True)
    ov_dir.mkdir(parents=True, exist_ok=True)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    # Identify chunk boundaries for smooth 0.30s act fades
    first_in_chunk, last_in_chunk, seen = set(), set(), {}
    for i, s in enumerate(shots):
        cid = s.get("chunk_id", "chunk_00")
        if cid not in seen:
            first_in_chunk.add(i)
        seen[cid] = i
    last_in_chunk.update(seen.values())

    concat_lines: list[str] = []
    total_frames = 0
    cursor_s = 0.0

    for i, s in enumerate(shots):
        sid = s.get("shot_id", f"shot_{i+1:03d}")
        tl_s = float(s.get("timeline_start_s", cursor_s))
        tl_e = float(s.get("timeline_end_s", tl_s + float(s["shot_dur"])))
        cursor_s = tl_e
        n_frames = max(1, round(tl_e * FPS) - round(tl_s * FPS))
        total_frames += n_frames
        dst_clip = clips_dir / f"{sid}.mp4"
        concat_lines.append(f"file '{dst_clip.resolve().as_posix()}'")

        if only_shots is not None:
            if sid not in only_shots:
                continue
        elif not force and dst_clip.exists() and dst_clip.stat().st_size > 20480:
            continue

        cap_png = make_caption_png(s["caption"], ov_dir / f"{sid}_cap.png", accent_rgba) if s.get("caption") else None
        ban_png = make_banner_png(s["act_banner"], ov_dir / f"{sid}_ban.png", cfg) if s.get("act_banner") else None

        fade_in = 0.50 if i == 0 else (0.30 if i in first_in_chunk else 0.0)
        fade_out = 1.20 if i == len(shots) - 1 else (0.30 if i in last_in_chunk else 0.0)

        if s.get("kind") == "archival_still":
            render_still_ken_burns(Path(s["file"]), dst_clip, n_frames, i, cap_png, ban_png, fade_in, fade_out, accent_rgb)
        else:
            render_video_shot(s, dst_clip, n_frames, cap_png, ban_png, fade_in, fade_out)
        print(f"[{i+1:3d}/{len(shots)}] Rendered {sid} ({s.get('kind')}, {n_frames}f = {n_frames/FPS:.2f}s)", flush=True)

    concat_file = work_dir / "clips_concat.txt"
    concat_file.write_text("\n".join(concat_lines), encoding="utf-8")

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat_file)]
    if audio_path and audio_path.is_file():
        cmd += ["-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy"]
        if audio_path.suffix.lower() in (".m4a", ".aac"):
            cmd += ["-c:a", "copy"]
        else:
            cmd += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
        cmd += ["-shortest"]
    else:
        cmd += ["-map", "0:v:0", "-c:v", "copy", "-an"]
    cmd += ["-movflags", "+faststart", str(out_mp4)]

    print(f"Muxing {len(shots)} clips ({total_frames} frames = {total_frames/FPS:.2f}s) -> {out_mp4}", flush=True)
    subprocess.run(cmd, check=True)
    print(f"DONE -> {out_mp4} ({out_mp4.stat().st_size / (1024*1024):.2f} MB)", flush=True)
    return out_mp4


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("shotlist", type=Path)
    ap.add_argument("--audio", type=Path, default=None, help="Master audio (.m4a or .wav)")
    ap.add_argument("--out", type=Path, required=True, help="Output 1080p30 MP4 path")
    ap.add_argument("--work-dir", type=Path, default=Path("work"))
    ap.add_argument("--config", type=Path, default=None, help="Channel branding JSON")
    ap.add_argument("--shots", nargs="*", default=None, help="Re-render only these shot_ids and remux")
    ap.add_argument("--force", action="store_true", help="Re-render all shots even if cached in work/clips")
    ap.add_argument("--min-free-gb", type=float, default=1.5)
    args = ap.parse_args(argv)
    try:
        only = set(args.shots) if args.shots else None
        render_episode(args.shotlist, args.audio, args.out, args.work_dir, args.config, only, args.force, args.min_free_gb)
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
