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

def _truncate_20(d: dict, key: str):
    val = d.get(key, "")
    words = val.split()
    if len(words) > 20:
        d[key] = " ".join(words[:20]) + "…"
        d.setdefault("_errors", []).append(f"{key} truncated to 20 words")


def _truncate_headline(d: dict, key: str, max_words: int = 5):
    val = d.get(key, "")
    words = val.split()
    if len(words) > max_words:
        d[key] = " ".join(words[:max_words])
        d.setdefault("_errors", []).append(f"{key} truncated to {max_words} words")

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
Scheme: {scheme_name}
Project Summary / Rationale:
---
{rationale}
---

Generate a structured script for a 60-second explainer video. The video has three sections:
WHY, HOW, and IMPACT. Return ONLY a JSON object with these exact keys:

{{
  "why_headline": "<3-5 word punchy headline for WHY - the problem/motivation, MAX 5 words>",
  "why_detail": "<1-2 sentence expansion of WHY, max 20 words, paraphrase not verbatim copy of rationale>",
  "why_highlight_words": ["<up to 3 important words/phrases to visually highlight>"],
  "how_headline": "<3-5 word headline for HOW - the methodology, MAX 5 words>",
  "how_detail": "<1-2 sentence expansion of HOW, max 20 words, paraphrase not verbatim copy of rationale>",
  "how_highlight_words": ["<up to 3 important words/phrases>"],
  "impact_headline": "<3-5 word headline for IMPACT - the outcome/significance, MAX 5 words>",
  "impact_detail": "<1-2 sentence expansion of IMPACT, max 20 words, paraphrase not verbatim copy of rationale>",
  "impact_highlight_words": ["<up to 3 important words/phrases>"],
  "narration": "<Complete spoken script for 60 seconds (~140-155 words TOTAL, including the opening line).
                 MUST start with: 'Welcome to this short reel on {title}, by {pi_name} and team, funded under the ANRF {scheme_name}.'
                 Then continue:
                 - WHY (15s): why this research matters
                 - HOW (15s): how the team is solving it
                 - IMPACT (15s): what difference it makes for India/world
                 - Closing (5s): 'This research is funded by ANRF - India's national research foundation.'
                 No section labels in narration - it must flow as natural spoken language.
                 STRICT LIMIT: entire narration must be 140–155 words. Count carefully.>"
}}

CONSTRAINTS:
- Do NOT invent facts not present in the rationale.
- Highlight words must appear verbatim in the corresponding detail text (lowercase-insensitive).
- The highlight phrases should be 1-3 word noun phrases.
- For why_detail, how_detail, impact_detail: paraphrase the rationale into plain language; do NOT copy phrases verbatim. Max 20 words each.
- Narration: 1 punchy sentence per section plus the closing line. Target 140-155 words.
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
    scheme_name: str = "Advanced Research Grant",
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
        scheme_name=scheme_name,
    )
    try:
        response = client.models.generate_content(
            model="gemini-3.1-flash-lite",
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
        result = json.loads(response.text)
        _truncate_20(result, "why_detail")
        _truncate_20(result, "how_detail")
        _truncate_20(result, "impact_detail")
        _truncate_headline(result, "why_headline", max_words=5)
        _truncate_headline(result, "how_headline", max_words=5)
        _truncate_headline(result, "impact_headline", max_words=5)
        return result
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
            "_errors": [],
        }
    except Exception as e:
        log.error("Script gen failed: %s", e)
        raise
