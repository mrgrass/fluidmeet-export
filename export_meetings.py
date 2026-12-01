"""Bulk-export all FluidVoice meetings (read-only, via fv-serve).

For each meeting, writes to the output directory:
  <date>_<title>_<id8>.json  full data (metadata + transcript turns)
  <date>_<title>_<id8>.md    readable transcript (+ saved summary, if any)
plus an index.csv listing every meeting.
"""

import argparse
import csv
import json
import re
import subprocess
import sys
from pathlib import Path

FV_SERVE = "/Applications/FluidVoice.app/Contents/Helpers/fv-serve"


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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-o", "--output", type=Path, default=Path("export"))
    parser.add_argument(
        "--since",
        default="36500d",
        help="e.g. 30d, 24h, YYYY-MM-DD (default: everything)",
    )
    parser.add_argument("--force", action="store_true", help="overwrite existing files")
    args = parser.parse_args()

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
