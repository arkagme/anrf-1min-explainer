# ANRF ARG Research-to-Reel POC

Standalone proof-of-concept that converts ANRF ARG-funded research projects (from the PRISM portal) into ~60-second portrait explainer videos.

## Quick start (5 min)

```bash
# 1. Backend
cd backend
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
playwright install-deps chromium
cp ../anrf_arg_new.png assets/anrf-logo.png
cp ../prism_clean_anrf_response.json data/prism_anrf_arg.json
uvicorn app.main:app --host 127.0.0.1 --port 8000 &

# 2. Frontend
cd ../frontend
npm install
npm run dev &

# 3. Open
open http://localhost:5173
```

## Environment variables

Copy `backend/.env` and fill in:

```
GEMINI_API_KEY=...   # for script + image generation
SARVAM_API_KEY=...   # for text-to-speech
```

## What you can do

- Browse all 485 ANRF ARG projects in a card grid
- Click a card to open its detail panel
- "Fetch Full Details" → scrapes PI email, designation, rationale from PRISM
- "Generate Script" → AI writes WHY/HOW/IMPACT headlines + narration
- "Generate Video" → pipeline creates a 1080×1920 portrait MP4

## Files

- `guide.md` — full reference design (template spec, code samples, deployment)
- `BUILD_PLAN.md` — step-by-step build guide
- `backend/` — FastAPI Python backend
- `frontend/` — React + Tailwind frontend
- `response.html` — sample PRISM detail page
- `prism_clean_anrf_response.json` — seed JSON with 485 projects
- `output_progressive_*.mp4` — reference video samples
