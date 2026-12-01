"""Bulk-export all FluidVoice meetings (read-only, via fv-serve).

For each meeting, writes to the output directory:
  <date>_<title>_<id8>.json  full data (metadata + transcript turns)
  <date>_<title>_<id8>.md    readable transcript (+ saved summary, if any)
  <date>_<title>_<id8>.m4a   mixed audio (only with --audio; requires ffmpeg)
plus an index.csv listing every meeting.
"""

import argparse
import csv
import json
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FV_SERVE = "/Applications/FluidVoice.app/Contents/Helpers/fv-serve"
MEETINGS_DIR = Path.home() / "Library/Application Support/FluidVoice/Meetings"


def run(*args: str, allow_fail: bool = False) -> str:
    """Run fv-serve and return stdout; exit with a clear error on failure."""
    result = subprocess.run(
        [FV_SERVE, *args], capture_output=True, text=True, check=False
    )
    if result.returncode != 0 and not allow_fail:
        detail = result.stderr or result.stdout
        sys.exit(f"fv-serve {' '.join(args)} failed:\n{detail}")
    return result.stdout


def slugify(text: str, max_len: int = 60) -> str:
    slug = re.sub(r"[^\w]+", "-", text.strip().lower()).strip("-")
    return slug[:max_len] or "untitled"


def fmt_ts(seconds: float) -> str:
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def to_markdown(meeting: dict, summary: str | None) -> str:
    lines = [
        f"# {meeting['title']}",
        "",
        f"- Date: {meeting['startedAt']}",
        f"- Duration: {fmt_ts(meeting['durationSeconds'])}",
        f"- Language: {meeting.get('languageCode', '?')}",
        f"- Speaker: {', '.join(meeting.get('speakers', []))}",
        f"- ID: {meeting['id']}",
        "",
    ]
    if summary:
        lines += ["## Summary", "", summary.strip(), ""]
    lines += ["## Transcript", ""]
    lines += [
        f"**[{fmt_ts(t['startSeconds'])}] {t['speaker']}:** {t['text']}"
        for t in meeting.get("turns", [])
    ]
    return "\n".join(lines) + "\n"


def get_summary(meeting_id: str) -> str | None:
    out = run("meet", "summary", meeting_id, allow_fail=True).strip()
    if not out or out.startswith("No current saved summary"):
        return None
    return out


def track_chunks(track_dir: Path) -> list[Path]:
    """Chunk files of one track in recording order (track.json, else by name)."""
    meta = track_dir / "track.json"
    if meta.exists():
        chunks = sorted(
            json.loads(meta.read_text()).get("chunks", []),
            key=lambda c: c["sequence"],
        )
        paths = [track_dir.parent.parent / c["relativeFilePath"] for c in chunks]
        if paths and all(p.exists() for p in paths):
            return paths
    return sorted(track_dir.glob("*.caf"))


def export_audio(meeting_id: str, meetings_dir: Path, dest: Path) -> bool:
    """Concatenate each track's chunks and mix all tracks into one AAC file."""
    tracks_root = meetings_dir / meeting_id / "tracks"
    track_dirs = sorted(d for d in tracks_root.glob("*") if d.is_dir())
    tracks = [(d, track_chunks(d)) for d in track_dirs]
    tracks = [(d, chunks) for d, chunks in tracks if chunks]
    if not tracks:
        return False

    with tempfile.TemporaryDirectory() as tmp:
        cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y"]
        for i, (_, chunks) in enumerate(tracks):
            listing = Path(tmp) / f"track{i}.txt"
            listing.write_text("".join(f"file {shlex.quote(str(c))}\n" for c in chunks))
            cmd += ["-f", "concat", "-safe", "0", "-i", str(listing)]
        if len(tracks) > 1:
            inputs = "".join(f"[{i}:a]" for i in range(len(tracks)))
            cmd += [
                "-filter_complex",
                f"{inputs}amix=inputs={len(tracks)}:normalize=0[out]",
                "-map",
                "[out]",
            ]
        cmd += ["-c:a", "aac", "-b:a", "128k", str(dest)]
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        dest.unlink(missing_ok=True)
        print(f"  audio export failed: {result.stderr.strip()}", file=sys.stderr)
        return False
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-o", "--output", type=Path, default=Path("export"))
    parser.add_argument(
        "--since",
        default="36500d",
        help="e.g. 30d, 24h, YYYY-MM-DD (default: everything)",
    )
    parser.add_argument(
        "--audio",
        action="store_true",
        help="also export mixed audio as .m4a (requires ffmpeg)",
    )
    parser.add_argument(
        "--meetings-dir",
        type=Path,
        default=MEETINGS_DIR,
        help="FluidVoice meetings folder (default: %(default)s)",
    )
    parser.add_argument("--force", action="store_true", help="overwrite existing files")
    args = parser.parse_args()

    if args.audio and not shutil.which("ffmpeg"):
        sys.exit("--audio requires ffmpeg (e.g. `brew install ffmpeg`)")
    args.output.mkdir(parents=True, exist_ok=True)
    meetings = json.loads(
        run("meet", "list", "--since", args.since, "--limit", "100000", "--json")
    )
    print(f"Found {len(meetings)} meetings")

    index_rows = []
    for i, item in enumerate(meetings, 1):
        meeting_id = item["id"]
        stem = f"{item['startedAt'][:10]}_{slugify(item['title'])}_{meeting_id[:8]}"
        json_path = args.output / f"{stem}.json"
        md_path = args.output / f"{stem}.md"
        index_rows.append(
            {
                "id": meeting_id,
                "date": item["startedAt"],
                "title": item["title"],
                "duration_s": item["durationSeconds"],
                "speaker": "; ".join(item.get("speakers", [])),
                "file": md_path.name,
            }
        )
        audio_path = args.output / f"{stem}.m4a"
        if args.audio and (not audio_path.exists() or args.force):
            ok = export_audio(meeting_id, args.meetings_dir, audio_path)
            print(
                f"[{i}/{len(meetings)}] audio {'exported' if ok else 'missing'}: {stem}"
            )
        if json_path.exists() and md_path.exists() and not args.force:
            print(f"[{i}/{len(meetings)}] skipping (exists): {stem}")
            continue
        meeting = json.loads(run("meet", "show", meeting_id, "--json"))
        summary = get_summary(meeting_id)
        if summary:
            meeting["summaryText"] = summary
        json_path.write_text(json.dumps(meeting, ensure_ascii=False, indent=2))
        md_path.write_text(to_markdown(meeting, summary))
        print(f"[{i}/{len(meetings)}] exported: {stem}")

    with (args.output / "index.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(index_rows[0]) if index_rows else [])
        if index_rows:
            writer.writeheader()
            writer.writerows(index_rows)
    print(f"Done. Output in {args.output.resolve()}")


if __name__ == "__main__":
    main()
