import json
import shutil
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from note_taker import run_note_job

load_dotenv()

app = FastAPI(title="Meeting capture → Sarvam + notes")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = Path("temp_uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

RESULT_FILE = Path("latest_result.json")


def _json_safe_result(result: dict) -> dict:
    notes = []
    for n in result.get("notes") or []:
        notes.append(
            {
                "source_name": n.get("source_name"),
                "markdown": n.get("markdown"),
            }
        )
    return {"notes": notes, "failed": list(result.get("failed") or [])}


@app.post("/upload")
async def upload_audio(file: UploadFile = File(...)):
    safe_name = Path(file.filename or "meeting.webm").name
    file_path = UPLOAD_DIR / safe_name

    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    result = run_note_job(
        [file_path],
        output_dir=Path("out"),
        notes_dir=Path("notes"),
        model="saaras:v3",
        mode="transcribe",
        language_code="en-IN",
        with_diarization=True,
        num_speakers=2,
        save_markdown=True,
        log_failures=True,
    )

    payload = _json_safe_result(result)
    RESULT_FILE.write_text(json.dumps(
        payload, ensure_ascii=False, indent=2), encoding="utf-8")

    return payload


@app.get("/latest")
def get_latest():
    if not RESULT_FILE.exists():
        return {"notes": [], "failed": []}

    return json.loads(RESULT_FILE.read_text(encoding="utf-8"))


@app.get("/test")
def test():
    return {"msg": "working"}
