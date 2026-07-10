import asyncio
import json
import logging
import pathlib
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sse_starlette.sse import EventSourceResponse

from app.config import settings
from app.database import init_db, get_conn
from app.models import ProjectsListResponse, ProjectDetail, ScriptPayload
from app.scraper import fetch_project_details
from app.pipeline import run_pipeline, SSE_BUS

logging.basicConfig(level=logging.INFO, format="[%(name)s] %(message)s")
log = logging.getLogger("main")

@asynccontextmanager
async def lifespan(app: FastAPI):
    pathlib.Path(settings.videos_dir).mkdir(parents=True, exist_ok=True)
    pathlib.Path(settings.tmp_dir).mkdir(parents=True, exist_ok=True)
    init_db()
    yield

app = FastAPI(title="ANRF ARG Video POC", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/api/health")
def health():
    return {"status": "ok"}

@app.get("/api/projects", response_model=ProjectsListResponse)
def list_projects(
    search: str = Query(""),
    sub_area: str = Query(""),
    state: str = Query(""),
    offset: int = Query(0),
    limit: int = Query(50),
):
    with get_conn() as conn:
        clauses = ["1=1"]
        params: list = []
        if search:
            clauses.append(
                "(LOWER(title) LIKE ? OR LOWER(pi_name) LIKE ? OR LOWER(institute) LIKE ?)"
            )
            like = f"%{search.lower()}%"
            params += [like, like, like]
        if sub_area:
            clauses.append("LOWER(sub_area) LIKE ?")
            params.append(f"%{sub_area.lower()}%")
        if state:
            clauses.append("LOWER(state) = ?")
            params.append(state.lower())
        where = " AND ".join(clauses)
        total = conn.execute(
            f"SELECT COUNT(*) FROM projects WHERE {where}", params
        ).fetchone()[0]
        rows = conn.execute(
            f"""SELECT id, file_num, title, pi_name, institute, state, sub_area,
                       total_cost, sanction_date, video_status
                FROM projects WHERE {where}
                ORDER BY sanction_date DESC
                LIMIT ? OFFSET ?""",
            params + [limit, offset],
        ).fetchall()
    return {"total": total, "projects": [dict(r) for r in rows]}

@app.get("/api/projects/{project_id}", response_model=ProjectDetail)
def get_project(project_id: str):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Project not found")
    d = dict(row)
    for hf in ("why_highlights", "how_highlights", "impact_highlights"):
        col = f"script_{hf}"
        if d.get(col):
            try:
                d[col] = json.loads(d[col])
            except (TypeError, ValueError):
                d[col] = []
    d["why_headline"]          = d.pop("script_why_headline", None)
    d["why_detail"]            = d.pop("script_why_detail", None)
    d["why_highlight_words"]   = d.pop("script_why_highlights", None)
    d["how_headline"]          = d.pop("script_how_headline", None)
    d["how_detail"]            = d.pop("script_how_detail", None)
    d["how_highlight_words"]   = d.pop("script_how_highlights", None)
    d["impact_headline"]       = d.pop("script_impact_headline", None)
    d["impact_detail"]         = d.pop("script_impact_detail", None)
    d["impact_highlight_words"] = d.pop("script_impact_highlights", None)
    d["narration"]             = d.pop("script_narration", None)
    return d

@app.post("/api/projects/{project_id}/fetch-details")
async def fetch_details(project_id: str):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT encoded_id FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
    if not row:
        raise HTTPException(404, "Project not found")
    details = await fetch_project_details(row["encoded_id"])
    with get_conn() as conn:
        conn.execute("""
            UPDATE projects SET
                pi_name        = COALESCE(NULLIF(?, ''), pi_name),
                pi_email       = ?,
                pi_designation = ?,
                pi_department  = ?,
                institute      = COALESCE(NULLIF(?, ''), institute),
                institute_addr = ?,
                rationale      = ?,
                scraped_at     = datetime('now')
            WHERE id = ?
        """, (
            details["pi_name"], details["pi_email"],
            details["pi_designation"], details["pi_department"],
            details["institute"], details["institute_addr"],
            details["rationale"], project_id,
        ))
    return {"ok": True, "scraped": True}

@app.post("/api/projects/{project_id}/generate-script")
async def gen_script(project_id: str):
    from app.script_gen import generate_script
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if not row:
        raise HTTPException(404)
    r = dict(row)
    if not r.get("rationale"):
        raise HTTPException(400, "Fetch project details first")
    result = await generate_script(
        title=r["title"],
        pi_name=r["pi_name"],
        designation=r.get("pi_designation", "Researcher"),
        department=r.get("pi_department", r["sub_area"]),
        institute=r["institute"],
        sub_area=r["sub_area"],
        rationale=r["rationale"],
        scheme_name=r.get("scheme_name", "Advanced Research Grant"),
    )
    with get_conn() as conn:
        conn.execute("""
            UPDATE projects SET
                script_why_headline     = ?,
                script_why_detail       = ?,
                script_why_highlights   = ?,
                script_how_headline     = ?,
                script_how_detail       = ?,
                script_how_highlights   = ?,
                script_impact_headline  = ?,
                script_impact_detail    = ?,
                script_impact_highlights = ?,
                script_narration        = ?,
                script_generated_at     = datetime('now')
            WHERE id = ?
        """, (
            result.get("why_headline"), result.get("why_detail"),
            json.dumps(result.get("why_highlight_words", [])),
            result.get("how_headline"), result.get("how_detail"),
            json.dumps(result.get("how_highlight_words", [])),
            result.get("impact_headline"), result.get("impact_detail"),
            json.dumps(result.get("impact_highlight_words", [])),
            result.get("narration"),
            project_id,
        ))
    return result

@app.put("/api/projects/{project_id}/script")
def save_script(project_id: str, payload: ScriptPayload):
    with get_conn() as conn:
        conn.execute("""
            UPDATE projects SET
                script_why_headline     = ?,
                script_why_detail       = ?,
                script_why_highlights   = ?,
                script_how_headline     = ?,
                script_how_detail       = ?,
                script_how_highlights   = ?,
                script_impact_headline  = ?,
                script_impact_detail    = ?,
                script_impact_highlights = ?,
                script_narration        = ?
            WHERE id = ?
        """, (
            payload.why_headline, payload.why_detail,
            json.dumps(payload.why_highlight_words),
            payload.how_headline, payload.how_detail,
            json.dumps(payload.how_highlight_words),
            payload.impact_headline, payload.impact_detail,
            json.dumps(payload.impact_highlight_words),
            payload.narration, project_id,
        ))
    return {"ok": True}

@app.post("/api/projects/{project_id}/generate-video")
async def start_video_gen(project_id: str):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if not row:
        raise HTTPException(404)
    r = dict(row)
    if not r.get("script_narration"):
        raise HTTPException(400, "Generate and save a script first")
    if r.get("video_status") == "processing":
        raise HTTPException(409, "Video generation already in progress")
    with get_conn() as conn:
        conn.execute(
            "UPDATE projects SET video_status='processing', video_error=NULL WHERE id=?",
            (project_id,),
        )
    asyncio.create_task(run_pipeline(project_id))
    return {"ok": True, "status": "processing"}

@app.get("/api/projects/{project_id}/status")
async def project_status(project_id: str):
    async def event_generator():
        with get_conn() as conn:
            past = conn.execute(
                "SELECT step, status, message FROM pipeline_events "
                "WHERE project_id = ? ORDER BY id",
                (project_id,),
            ).fetchall()
        for row in past:
            yield {"data": json.dumps({"step": row["step"], "status": row["status"], "message": row["message"]})}
            if row["step"] == "done" or row["status"] == "failed":
                return
        queue = asyncio.Queue()
        SSE_BUS.setdefault(project_id, []).append(queue)
        try:
            while True:
                event = await asyncio.wait_for(queue.get(), timeout=30.0)
                yield {"data": json.dumps(event)}
                if event.get("step") == "done" or event.get("status") == "failed":
                    break
        except asyncio.TimeoutError:
            yield {"data": json.dumps({"step": "ping"})}
        finally:
            SSE_BUS.get(project_id, []).remove(queue)
    return EventSourceResponse(event_generator())

@app.get("/api/videos/{project_id}")
def serve_video(project_id: str):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT video_path FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
    if not row or not row["video_path"]:
        raise HTTPException(404, "No video for this project")
    p = pathlib.Path(row["video_path"])
    if not p.exists():
        raise HTTPException(404, "Video file not found on disk")
    return FileResponse(str(p), media_type="video/mp4", filename=f"anrf-arg-{project_id}.mp4")
