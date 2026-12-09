import os
import re
import shutil
import threading
import traceback
import uuid
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse

from pipeline import run_pipeline

WORK = Path(os.getenv("WORK_DIR", "jobs"))
WORK.mkdir(exist_ok=True)
API_TOKEN = os.getenv("API_TOKEN")

app = FastAPI(title="VietDub")
JOBS: dict = {}
GPU_LOCK = threading.Semaphore(1)  # xử lý lần lượt từng video


def auth(token: Optional[str]):
    if API_TOKEN and token != API_TOKEN:
        raise HTTPException(401, "Sai API token")


def worker(jid: str, src: Path, voice: str, lipsync: bool):
    job = JOBS[jid]

    def progress(p: int, stage: str):
        job.update(progress=p, stage=stage)

    with GPU_LOCK:
        try:
            warn = run_pipeline(src.parent, src, voice, lipsync, progress)
            job.update(status="done", progress=100,
                       stage="Xong" + (f" ({warn})" if warn else ""))
        except Exception as e:
            traceback.print_exc()
            job.update(status="error", error=str(e)[:500], stage="Lỗi")


@app.post("/jobs")
async def create_job(
    file: UploadFile = File(...),
    voice: str = Form("vi-VN-HoaiMyNeural"),
    lipsync: bool = Form(True),
    x_api_token: Optional[str] = Header(None),
):
    auth(x_api_token)
    if not re.fullmatch(r"vi-VN-\w+Neural", voice):
        raise HTTPException(400, "Giọng không hợp lệ")
    jid = uuid.uuid4().hex[:12]
    d = WORK / jid
    d.mkdir()
    src = d / "input.mp4"
    with src.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    JOBS[jid] = {"status": "processing", "progress": 0, "stage": "Đang xếp hàng"}
    threading.Thread(target=worker, args=(jid, src, voice, lipsync), daemon=True).start()
    return {"id": jid}


@app.get("/jobs/{jid}")
def job_status(jid: str, x_api_token: Optional[str] = Header(None)):
    auth(x_api_token)
    if jid not in JOBS:
        raise HTTPException(404, "Không có job")
    return JOBS[jid]


@app.get("/jobs/{jid}/result")
def job_result(jid: str, x_api_token: Optional[str] = Header(None)):
    auth(x_api_token)
    out = WORK / jid / "result.mp4"
    if not out.exists():
        raise HTTPException(404, "Chưa có kết quả")
    return FileResponse(out, media_type="video/mp4", filename="vietdub.mp4")
