from __future__ import annotations

import shutil
import threading
from pathlib import Path

import uuid

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from .mcp import MCPOrchestrator
from .schemas import (
    ConfigureRequest,
    CreatePlanResponse,
    FeedbackRequest,
    GenerateResponse,
    StatusResponse,
    UpdatePlanRequest,
)
from .storage import JobStore

app = FastAPI(title="Video Creation Agent")

store = JobStore(base_dir="outputs")
mcp = MCPOrchestrator(store=store, output_dir="outputs")

static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    html = (static_dir / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(content=html)


@app.post("/api/create-plan", response_model=CreatePlanResponse)
async def create_plan(
    content: str = Form(...),
    prompt: str = Form(""),
    attachments: list[UploadFile] = File(default=[]),
) -> CreatePlanResponse:
    # Create a job id first so attachments are stored per-job (prevents
    # cross-user overwrites and keeps assets grouped with the output).
    job_id = uuid.uuid4().hex
    out_attachments_dir = Path("outputs") / job_id / "attachments"
    out_attachments_dir.mkdir(parents=True, exist_ok=True)

    filenames = [f.filename or "" for f in attachments]
    saved_paths: list[str] = []
    for idx, f in enumerate(attachments):
        if not f.filename:
            continue
        # Use a stable unique name to avoid collisions when two attachments share
        # the same filename (common with phone photos like IMG_0001.jpg).
        safe_name = Path(f.filename).name
        dest = out_attachments_dir / f"{idx:02d}_{safe_name}"
        with dest.open("wb") as w:
            shutil.copyfileobj(f.file, w)
        saved_paths.append(str(dest))

    try:
        # Persist the pre-created job id so attachments and outputs share the same folder.
        job_id = mcp.create_job(
            content=content,
            prompt=prompt,
            attachment_paths=saved_paths,
            filenames=filenames,
            job_id=job_id,
        )
        plan = mcp.plan(job_id=job_id)
        return CreatePlanResponse(job_id=job_id, plan=plan)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/{job_id}/plan")
def update_plan(job_id: str, req: UpdatePlanRequest) -> dict:
    if not store.exists(job_id):
        raise HTTPException(status_code=404, detail="Job not found")
    mcp.update_plan(job_id=job_id, plan=req.plan)
    return {"ok": True}


@app.post("/api/{job_id}/configure")
def configure(job_id: str, req: ConfigureRequest) -> dict:
    if not store.exists(job_id):
        raise HTTPException(status_code=404, detail="Job not found")
    mcp.configure(
        job_id=job_id,
        audio_type=req.audio_type,
        duration_minutes=req.duration_minutes,
        enable_background_music=req.enable_background_music,
        fast_mode=req.fast_mode,
    )
    # Return the updated plan so UI can show updated duration + scene seconds.
    job = store.get(job_id)
    return {"ok": True, "plan": job.plan, "fast_mode": job.fast_mode}


@app.post("/api/{job_id}/generate", response_model=GenerateResponse)
def generate(job_id: str) -> GenerateResponse:
    if not store.exists(job_id):
        raise HTTPException(status_code=404, detail="Job not found")

    job = store.get(job_id)
    if job.status == "done" and job.output_video_path:
        return GenerateResponse(
            job_id=job_id,
            status="done",
            video_url=f"/download/{job_id}",
            play_url=f"/video/{job_id}",
        )
    if job.status == "generating":
        return GenerateResponse(job_id=job_id, status="generating")

    # Mark generating immediately to avoid spawning multiple threads on double-clicks.
    job.status = "generating"
    job.errors = []
    store.save_plan_snapshot(job_id)

    # Run generation in a background thread so the browser doesn't hang on a long request.
    def _run() -> None:
        try:
            mcp.generate(job_id=job_id)
        except Exception as e:
            j = store.get(job_id)
            j.status = "error"
            j.errors.append(str(e))
            store.save_plan_snapshot(job_id)

    threading.Thread(target=_run, daemon=True).start()
    return GenerateResponse(job_id=job_id, status="generating")


@app.post("/api/{job_id}/feedback")
def feedback(job_id: str, req: FeedbackRequest) -> dict:
    if not store.exists(job_id):
        raise HTTPException(status_code=404, detail="Job not found")
    mcp.apply_feedback(job_id=job_id, feedback=req.feedback)
    return {"ok": True}


@app.get("/download/{job_id}")
def download(job_id: str) -> FileResponse:
    if not store.exists(job_id):
        raise HTTPException(status_code=404, detail="Job not found")
    job = store.get(job_id)
    if not job.output_video_path:
        raise HTTPException(status_code=404, detail="Video not generated yet")
    return FileResponse(job.output_video_path, filename=f"video_{job_id}.mp4")


@app.get("/video/{job_id}")
def video_inline(job_id: str) -> FileResponse:
    """Inline playable video endpoint (for <video> tag).

    `FileResponse(..., filename=...)` tends to set Content-Disposition=attachment
    which triggers a download in some browsers; for playback we serve inline.
    """
    if not store.exists(job_id):
        raise HTTPException(status_code=404, detail="Job not found")
    job = store.get(job_id)
    if not job.output_video_path:
        raise HTTPException(status_code=404, detail="Video not generated yet")
    return FileResponse(
        job.output_video_path,
        media_type="video/mp4",
        headers={"Content-Disposition": "inline"},
    )


@app.get("/api/{job_id}/status", response_model=StatusResponse)
def status(job_id: str) -> StatusResponse:
    if not store.exists(job_id):
        raise HTTPException(status_code=404, detail="Job not found")
    job = store.get(job_id)
    return StatusResponse(
        job_id=job_id,
        status=job.status,
        video_url=f"/download/{job_id}" if job.output_video_path else None,
        play_url=f"/video/{job_id}" if job.output_video_path else None,
        errors=job.errors,
    )
