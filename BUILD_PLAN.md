# ANRF ARG Research-to-Reel — Build Plan
**Version 1.0 · July 2026**

This is the **execution** document. It is the plan an agent follows, phase by phase, to build the POC. The reference design (template spec, code samples, deployment recipes) lives in `guide.md` — this file tells you **what to do first, how to verify it worked, and what to do when it doesn't**.

The output is a standalone POC: a FastAPI backend + React frontend + static-info MP4 generator, with no SARAL integration. It will be ported to SARAL later.

---

## §A. What this POC is

A web app that lets a user pick any of the **485 ANRF ARG-funded research projects** (April 2026 – March 2027 batch), reads the project details from the PRISM portal on demand, calls Gemini to generate a WHY/HOW/IMPACT script + 3 nano-banana illustrations, calls Sarvam TTS to narrate it, and renders a 1080×1920 portrait MP4 whose single static frame follows the ANRF infographic template (audited from two reference samples in this folder).

```
┌─────────────────────────────────────────────────────────────────────┐
│                   PRISM Seed JSON (485 projects)                    │
│                      backend/data/prism_anrf_arg.json               │
└──────────────────────────────┬──────────────────────────────────────┘
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                  FastAPI Backend  (port 8000)                       │
│  GET  /api/projects          list (paginated, filterable)            │
│  GET  /api/projects/{id}     detail (auto-fetches PRISM on miss)    │
│  POST /api/projects/{id}/fetch-details   BeautifulSoup scrape       │
│  POST /api/projects/{id}/generate-script Gemini 2.5 Flash           │
│  PUT  /api/projects/{id}/script          save edits (with highlights)│
│  POST /api/projects/{id}/generate-video  async pipeline (SSE)       │
│  GET  /api/projects/{id}/status          SSE progress stream        │
│  GET  /api/health                        health check                │
│  GET  /api/videos/{id}                   serve MP4 from disk         │
│                                                                     │
│  Pipeline (sequential, one job at a time, single worker):            │
│    1. generate_images   (3× nano-banana 1:1 composite illustrations)│
│    2. render_template   (Playwright → 1080×1920 PNG with QR + hex)  │
│    3. synthesize_audio  (Sarvam TTS bulbul:v1, 500-char chunks)     │
│    4. compose_video     (FFmpeg → H.264 portrait MP4)                │
└──────────────────────────────┬──────────────────────────────────────┘
                               │   Nginx /api/* reverse proxy
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│              React Frontend (Vite build, served by Nginx)           │
│  ProjectGrid → ProjectCard[] → ProjectSidePanel                     │
│                                ├── OverviewTab                      │
│                                ├── ScriptTab (editable, highlights) │
│                                └── VideoTab (SSE + player)           │
└─────────────────────────────────────────────────────────────────────┘
```

**Layout (1080×1920 portrait, audited from samples):**

```
┌──────────────────────────────────┐ y=0
│  Header (440px)                  │  ANRF logo + project title + hex bg
│  ─────────────────────────────── │ y=440
│  PI Row (132px)                  │  👤 name | 🏛 institute | ⚗ department
│  ─────────────────────────────── │ y=572
│  WHY Section (318px, #003FA7)    │  ? (label) | [illustration] | text
│  ─────────────────────────────── │ y=890
│  HOW Section (318px, #01708F)    │  💡 (label) | [illustration] | text
│  ─────────────────────────────── │ y=1208
│  IMPACT Section (318px, #4B3EAC) │  📈 (label) | [illustration] | text
│  ─────────────────────────────── │ y=1526
│  Contact Bar (84px, #002D7A)     │  ✉ email
│  ─────────────────────────────── │ y=1610
│  Footer (310px, #002B74)         │  [QR] | globe + 3 lines + URL + hex
└──────────────────────────────────┘ y=1920
```

Full template spec (colors, fonts, icons, hex SVG, QR code) is in `guide.md` §3.

---

## §B. The 9 phases

Each phase is independent enough that you can stop after any one and have something demonstrable. The verification step at the end of each phase is what you run to confirm "yes, this works, on to the next phase."

The whole build is designed to take ~6-10 hours of focused work in a single sitting for an experienced agent.

### Phase 1 — Repo scaffold + Python venv + system deps
**Goal:** the `backend/` and `frontend/` directories exist, the Python venv is up, all the heavy libraries install cleanly, and the basic FastAPI app can boot.

**Files touched:**
- `backend/app/__init__.py` (empty)
- `backend/app/main.py` (just the `app = FastAPI()` and a `/api/health` endpoint)
- `backend/app/config.py` (settings from env)
- `backend/requirements.txt`
- `backend/.env` (with `GEMINI_API_KEY`, `SARVAM_API_KEY`)
- `frontend/` (Vite + React scaffold)

