from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from graph import app as langgraph_app


BASE_DIR = Path(__file__).resolve().parent
INDEX_PATH = BASE_DIR / "index.html"


def _index_file_debug() -> dict[str, Any]:
    if not INDEX_PATH.exists():
        return {
            "exists": False,
            "path": str(INDEX_PATH),
            "cwd": os.getcwd(),
            "__file__": str(Path(__file__).resolve()),
        }
    stat = INDEX_PATH.stat()
    return {
        "exists": True,
        "path": str(INDEX_PATH),
        "cwd": os.getcwd(),
        "__file__": str(Path(__file__).resolve()),
        "size_bytes": stat.st_size,
        "mtime_epoch": stat.st_mtime,
    }


@asynccontextmanager
async def lifespan(_: FastAPI):
    print("[startup] cwd:", os.getcwd())
    print("[startup] __file__:", Path(__file__).resolve())
    print("[startup] index.html:", _index_file_debug())
    yield


app = FastAPI(lifespan=lifespan)


class ChatRequest(BaseModel):
    user_query: str
    thread_id: str


@app.get("/")
async def root(_: Request):
    # Debug: confirm which index.html is being served for each request.
    print("[GET /] serving:", _index_file_debug())

    if not INDEX_PATH.exists():
        raise HTTPException(
            status_code=500,
            detail=f"index.html not found at {INDEX_PATH} (cwd={os.getcwd()})",
        )

    # Prevent browser/proxy caching so HTML changes show immediately on refresh.
    no_cache_headers = {
        "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
        "Pragma": "no-cache",
        "Expires": "0",
    }
    return FileResponse(INDEX_PATH, headers=no_cache_headers)


@app.post("/api/chat")
async def chat(payload: ChatRequest, request: Request):
    config = {"configurable": {"thread_id": payload.thread_id}}
    inputs = {"user_query": payload.user_query}

    def _sse(data: dict[str, Any]) -> str:
        return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"

    async def _stream():
        node_messages = {
            "manager": "Agent manager is working...",
            "router": "Agent router is working...",
            "quant": "Agent quant is working...",
            "researcher": "Agent researcher is working...",
            "reporter": "Agent reporter is working...",
        }
        known_nodes = set(node_messages.keys())
        last_status: str | None = None
        final_report = ""

        try:
            yield _sse({"type": "status", "message": "Processing request..."})

            if hasattr(langgraph_app, "astream_events"):
                async def _events_iter():
                    try:
                        async for ev in langgraph_app.astream_events(inputs, config=config, version="v1"):
                            yield ev
                    except TypeError:
                        async for ev in langgraph_app.astream_events(inputs, config=config):
                            yield ev

                async for ev in _events_iter():
                    if await request.is_disconnected():
                        return

                    if not isinstance(ev, dict):
                        continue

                    event_type = str(ev.get("event") or "")
                    if event_type == "on_tool_start":
                        tool_name = str(ev.get("name") or "").strip() or "unknown_tool"
                        msg = f"Using tool: {tool_name}..."
                        if msg != last_status:
                            last_status = msg
                            yield _sse({"type": "status", "message": msg})

                    metadata = ev.get("metadata") or {}
                    node = metadata.get("langgraph_node") or metadata.get("node") or ev.get("name")
                    node = str(node or "").strip()
                    node_l = node.lower()
                    for k in known_nodes:
                        if node_l == k or node_l.endswith(f"{k}_node") or node_l.endswith(k):
                            node = k
                            break

                    data = ev.get("data") or {}
                    output = data.get("output")
                    chunk = data.get("chunk")

                    if isinstance(output, dict) and "final_report" in output:
                        final_report = str(output["final_report"] or "")

                    if isinstance(chunk, dict) and "final_report" in chunk:
                        final_report = str(chunk["final_report"] or "")

                    if node in known_nodes and event_type.endswith("_start"):
                        msg = node_messages.get(node)
                        if msg and msg != last_status:
                            last_status = msg
                            yield _sse({"type": "status", "message": msg})

            elif hasattr(langgraph_app, "astream"):
                async for state in langgraph_app.astream(inputs, config=config):
                    if await request.is_disconnected():
                        return
                    if isinstance(state, dict):
                        for _key, val in state.items():
                            if isinstance(val, dict) and "final_report" in val:
                                final_report = str(val["final_report"] or "")
                        if "final_report" in state:
                            final_report = str(state["final_report"] or "")

            elif hasattr(langgraph_app, "ainvoke"):
                result = await langgraph_app.ainvoke(inputs, config=config)
                if isinstance(result, dict):
                    final_report = str(result.get("final_report", "") or "")
            else:
                result = langgraph_app.invoke(inputs, config=config)
                if isinstance(result, dict):
                    final_report = str(result.get("final_report", "") or "")

            yield _sse({"type": "final", "response": final_report})
        except asyncio.CancelledError:
            return
        except Exception as e:
            yield _sse({"type": "error", "message": str(e)})

    headers = {
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }
    return StreamingResponse(_stream(), media_type="text/event-stream", headers=headers)


if __name__ == "__main__":
    import uvicorn

    # `reload=True` restarts the server on file changes (Python + index.html).
    uvicorn.run("web_server:app", host="0.0.0.0", port=8000, reload=True)
