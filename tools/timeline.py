"""Timeline validation (zero-repeat, bounds, moving-video ratio), Whisper sync checking, and credit/chapter exports."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

from tools.common import probe_summary


def fmt_mmss(sec: float) -> str:
    sec = max(0, int(round(sec)))
    m, s = divmod(sec, 60)
    return f"{m:02d}:{s:02d}"


def validate_shotlist(
    shots: list[dict],
    expected_chunks: set[str] | None = None,
    min_shots: int = 1,
    min_video_ratio: float = 0.75,
    probe_files: bool = True,
) -> dict:
    """Validate zero overlapping/repeated clips, valid file bounds, no adjacent source repeats, and moving ratio."""
    errors: list[str] = []
    if len(shots) < min_shots:
        errors.append(f"Only {len(shots)} shots (min required: {min_shots})")

    if expected_chunks is not None:
        covered = {s.get("chunk_id") for s in shots if s.get("chunk_id")}
        missing = expected_chunks - covered
        if missing:
            errors.append(f"Missing chunk coverage: {sorted(missing)}")

    dur_cache: dict[str, float] = {}
    used_intervals: dict[str, list[tuple[float, float, int]]] = defaultdict(list)
    still_counts: dict[str, int] = defaultdict(int)
    unique_sources: set[str] = set()

    video_dur = 0.0
    still_dur = 0.0

    for idx, s in enumerate(shots):
        raw_file = s.get("file")
        if not raw_file:
            errors.append(f"Shot #{idx}: missing 'file'")
            continue
        fpath = Path(raw_file)
        key = str(fpath).replace("\\", "/")
        unique_sources.add(key)

        if probe_files and not fpath.is_file():
            errors.append(f"Shot #{idx}: missing file {fpath}")
            continue

        kind = s.get("kind", "stock_video")
        shot_dur = float(s.get("shot_dur", 0.0))
        if shot_dur <= 0.4:
            errors.append(f"Shot #{idx}: too short shot_dur={shot_dur}")

        if idx > 0 and str(Path(shots[idx - 1].get("file", ""))).replace("\\", "/") == key:
            errors.append(f"Shot #{idx}: adjacent shot uses same source file {key}")

        if kind == "archival_still":
            still_dur += shot_dur
            still_counts[key] += 1
            if still_counts[key] > 1:
                errors.append(f"Shot #{idx}: archival still repeated: {key}")
        else:
            video_dur += shot_dur
            ss = float(s.get("start_s", 0.0))
            ee = float(s.get("end_s", ss + shot_dur))
            if ss < -0.01 or ee <= ss:
                errors.append(f"Shot #{idx}: invalid trim range {ss:.2f}..{ee:.2f} ({key})")
            if abs((ee - ss) - shot_dur) > 0.25 and kind != "maps_gfx":
                errors.append(f"Shot #{idx}: trim span {(ee - ss):.2f}s != shot_dur {shot_dur:.2f}s (looping/speedup forbidden)")

            if probe_files:
                if key not in dur_cache:
                    dur_cache[key] = probe_summary(fpath)["duration_s"]
                max_dur = dur_cache[key]
                if ee > max_dur + 0.15:
                    errors.append(f"Shot #{idx}: out of bounds {ss:.2f}..{ee:.2f} > {max_dur:.2f} ({key})")
                if max_dur < 30.0 and len(used_intervals[key]) >= 1:
                    errors.append(f"Shot #{idx}: short clip (<30s) reused: {key}")

            for prev_s, prev_e, prev_idx in used_intervals[key]:
                if ss < prev_e + 0.5 and ee > prev_s - 0.5:
                    errors.append(
                        f"Shot #{idx} ({ss:.2f}-{ee:.2f}) overlaps/repeats Shot #{prev_idx} ({prev_s:.2f}-{prev_e:.2f}) in {key}"
                    )
            used_intervals[key].append((ss, ee, idx))

    total_dur = video_dur + still_dur
    video_ratio = video_dur / max(total_dur, 1e-6)
    if total_dur > 0 and video_ratio < min_video_ratio:
        errors.append(f"Moving video/animation ratio {video_ratio:.1%} < {min_video_ratio:.0%}")

    return {
        "valid": not errors,
        "shot_count": len(shots),
        "total_duration_s": round(total_dur, 2),
        "moving_duration_s": round(video_dur, 2),
        "still_duration_s": round(still_dur, 2),
        "moving_ratio": round(video_ratio, 4),
        "unique_sources": len(unique_sources),
        "errors": errors,
    }


def check_sync_anchors(shots: list[dict], alignment: dict, anchors: list[dict], tolerance_s: float = 1.5) -> list[dict]:
    """Compare spoken anchor phrases in vo_alignment.json against matched shots in shotlist.json."""
    all_words = []
    for ch in alignment.get("chunks", []):
        all_words.extend(ch.get("words", []))

    def find_phrase_time(phrase: str) -> float | None:
        pl = phrase.lower()
        for i, w in enumerate(all_words):
            win = " ".join(x["word"].lower() for x in all_words[i : i + 6])
            if pl in win:
                return float(w["start"])
        return None

    results = []
    for anc in anchors:
        phrase = anc["phrase"]
        match_sub = anc["file_match"].lower()
        wt = find_phrase_time(phrase)
        matched = [s for s in shots if match_sub in str(s.get("file", "")).lower()]
        if wt is None or not matched:
            results.append({"phrase": phrase, "word_s": wt, "shot_id": None, "status": "MISSING"})
            continue
        best = min(matched, key=lambda x: abs((x["timeline_start_s"] + x["timeline_end_s"]) / 2 - wt))
        in_span = best["timeline_start_s"] - tolerance_s <= wt <= best["timeline_end_s"] + tolerance_s
        results.append({
            "phrase": phrase,
            "word_s": round(wt, 2),
            "shot_id": best.get("shot_id"),
            "shot_span": [round(best["timeline_start_s"], 2), round(best["timeline_end_s"], 2)],
            "file": Path(best["file"]).name,
            "offset_s": round(wt - best["timeline_start_s"], 2),
            "status": "OK" if in_span else "OFFSET",
        })
    return results


def export_docs(shots: list[dict], inventory_csv: Path | None, out_md: Path, out_chapters: Path | None = None) -> dict:
    """Export timecode ledger Markdown, YouTube CC-BY attribution block, and YouTube MM:SS chapters."""
    inv_rows: dict[str, dict] = {}
    if inventory_csv and inventory_csv.is_file():
        with open(inventory_csv, "r", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                inv_rows[row.get("file", "").replace("\\", "/")] = row

    total_s = shots[-1]["timeline_end_s"] if shots and "timeline_end_s" in shots[-1] else sum(s["shot_dur"] for s in shots)
    lines = [
        "# Timecode Usage & Attribution Ledger",
        "",
        f"**Total shots:** {len(shots)} | **Total duration:** `{total_s:.2f} s` (`{fmt_mmss(total_s)}`)",
        "",
        "| Shot | Timeline | Source Trim | Dur | Kind | Source / License | Narration Cue |",
        "|---|---|---|---:|---|---|---|",
    ]
    used_cc: dict[str, dict] = {}
    chapters: list[str] = []

    for idx, s in enumerate(shots):
        sid = s.get("shot_id", f"shot_{idx+1:03d}")
        f_key = str(s.get("file", "")).replace("\\", "/")
        row = inv_rows.get(f_key, {})
        tl_s = s.get("timeline_start_s", 0.0)
        tl_e = s.get("timeline_end_s", tl_s + s.get("shot_dur", 0.0))
        src_span = "still (Ken Burns)" if s.get("kind") == "archival_still" else f"{s.get('start_s', 0.0):.2f}-{s.get('end_s', 0.0):.2f}s"
        lic = row.get("license", "")
        name = row.get("name", Path(f_key).name)
        url = row.get("url", "")
        src_col = f"[{name}]({url})" if url else name
        cue = s.get("narration_cue", "")
        lines.append(f"| `{sid}` | `{fmt_mmss(tl_s)}-{fmt_mmss(tl_e)}` | `{src_span}` | {s['shot_dur']:.2f}s | {s['kind']} | {src_col} ({lic}) | {cue} |")

        if "cc by" in lic.lower() and url:
            used_cc[row.get("asset_id", f_key)] = row

        banner = s.get("chapter_title") or s.get("act_banner") or ""
        if idx == 0 and (not banner or banner == "TITLE_CARD"):
            chapters.append("00:00 Intro")
        elif banner and banner != "TITLE_CARD":
            chapters.append(f"{fmt_mmss(tl_s)} {banner}")

    lines.extend([
        "",
        "## YouTube CC-BY Attribution Block",
        "",
        "```text",
        "Creative Commons Attribution (CC BY) materials:",
    ])
    for aid, r in sorted(used_cc.items()):
        lines.append(f"- {r.get('name', aid)} — {r.get('attribution', '')} ({r.get('license', '')})")
    lines.extend(["```", ""])

    if chapters:
        lines.extend(["## YouTube Chapters", "", "```text", *chapters, "```", ""])

    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(lines), encoding="utf-8")
    if out_chapters:
        out_chapters.parent.mkdir(parents=True, exist_ok=True)
        out_chapters.write_text("\n".join(chapters) + "\n", encoding="utf-8")
    return {"shots": len(shots), "cc_attributions": len(used_cc), "chapters": len(chapters)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("validate", help="Validate shotlist (0 repeats, bounds, moving-video ratio)")
    p.add_argument("shotlist", type=Path)
    p.add_argument("--vo", type=Path, default=None)
    p.add_argument("--min-shots", type=int, default=1)
    p.add_argument("--min-video-ratio", type=float, default=0.75)
    p.add_argument("--no-probe", action="store_true")

    p = sub.add_parser("check-sync", help="Verify visual anchor phrases against Whisper alignment")
    p.add_argument("shotlist", type=Path)
    p.add_argument("alignment", type=Path)
    p.add_argument("--anchors", type=Path, required=True)
    p.add_argument("--tolerance", type=float, default=1.5)

    p = sub.add_parser("export-docs", help="Export Markdown timecodes, CC-BY attribution block & YouTube chapters")
    p.add_argument("shotlist", type=Path)
    p.add_argument("--inventory", type=Path, default=None)
    p.add_argument("--out-md", type=Path, required=True)
    p.add_argument("--out-chapters", type=Path, default=None)

    args = ap.parse_args(argv)
    try:
        raw = json.loads(args.shotlist.read_text(encoding="utf-8"))
        shots = raw.get("shots", raw) if isinstance(raw, dict) else raw

        if args.cmd == "validate":
            expected = None
            if args.vo and args.vo.is_file():
                expected = {c["chunk_id"] for c in json.loads(args.vo.read_text(encoding="utf-8"))}
            res = validate_shotlist(shots, expected, args.min_shots, args.min_video_ratio, not args.no_probe)
            print(f"Shots: {res['shot_count']} | Duration: {res['total_duration_s']}s ({res['total_duration_s']/60:.2f} min)")
            print(f"Moving video+maps: {res['moving_duration_s']}s ({res['moving_ratio']:.1%}) | Stills: {res['still_duration_s']}s")
            print(f"Unique source files: {res['unique_sources']}")
            if not res["valid"]:
                print(f"FAIL ({len(res['errors'])} errors):", file=sys.stderr)
                for e in res["errors"][:25]:
                    print(f"  - {e}", file=sys.stderr)
                return 1
            print("PASS: 0 overlaps, 0 repeated stills/short clips, 0 adjacent repeats, valid bounds.")
        elif args.cmd == "check-sync":
            align = json.loads(args.alignment.read_text(encoding="utf-8"))
            anchors = json.loads(args.anchors.read_text(encoding="utf-8"))
            rows = check_sync_anchors(shots, align, anchors, args.tolerance)
            for r in rows:
                print(f"{r['phrase']:24s} | word={str(r['word_s']):>6s}s | {str(r['shot_id']):8s} {str(r.get('shot_span','')):16s} | {r['status']} ({r.get('offset_s', '')})")
            if any(r["status"] != "OK" for r in rows):
                return 1
        elif args.cmd == "export-docs":
            info = export_docs(shots, args.inventory, args.out_md, args.out_chapters)
            print(json.dumps(info, indent=2))
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
