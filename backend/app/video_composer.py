from __future__ import annotations
import asyncio
import logging
import pathlib
import subprocess

log = logging.getLogger("video-composer")

async def compose_video(
    png_path: pathlib.Path,
    wav_path: pathlib.Path,
    output_path: pathlib.Path,
) -> pathlib.Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    probe_cmd = [
        "ffprobe", "-v", "quiet",
        "-show_entries", "format=duration",
        "-of", "csv=p=0",
        str(wav_path),
    ]
    result = subprocess.run(probe_cmd, capture_output=True, text=True, check=True)
    duration_s = float(result.stdout.strip())
    log.info("Audio duration: %.2fs", duration_s)
    cmd = [
        "ffmpeg", "-y",
        "-loop", "1",
        "-i", str(png_path),
        "-i", str(wav_path),
        "-filter_complex",
        "[0:v]scale=1080:1920:force_original_aspect_ratio=disable,"
        "setsar=1[vout]",
        "-map", "[vout]",
        "-map", "1:a",
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "128k",
        "-t", str(duration_s),
        "-movflags", "+faststart",
        str(output_path),
    ]
    log.info("Running FFmpeg: %s", " ".join(cmd))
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
    log.info("Video composed -> %s (%.1f MB, %.1fs)", output_path, size_mb, duration_s)
    return output_path