**Commands:**
```bash
# 1. System deps (Debian/Ubuntu; macOS: skip the apt steps)
sudo apt update
sudo apt install -y python3.11 python3.11-venv python3.11-dev python3-pip ffmpeg nginx

# 2. Backend venv
cd backend
python3.11 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
playwright install chromium
playwright install-deps chromium

# 3. Frontend scaffold
cd ../frontend
npm create vite@latest . -- --template react
npm install
npm install axios lucide-react clsx
npm install -D tailwindcss@3.4.4 postcss autoprefixer
npx tailwindcss init -p

# 4. Copy the seed JSON
cp ../prism_clean_anrf_response.json ../backend/data/prism_anrf_arg.json
cp ../anrf_arg_new.png ../backend/assets/anrf-logo.png

# 5. Download Nunito fonts
mkdir -p ../backend/assets/fonts
for w in Regular SemiBold Bold ExtraBold Black; do
  curl -L "https://github.com/googlefonts/nunito/raw/main/fonts/ttf/Nunito-$w.ttf" \
    -o "../backend/assets/fonts/Nunito-$w.ttf"
done
```

**Verification:**
```bash
# Backend boots and health endpoint works
cd backend && source .venv/bin/activate
python -c "import fastapi, google.genai, playwright, qrcode, jinja2; print('ok')"
uvicorn app.main:app --host 127.0.0.1 --port 8000 &
sleep 2
curl -s http://127.0.0.1:8000/api/health
# → {"status":"ok"}
kill %1

# Frontend dev server boots
cd ../frontend
npm run dev &
sleep 3
curl -sI http://localhost:5173 | head -1
# → HTTP/1.1 200 OK
kill %1
```

**Common failures → fix:**
- `playwright install-deps` fails on macOS → use `npx playwright install-deps` or skip; macOS ships most system libs.
- `npx tailwindcss init -p` writes to wrong directory → `cd frontend` first, then run.
- `No module named google.genai` → confirm `google-genai>=1.0.0` is in requirements, not `google-generativeai` (the legacy SDK).
- Port 8000/5173 already in use → `lsof -ti:8000 | xargs kill -9` (or pick a different port and update `.env`).

### Phase 2 — Seed 485 projects into SQLite
**Goal:** the `prism_anrf_arg.json` is parsed and all 485 rows are in the `projects` table, with PI names and institutes properly Unicode-normalized.

**Files touched:**
- `backend/app/database.py` (from `guide.md` §6.2)
- `backend/app/scraper.py` (the `_normalize_text` helper is reused for backfill)

**Commands:**
```bash
cd backend && source .venv/bin/activate
python -c "from app.database import init_db; init_db()"
sqlite3 anrf_poc.db "SELECT COUNT(*) FROM projects;"
# → 485

# Spot-check normalization worked
sqlite3 anrf_poc.db "SELECT pi_name, institute FROM projects WHERE id=542025005565;"
# → Dr. Sahely Bhadra|Indian Institute of Technology Palakkad
#    (NOT "Sahely  Bhadra" with double-space, NOT "IIT Palakkad  " with em-space)
```

**Verification:**
- `COUNT(*) == 485`
- The Sahely Bhadra row's `pi_name` is "Dr. Sahely Bhadra" (single space, not double)
- The Sahely Bhadra row's `institute` has no trailing U+2003 (em-space)
- A row with a Hindi or other non-ASCII name (if any) round-trips correctly (no `?` or `\\u` escapes in the displayed value)

**Common failures → fix:**
- `ModuleNotFoundError: app.scraper` during seed backfill → `app/scraper.py` must already exist with the `_normalize_text` helper exposed. If you did Phase 2 before Phase 3, copy the helper into `database.py` directly.
- `INSERT OR IGNORE` not actually re-normalizing → the backfill loop must run unconditionally (not gated by `existing >= len(proposals)`).
- `sqlite3` CLI not installed → `sudo apt install -y sqlite3`, or use Python: `python -c "import sqlite3; c=sqlite3.connect('anrf_poc.db'); print(c.execute('SELECT COUNT(*) FROM projects').fetchone())"`.

### Phase 3 — PRISM scraper + fetch-details endpoint
**Goal:** the agent can fetch a project's full details (PI email, designation, department, rationale) from `prism.serbonline.in` and persist them in the DB.

**Files touched:**
- `backend/app/scraper.py` (from `guide.md` §6.3, the post-patch version)
- `backend/app/main.py` (add the `/fetch-details` endpoint)
- `backend/app/models.py` (basic ProjectSummary + ProjectDetail)

**Commands:**
```bash
cd backend && source .venv/bin/activate
uvicorn app.main:app --host 127.0.0.1 --port 8000 &
sleep 2

# Try fetching the Sahely Bhadra project
curl -s -X POST http://127.0.0.1:8000/api/projects/542025005565/fetch-details | python -m json.tool
# → {"ok": true, "scraped": true}

# Verify the rationale was saved
sqlite3 anrf_poc.db "SELECT length(rationale), pi_email, pi_designation FROM projects WHERE id=542025005565;"
# → ~2000|1500|sahely[at]iitpkd[dot]ac[dot]in|Associate Professor
kill %1
```

**Verification:**
- `pi_email` is non-empty and contains `[at]` and `[dot]` literally (not `@` and `.`)
- `rationale` length is 1000+ chars (the real rationale is long)
- `pi_designation` is non-empty (e.g., "Associate Professor")
- A second curl call (re-fetch) doesn't corrupt any data (idempotency)

