from __future__ import annotations
import asyncio
import math
import logging
import pathlib
import subprocess
import wave

log = logging.getLogger("video-composer")

_ZOOM_FACTOR = 1.8

# Cinematic Ken-Burns animation: normal → zoom into section → pan across →
# zoom out → breathing time → next section.  Each section gets the full
# ken-burns treatment (text-side focus → diagram-side focus), then we
# return to a normal "breathing" full view before the next section.
#
# Flow (60s total):
#   0-7s   : intro / welcome — full view (breathing)
#   7-9s   : zoom in  (z 1.0→1.8, x 0→TEXT_X, y 0→WHY_Y)
#   9-15s  : hold at WHY text  (z=1.8, x=TEXT_X, y=WHY_Y)
#  15-17s  : pan WHY (x TEXT_X→DIAG_X, y stays)
#  17-19s  : hold at WHY diagram
#  19-21s  : zoom out to full
#  21-23s  : breathing (full view)
#  23-25s  : zoom into HOW diagram (HOW reverses the pan direction)
#  25-30s  : hold at HOW diagram
#  30-32s  : pan HOW (diagram → text)
#  32-34s  : hold at HOW text
#  34-36s  : zoom out
#  36-38s  : breathing
#  38-40s  : zoom into IMPACT text
#  40-45s  : hold at IMPACT text
#  45-47s  : pan IMPACT (text → diagram)
#  47-49s  : hold at IMPACT diagram
#  49-51s  : zoom out
#  51-60s  : closing — full view (extended breathing)
#
# z=1.8 → visible source region = 600×1067.  Body text is at source x≈515-1068
# (≈553 wide) so a 1.8× zoom shows ~95% of the text with x_left=440 (text focus).
# For diagram focus (image at x≈155-515) we pan left to x_left=180 so most of
# the image is visible while still keeping some text context on the right.
#
# zoompan's x/y are the TOP-LEFT of the visible source region (not the center).

_TEXT_X = 480   # x_left for text focus -> visible x: 480-1080 (text ~fully visible)
_DIAG_X = 180   # x_left for diagram focus -> visible x: 180-780 (image 180-515)

# Body text Y-centers: WHY 770, HOW 1080, IMPACT 1350.
# visible height at z=1.8 = 1067.  y_top = body_y - 533.
_WHY_Y = 770 - 533   # = 237
_HOW_Y = 1080 - 533  # = 547
_IMPACT_Y = 1350 - 533  # = 817

_Z_BPS = [
    # Intro (full view)
    (0, 1.0),
    (7, 1.0),
    # WHY — zoom in to text
    (9, _ZOOM_FACTOR),
    # Hold WHY text
    (15, _ZOOM_FACTOR),
    # Pan WHY to diagram (z unchanged)
    (17, _ZOOM_FACTOR),
    # Hold WHY diagram
    (19, _ZOOM_FACTOR),
    # Zoom out
    (21, 1.0),
    # Breathing at full
    (23, 1.0),
    # HOW — zoom into diagram (reversed direction)
    (25, _ZOOM_FACTOR),
    # Hold HOW diagram
    (30, _ZOOM_FACTOR),
    # Pan HOW to text
    (32, _ZOOM_FACTOR),
    # Hold HOW text
    (34, _ZOOM_FACTOR),
    # Zoom out
    (36, 1.0),
    # Breathing
    (38, 1.0),
    # IMPACT — zoom into text
    (40, _ZOOM_FACTOR),
    # Hold IMPACT text
    (45, _ZOOM_FACTOR),
    # Pan IMPACT to diagram
    (47, _ZOOM_FACTOR),
    # Hold IMPACT diagram
    (49, _ZOOM_FACTOR),
    # Zoom out
    (51, 1.0),
    # Closing full view
    (60, 1.0),
]

_Y_BPS = [
    (0, 0.0),
    (7, 0.0),
    (9, _WHY_Y),
    (15, _WHY_Y),
    (17, _WHY_Y),
    (19, _WHY_Y),
    (21, 0.0),
    (23, 0.0),
    (25, _HOW_Y),
    (30, _HOW_Y),
    (32, _HOW_Y),
    (34, _HOW_Y),
    (36, 0.0),
    (38, 0.0),
    (40, _IMPACT_Y),
    (45, _IMPACT_Y),
    (47, _IMPACT_Y),
    (49, _IMPACT_Y),
    (51, 0.0),
    (60, 0.0),
]

