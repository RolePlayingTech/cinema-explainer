"""Shared cross-platform helpers for Cinema Explainer tools (stdlib-first)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DEFAULT_USER_AGENT = "CinemaExplainerToolkit/1.0 (+https://github.com/RolePlayingTech/cinema-explainer)"

_FONT_CANDIDATES = {
    "regular": [
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ],
    "bold": [
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ],
    "serif": [
        r"C:\Windows\Fonts\georgia.ttf",
        r"C:\Windows\Fonts\times.ttf",
        "/System/Library/Fonts/Supplemental/Georgia.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    ],
    "serif_bold": [
        r"C:\Windows\Fonts\georgiab.ttf",
        r"C:\Windows\Fonts\timesbd.ttf",
        "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
    ],
    "mono": [
        r"C:\Windows\Fonts\consola.ttf",
        "/System/Library/Fonts/Menlo.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    ],
}


def find_font(style: str = "regular") -> str | None:
    """Return the first existing font path for the requested style across Windows/macOS/Linux."""
    for candidate in _FONT_CANDIDATES.get(style, _FONT_CANDIDATES["regular"]):
        if Path(candidate).is_file():
            return candidate
    return None


def load_pil_font(size: int, style: str = "regular"):
    """Load a PIL TrueType font with graceful fallback to default bitmap font."""
    from PIL import ImageFont

    path = find_font(style)
    if path:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.load_default()


def free_disk_gb(path: str | Path = ".") -> float:
    """Return free disk space in gigabytes for the filesystem containing path."""
    target = Path(path).resolve()
    while not target.exists() and target.parent != target:
        target = target.parent
    usage = shutil.disk_usage(target)
    return round(usage.free / (1024 ** 3), 2)


def ffprobe_json(path: str | Path, timeout: int = 30) -> dict:
    """Run ffprobe and return parsed format+streams JSON."""
    exe = shutil.which("ffprobe")
    if not exe:
        raise RuntimeError("ffprobe not found on PATH")
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Media file not found: {p}")
    proc = subprocess.run(
        [exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(p)],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {p}: {proc.stderr.strip()}")
    return json.loads(proc.stdout)


def parse_fps(rate_str: str | None) -> float:
    if not rate_str or rate_str == "0/0":
        return 0.0
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        d = float(den)
        return round(float(num) / d, 3) if d else 0.0
    return round(float(rate_str), 3)


def probe_summary(path: str | Path) -> dict:
    """Return a compact, context-friendly media summary dict."""
    p = Path(path)
    info = ffprobe_json(p)
    fmt = info.get("format", {})
    streams = info.get("streams", [])
    vs = next((s for s in streams if s.get("codec_type") == "video"), None)
    aus = next((s for s in streams if s.get("codec_type") == "audio"), None)
    summary = {
        "file": str(p),
        "format": fmt.get("format_name", ""),
        "duration_s": round(float(fmt.get("duration", 0.0)), 3),
        "size_mb": round(p.stat().st_size / (1024 * 1024), 2),
    }
    if vs:
        summary["video"] = {
            "codec": vs.get("codec_name", ""),
            "width": int(vs.get("width", 0)),
            "height": int(vs.get("height", 0)),
            "fps": parse_fps(vs.get("avg_frame_rate") or vs.get("r_frame_rate")),
            "pix_fmt": vs.get("pix_fmt", ""),
            "duration_s": round(float(vs.get("duration", summary["duration_s"])), 3),
        }
    if aus:
        summary["audio"] = {
            "codec": aus.get("codec_name", ""),
            "sample_rate": int(aus.get("sample_rate", 0)),
            "channels": int(aus.get("channels", 0)),
            "bit_rate": int(aus.get("bit_rate", 0)) if aus.get("bit_rate") else 0,
            "duration_s": round(float(aus.get("duration", summary["duration_s"])), 3),
        }
    return summary


def http_get_json(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: int = 30,
    retries: int = 3,
    backoff_s: float = 2.0,
) -> dict:
    """GET JSON with polite User-Agent and exponential backoff on HTTP 429/5xx."""
    hdrs = {"User-Agent": DEFAULT_USER_AGENT, "Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    last_err: Exception | None = None
    for attempt in range(retries):
        req = Request(url, headers=hdrs)
        try:
            with urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except HTTPError as exc:
            last_err = exc
            if exc.code in (429, 500, 502, 503, 504) and attempt + 1 < retries:
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                delay = float(retry_after) if retry_after and retry_after.isdigit() else backoff_s * (2 ** attempt)
                time.sleep(min(delay, 30.0))
                continue
            raise RuntimeError(f"HTTP {exc.code} for {url}") from None
        except (URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            last_err = exc
            if attempt + 1 < retries:
                time.sleep(backoff_s * (2 ** attempt))
                continue
            raise RuntimeError(f"Request failed for {url}: {exc}") from None
    raise RuntimeError(f"Request exhausted retries for {url}: {last_err}")


def http_download(
    url: str,
    dest: str | Path,
    headers: dict[str, str] | None = None,
    timeout: int = 120,
    retries: int = 3,
    backoff_s: float = 2.0,
    min_bytes: int = 512,
) -> Path:
    """Atomically download a remote file via a .part temp file with HTTP 429 retry."""
    dest_path = Path(dest)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    part_path = dest_path.with_suffix(dest_path.suffix + ".part")
    hdrs = {"User-Agent": DEFAULT_USER_AGENT}
    if headers:
        hdrs.update(headers)

    last_err: Exception | None = None
    for attempt in range(retries):
        req = Request(url, headers=hdrs)
        try:
            with urlopen(req, timeout=timeout) as resp:
                total = 0
                with open(part_path, "wb") as out_f:
                    while True:
                        chunk = resp.read(1024 * 128)
                        if not chunk:
                            break
                        out_f.write(chunk)
                        total += len(chunk)
                if total < min_bytes:
                    part_path.unlink(missing_ok=True)
                    raise RuntimeError(f"Downloaded file too small ({total} bytes) from {url}")
            os.replace(part_path, dest_path)
            return dest_path
        except HTTPError as exc:
            part_path.unlink(missing_ok=True)
            last_err = exc
            if exc.code in (429, 500, 502, 503, 504) and attempt + 1 < retries:
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                delay = float(retry_after) if retry_after and retry_after.isdigit() else backoff_s * (2 ** attempt)
                time.sleep(min(delay, 30.0))
                continue
            raise RuntimeError(f"HTTP {exc.code} downloading {url}") from None
        except (URLError, TimeoutError, OSError) as exc:
            part_path.unlink(missing_ok=True)
            last_err = exc
            if attempt + 1 < retries:
                time.sleep(backoff_s * (2 ** attempt))
                continue
            raise RuntimeError(f"Download failed for {url}: {exc}") from None
    raise RuntimeError(f"Download exhausted retries for {url}: {last_err}")


def ytdlp_base_cmd() -> list[str]:
    """Build base yt-dlp command; auto-selects Node JS runtime on Windows to avoid deno UTF-8 path bugs."""
    exe = shutil.which("yt-dlp")
    if not exe:
        raise RuntimeError("yt-dlp not found on PATH")
    cmd = [exe]
    if os.name == "nt" and shutil.which("node"):
        cmd.extend(["--js-runtimes", "node"])
    return cmd
