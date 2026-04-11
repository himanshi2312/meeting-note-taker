"""
Note taker: transcribe audio with Sarvam batch STT and save readable Markdown notes.

Set SARVAM_API_KEY in your environment (Dashboard: https://dashboard.sarvam.ai/).
"""

from __future__ import annotations
from summarizer import summarize_transcript
import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from sarvamai import SarvamAI


def _resolve_api_key(explicit: str | None = None) -> str:
    key = (explicit or "").strip() or os.environ.get(
        "SARVAM_API_KEY", "").strip()
    if not key:
        raise ValueError(
            "Missing Sarvam API key: set SARVAM_API_KEY or pass api_key=…",
        )
    return key


def _require_api_key() -> str:
    try:
        return _resolve_api_key()
    except ValueError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)


def _format_timestamp(seconds: float) -> str:
    if seconds < 0:
        seconds = 0.0
    m, s = divmod(int(round(seconds)), 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h:d}:{m:02d}:{s:02d}"
    return f"{m:d}:{s:02d}"


def _note_from_payload(
    source_name: str,
    payload: dict,
    *,
    mode: str,
    model: str,
    api_key: str | None = None,
) -> str:
    lines: list[str] = []
    title = Path(source_name).stem.replace("_", " ").strip() or source_name
    lines.append(f"# Notes: {title}")
    lines.append("")
    lines.append(
        f"- **Processed:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    lines.append(f"- **Source file:** `{source_name}`")
    lines.append(f"- **Model:** `{model}` · **Mode:** `{mode}`")
    lang = payload.get("language_code")
    if lang:
        lines.append(f"- **Language:** `{lang}`")
    lines.append("")

    transcript = (payload.get("transcript") or "").strip()
    llm_summary = ""

    if transcript:
        try:
            summary_result = summarize_transcript(transcript, api_key=api_key)
            llm_summary = (summary_result.get("summary_text") or "").strip()
        except Exception as e:
            llm_summary = f"_(LLM summary failed: {e})_"

    if llm_summary:
        lines.append("## AI Summary")
        lines.append("")
        lines.append(llm_summary)
        lines.append("")

    lines.append("## Transcript")
    lines.append("")
    lines.append(transcript if transcript else "_(empty)_")
    lines.append("")

    diarized = payload.get("diarized_transcript") or {}
    entries = diarized.get("entries") or []
    if entries:
        lines.append("## By speaker")
        lines.append("")
        for e in entries:
            sp = e.get("speaker_id", "?")
            start = e.get("start_time_seconds", 0.0)
            end = e.get("end_time_seconds", 0.0)
            text = (e.get("transcript") or "").strip()
            t0 = _format_timestamp(float(start) if start is not None else 0.0)
            t1 = _format_timestamp(float(end) if end is not None else 0.0)
            lines.append(f"**Speaker {sp}** · [{t0} – {t1}]")
            lines.append("")
            lines.append(text if text else "_(empty)_")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def run_note_job(
    audio_paths: list[Path],
    *,
    api_key: str | None = None,
    output_dir: Path,
    notes_dir: Path,
    model: str,
    mode: str,
    language_code: str,
    with_diarization: bool,
    num_speakers: int | None,
    save_markdown: bool = True,
    log_failures: bool = True,
) -> dict:
    """
    Run Sarvam batch STT and build Markdown notes.

    Returns:
        {
            "notes": [{"source_name": str, "markdown": str, "markdown_path": Path | None}],
            "failed": [{"file_name": str, "error_message": str}],
        }
    """
    client = SarvamAI(api_subscription_key=_resolve_api_key(api_key))

    kwargs: dict = {
        "model": model,
        "mode": mode,
        "language_code": language_code,
        "with_diarization": with_diarization,
    }
    if with_diarization and num_speakers is not None:
        kwargs["num_speakers"] = num_speakers

    job = client.speech_to_text_job.create_job(**kwargs)

    str_paths = [str(p.resolve()) for p in audio_paths]
    job.upload_files(file_paths=str_paths)
    job.start()
    job.wait_until_complete()

    file_results = job.get_file_results()
    failed = list(file_results.get("failed") or [])
    if log_failures:
        for f in failed:
            name = f.get("file_name", "?")
            err = f.get("error_message", "unknown error")
            print(f"Failed: {name} — {err}", file=sys.stderr)

    successful = file_results.get("successful") or []
    notes_out: list[dict] = []

    output_dir.mkdir(parents=True, exist_ok=True)
    if save_markdown:
        notes_dir.mkdir(parents=True, exist_ok=True)

    if successful:
        job.download_outputs(output_dir=str(output_dir))

    for item in successful:
        file_name = item.get("file_name") or ""
        stem = Path(file_name).name
        json_path = output_dir / f"{stem}.json"
        if not json_path.is_file():
            if log_failures:
                print(
                    f"Warning: expected JSON not found: {json_path}", file=sys.stderr)
            continue
        with open(json_path, encoding="utf-8") as f:
            payload = json.load(f)
        note_body = _note_from_payload(
            stem,
            payload,
            mode=mode,
            model=model,
            api_key=api_key,
        )
        md_path: Path | None = None
        if save_markdown:
            md_path = notes_dir / f"{Path(stem).stem}_notes.md"
            md_path.write_text(note_body, encoding="utf-8")
            if log_failures:
                print(f"Wrote {md_path}")
        notes_out.append(
            {
                "source_name": stem,
                "markdown": note_body,
                "markdown_path": md_path,
            },
        )

    return {"notes": notes_out, "failed": failed}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Transcribe audio with Sarvam batch API and write Markdown notes.",
    )
    parser.add_argument(
        "audio",
        nargs="+",
        type=Path,
        help="One or more audio files (up to 20 per job, max ~1h each).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("output"),
        help="Directory for downloaded JSON from Sarvam (default: ./output).",
    )
    parser.add_argument(
        "--notes-dir",
        type=Path,
        default=Path("notes"),
        help="Directory for generated Markdown notes (default: ./notes).",
    )
    parser.add_argument(
        "--model",
        default="saaras:v3",
        help="STT model (default: saaras:v3).",
    )
    parser.add_argument(
        "--mode",
        default="transcribe",
        choices=[
            "transcribe",
            "translate",
            "verbatim",
            "translit",
            "codemix",
        ],
        help="Transcription mode (default: transcribe).",
    )
    parser.add_argument(
        "--language",
        default="en-IN",
        dest="language_code",
        help="BCP-47 language code (default: en-IN).",
    )
    parser.add_argument(
        "--no-diarization",
        action="store_true",
        help="Disable speaker diarization.",
    )
    parser.add_argument(
        "--num-speakers",
        type=int,
        default=None,
        metavar="N",
        help="Hint for diarization (optional).",
    )

    args = parser.parse_args()
    paths = [p for p in args.audio]
    for p in paths:
        if not p.is_file():
            print(f"Not a file: {p}", file=sys.stderr)
            sys.exit(1)
    if len(paths) > 20:
        print("Batch API allows at most 20 files per job.", file=sys.stderr)
        sys.exit(1)

    try:
        result = run_note_job(
            paths,
            output_dir=args.output_dir,
            notes_dir=args.notes_dir,
            model=args.model,
            mode=args.mode,
            language_code=args.language_code,
            with_diarization=not args.no_diarization,
            num_speakers=args.num_speakers,
        )
    except ValueError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)
    if not result["notes"]:
        print("No files transcribed successfully.", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