**Common failures → fix:**
- `httpx.ConnectError` or 403 from PRISM → add the polite headers (User-Agent, Referer) exactly as in §6.3; if the portal adds Cloudflare, you may need `curl_cffi` with `impersonate="chrome"` (see `anrf_api_audit/AGENTS.md` for the load-balancer-fingerprinting note).
- The HTML structure changes and `find(id="email")` returns None → fall back to `find("h5", string="Email")` then `find_next("p")`.
- `rationale` is empty → the regex match for `"[Rationale of Research]"` is case-sensitive; check the exact prefix the portal uses.

### Phase 4 — Frontend grid + side panel
**Goal:** the user can see all 485 projects as cards, search/filter, and click a card to see the project details in a side panel.

**Files touched:**
- `frontend/src/App.jsx`
- `frontend/src/api/client.js`
- `frontend/src/components/ProjectGrid.jsx`
- `frontend/src/components/ProjectCard.jsx`
- `frontend/src/components/ProjectSidePanel.jsx`
- `frontend/src/components/tabs/OverviewTab.jsx`
- `frontend/src/components/FilterBar.jsx`

**Commands:**
```bash
cd frontend
npm run dev &
sleep 3

# Visit http://localhost:5173 — should see 485 cards
# Click the first card — side panel should slide in with PI / institute / file num
# Type "IISc" in the search box — should filter to 1 result
# Click "Fetch Full Details" — should call the API, populate rationale, show text
kill %1
```

**Verification:**
- 485 cards visible
- Search by PI name substring works (e.g., "Khan" finds Shabana Khan)
- Search by institute works (e.g., "IISc" finds 1)
- Filter by `sub_area` works (the dropdown should be populated from the `subAreaDesc` values)
- Clicking a card opens the side panel; "Fetch Full Details" populates the rationale in <2 seconds

**Common failures → fix:**
- CORS error in browser console when calling `/api/*` → confirm the FastAPI CORS middleware is `allow_origins=["*"]` (fine for POC).
- The `GET /api/projects` returns 485 rows but pagination is off → check that the backend query has `LIMIT ? OFFSET ?` and the frontend is sending both params.
- Search is slow (>2s) → add a SQLite index on `pi_name`, `institute`, `title` (or just `LOWER(...) LIKE` queries; the schema is small enough that the full-scan is fine for 485 rows).

### Phase 5 — Gemini script generation
**Goal:** the user can click "Generate Script with AI" and the backend calls Gemini 2.5 Flash, which returns a JSON with `why_headline`, `why_detail`, `why_highlight_words` (and the how/impact equivalents) and `narration` (140-155 words).

**Files touched:**
- `backend/app/script_gen.py` (from `guide.md` §8)
- `backend/app/main.py` (add `/generate-script` endpoint)
- `frontend/src/components/tabs/ScriptTab.jsx` (editable form with three sections + narration)

**Commands:**
```bash
cd backend && source .venv/bin/activate
uvicorn app.main:app --host 127.0.0.1 --port 8000 &
sleep 2

curl -s -X POST http://127.0.0.1:8000/api/projects/542025005565/generate-script \
  | python -m json.tool

# Verify the saved script
sqlite3 anrf_poc.db \
  "SELECT script_narration, script_why_highlights FROM projects WHERE id=542025005565;"
kill %1
```

**Verification:**
- The JSON response has all 10 keys (`why_headline`, `why_detail`, `why_highlight_words`, `how_*`, `impact_*`, `narration`)
- `narration` is 140-155 words (target 60 seconds at Sarvam pace 0.92)
- `script_why_highlights` is a non-empty JSON array (e.g., `["generative models", "molecular graph"]`)
- Editing the script in the React UI and clicking "Save Changes" persists the changes (PUT /api/projects/{id}/script works)

**Common failures → fix:**
- Gemini returns markdown fences (` ```json ... ``` `) around the JSON → the `script_gen.py` has a stripper, but if Gemini is being creative, expand the fence-handling logic.
- Gemini refuses to return `*_highlight_words` → relax the prompt's bullet "1-3 important words/phrases" to "0-3" so the model can return an empty list rather than fail.
- The script is in Hindi (Gemini defaults to Indian English) → confirm `system_instruction` says "educated Indian audience" but English.
- `narration` is over 200 words → add a post-generation check that trims or regenerates.

### Phase 6 — Nano-banana image generation (SARAL-style composite illustrations)
**Goal:** for each of WHY/HOW/IMPACT, generate ONE 1:1 composite illustration that depicts the **actual research subject** (not a generic editorial metaphor). Domain detection, palette selection, and SARAL-style rich prompts are all working.

**Files touched:**
- `backend/app/image_gen.py` (from `guide.md` §9, the post-patch version)
- `backend/app/pipeline.py` (skeleton — full impl comes in Phase 8)

**Commands:**
```bash
cd backend && source .venv/bin/activate
python -c "
from app.image_gen import generate_section_image

# Test 1: chemistry project (CAAO)
data, tel = generate_section_image(
    'why',
    'Design and Synthesis of Cyclic Alkyl Amino Olefin (CAAO)',
    'Cyclic alkyl amino olefins (CAAOs) are needed to stabilize highly reactive low-valent main-group species.',
    'Organic Chemistry',
)
print(f'test 1 (chemistry): bytes={len(data) if data else 0}, palette={tel.get(\"palette_primary\")}')
# → test 1 (chemistry): bytes=~50000-200000, palette=#00729B

# Test 2: earth science project
data, tel = generate_section_image(
    'why',
    'Holocene Sea-Level Dynamics and Coastal Vulnerability along Western India',
    'Sea-level rise threatens 200 million Indians living along the western coast. Paleo-records help predict future risk.',
    'Earth Science',
)
print(f'test 2 (earth): bytes={len(data) if data else 0}, palette={tel.get(\"palette_primary\")}')
# → test 2 (earth): bytes=~50000-200000, palette=#57812C
"
```

