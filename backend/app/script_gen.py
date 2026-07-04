import json
import logging
from google import genai as genai_sdk
from google.genai import types

log = logging.getLogger("script-gen")

_SCRIPT_SCHEMA = types.Schema(
    type=types.Type.OBJECT,
    properties={
        "why_headline":          types.Schema(type=types.Type.STRING),
        "why_detail":            types.Schema(type=types.Type.STRING),
        "why_highlight_words":   types.Schema(
            type=types.Type.ARRAY,
            items=types.Schema(type=types.Type.STRING),
        ),
        "how_headline":          types.Schema(type=types.Type.STRING),
        "how_detail":            types.Schema(type=types.Type.STRING),
        "how_highlight_words":   types.Schema(
            type=types.Type.ARRAY,
            items=types.Schema(type=types.Type.STRING),
        ),
        "impact_headline":       types.Schema(type=types.Type.STRING),
        "impact_detail":         types.Schema(type=types.Type.STRING),
        "impact_highlight_words": types.Schema(
            type=types.Type.ARRAY,
            items=types.Schema(type=types.Type.STRING),
        ),
        "narration":             types.Schema(type=types.Type.STRING),
    },
    required=[
        "why_headline", "why_detail", "why_highlight_words",
        "how_headline", "how_detail", "how_highlight_words",
        "impact_headline", "impact_detail", "impact_highlight_words",
        "narration",
    ],
)

SYSTEM_PROMPT = """You are a science communicator for ANRF (Anusandhan National Research Foundation),
India's national research funding body. Your job is to create concise, accurate, and inspiring
1-minute explainer video scripts for government-funded research projects, intended for a general
educated Indian audience. The tone should be confident, accessible, and proud of Indian science."""

USER_PROMPT_TEMPLATE = """
PROJECT DETAILS:
Title: {title}
PI: {pi_name} ({designation}, Department of {department})
Institute: {institute}
Field: {sub_area}
Project Summary / Rationale:
---
{rationale}
---

Generate a structured script for a 60-second explainer video. The video has three sections:
WHY, HOW, and IMPACT. Return ONLY a JSON object with these exact keys:

{{
  "why_headline": "<8-12 word punchy headline for WHY - the problem/motivation>",
  "why_detail": "<2-3 sentence expansion of WHY, max 60 words, plain language>",
  "why_highlight_words": ["<up to 3 important words/phrases to visually highlight>"],
  "how_headline": "<8-12 word headline for HOW - the methodology>",
  "how_detail": "<2-3 sentence expansion of HOW, max 60 words>",
  "how_highlight_words": ["<up to 3 important words/phrases>"],
  "impact_headline": "<8-12 word headline for IMPACT - the outcome/significance>",
  "impact_detail": "<2-3 sentence expansion of IMPACT, max 60 words>",
  "impact_highlight_words": ["<up to 3 important words/phrases>"],
  "narration": "<Complete spoken script for 60 seconds (~140-155 words). Structure:
                 - Opening hook (10s): state the problem compellingly
                 - WHY (15s): why this research matters
                 - HOW (15s): how the team is solving it
                 - IMPACT (15s): what difference it makes for India/world
                 - Closing (5s): 'This research is funded by ANRF - India's national research foundation.'
                 No section labels in narration - it must flow as natural spoken language.>"
}}

CONSTRAINTS:
- Do NOT invent facts not present in the rationale.
- Highlight words must appear verbatim in the corresponding detail text (lowercase-insensitive).
- The highlight phrases should be 1-3 word noun phrases.
- Narration must be exactly 1-2 sentences per section plus the closing line.
- Target 140-155 words in narration.
- Return ONLY the JSON object, no markdown fences, no preamble.
- Don't send back complex equations or formulas.
"""

async def generate_script(
    title: str,
    pi_name: str,
    designation: str,
    department: str,
    institute: str,
    sub_area: str,
    rationale: str,
) -> dict:
    from app.config import settings as _st
    api_key = _st.gemini_api_key or _st.google_api_key
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not set")
    client = genai_sdk.Client(api_key=api_key)
    prompt = USER_PROMPT_TEMPLATE.format(
        title=title,
        pi_name=pi_name,
        designation=designation or "Researcher",
        department=department or "Research",
        institute=institute,
        sub_area=sub_area,
        rationale=rationale[:3000],
    )
    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                temperature=0.7,
                max_output_tokens=8192,
                response_mime_type="application/json",
                response_schema=_SCRIPT_SCHEMA,
                safety_settings=[
                    {"category": "HARM_CATEGORY_HARASSMENT",       "threshold": "BLOCK_ONLY_HIGH"},
                    {"category": "HARM_CATEGORY_HATE_SPEECH",      "threshold": "BLOCK_ONLY_HIGH"},
                    {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT","threshold": "BLOCK_ONLY_HIGH"},
                    {"category": "HARM_CATEGORY_DANGEROUS_CONTENT","threshold": "BLOCK_ONLY_HIGH"},
                ],
            ),
        )
        # Check if the response was blocked or truncated
        if hasattr(response, "candidates") and response.candidates:
            fr = response.candidates[0].finish_reason
            if fr and fr.name != "STOP":
                log.warning("Gemini finish_reason=%s, text_len=%d", fr.name, len(response.text or ""))
        # Log prompt feedback if blocked
        if hasattr(response, "prompt_feedback") and response.prompt_feedback:
            pf = response.prompt_feedback
            if pf.block_reason:
                log.error("Gemini prompt blocked: block_reason=%s", pf.block_reason)
                raise RuntimeError(f"Gemini prompt blocked: {pf.block_reason}")
        return json.loads(response.text)
    except json.JSONDecodeError as e:
        log.error("Script gen: Gemini returned malformed JSON: %s", e)
        log.error("Raw response (%d chars): %s", len(response.text), response.text[:500])
        if response.candidates:
            log.error("finish_reason=%s", response.candidates[0].finish_reason)
        log.warning("Returning fallback script to avoid 500 crash")
        return {
            "why_headline": "Unable to generate",
            "why_detail": "The AI model returned an incomplete response. Please try again.",
            "why_highlight_words": [],
            "how_headline": "Unable to generate",
            "how_detail": "Please try again.",
            "how_highlight_words": [],
            "impact_headline": "Unable to generate",
            "impact_detail": "Please try again.",
            "impact_highlight_words": [],
            "narration": "",
            "_error": True,
        }
    except Exception as e:
        log.error("Script gen failed: %s", e)
        raise