# X timeline.  WHY: text → diagram.  HOW: diagram → text.  IMPACT: text → diagram.
_X_BPS = [
    (0, 0),
    (7, 0),
    (9, _TEXT_X),       # WHY text focus
    (15, _TEXT_X),
    (17, _DIAG_X),      # WHY pan to diagram
    (19, _DIAG_X),
    (21, 0),           # WHY zoom out
    (23, 0),           # breathing
    (25, _DIAG_X),      # HOW diagram focus (reverse)
    (30, _DIAG_X),
    (32, _TEXT_X),      # HOW pan to text
    (34, _TEXT_X),
    (36, 0),           # HOW zoom out
    (38, 0),           # breathing
    (40, _TEXT_X),      # IMPACT text focus
    (45, _TEXT_X),
    (47, _DIAG_X),      # IMPACT pan to diagram
    (49, _DIAG_X),
    (51, 0),           # IMPACT zoom out
    (60, 0),           # closing
]


def _build_interp_expr(bps: list[tuple[float, float]], fps: int = 30) -> str:
    if not bps:
        return "0"
    # zoompan doesn't expose a time variable we can rely on;
    # use `on` (current frame number, 1..d) and convert breakpoint seconds to frames.
    def t_to_f(t: float) -> int:
        return int(round(t * fps))
    expr = str(bps[-1][1])
    for i in range(len(bps) - 1, 0, -1):
        f_cur = t_to_f(bps[i][0])
        v_cur = bps[i][1]
        f_prev = t_to_f(bps[i - 1][0])
        v_prev = bps[i - 1][1]
        if v_cur == v_prev:
            interp = str(v_cur)
        elif i == 1 and bps[0][0] == 0:
            interp = f"{v_prev}+({v_cur - v_prev})*(on/{f_cur})"
        else:
            df = f_cur - f_prev
            dv = v_cur - v_prev
            interp = f"{v_prev}+({dv})*((on-{f_prev})/{df})"
        expr = f"if(lte(on,{f_cur}),{interp},{expr})"
    return expr


async def compose_zoomed_video(
    full_png: pathlib.Path,
    wav_path: pathlib.Path,
    output_path: pathlib.Path,
) -> pathlib.Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav_path), "r") as wf:
        audio_dur = wf.getnframes() / wf.getframerate()
    log.info("Audio duration: %.2fs, building dynamic zoom video", audio_dur)

    fps = 30
    anim_dur = max(60.0, audio_dur)
    d_frames = int(math.ceil(anim_dur * fps))

    z_expr = _build_interp_expr(_Z_BPS, fps=fps)
    y_expr = _build_interp_expr(_Y_BPS, fps=fps)
    x_expr = _build_interp_expr(_X_BPS, fps=fps)

    filter_complex = (
        f"[0:v]zoompan="
        f"z='{z_expr}':"
        f"x='{x_expr}':"
        f"y='{y_expr}':"
        f"d={d_frames}:"
        f"s=1080x1920:"
        f"fps={fps}"
        f",format=yuv420p[vout]"
    )

    cmd = [
        "ffmpeg", "-y",
        "-loop", "1", "-framerate", str(fps), "-i", str(full_png),
        "-i", str(wav_path),
        "-filter_complex", filter_complex,
        "-map", "[vout]",
        "-map", "1:a",
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "128k",
        "-shortest",
        "-movflags", "+faststart",
        str(output_path),
    ]
    log.info("Running FFmpeg zoompan:\n%s", " ".join(cmd))
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()
    if proc.returncode != 0:
        log.error("FFmpeg failed:\n%s", stderr.decode())
        raise subprocess.CalledProcessError(proc.returncode, cmd, stderr=stderr)
    size_mb = output_path.stat().st_size / 1024 / 1024
    out_dur = output_path.stat().st_size  # will get real dur from ffprobe
    log.info("Video composed -> %s (%.1f MB)", output_path, size_mb)
    return output_path


async def _compose_video_static(
    png_path: pathlib.Path,
    wav_path: pathlib.Path,
    output_path: pathlib.Path,
) -> pathlib.Path:
    """Fallback: single static PNG (no zoom). Used for local/debug."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav_path), "r") as wf:
        duration_s = wf.getnframes() / wf.getframerate()
    cmd = [
        "ffmpeg", "-y",
        "-loop", "1",
        "-i", str(png_path),
        "-i", str(wav_path),
        "-filter_complex",
        "[0:v]scale=1080:1920:force_original_aspect_ratio=disable,setsar=1[vout]",
        "-map", "[vout]",
        "-map", "1:a",
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "128k",
        "-shortest",
        "-movflags", "+faststart",
        str(output_path),
    ]
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()
    if proc.returncode != 0:
        log.error("FFmpeg failed:\n%s", stderr.decode())
        raise subprocess.CalledProcessError(proc.returncode, cmd, stderr=stderr)
    return output_path