**Verification:**
- All 3 test calls return PNG bytes (50KB-300KB), not None
- The chemistry call's palette primary is `#00729B` (deep teal)
- The earth call's palette primary is `#57812C` (olive green)
- Open the saved PNGs in an image viewer; verify:
  - The chemistry image shows an actual molecular structure (ball-and-stick or similar)
  - The earth image shows coastline / ocean / sea-level (NOT a generic stock image)
  - NO text, labels, numbers, or watermarks anywhere
  - Light/white background, NOT dark
  - Vivid, saturated colors

**Common failures → fix:**
- `gemini-3.1-flash-image` returns no image (None) → increase `MAX_ATTEMPTS` to 3, log the full prompt for debugging, check the API key has access to image generation.
- Model returns an image WITH text rendered → strengthen the "No text, letters, numbers, labels, captions, watermarks, or any written characters anywhere" anti-instruction; consider adding "Do not include any axis labels, tick marks, scale bars, or numerical annotations even in scientific diagrams."
- Model returns a dark/black background → strengthen the "MUST be LIGHT (near white or very light pastel). NOT dark. NOT black" instruction.
- Image is unrelated to the topic → increase the title/detail text length in the prompt; the current cap of 400 chars may be truncating the actual research description.

### Phase 7 — Playwright template render (the pixel-perfect test)
**Goal:** the rendered PNG at 1080×1920 matches the reference samples visually (color audit + structural audit). This is the **smoking gun** phase — if the rendered PNG doesn't match the audit colors, the rest doesn't matter.

**Files touched:**
- `backend/app/compositor.py` (from `guide.md` §12)
- `backend/templates/infographic.html` (from `guide.md` §11, the post-patch version)
- `backend/assets/anrf-logo.png` (already copied in Phase 1)
- `backend/assets/fonts/Nunito-*.ttf` (already downloaded in Phase 1)

**Commands:**
```bash
cd backend && source .venv/bin/activate

# Render a single project's infographic PNG
python -c "
import asyncio
from app.compositor import render_infographic

# Use the script we generated in Phase 5 (or hardcode for first test)
script = {
    'why_headline':          'Cyclic amino olefins as a versatile tool',
    'why_detail':            'Cyclic alkyl <span class=\"why-hl\">amino olefins</span> (CAAOs) are needed to <span class=\"why-hl\">stabilize highly reactive chemical species</span>.',
    'why_highlight_words':   ['amino olefins', 'stabilize highly reactive chemical species'],
    'how_headline':          'Design CAAOs with balanced electron properties',
    'how_detail':            'Design novel CAAO molecules with <span class=\"how-hl\">balanced electron-donating and accepting</span> properties.',
    'how_highlight_words':   ['balanced electron-donating and accepting'],
    'impact_headline':       'Next-gen catalysts and main-group chemistry',
    'impact_detail':         'Enable <span class=\"impact-hl\">next-generation catalysts</span> and expand the <span class=\"impact-hl\">frontiers</span> of fundamental chemistry.',
    'impact_highlight_words': ['next-generation catalysts', 'frontiers'],
}

asyncio.run(render_infographic(
    title='Design and Synthesis of Cyclic Alkyl Amino Olefin (CAAO) and Its Utility for the Isolation of Low-valent Main-Group Species',
    pi_name='Prof. Shabana Khan',
    pi_email='shabana[at]iiserpune[dot]ac[dot]in',
    pi_department='Department of Chemistry',
    institute='Indian Institute of Science Education and Research (IISER), Pune',
    sub_area='Organic Chemistry',
    script=script,
    why_img=None, how_img=None, impact_img=None,
    output_path='/tmp/test_infographic.png',
))
print('rendered /tmp/test_infographic.png')
"

# Open /tmp/test_infographic.png in any image viewer — it should be 1080x1920
file /tmp/test_infographic.png
# → PNG image data, 1080 x 1920, 8-bit/color RGB, non-interlaced
```

