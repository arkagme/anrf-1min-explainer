from __future__ import annotations
import logging
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout
from google import genai as genai_sdk
from google.genai import errors as genai_errors
from google.genai import types

log = logging.getLogger("image-gen")

MODEL = "gemini-3.1-flash-image"
TIMEOUT_S = 30.0
MAX_ATTEMPTS = 2
BACKOFF_S = 2.0

_DOMAIN_PALETTES = {
    "biology":     ("clean white (#ffffff)",       "#00729B", "#003FA7"),
    "biomedical":  ("clean white (#ffffff)",       "#00729B", "#003FA7"),
    "health":      ("clean white (#ffffff)",       "#00729B", "#003FA7"),
    "chemistry":   ("clean white (#ffffff)",       "#00729B", "#003FA7"),
    "organic":     ("clean white (#ffffff)",       "#00729B", "#003FA7"),
    "inorganic":   ("clean white (#ffffff)",       "#00729B", "#003FA7"),
    "physics":     ("clean white (#ffffff)",       "#00729B", "#003FA7"),
    "quantum":     ("very light grey (#f8fafc)",   "#00729B", "#003FA7"),
    "material":    ("clean white (#ffffff)",       "#0059B8", "#01708F"),
    "condensed":   ("clean white (#ffffff)",       "#0059B8", "#01708F"),
    "mechanical":  ("clean white (#ffffff)",       "#0059B8", "#01708F"),
    "robotics":    ("clean white (#ffffff)",       "#0059B8", "#01708F"),
    "power":       ("clean white (#ffffff)",       "#0059B8", "#01708F"),
    "electric":    ("clean white (#ffffff)",       "#0059B8", "#01708F"),
    "communication":("clean white (#ffffff)",      "#0059B8", "#01708F"),
    "signal":      ("clean white (#ffffff)",       "#0059B8", "#01708F"),
    "computer":    ("clean white (#ffffff)",       "#0059B8", "#01708F"),
    "software":    ("clean white (#ffffff)",       "#0059B8", "#01708F"),
    "data":        ("clean white (#ffffff)",       "#0059B8", "#01708F"),
    "earth":       ("very light sky blue (#f0f8ff)", "#57812C", "#4B3EAC"),
    "climate":     ("very light sky blue (#f0f8ff)", "#57812C", "#4B3EAC"),
    "atmospheric": ("very light sky blue (#f0f8ff)", "#57812C", "#4B3EAC"),
    "plant":       ("very light green (#f5fbf5)",  "#57812C", "#4B3EAC"),
    "agriculture": ("very light green (#f5fbf5)",  "#57812C", "#4B3EAC"),
    "civil":       ("very light grey (#f8f8f8)",   "#0059B8", "#01708F"),
    "mining":      ("very light grey (#f8f8f8)",   "#0059B8", "#01708F"),
    "mathematics": ("clean white (#ffffff)",       "#00729B", "#003FA7"),
    "statistical": ("clean white (#ffffff)",       "#00729B", "#003FA7"),
}
_DEFAULT_PALETTE = ("clean white (#ffffff)", "#0059B8", "#01708F")

def _detect_palette(sub_area: str) -> tuple[str, str, str]:
    if not sub_area:
        return _DEFAULT_PALETTE
    s = sub_area.lower()
    for kw, pal in _DOMAIN_PALETTES.items():
        if kw in s:
            return pal
    return _DEFAULT_PALETTE

_SECTION_ROLES = {
    "why": (
        "WHY (the problem / motivation / status quo that this research challenges). "
        "Show the actual subject matter of the research: the molecule, structure, "
        "organism, device, or phenomenon the project is about. "
        "Make the viewer think 'this is what the project studies'."
    ),
    "how": (
        "HOW (the method / approach / process). "
        "Show the actual technique, tool, or process: a piece of equipment, a "
        "lab apparatus, a workflow without text labels, a manufacturing process, "
        "etc. If the method has 3-4 sequential steps, show them as small "
        "left-to-right vignettes connected by thin arrows."
    ),
    "impact": (
        "IMPACT (the outcome / benefit / transformation). "
        "Show the positive real-world result: a healed bone, a working device, "
        "a flourishing plant, a synthesized material being used. "
        "Optimistic, forward-looking. If 2-3 stage snapshots (before/during/after), "
        "show them as left-to-right vignettes."
    ),
}

