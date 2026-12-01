# fluidmeet-export

Bulk-export all your FluidVoice meetings to local files.
The script uses the `fv-serve` helper bundled with FluidVoice, which is read-only.

## Requirements

- macOS with FluidVoice installed (`/Applications/FluidVoice.app`)
- Meeting sharing enabled in FluidVoice: *FluidMeet settings > Integrations*
- [uv](https://docs.astral.sh/uv/)
- [ffmpeg](https://ffmpeg.org) (only for `--audio`): `brew install ffmpeg`

## Usage

```bash
uv run python export_meetings.py -o export
```

| Option | Description |
| --- | --- |
| `-o`, `--output DIR` | Output directory (default: `export`) |
| `--since VALUE` | Only meetings since `30d`, `24h` or `YYYY-MM-DD` (default: all) |
| `--audio` | Also export the meeting audio as `.m4a` (see below) |
| `--meetings-dir DIR` | FluidVoice meetings folder (default: `~/Library/Application Support/FluidVoice/Meetings`) |
| `--force` | Overwrite files that already exist (default: skip them) |

## Output

For each meeting:

- `<date>_<title>_<id8>.json`: metadata and transcript turns (speaker, start/end seconds, text), plus the saved summary if one exists
- `<date>_<title>_<id8>.md`: readable transcript with timestamps, plus the summary if one exists

With `--audio`, also `<date>_<title>_<id8>.m4a`: all recorded tracks (application audio and microphone) mixed into one AAC file.

Plus `index.csv` listing all meetings.

## Audio notes

`fv-serve` does not expose audio, so `--audio` reads FluidVoice's local meeting folder directly, where each track is stored as one-minute `.caf` chunks. This is an undocumented internal layout and may change in future FluidVoice versions. Audio is exported at 128 kbps AAC (roughly 1 MB per minute).

Transcripts come from speech recognition, so names and unusual words may be wrong. Unidentified speakers appear as "Speaker N" or "Unknown speaker".

## Privacy

Exports contain private meeting transcripts. `export/` is in `.gitignore`; keep it out of version control.

## Development

```bash
uv sync
uv run ruff check .
uv run ruff format .
```
