"""Audio & script production pipeline: script chunking + anti-slop audit, ElevenLabs MCP download, Whisper alignment + SRT, and EBU R128 broadcast mixing."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import wave
from difflib import SequenceMatcher
from pathlib import Path

from tools.common import http_download, probe_summary

TARGET_SR = 48000

BANNED_CLICHES = {
    "pl": [
        "wyobraź sobie",
        "ale to nie wszystko",
        "co ciekawe",
        "historia zatoczyła koło",
        "nie jest przypadkiem",
        "nazwa nie jest przypadkowa",
        "przyjrzyjmy się bliżej",
        "w dzisiejszym odcinku",
    ],
    "en": [
        "in a world where",
        "but that's not all",
        "let's dive in",
        "buckle up",
        "delve into",
        "history repeats itself",
        "needless to say",
        "what's even more interesting",
    ],
}

TAG_RE = re.compile(r"\[[a-zA-Z\s_-]{2,32}\]")


def strip_v4_tags(text: str) -> str:
    cleaned = TAG_RE.sub("", text)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r" ([.,;:!?])", r"\1", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return "\n".join(line.strip() for line in cleaned.splitlines()).strip()


def audit_script_text(text: str, lang: str = "pl") -> dict:
    low = text.lower()
    cliches = [p for p in BANNED_CLICHES.get(lang, []) if p in low]
    has_ssml = bool(re.search(r"<\s*(break|speak|prosody)\b", low))
    return {"cliches": cliches, "has_unsupported_ssml": has_ssml}


def parse_script_chunks(md_text: str, lang: str = "pl", max_chars: int = 2300) -> tuple[list[dict], list[str]]:
    """
    Parse markdown script sections headed by `### Chunk ...` or `### ...` into vo_chunks records.
    If no `###` narration headings exist, splits on `---` dividers.
    """
    # Optional marker: if `## II.` or `## Script` exists, parse from there onward
    body = md_text
    m_start = re.search(r"(?m)^##\s+(?:II\.|Script|Narration|Pełny tekst)", md_text)
    if m_start:
        body = md_text[m_start.end() :]

    sections = re.split(r"(?m)^###\s+", body)
    chunks: list[dict] = []
    warnings: list[str] = []

    raw_blocks: list[tuple[str, str]] = []
    if len(sections) > 1:
        for sec in sections[1:]:
            lines = sec.strip().splitlines()
            title = lines[0].strip() if lines else f"Segment {len(raw_blocks)}"
            content = "\n".join(lines[1:]).strip()
            content = re.sub(r"(?m)^---\s*$", "", content).strip()
            if content:
                raw_blocks.append((title, content))
    else:
        for idx, part in enumerate(re.split(r"(?m)^---\s*$", body)):
            part = part.strip()
            if part:
                raw_blocks.append((f"Segment {idx}", part))

    for idx, (title, raw_prompt) in enumerate(raw_blocks):
        cid = f"chunk_{idx:02d}"
        clean = strip_v4_tags(raw_prompt)
        audit = audit_script_text(raw_prompt, lang=lang)
        if audit["has_unsupported_ssml"]:
            warnings.append(f"{cid}: contains SSML tags (<break>/<prosody>) unsupported by eleven_v4")
        for c in audit["cliches"]:
            warnings.append(f"{cid}: AI-slop cliché detected: '{c}'")
        if len(raw_prompt) > max_chars:
            warnings.append(f"{cid}: {len(raw_prompt)} chars exceeds recommended {max_chars} char limit")
        chunks.append({
            "chunk_id": cid,
            "act_title": title,
            "clean_text": clean,
            "v4_prompt": raw_prompt,
            "word_count": len(clean.split()),
            "char_count": len(raw_prompt),
        })
    return chunks, warnings


def download_mcp_audio(status_json: Path, runs_json: Path, out_probe: Path | None = None) -> list[dict]:
    """Download all completed ElevenLabs MCP flow audio outputs and verify with ffprobe."""
    status = json.loads(status_json.read_text(encoding="utf-8"))
    runs = json.loads(runs_json.read_text(encoding="utf-8"))
    if not status.get("all_completed"):
        pending = [g["id"] for g in status.get("generations", []) if g.get("status") != "completed"]
        raise RuntimeError(f"Flow status is not all_completed; pending/failed IDs: {pending}")

    links_by_id = {x["generation_id"]: x for x in status.get("generation_links", [])}
    gens_by_id = {x["id"]: x for x in status.get("generations", [])}
    media_by_id = {x["generation_id"]: x for x in status.get("media", [])}

    report = []
    for item in runs["items"]:
        gid = item["generation_id"]
        target = Path(item["target"])
        gen = gens_by_id.get(gid, {})
        link = links_by_id.get(gid, {})
        med = media_by_id.get(gid, {})
        urls = [u for u in (link.get("download_url"), gen.get("content_url"), med.get("master_url"), link.get("fallback_download_url")) if u]
        if not urls:
            raise RuntimeError(f"No download URL found for {item['id']} ({gid})")

        last_err: Exception | None = None
        for u in urls:
            try:
                http_download(u, target, min_bytes=1000)
                last_err = None
                break
            except Exception as exc:
                last_err = exc
        if last_err is not None:
            raise RuntimeError(f"Failed downloading {item['id']}: {last_err}")

        info = probe_summary(target)
        audio_info = info.get("audio") or {}
        if info["duration_s"] <= 0 or audio_info.get("sample_rate", 0) <= 0:
            raise RuntimeError(f"Invalid audio stream in {target}")
        rec = {
            "id": item["id"],
            "category": item.get("category", "audio"),
            "target": str(target),
            "generation_id": gid,
            "credits": (gen.get("price") or {}).get("credits"),
            "duration_s": info["duration_s"],
            "sample_rate": audio_info.get("sample_rate", 0),
            "channels": audio_info.get("channels", 0),
        }
        report.append(rec)
        print(f"OK {rec['id']:28s} -> {rec['duration_s']:7.2f}s ({rec['sample_rate']}Hz)", flush=True)

    if out_probe:
        out_probe.parent.mkdir(parents=True, exist_ok=True)
        out_probe.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def fmt_srt_time(t: float) -> str:
    t = max(0.0, t)
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def wrap_subtitle(text: str, max_chars: int = 42) -> str:
    words = text.split()
    lines, cur = [], ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if len(cand) <= max_chars:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) <= 2:
        return "\n".join(lines)
    mid = len(text) // 2
    split_at = min((i for i, ch in enumerate(text) if ch == " "), key=lambda i: abs(i - mid), default=mid)
    return text[:split_at].strip() + "\n" + text[split_at + 1 :].strip()


def align_clean_words_to_whisper(clean_text: str, whisper_words: list[dict], chunk_dur_s: float) -> list[dict]:
    """Map authoritative clean_text spelling onto faster-whisper word timestamps via SequenceMatcher."""
    clean_tokens = clean_text.split()
    if not clean_tokens:
        return []
    a = [re.sub(r"\W+", "", t.lower()) for t in clean_tokens]
    b = [re.sub(r"\W+", "", w["word"].lower()) for w in whisper_words]

    sm = SequenceMatcher(None, a, b, autojunk=False)
    mapped: list[dict | None] = [None] * len(clean_tokens)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                ww = whisper_words[j1 + k]
                t0, t1 = float(ww["start"]), float(ww["end"])
                mapped[i1 + k] = {"word": clean_tokens[i1 + k], "start": t0, "end": max(t0 + 0.04, t1)}
        elif tag == "replace" and (i2 - i1) > 0 and (j2 - j1) > 0:
            span_s, span_e = float(whisper_words[j1]["start"]), float(whisper_words[j2 - 1]["end"])
            n = i2 - i1
            for k in range(n):
                t0 = span_s + (span_e - span_s) * (k / n)
                t1 = span_s + (span_e - span_s) * ((k + 1) / n)
                mapped[i1 + k] = {"word": clean_tokens[i1 + k], "start": t0, "end": max(t0 + 0.04, t1)}

    i = 0
    while i < len(mapped):
        if mapped[i] is not None:
            i += 1
            continue
        j = i
        while j < len(mapped) and mapped[j] is None:
            j += 1
        left_t = mapped[i - 1]["end"] if i > 0 else 0.0
        right_t = mapped[j]["start"] if j < len(mapped) else chunk_dur_s
        if right_t <= left_t:
            right_t = min(chunk_dur_s, left_t + 0.25 * (j - i))
        weights = [max(1, len(clean_tokens[k])) for k in range(i, j)]
        tot_w = sum(weights)
        cur_t = left_t
        for k, w_len in zip(range(i, j), weights):
            step = (right_t - left_t) * (w_len / tot_w)
            mapped[k] = {"word": clean_tokens[k], "start": cur_t, "end": max(cur_t + 0.03, cur_t + step)}
            cur_t += step
        i = j

    out = []
    for m in mapped:
        assert m is not None
        st = max(0.0, min(chunk_dur_s - 0.04, round(m["start"], 3)))
        en = max(st + 0.03, min(chunk_dur_s, round(m["end"], 3)))
        out.append({"word": m["word"], "start": st, "end": en})
    return out


def build_srt_cues(global_words: list[dict], max_chars_line: int = 42) -> list[tuple[float, float, str]]:
    cues: list[tuple[float, float, str]] = []
    cur: list[dict] = []
    for gw in global_words:
        cur.append(gw)
        joined = " ".join(x["word"] for x in cur)
        ends_sent = gw["word"].endswith((".", "?", "!", "…", "”", '"'))
        ends_clause = gw["word"].endswith((",", "—", "–", ";", ":"))
        if (ends_sent and len(cur) >= 3) or (ends_clause and len(joined) >= 42) or len(joined) >= 68 or len(cur) >= 11:
            st = cur[0]["start"]
            en = max(st + 0.6, cur[-1]["end"] + 0.08)
            cues.append((st, en, wrap_subtitle(joined, max_chars_line)))
            cur = []
    if cur:
        joined = " ".join(x["word"] for x in cur)
        st = cur[0]["start"]
        en = max(st + 0.6, cur[-1]["end"] + 0.08)
        cues.append((st, en, wrap_subtitle(joined, max_chars_line)))
    return cues


def align_vo(
    chunks_json: Path,
    vo_dir: Path,
    out_wav: Path,
    out_json: Path,
    out_srt: Path,
    lang: str = "pl",
    whisper_model: str = "small",
    intro_s: float = 0.40,
    pause_s: float = 1.00,
    outro_s: float = 2.50,
) -> dict:
    """Decode VO chunks, run faster-whisper verification + alignment, build vo_master.wav & clean SRT."""
    import numpy as np
    from faster_whisper import WhisperModel

    chunks = json.loads(chunks_json.read_text(encoding="utf-8"))
    print(f"Loading faster-whisper ({whisper_model}, cpu, int8)...", flush=True)
    model = WhisperModel(whisper_model, device="cpu", compute_type="int8")

    tmp_dir = out_wav.parent / "_vo_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    master_parts = [np.zeros((int(intro_s * TARGET_SR), 2), dtype=np.int16)]
    cursor_s = intro_s
    alignment = {
        "intro_silence_s": intro_s,
        "inter_chunk_pause_s": pause_s,
        "outro_silence_s": outro_s,
        "chunks": [],
    }
    all_cues: list[tuple[float, float, str]] = []

    for idx, ch in enumerate(chunks):
        cid = ch["chunk_id"]
        src_audio = vo_dir / f"{cid}.mp3"
        if not src_audio.exists():
            src_audio = vo_dir / f"{cid}.wav"
        raw_wav = tmp_dir / f"{cid}_raw.wav"
        trim_wav = tmp_dir / f"{cid}.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src_audio), "-ac", "2", "-ar", str(TARGET_SR), "-c:a", "pcm_s16le", str(raw_wav)],
            check=True,
        )
        with wave.open(str(raw_wav), "rb") as w:
            arr = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).reshape(-1, 2)
        mono_abs = np.max(np.abs(arr), axis=1)
        nz = np.where(mono_abs > 85)[0]
        if len(nz):
            margin = int(0.12 * TARGET_SR)
            s0 = max(0, int(nz[0]) - margin)
            s1 = min(len(arr), int(nz[-1]) + 1 + margin)
            trimmed = arr[s0:s1]
        else:
            trimmed = arr
        with wave.open(str(trim_wav), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(TARGET_SR)
            w.writeframes(trimmed.tobytes())
        raw_wav.unlink(missing_ok=True)
        dur_s = round(len(trimmed) / TARGET_SR, 3)

        segs_iter, _ = model.transcribe(str(trim_wav), language=lang, word_timestamps=True, beam_size=3)
        w_words, w_parts = [], []
        for seg in segs_iter:
            w_parts.append(seg.text.strip())
            for ww in (seg.words or []):
                w_words.append({"word": ww.word.strip(), "start": float(ww.start), "end": float(ww.end)})
        whisper_text = " ".join(w_parts)
        ref_w = re.findall(r"\w+", ch["clean_text"].lower())
        hyp_w = re.findall(r"\w+", whisper_text.lower())
        sim = round(SequenceMatcher(None, ref_w, hyp_w).ratio(), 4)
        print(f"{cid}: {dur_s:.2f}s | Whisper sim={sim:.3f} ({len(hyp_w)}/{len(ref_w)} words)", flush=True)

        word_entries = align_clean_words_to_whisper(ch["clean_text"], w_words, dur_s)
        if word_entries and (word_entries[0]["start"] > 2.0 or word_entries[-1]["end"] < dur_s - 3.5):
            raise RuntimeError(f"Suspicious alignment span in {cid}: {word_entries[0]}..{word_entries[-1]} vs {dur_s}s")

        global_words = [
            {
                "word": w["word"],
                "local_start": w["start"],
                "local_end": w["end"],
                "start": round(cursor_s + w["start"], 3),
                "end": round(cursor_s + w["end"], 3),
            }
            for w in word_entries
        ]
        all_cues.extend(build_srt_cues(global_words))
        alignment["chunks"].append({
            "chunk_id": cid,
            "act_title": ch.get("act_title", cid),
            "timeline_start_s": round(cursor_s, 3),
            "timeline_end_s": round(cursor_s + dur_s, 3),
            "duration_s": dur_s,
            "whisper_similarity": sim,
            "whisper_text": whisper_text,
            "words": global_words,
        })
        master_parts.append(trimmed)
        cursor_s += dur_s
        if idx < len(chunks) - 1:
            master_parts.append(np.zeros((int(pause_s * TARGET_SR), 2), dtype=np.int16))
            cursor_s += pause_s
        trim_wav.unlink(missing_ok=True)

    master_parts.append(np.zeros((int(outro_s * TARGET_SR), 2), dtype=np.int16))
    cursor_s += outro_s
    alignment["total_duration_s"] = round(cursor_s, 3)

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(TARGET_SR)
        w.writeframes(np.vstack(master_parts).tobytes())

    srt_blocks = []
    for i, (st, en, txt) in enumerate(all_cues, 1):
        if i < len(all_cues) and en > all_cues[i][0] - 0.04:
            en = max(st + 0.35, all_cues[i][0] - 0.04)
        srt_blocks.append(f"{i}\n{fmt_srt_time(st)} --> {fmt_srt_time(en)}\n{txt}\n")
    out_srt.parent.mkdir(parents=True, exist_ok=True)
    out_srt.write_text("\n".join(srt_blocks), encoding="utf-8")
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(alignment, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"DONE -> {out_wav} ({alignment['total_duration_s']:.2f}s) | SRT cues: {len(all_cues)}", flush=True)
    return alignment


def _load_audio_f32(path: Path):
    import numpy as np

    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(TARGET_SR), "pipe:1"],
        capture_output=True, check=True,
    )
    return np.frombuffer(proc.stdout, dtype=np.float32).reshape(-1, 2).copy()


def _rms_norm(arr, target_dbfs: float):
    import numpy as np

    cur = float(np.sqrt(np.mean(arr ** 2) + 1e-12))
    return arr * ((10.0 ** (target_dbfs / 20.0)) / cur)


def _apply_fade(seg, fi_s: float, fo_s: float):
    import numpy as np

    seg = seg.copy()
    n_in = min(len(seg), int(fi_s * TARGET_SR))
    n_out = min(len(seg), int(fo_s * TARGET_SR))
    if n_in > 0:
        seg[:n_in] *= np.linspace(0.0, 1.0, n_in, dtype=np.float32)[:, None]
    if n_out > 0:
        seg[-n_out:] *= np.linspace(1.0, 0.0, n_out, dtype=np.float32)[:, None]
    return seg


def _duck_envelope(vo, duck_gain: float = 0.085, idle_gain: float = 0.28):
    import numpy as np

    mono = np.abs(vo).mean(axis=1)
    hop = TARGET_SR // 50
    n_bins = (len(mono) + hop - 1) // hop
    padded = np.pad(mono, (0, n_bins * hop - len(mono)))
    bin_rms = np.sqrt(np.mean(padded.reshape(n_bins, hop) ** 2, axis=1) + 1e-12)
    active = (bin_rms > 0.010).astype(np.float32)

    held = np.zeros_like(active)
    counter = 0
    for i, a in enumerate(active):
        if a > 0.5:
            counter = 22
        if counter > 0:
            held[i] = 1.0
            counter -= 1

    env_bin = np.zeros_like(held)
    cur = held[0]
    for i, target in enumerate(held):
        alpha = 0.28 if target > cur else 0.045
        cur = cur + alpha * (target - cur)
        env_bin[i] = cur

    gains_bin = idle_gain * (1.0 - env_bin) + duck_gain * env_bin
    x_bin = np.arange(n_bins, dtype=np.float32) * hop + hop * 0.5
    gains = np.interp(np.arange(len(mono), dtype=np.float32), x_bin, gains_bin).astype(np.float32)
    return gains[:, None]


def mix_audio(
    vo_wav: Path,
    mix_plan_json: Path | None,
    out_m4a: Path,
    target_lufs: float = -14.0,
    target_tp: float = -1.5,
    keep_wav: bool = False,
) -> Path:
    """Broadcast vocal processing + non-looping music + voice ducking + SFX + 2-pass loudnorm + 4x oversampled AAC limiter."""
    import numpy as np

    work_dir = out_m4a.parent
    work_dir.mkdir(parents=True, exist_ok=True)
    vo_proc = work_dir / "_tmp_vo_proc.wav"
    raw_mix = work_dir / "_tmp_raw_mix.wav"
    norm_wav = work_dir / "_tmp_norm_master.wav"

    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(vo_wav),
            "-af", "highpass=f=75,acompressor=threshold=-20dB:ratio=2.4:attack=12:release=140:makeup=2dB",
            "-ac", "2", "-ar", str(TARGET_SR), "-c:a", "pcm_s16le", str(vo_proc),
        ],
        check=True,
    )
    vo = _rms_norm(_load_audio_f32(vo_proc), -16.5)
    n_samples = len(vo)
    music_bed = np.zeros_like(vo)
    sfx_bed = np.zeros_like(vo)

    if mix_plan_json and mix_plan_json.is_file():
        plan = json.loads(mix_plan_json.read_text(encoding="utf-8"))
        duck_gain = float(plan.get("music_duck_gain", 0.085))
        idle_gain = float(plan.get("music_idle_gain", 0.28))
        track_cache: dict[str, np.ndarray] = {}

        for seg in plan.get("music_segments", []):
            fpath = seg["file"]
            if fpath not in track_cache:
                track_cache[fpath] = _rms_norm(_load_audio_f32(Path(fpath)), -18.0)
            src = track_cache[fpath]
            i0 = int(round(float(seg.get("src_start_s", 0.0)) * TARGET_SR))
            i1 = min(len(src), int(round(float(seg.get("src_end_s", len(src) / TARGET_SR)) * TARGET_SR)))
            piece = _apply_fade(src[i0:i1], float(seg.get("fade_in_s", 1.5)), float(seg.get("fade_out_s", 2.0)))
            d0 = int(round(float(seg["timeline_start_s"]) * TARGET_SR))
            d1 = min(n_samples, d0 + len(piece))
            if d1 > d0:
                music_bed[d0:d1] += piece[: d1 - d0]

        music_bed *= _duck_envelope(vo, duck_gain=duck_gain, idle_gain=idle_gain)

        for ev in plan.get("sfx_events", []):
            arr = _rms_norm(_load_audio_f32(Path(ev["file"])), float(ev.get("target_dbfs", -19.0)))
            piece = _apply_fade(arr, float(ev.get("fade_in_s", 0.1)), float(ev.get("fade_out_s", 0.8)))
            d0 = int(round(float(ev["timeline_start_s"]) * TARGET_SR))
            d1 = min(n_samples, d0 + len(piece))
            if d1 > d0:
                sfx_bed[d0:d1] += piece[: d1 - d0]

    total = np.clip(vo + music_bed + sfx_bed, -0.999, 0.999)
    with wave.open(str(raw_mix), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(TARGET_SR)
        w.writeframes((total * 32767.0).astype(np.int16).tobytes())

    # Two-pass EBU R128 loudnorm
    null_sink = "NUL" if sys.platform == "win32" else "/dev/null"
    p1 = subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-i", str(raw_mix), "-af", f"loudnorm=I={target_lufs}:TP={target_tp}:LRA=9.0:print_format=json", "-f", "null", null_sink],
        capture_output=True, text=True, check=True,
    )
    m = re.search(r"\{[\s\S]*?\}", p1.stderr)
    if not m:
        raise RuntimeError("Failed to parse loudnorm pass-1 stats")
    st = json.loads(m.group(0))
    ln = (
        f"loudnorm=I={target_lufs}:TP={target_tp}:LRA=9.0:linear=true:"
        f"measured_I={st['input_i']}:measured_TP={st['input_tp']}:"
        f"measured_LRA={st['input_lra']}:measured_thresh={st['input_thresh']}:"
        f"offset={st['target_offset']}"
    )
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(raw_mix), "-af", ln, "-ac", "2", "-ar", str(TARGET_SR), "-c:a", "pcm_s16le", str(norm_wav)],
        check=True,
    )

    # 4x oversampled true-peak ceiling before AAC prevents intersample overshoot > -1.0 dBTP
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(norm_wav),
            "-af", "aresample=192000,alimiter=limit=0.72:attack=1:release=40:level=disabled,aresample=48000",
            "-c:a", "aac", "-b:a", "192k", "-ar", str(TARGET_SR),
            str(out_m4a),
        ],
        check=True,
    )

    for tmp in (vo_proc, raw_mix):
        tmp.unlink(missing_ok=True)
    if not keep_wav:
        norm_wav.unlink(missing_ok=True)
    print(f"DONE -> {out_m4a} ({out_m4a.stat().st_size / (1024*1024):.2f} MB)", flush=True)
    return out_m4a


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("chunk-script", help="Split markdown narration into vo_chunks.json + anti-AI-slop & eleven_v4 audit")
    p.add_argument("script", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--lang", default="pl")
    p.add_argument("--max-chars", type=int, default=2300)

    p = sub.add_parser("download-mcp", help="Download all completed audio files from ElevenLabs MCP flow_run_status JSON")
    p.add_argument("status_json", type=Path)
    p.add_argument("runs_json", type=Path)
    p.add_argument("--out-probe", type=Path, default=None)

    p = sub.add_parser("align", help="Run faster-whisper QA & word alignment -> vo_master.wav + vo_alignment.json + .srt")
    p.add_argument("chunks_json", type=Path)
    p.add_argument("--vo-dir", type=Path, required=True)
    p.add_argument("--out-wav", type=Path, required=True)
    p.add_argument("--out-json", type=Path, required=True)
    p.add_argument("--out-srt", type=Path, required=True)
    p.add_argument("--lang", default="pl")
    p.add_argument("--whisper-model", default="small")
    p.add_argument("--intro", type=float, default=0.40)
    p.add_argument("--pause", type=float, default=1.00)
    p.add_argument("--outro", type=float, default=2.50)

    p = sub.add_parser("mix", help="Mix VO + music + SFX with voice ducking, 2-pass loudnorm and 4x oversampled AAC limiter")
    p.add_argument("vo_wav", type=Path)
    p.add_argument("--plan", type=Path, default=None)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--lufs", type=float, default=-14.0)
    p.add_argument("--tp", type=float, default=-1.5)
    p.add_argument("--keep-wav", action="store_true")

    args = ap.parse_args(argv)
    try:
        if args.cmd == "chunk-script":
            chunks, warnings = parse_script_chunks(args.script.read_text(encoding="utf-8"), args.lang, args.max_chars)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(chunks, ensure_ascii=False, indent=2), encoding="utf-8")
            tot_w = sum(c["word_count"] for c in chunks)
            tot_c = sum(c["char_count"] for c in chunks)
            print(f"Chunks: {len(chunks)} | Words: {tot_w} (~{tot_w/140:.1f} min @140wpm) | v4 chars: {tot_c}")
            for w in warnings:
                print(f"WARN: {w}", file=sys.stderr)
        elif args.cmd == "download-mcp":
            download_mcp_audio(args.status_json, args.runs_json, args.out_probe)
        elif args.cmd == "align":
            align_vo(args.chunks_json, args.vo_dir, args.out_wav, args.out_json, args.out_srt, args.lang, args.whisper_model, args.intro, args.pause, args.outro)
        elif args.cmd == "mix":
            mix_audio(args.vo_wav, args.plan, args.out, args.lufs, args.tp, args.keep_wav)
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