**Verification — COLOR AUDIT (this is the smoking gun):**
```bash
# Use Pillow to sample the rendered PNG at known Y positions.
# The expected colors are the audited values from the actual samples.
python -c "
from PIL import Image
img = Image.open('/tmp/test_infographic.png')
W, H = img.size
print(f'size: {W}x{H}  (expect 1080x1920)')
print()

# Map spec Y (1080-coord) → PNG Y (1080-coord is the same here)
samples = [
    # (spec Y, what, expected hex)
    (150,  'header bg pixel',                '#FFFFFF'),
    (700,  'WHY section left-label column',   '#003FA7'),
    (1000, 'HOW section left-label column',   '#01708F'),
    (1340, 'IMPACT section left-label column','#4B3EAC'),
    (1568, 'Contact bar',                     '#002D7A'),
    (1750, 'Footer',                          '#002B74'),
]
for y, label, expected in samples:
    r, g, b = img.getpixel((30, y))[:3]
    got = f'#{r:02X}{g:02X}{b:02X}'
    ok = '✓' if got == expected else '✗'
    print(f'  y={y:4d}  {label:38s}  got {got}  want {expected}  {ok}')

# Also check QR code is in the footer (bottom-left)
qr_pixels = sum(1 for x in range(40, 240) for y in range(1660, 1860)
                if img.getpixel((x, y))[0] < 200 and img.getpixel((x, y))[1] < 200)
print(f'QR-code dark pixels in footer left: {qr_pixels}  (expect >5000)')

# Also check hex pattern is in the header (top-right)
hex_pixels = sum(1 for x in range(600, 1060) for y in range(0, 440)
                 if not (img.getpixel((x, y))[0] > 240 and img.getpixel((x, y))[1] > 240))
print(f'Hex-pattern non-white pixels in header right: {hex_pixels}  (expect >2000)')
"
```

Expected output:
```
size: 1080x1920
  y= 150  header bg pixel                    got #FFFFFF  want #FFFFFF  ✓
  y= 700  WHY section left-label column      got #003FA7  want #003FA7  ✓
  y=1000  HOW section left-label column      got #01708F  want #01708F  ✓
  y=1340  IMPACT section left-label column   got #4B3EAC  want #4B3EAC  ✓
  y=1568  Contact bar                         got #002D7A  want #002D7A  ✓
  y=1750  Footer                              got #002B74  want #002B74  ✓
QR-code dark pixels in footer left: 6500  (expect >5000)  ✓
Hex-pattern non-white pixels in header right: 3200  (expect >2000)  ✓
```

