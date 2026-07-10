from __future__ import annotations
import asyncio
import json
import logging
import pathlib
from typing import Any

from app.config import settings
from app.database import get_conn
from app.image_gen import generate_section_image
from app.tts import synthesize
from app.compositor import render_infographic
from app.video_composer import compose_zoomed_video

log = logging.getLogger("pipeline")

SSE_BUS: dict[str, list[asyncio.Queue]] = {}

async def _emit(project_id: str, step: str, status: str, message: str = ""):
    event: dict[str, Any] = {"step": step, "status": status, "message": message}
    for q in SSE_BUS.get(project_id, []):
        await q.put(event)
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO pipeline_events (project_id, step, status, message) VALUES (?,?,?,?)",
            (project_id, step, status, message),
        )

async def run_pipeline(project_id: str):
    try:
        with get_conn() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not row:
            raise ValueError(f"Project {project_id} not found")
        p = dict(row)
        tmp = pathlib.Path(settings.tmp_dir)

        await _emit(project_id, "generate_images", "started",
                    "Generating WHY / HOW / IMPACT illustrations with Gemini...")

        why_img, why_tel = generate_section_image(
            "why", p["title"], p.get("script_why_detail", ""),
            p.get("sub_area", ""),
        )
        await _emit(project_id, "generate_images", "progress",
                    f"WHY illustration done (palette={why_tel.get('palette_primary')})")
        how_img, how_tel = generate_section_image(
            "how", p["title"], p.get("script_how_detail", ""),
            p.get("sub_area", ""),
        )
        await _emit(project_id, "generate_images", "progress",
                    f"HOW illustration done (palette={how_tel.get('palette_primary')})")
        impact_img, imp_tel = generate_section_image(
            "impact", p["title"], p.get("script_impact_detail", ""),
            p.get("sub_area", ""),
        )
        await _emit(project_id, "generate_images", "done", "All illustrations generated")

        await _emit(project_id, "render_template", "started", "Rendering infographic template...")
        png_path = tmp / f"{project_id}_infographic.png"

        def _load_highlights(raw):
            if not raw:
                return []
            try:
                v = json.loads(raw)
                return v if isinstance(v, list) else []
            except (TypeError, ValueError):
                return []
        why_hl   = _load_highlights(p.get("script_why_highlights"))
        how_hl   = _load_highlights(p.get("script_how_highlights"))
        impact_hl = _load_highlights(p.get("script_impact_highlights"))

        script = {
            "why_headline":          p.get("script_why_headline", ""),
            "why_detail":            p.get("script_why_detail", ""),
            "why_highlight_words":   why_hl,
            "how_headline":          p.get("script_how_headline", ""),
            "how_detail":            p.get("script_how_detail", ""),
            "how_highlight_words":   how_hl,
            "impact_headline":       p.get("script_impact_headline", ""),
            "impact_detail":         p.get("script_impact_detail", ""),
            "impact_highlight_words": impact_hl,
        }
        await render_infographic(
            title=p["title"],
            pi_name=p["pi_name"],
            pi_email=p.get("pi_email", ""),
            pi_department=p.get("pi_department", p["sub_area"]),
            institute=p["institute"],
            sub_area=p["sub_area"],
            script=script,
            why_img=why_img, how_img=how_img, impact_img=impact_img,
            output_path=png_path,
        )
        await _emit(project_id, "render_template", "done", "Infographic rendered")

        await _emit(project_id, "synthesize_audio", "started",
                    "Synthesising narration with Sarvam TTS...")
        narration = p.get("script_narration", "")
        wav_bytes = await synthesize(narration)
        wav_path = tmp / f"{project_id}_narration.wav"
        wav_path.write_bytes(wav_bytes)
        await _emit(project_id, "synthesize_audio", "done", "Audio synthesis complete")

        await _emit(project_id, "compose_video", "started",
                    "Composing final video with dynamic zoom...")
        videos_dir = pathlib.Path(settings.videos_dir)
        videos_dir.mkdir(parents=True, exist_ok=True)
        mp4_path = videos_dir / f"{project_id}.mp4"
        await compose_zoomed_video(png_path, wav_path, mp4_path)
        png_path.unlink(missing_ok=True)
        wav_path.unlink(missing_ok=True)

        with get_conn() as conn:
            conn.execute(
                """UPDATE projects SET
                   video_status='done', video_path=?, video_generated_at=datetime('now')
                   WHERE id=?""",
                (str(mp4_path), project_id),
            )
        await _emit(project_id, "done", "done", "Video ready!")
        log.info("Pipeline complete for %s -> %s", project_id, mp4_path)

    except Exception as exc:
        log.exception("Pipeline failed for %s: %s", project_id, exc)
        with get_conn() as conn:
            conn.execute(
                "UPDATE projects SET video_status='failed', video_error=? WHERE id=?",
                (str(exc), project_id),
            )
        await _emit(project_id, "error", "failed", str(exc))
