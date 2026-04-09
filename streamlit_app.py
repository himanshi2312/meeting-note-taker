"""
Local web UI for Sarvam batch note-taking (Streamlit).

Run:  streamlit run streamlit_app.py

Why Streamlit (not Vercel alone): batch jobs can run for minutes; Vercel serverless
functions time out quickly unless you add a separate job queue + storage backend.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import streamlit as st

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

from note_taker import run_note_job


def _get_api_key() -> str:
    try:
        if "SARVAM_API_KEY" in st.secrets:
            k = st.secrets["SARVAM_API_KEY"]
            if k:
                return str(k).strip()
    except (FileNotFoundError, KeyError, TypeError, AttributeError, RuntimeError):
        pass
    env = os.environ.get("SARVAM_API_KEY", "").strip()
    if env:
        return env
    sidebar = st.session_state.get("api_key_input", "").strip()
    return sidebar


def main() -> None:
    st.set_page_config(page_title="Sarvam note taker",
                       page_icon="📝", layout="wide")
    st.title("Meeting / audio note taker")
    st.caption(
        "Upload recordings → Sarvam batch STT → Markdown notes (runs on this machine).")

    st.subheader("Record from a meeting (Chrome tab audio)")
    st.markdown(
        """
1. **Terminal:** `uvicorn server:app --reload --port 8000` (same folder as this project).
2. **Chrome:** Extensions → Developer mode → **Load unpacked** → select the **`extension`** folder.
3. Open **Google Meet** or **Teams on the web** in Chrome and join the call.
4. Click the extension icon → **Start recording** → choose **Chrome Tab** → pick the
   meeting tab → turn on **Share tab audio** → Share.
5. Click **Stop & upload** when finished. The API transcribes and writes
   `latest_result.json` plus files under `notes/`.
6. Below, click **Load latest capture result** to view notes in this app.

**Note:** This does *not* auto-join as a meeting bot (Zoom/Meet forbids that without
   approved integrations). You stay in the meeting; we capture the tab’s audio.
        """
    )
    if st.button("Load latest capture result"):
        latest = Path("latest_result.json")
        if not latest.is_file():
            st.warning(
                "No `latest_result.json` yet. Run the server, capture from the extension, then try again."
            )
        else:
            try:
                st.session_state.last_result = json.loads(
                    latest.read_text(encoding="utf-8")
                )
                st.session_state.last_error = None
                st.success("Loaded capture result.")
            except Exception as e:
                st.error(f"Could not read result: {e}")

    with st.sidebar:

        model = st.selectbox("Model", ["saaras:v3"], index=0)
        mode = st.selectbox(
            "Mode",
            ["transcribe", "translate", "verbatim", "translit", "codemix"],
        )
        language_code = st.text_input("Language code", value="en-IN")
        with_diarization = st.checkbox("Speaker diarization", value=True)
        num_speakers = st.number_input(
            "Speaker hint (optional)",
            min_value=1,
            max_value=8,
            value=2,
            help="Leave as-is if unsure; used only when diarization is on.",
        )
        use_speaker_hint = st.checkbox("Send speaker count hint", value=True)

    uploads = st.file_uploader(
        "Audio files",
        type=["mp3", "wav", "m4a", "flac", "ogg", "webm"],
        accept_multiple_files=True,
        help="Up to 20 files per job; each up to ~1 hour (Sarvam batch limits).",
    )

    if "last_result" not in st.session_state:
        st.session_state.last_result = None
    if "last_error" not in st.session_state:
        st.session_state.last_error = None

    go = st.button("Transcribe & build notes",
                   type="primary", disabled=not uploads)

    if go:
        st.session_state.last_result = None
        st.session_state.last_error = None
        key = _get_api_key()
        if not key:
            st.session_state.last_error = "Add your Sarvam API key in the sidebar or environment."
        elif not uploads:
            st.session_state.last_error = "Upload at least one audio file."
        elif len(uploads) > 20:
            st.session_state.last_error = "At most 20 files per batch job."
        else:
            try:
                with st.spinner("Creating job, uploading, waiting for Sarvam… This may take a while."):
                    with tempfile.TemporaryDirectory(prefix="sarvam_notes_") as tmp:
                        tmp_path = Path(tmp)
                        upload_dir = tmp_path / "in"
                        out_dir = tmp_path / "out"
                        notes_dir = tmp_path / "notes"
                        upload_dir.mkdir(parents=True)
                        paths: list[Path] = []
                        for uf in uploads:
                            name = Path(uf.name).name
                            dest = upload_dir / name
                            dest.write_bytes(uf.getvalue())
                            paths.append(dest)

                        n_speakers = (
                            int(num_speakers)
                            if with_diarization and use_speaker_hint
                            else None
                        )
                        result = run_note_job(
                            paths,
                            api_key=key,
                            output_dir=out_dir,
                            notes_dir=notes_dir,
                            model=model,
                            mode=mode,
                            language_code=language_code.strip() or "en-IN",
                            with_diarization=with_diarization,
                            num_speakers=n_speakers,
                            save_markdown=False,
                            log_failures=False,
                        )
                        st.session_state.last_result = result
            except Exception as e:
                st.session_state.last_error = str(e)

    err = st.session_state.last_error
    if err:
        st.error(err)

    res = st.session_state.last_result
    if res:
        failed = res.get("failed") or []
        if failed:
            st.warning("Some files failed:")
            for f in failed:
                st.write(
                    f"**{f.get('file_name', '?')}** — {f.get('error_message', '')}")

        for item in res.get("notes") or []:
            name = item.get("source_name", "note")
            md = item.get("markdown") or ""

            st.subheader(f"📄 {name}")

            tabs = st.tabs(["🧠 Summary", "📜 Transcript"])

            # Split safely
            parts = md.split("## Transcript")

            with tabs[0]:
                st.markdown(parts[0])  # everything before transcript

            with tabs[1]:
                if len(parts) > 1:
                    st.markdown("## Transcript" + parts[1])
                else:
                    st.markdown("Transcript not available")
            st.download_button(
                label=f"Download {Path(name).stem}_notes.md",
                data=md.encode("utf-8"),
                file_name=f"{Path(name).stem}_notes.md",
                mime="text/markdown",
                key=f"dl_{name}",
            )


if __name__ == "__main__":
    main()