def _build_prompt(section: str, title: str, detail: str, sub_area: str) -> str:
    bg_hint, primary, accent = _detect_palette(sub_area)
    role = _SECTION_ROLES.get(section, _SECTION_ROLES["why"])
    detail = (detail or "").strip()[:400]
    return f"""You are creating a single composite scientific illustration for a research explainer video.

IMPORTANT: everything in this prompt - including any mention of zones, regions, fractions, measurements, or layout - is an instruction for how to compose the image. None of it is content to draw. Do not render any of these instructions, labels, numbers, or descriptions as text, captions, or annotations anywhere in the image. The image must contain the illustration only, with no writing at all.

Research project title: {title}
Section: {role}

Project description for this section: {detail}

ILLUSTRATION REQUIREMENTS:
- Create one composite scientific illustration that depicts the ACTUAL subject matter of the research.
- Use the actual objects, systems, organisms, devices, or environments that this research concerns.

COLOUR AND STYLE:
- Background: {bg_hint} - must be LIGHT (near white or very light pastel). NOT dark. NOT black.
- Primary illustration colour: {primary}
- Secondary accent colour: {accent}
- Style: clean scientific editorial illustration with a flat-vector feel - crisp edges, bold fills.
- Colours must be vivid on the light background so they POP.

COMPOSITION:
- The image is a 1:1 square, used as a section illustration inside a larger infographic card.
- Fill the square confidently - the illustration is the entire content.
- For HOW and IMPACT sections, you may use up to 3-4 small left-to-right vignettes connected by thin arrows to show a sequence. This is the only diagram-like element allowed. NO labels, NO text on arrows.
- For WHY sections, prefer a single hero illustration.

HARD CONSTRAINTS:
- No text, letters, numbers, labels, captions, watermarks, or any written characters anywhere in the image.
- No human faces or photographic elements.
- No dark or black backgrounds.
- No audio/podcast/microphone/waveform imagery.
- No dashboard, gauges, meters, or UI elements.
- No corporate clipart style.

Use Google Search and Image Search to research what the real SUBJECT MATTER of this research looks like."""

def _make_client() -> genai_sdk.Client:
    from app.config import settings as _st
    return genai_sdk.Client(api_key=_st.gemini_api_key or _st.google_api_key)

def _do_generate(prompt: str) -> bytes | None:
    client = _make_client()
    response = client.models.generate_content(
        model=MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_modalities=["IMAGE"],
            tools=[types.Tool(google_search=types.GoogleSearch())],
        ),
    )
    if not response or not response.candidates:
        return None
    cand = response.candidates[0]
    fr = getattr(cand, "finish_reason", None)
    if fr and getattr(fr, "name", "") not in ("STOP", ""):
        log.warning("finish_reason=%s, no image content", fr.name)
    content = getattr(cand, "content", None)
    if content is None:
        return None
    for part in (getattr(content, "parts", None) or []):
        inline = getattr(part, "inline_data", None)
        if inline and getattr(inline, "mime_type", "") and inline.mime_type.startswith("image/"):
            return inline.data
    return None

def _is_retryable(exc: Exception) -> bool:
    if isinstance(exc, genai_errors.APIError):
        return exc.code in (429, 500, 502, 503, 504)
    if isinstance(exc, TypeError):
        return False
    return not isinstance(exc, (ValueError,))

def generate_section_image(
    section: str,
    title: str,
    detail: str,
    sub_area: str,
) -> tuple[bytes | None, dict]:
    _, primary, accent = _detect_palette(sub_area)
    telemetry = {
        "section": section,
        "palette_primary": primary,
        "palette_accent": accent,
        "attempts": 0,
        "last_error": "",
    }
    try:
        _make_client()
    except Exception as exc:
        log.error("[%s] unable to create Vertex AI/Gemini client: %s", section, exc)
        telemetry["last_error"] = f"client error: {exc}"
        return None, telemetry
    prompt = _build_prompt(section, title, detail, sub_area)
    last_error = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        telemetry["attempts"] = attempt
        log.info("[%s] image-gen attempt %d/%d", section, attempt, MAX_ATTEMPTS)
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(_do_generate, prompt)
            try:
                data = fut.result(timeout=TIMEOUT_S)
                if data:
                    log.info("[%s] image-gen succeeded on attempt %d", section, attempt)
                    return data, telemetry
                last_error = "model returned no image"
                log.warning("[%s] %s", section, last_error)
            except FutTimeout:
                last_error = f"attempt {attempt} timed out (>={TIMEOUT_S}s)"
                log.warning("[%s] %s", section, last_error)
            except Exception as exc:
                err_msg = f"{type(exc).__name__}: {exc}"[:300]
                if not _is_retryable(exc):
                    last_error = f"non-retryable: {err_msg}"
                    log.error("[%s] %s", section, last_error)
                    break
                last_error = err_msg
                log.warning("[%s] retryable error: %s", section, err_msg)
        if attempt < MAX_ATTEMPTS:
            time.sleep(BACKOFF_S)
    telemetry["last_error"] = last_error
    log.error("[%s] image-gen failed after %d attempts: %s", section, MAX_ATTEMPTS, last_error)
    return None, telemetry
