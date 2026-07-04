from __future__ import annotations
import asyncio
import base64
import json
import logging
import re
import httpx

log = logging.getLogger("tts")

SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech"
MAX_CHARS_PER_CHUNK = 400
SAMPLE_RATE = 22050

async def synthesize(text: str, api_key: str | None = None) -> bytes:
    if api_key is None:
        from app.config import settings as _st
        api_key = _st.sarvam_api_key
    if not api_key:
        raise RuntimeError("SARVAM_API_KEY not set")
    chunks = _split_text(text)
    if not chunks:
        return b""
    async with httpx.AsyncClient(timeout=30.0) as client:
        async def _one(chunk):
            log.info("TTS chunk %d chars", len(chunk))
            resp = await client.post(
                SARVAM_TTS_URL,
                headers={
                    "api-subscription-key": api_key,
                    "Content-Type": "application/json",
                },
                content=json.dumps({
                    "inputs": [chunk],
                    "target_language_code": "en-IN",
                    "speaker": "ritu",
                    "pace": 0.92,
                    "speech_sample_rate": SAMPLE_RATE,
                    "temperature": 0.6,
                    "model": "bulbul:v3",
                }),
            )
            if resp.status_code != 200:
                err = resp.json().get("error") or {}
                msg = err.get("message", resp.text)[:200]
                code = err.get("code", resp.status_code)
                raise RuntimeError(f"Sarvam {code}: {msg}")
            data = resp.json()
            audio_b64 = data.get("audios", [None])[0]
            if not audio_b64:
                raise RuntimeError(f"Sarvam returned no audio: {data}")
            return base64.b64decode(audio_b64)
        wav_chunks: list[bytes] = await asyncio.gather(*[_one(c) for c in chunks])
    return _concat_wav(wav_chunks) if len(wav_chunks) > 1 else wav_chunks[0]

def _split_text(text: str) -> list[str]:
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())
    chunks: list[str] = []
    current = ""
    for s in sentences:
        if len(current) + len(s) + 1 <= MAX_CHARS_PER_CHUNK:
            current += (" " if current else "") + s
        else:
            if current:
                chunks.append(current)
            current = s
    if current:
        chunks.append(current)
    return chunks or [text[:MAX_CHARS_PER_CHUNK]]

def _concat_wav(chunks: list[bytes]) -> bytes:
    import struct
    if not chunks:
        return b""
    if len(chunks) == 1:
        return chunks[0]
    header = chunks[0][:44]
    pcm_parts = [chunks[0][44:]]
    for chunk in chunks[1:]:
        pcm_parts.append(chunk[44:])
    total_pcm = b"".join(pcm_parts)
    total_size = 36 + len(total_pcm)
    data_size = len(total_pcm)
    header_list = bytearray(header)
    struct.pack_into("<I", header_list, 4, total_size)
    struct.pack_into("<I", header_list, 40, data_size)
    return bytes(header_list) + total_pcm