**If any check fails**, see §D "Things an agent will get wrong" — most likely culprit is the `sec-card` positioning (the white card must start at x=155, not at the section's left edge).

**Common failures → fix:**
- `playwright._impl._api_types.Error: Executable doesn't exist` → `playwright install chromium`
- The compositor reports a success but the PNG is all white → the Jinja template render failed silently; check the `tmp_html` file before `page.goto()`.
- Highlight words are not colored → the `<span class="why-hl">` etc. CSS classes are not in the §11 template; check the template HTML has the `.why-hl { color: #00729B; font-weight: 700; }` rule.
- QR code missing → the `qr_b64` variable is empty; check the `_generate_qr_png_base64()` helper in `compositor.py` is being called.

### Phase 8 — Sarvam TTS + FFmpeg compose (the audio + video finalization)
**Goal:** the WAV from Sarvam matches the narration timing (~55-65 seconds for 140-155 words), and FFmpeg produces a valid 1080×1920 H.264 MP4 with the audio as the only audio track.

**Files touched:**
- `backend/app/tts.py` (from `guide.md` §10 with `MAX_CHARS_PER_CHUNK = 500`)
- `backend/app/video_composer.py` (from `guide.md` §13 with the 1080×1920 note)
- `backend/app/pipeline.py` (full orchestrator from §15)
- `backend/app/main.py` (`/generate-video`, `/status` SSE, `/videos/{id}` endpoints)

**Commands:**
```bash
cd backend && source .venv/bin/activate

# Test TTS standalone
python -c "
import asyncio
from app.tts import synthesize
wav = asyncio.run(synthesize('This research is funded by ANRF. The team has designed novel cyclic alkyl amino olefins.'))
print(f'WAV bytes: {len(wav)}')
with open('/tmp/test_tts.wav', 'wb') as f: f.write(wav)
"
# Get the duration
ffprobe -v error -show_entries format=duration -of csv=p=0 /tmp/test_tts.wav
# → ~7-8 seconds

# Test the full pipeline for one project
uvicorn app.main:app --host 127.0.0.1 --port 8000 &
sleep 2

curl -s -X POST http://127.0.0.1:8000/api/projects/542025007860/generate-video
# → {"ok": true, "status": "processing"}

# Wait ~90s for the pipeline to finish (3 image calls + render + tts + ffmpeg)
sleep 90

# Check the video was produced
ls -la videos/542025007860.mp4
# → ~5-10 MB

# Verify the video is valid and has audio
ffprobe -v error -show_format -show_streams videos/542025007860.mp4 2>&1 | grep -E 'codec_name|duration|width|height'
# → codec_name=h264, codec_name=aac, duration=~60, width=1080, height=1920

kill %1
```

**Verification:**
- WAV file is 22050Hz mono PCM
- MP4 is 1080×1920, H.264 (yuv420p), AAC audio, duration 55-65s
- The MP4 plays in VLC / browser
- The visual is the same single static frame for the whole 60s (no animation)
- The audio is the Sarvam TTS narration (English, female, `meera` voice)

**Common failures → fix:**
- `Sarvam returned no audio: {...}` → check the API key, the model name `bulbul:v1`, the `target_language_code: en-IN`.
- WAV duration is 0 → the WAV header is malformed; check the `SAMPLE_RATE = 22050` constant in `tts.py`.
- FFmpeg fails with "width not divisible by 2" → the spec already forces 1080×1920 which are both divisible by 2, but if you change the viewport later, add `scale=trunc(iw/2)*2:trunc(ih/2)*2` to the filter.
- The video is 0 bytes → check `ffprobe` of the WAV is non-zero; if WAV is fine but MP4 is empty, the FFmpeg command crashed silently — log stderr.
- The narration is over 65 seconds → the `script_why_detail` was too long; check the script's word count.

### Phase 9 — Full UI integration with SSE progress + sample walkthrough
**Goal:** the user can click "Generate Video" in the React UI, watch the SSE events stream in real time, and play the resulting MP4 inline. End-to-end sample walkthrough: project `542025007860` (Dr. Shabana Khan, IISER Pune, CAAO) should produce an MP4 that's visually similar to the reference sample `output_progressive_8d2357b2-…mp4`.

**Files touched:**
- `frontend/src/components/tabs/VideoTab.jsx` (SSE subscription + video player)
- `backend/app/main.py` (the SSE `/status` endpoint)
- `nginx/anrf-poc.conf` (reverse proxy with `proxy_buffering off` for SSE)
- `systemd/anrf-poc-backend.service` (single-worker)

**Commands:**
```bash
# Start everything via systemd
sudo cp systemd/anrf-poc-backend.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable anrf-poc-backend
sudo systemctl start anrf-poc-backend
sudo systemctl status anrf-poc-backend
# → active (running)

# Build the frontend
cd frontend
npm run build
# → dist/ ready

# Nginx
sudo cp nginx/anrf-poc.conf /etc/nginx/sites-available/anrf-poc
sudo ln -s /etc/nginx/sites-available/anrf-poc /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx

# Visit the URL — should see the full app
open https://your-domain.example.com/

# End-to-end test: project 542025007860 (CAAO)
# 1. Click the card
# 2. Click "Fetch Full Details" (if not loaded)
# 3. Click "Generate Script" → wait ~10s → see 3 sections + narration
# 4. Click "Save Changes" (no changes needed)
# 5. Click "Generate Video" → SSE shows progress → 90s later, video plays

# Compare the output to the reference sample
ls -la videos/542025007860.mp4
# → same size range as the sample (~4-5 MB at 1080x1920, 60s)
```

**Verification — the end-to-end smoke test (this is THE Definition of Done):**
- All 4 SSE events fire in order: `generate_images` → `render_template` → `synthesize_audio` → `compose_video` → `done`
- The MP4 plays in the browser's `<video>` element
- The rendered PNG inside the MP4 has the **same audited colors** as Phase 7 (sample at y=700 should be `#003FA7`)
- The visual content of the rendered MP4 is **visually similar** to the reference sample `output_progressive_8d2357b2-…mp4`:
  - Same overall layout (logo left, title right, 3 sections, contact, footer with QR)
  - Same section colors (deep blue, cyan-teal, purple)
  - Highlighted text in the same teal/blue/green accent colors
  - QR code in the footer bottom-left
  - Hex pattern in the header top-right

**If the rendered video doesn't look like the sample, walk back to Phase 7 and re-run the color audit. If the colors are right but the content is different, walk back to Phase 6 and tighten the nano-banana prompts.**

---

## §C. End-to-end walkthrough: project `542025007860` (Dr. Shabana Khan, IISER Pune, CAAO)

This is the **canonical smoke test** for the POC. The agent should be able to run this end-to-end without errors.

**Project details** (from the seed JSON, line ~720):
```json
{
  "numProposalId": 542025007860,
  "strFileNum": "ANRF/ARG/2025/000155",
  "strPIFullName": "Srivatsan G Seergazhi",   // <-- NOTE: this is a different project!
  "strProjectTitle": "A multifunctional nucleotide toolbox..."
}
```

Wait — that doesn't match the sample. The sample's PI is **Dr. Shabana Khan** (IISER Pune, CAAO). Let me re-check... yes, the sample video is a different project than what's at index #5 in the JSON. The reference sample was likely hand-crafted by the user and **may not be in the seed JSON at all**. The seed JSON has 485 projects, none of which is the exact CAAO project shown in the sample.

**The end-to-end walkthrough is therefore:** pick **any project in the seed JSON** that has a `sub_area` of "Organic Chemistry" or "Inorganic Chemistry" or "Biomedical and Health Sciences" (BHS) — the chemistry-related ones will most likely produce nano-banana images that look similar in style to the reference sample. A safe pick is `542025005565` (Sahely Bhadra, IIT Palakkad, small-molecule GenAI) or any BHS project.

For the walkthrough, use **`542025005565`** (the FIRST project in the seed JSON, "Sahely Bhadra / IIT Palakkad / small-molecule GenAI"). This is guaranteed to be in the database and has a substantive rationale.

**Step-by-step trace:**

1. **Fetch details** → expect `pi_name="Dr. Sahely Bhadra"`, `pi_email="sahely[at]iitpkd[dot]ac[dot]in"`, `pi_designation="Associate Professor"`, `pi_department="Data Science"`, `institute="Indian Institute of Technology Palakkad"`, `rationale` length > 1500 chars.

2. **Generate script** → expect a `why_highlight_words` array with chemistry-relevant terms (e.g., `["generative models", "molecular graphs"]`), `narration` of 140-155 words ending with the ANRF closing line.

3. **Generate 3 images** → expect:
   - WHY image: an illustration depicting generative AI for drug discovery (NOT a generic AI brain)
   - HOW image: a process diagram showing the multi-view kernel method or the generation pipeline (3-4 vignettes with arrows)
   - IMPACT image: an optimistic outcome scene (drug molecules, medical research, etc.)

4. **Render infographic PNG** → expect a 1080×1920 PNG with:
   - Header: "Specific properties guided explainable small molecule generation combining GenAI and Multi-view Kernel model" (left-aligned, dark text, 5-line max)
   - PI row: "Dr. Sahely Bhadra" | "Indian Institute of Technology Palakkad" | "Data Science"
   - WHY section: blue (`#003FA7`) label box on left, illustration in center, headline + detail with teal-highlighted words on right
   - HOW section: cyan-teal (`#01708F`) label box
   - IMPACT section: purple (`#4B3EAC`) label box
   - Contact bar: dark blue (`#002D7A`) with the obfuscated email
   - Footer: dark blue (`#002B74`) with QR code on left, 3 lines + URL on right, hex pattern

5. **Synthesize audio** → expect a 22050Hz mono WAV, ~55-65 seconds long, Sarvam `meera` English voice.

6. **Compose video** → expect a 1080×1920 H.264 + AAC MP4, 55-65s, ~5-10MB, plays in VLC.

7. **Color audit (the smoking gun):** run the Pillow sample script from Phase 7 against the rendered PNG. All 6 colors must match exactly: `#FFFFFF`, `#003FA7`, `#01708F`, `#4B3EAC`, `#002D7A`, `#002B74`.

8. **Content audit (visual):** open the rendered MP4 and the reference sample side-by-side. The layouts should be recognizably the same template; the colors should match; the section organization (logo, title, 3 sections, contact, footer with QR) should be identical.

If all 8 steps pass, the POC is done. If step 4 fails (colors wrong), go back to §11. If step 3 fails (images bad), go back to §9 prompts. If step 2 fails (script malformed), tighten the §8 prompt.

---

## §D. Things an agent will get wrong

These are the failure modes we KNOW the agent will hit. Don't debug from scratch — check this list first.

### 1. The U+2003 (em-space) trap
**Symptom:** `institute` is something like `"Indian Institute of Technology Palakkad  "` with trailing whitespace that Python's `.strip()` does NOT remove. The trailing char is U+2003 (em-space), not a regular space.
**Fix:** use the `_normalize_text()` helper in `scraper.py` (from `guide.md` §6.3). It does `unicodedata.normalize('NFKC', x)` + removes all unicode whitespace + collapses runs of spaces. **The seed-backfill loop in §6.2 calls this for all existing rows.** If you see weird trailing whitespace in cards, you skipped the backfill.

### 2. The double-space in PI names
**Symptom:** `pi_name` is `"Sahely  Bhadra"` (two spaces) in the JSON and the rendered card shows it.
**Fix:** same `_normalize_text()` helper. The JSON has a literal double space; the helper collapses it.

### 3. `encodedProposalId` is exactly 184 hex chars
**Symptom:** scraping returns 404 or empty body. You probably URL-encoded the hex string and it's now %-encoded.
**Fix:** the `encodedProposalId` is 184 lowercase hex chars, no special chars, safe to interpolate directly into the URL. Don't URL-encode it.

### 4. The `#fileNo` ID is the right selector
**Symptom:** file number scraping returns empty.
**Fix:** the HTML has `<h4 id="fileNo">ANRF/ARG/2025/000074</h4>` — use `soup.find(id="fileNo")`, not `soup.find("h4", string=lambda t: t.startswith("ANRF/ARG"))`. The `id` selector is more reliable.

### 5. Sarvam chunk size is 500 chars, not 450
**Symptom:** narration synthesis fails partway or returns wrong audio.
**Fix:** `MAX_CHARS_PER_CHUNK = 500` in `tts.py`. The earlier guide value of 450 was overly conservative.

### 6. Different model names for text vs image
**Symptom:** script generation works but image generation fails (or vice versa).
**Fix:** `gemini-2.5-flash` for text (`script_gen.py`); `gemini-3.1-flash-image` for image (`image_gen.py`). They are different models with different API surfaces.

### 7. Playwright needs `--no-sandbox` on Debian/Ubuntu
**Symptom:** Playwright crashes with "Chromium failed to launch" or "permission denied" on a VM.
**Fix:** the `compositor.py` `browser.launch()` already passes `args=["--no-sandbox", "--disable-setuid-sandbox", ...]`. Don't remove them.

### 8. FastAPI must run with `workers=1`
**Symptom:** SSE events from the pipeline arrive in a different worker process than the EventSource connection, so the frontend never sees them.
**Fix:** the systemd service file has `Workers 1` in the uvicorn command. If you scale to multiple workers, move the SSE bus to Redis Pub/Sub (SARAL pattern). For the POC, single-worker is correct.

### 9. The `gemini-3.1-flash-image` model is a 1:1 model
**Symptom:** you ask for a 16:9 image and the model returns a 1:1 anyway, or you ask for 1:1 and the model returns something else.
**Fix:** the spec is 1:1, the template's visual column is 360×298 (close to square), so 1:1 is correct. Don't try to change the aspect.

### 10. `gemini-3.1-flash-image` is sometimes slow on first call
**Symptom:** the first image call times out at 30s; subsequent calls are faster.
**Fix:** `TIMEOUT_S = 45.0` in `image_gen.py`. If a call still times out, the `MAX_ATTEMPTS = 2` retries should catch most cases. If not, the fallback emoji panel kicks in.

### 11. The renderer wraps the visual+text in a white "card" — easy to miss
**Symptom:** the section's whole row is filled with the section color (`#003FA7` etc.) and the text is unreadable.
**Fix:** the §11 template has `.sec-card { position: absolute; left: 155px; ... background: #ffffff; }` which is a white card that floats over the colored section. If the card isn't there, the colored bg shows through. Verify the `.sec-card` div is in the HTML body for each section.

### 12. Highlight words need to appear verbatim in the detail
**Symptom:** you see the JSON `*_highlight_words` but the rendered text doesn't have colored words.
**Fix:** Gemini may return a highlight phrase that doesn't exactly match a substring in the detail (e.g., "low-valent" vs "low-valent main-group species"). The `_highlight_html` helper in `compositor.py` does case-insensitive substring matching and silently skips non-matches. If the user edits the detail, highlights can break — this is acceptable.

### 13. The `sec-card` width depends on the section's bg color
**Symptom:** the white card extends past the right edge or is too narrow.
**Fix:** the `.sec-card` is positioned `left: 155px; right: 12px;` relative to the `.section` (which is `position: relative`). Don't change the `.section { position: relative; }` declaration.

### 14. The QR code in the footer is generated at render time
**Symptom:** the footer shows nothing where the QR should be, or shows a broken-image icon.
**Fix:** the compositor must call `qrcode.make("https://prism.serbonline.in/")` and pass the base64 PNG as `qr_b64` to the template. If you skip this step, the `{% if qr_b64 %}` block is empty.

### 15. The reference samples in the repo are 640×960, NOT 1080×1920
**Symptom:** "but the sample is 640x960, why is my output 1080x1920?"
**Fix:** the samples are at half resolution for easy sharing. The agent's Playwright render targets `1080×1920` (the spec). The visual proportions are the same (2:3 aspect), so the layout matches. The samples are reference for COLORS, LAYOUT, and CONTENT style, not for resolution.

---

## §E. Definition of Done for the POC

The POC is showcaseable when ALL of these are true:

- [ ] **Phase 1-9 verifications all pass** (see §B)
- [ ] All 485 projects visible in the UI, filterable by sub_area / state
- [ ] For at least 3 different projects (one chemistry, one biology, one engineering), the user can: fetch details → generate script → edit (optional) → generate video → play the resulting MP4
- [ ] The rendered MP4's color audit (§B Phase 7) returns the exact audited hex codes for all 6 sampled positions
- [ ] The end-to-end walkthrough project (§C) produces a video that visually matches the reference sample's layout (same colors, same template, same content structure)
- [ ] The README in the repo root has a 5-step "How to run" that a new agent can follow without reading this file
- [ ] The systemd service is up, Nginx is serving on port 80/443, the app loads at the domain
- [ ] No untracked secrets in `.env` (it's in `.gitignore`)

**Out of scope (explicitly):**
- Live PRISM refresh (the JSON seed is the source of truth)
- SARAL integration (Redis Streams, GCS, Go gateway)
- User accounts / auth
- Per-section image regeneration ("regenerate just the HOW image" — pipeline is all-or-nothing)
- Animated video (crossfade between 3 frames) — POC is the single static frame

---

## §F. Quick start (5 min)

If you've already built it (or someone has) and just want to bring it up:

```bash
# 1. Backend
cd backend
source .venv/bin/activate
uvicorn app.main:app --host 127.0.0.1 --port 8000 &

# 2. Frontend dev (or use the built dist/ via Nginx)
cd ../frontend
npm run dev &

# 3. Open
open http://localhost:5173
```

For production (Debian VM):

```bash
# Backend (systemd, single worker)
sudo systemctl start anrf-poc-backend
sudo systemctl status anrf-poc-backend

# Frontend (Nginx serves the built dist/)
cd /home/ubuntu/anrf-arg-poc/frontend
npm run build
sudo systemctl reload nginx
open https://your-domain.example.com/
```

**Environment variables needed (in `backend/.env`):**
```
GEMINI_API_KEY=...        # for script + image gen
SARVAM_API_KEY=...        # for TTS
```

That's it. The DB is created on first run, seeded from the JSON, and the React app is purely static.

---

## See also

- `guide.md` — full reference (template spec, all module code, deployment recipes)
- `response.html` — sample PRISM detail page (use as scraping target for debugging)
- `prism_clean_anrf_response.json` — the 485-project seed
- `anrf_arg_new.png` — the ANRF ARG logo (copy to `backend/assets/anrf-logo.png`)
- `output_progressive_8d2357b2-980f-46af-b635-a6b937d57f59.mp4` — reference sample 1 (Dr. Shabana Khan, IISER Pune, CAAO)
- `output_progressive_9ce7bda1-1fa0-4246-8c05-3368b5b54fb6.mp4` — reference sample 2 (Dr. Mudasir Bashir Gugjoo, SKUAST-K, OsteoThrive-Patch)
