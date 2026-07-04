# ANRF ARG Research-to-Reel — POC Build Guide
**Version 1.0 · July 2026**

This is the complete implementation guide for a standalone POC that converts ANRF ARG-funded research projects (from the PRISM portal) into ~60-second portrait explainer videos. It is **not integrated into SARAL** — build it as an independent project. It will be ported to SARAL later.

---

## Table of Contents

1. [Goals & Non-Goals](#1-goals--non-goals)
2. [Architecture Overview](#2-architecture-overview)
3. [Template Pixel-Perfect Specification](#3-template-pixel-perfect-specification)
4. [Repository Structure](#4-repository-structure)
5. [System Dependencies](#5-system-dependencies)
6. [Data Layer — PRISM Seed + Scraper](#6-data-layer--prism-seed--scraper)
7. [SQLite State Schema](#7-sqlite-state-schema)
8. [Gemini Script Generation](#8-gemini-script-generation)
9. [Gemini Image Generation (nano-banana)](#9-gemini-image-generation-nano-banana)
10. [Sarvam TTS](#10-sarvam-tts)
11. [HTML Infographic Template](#11-html-infographic-template)
12. [Playwright Frame Renderer](#12-playwright-frame-renderer)
13. [FFmpeg Video Composer](#13-ffmpeg-video-composer)
14. [FastAPI Backend](#14-fastapi-backend)
15. [SSE Progress Events](#15-sse-progress-events)
16. [React Frontend](#16-react-frontend)
17. [Environment Variables](#17-environment-variables)
18. [Deployment](#18-deployment)
19. [Operational Notes & Gotchas](#19-operational-notes--gotchas)

---

## 1. Goals & Non-Goals

### Goals
- Show all 485 ANRF ARG projects (April 2026–March 2027 batch) in a searchable card grid.
- For any project: fetch its full details from the PRISM portal on demand, auto-generate a WHY/HOW/IMPACT script + narration via Gemini, let the user edit the script, then generate a ~60-second 1080×1920 portrait MP4 using AI section illustrations + Sarvam TTS narration + FFmpeg.
- Template fidelity: The final video must visually match the ANRF ARG infographic poster style (dark-navy WHY section, dark-teal HOW section, deep-navy IMPACT section, ANRF ARG logo top-left, footer with PRISM portal URL).
- Generated videos stored on local disk of the Debian VM.
- Deployable: backend on `systemctl`, frontend static files via Nginx, domain pointed to VM.

### Non-Goals (for now)
- No integration with SARAL's Redis Streams, GCS, or Go gateway.
- No authentication / user accounts.
- No database other than SQLite.
- No live refresh of the PRISM listing (the JSON seed file is used as the source of truth).
- No real-time parallel video generation (one job at a time is fine for the POC).

---

## 2. Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────┐
│                        PRISM Seed JSON (485 projects)               │
└──────────────────────────────┬──────────────────────────────────────┘
                               │  Loaded at startup into SQLite
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    FastAPI Backend  (port 8000)                      │
│                                                                     │
│  GET /api/projects          → list from SQLite                      │
│  POST /api/projects/{id}/fetch-details → BeautifulSoup scrape       │
│  POST /api/projects/{id}/generate-script → Gemini 2.5 Flash         │
│  PUT  /api/projects/{id}/script          → save edits               │
│  POST /api/projects/{id}/generate-video  → async pipeline           │
│  GET  /api/projects/{id}/status          → SSE progress stream      │
│  GET  /api/videos/{id}                   → serve MP4 from disk      │
│                                                                     │
│  Pipeline (sequential, Python async):                               │
│    1. fetch_details   (httpx + BS4 → SQLite)                        │
│    2. generate_script (Gemini → SQLite)                             │
│    3. generate_images (gemini-3.1-flash-image, 3× calls)            │
│    4. render_template (Playwright → PNG in /tmp)                    │
│    5. synthesize_audio (Sarvam TTS → WAV in /tmp)                   │
│    6. compose_video   (FFmpeg → MP4 on disk)                        │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
                    Nginx /api/* reverse proxy
                               │
┌──────────────────────────────▼──────────────────────────────────────┐
│                  React Frontend (Vite build, served by Nginx)        │
│                                                                     │
│  ProjectGrid  → ProjectCard[]  → ProjectSidePanel                   │
│                                   ├── OverviewTab                   │
│                                   ├── ScriptTab (editable)          │
│                                   └── VideoTab (progress + player)  │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 3. Template Pixel-Perfect Specification

The final output is a **1080 × 1920 px portrait PNG** that gets looped into a video. Every measurement below is in pixels at this resolution. The layout, colors, and accents below were **pixel-audited against the two reference video samples** in the repo (`output_progressive_8d2357b2-…mp4` and `output_progressive_9ce7bda1-…mp4`, both at 640×960). Scale all sample-derived numbers ×1.6875 to get the 1080×1920 spec values.

### 3.1 Overall Layout (top to bottom)

| Zone | Y start | Height | Notes |
|------|---------|--------|-------|
| Header | 0 | **440** | Logo + title + hex pattern background (top-right) |
| PI Row | 440 | **132** | Name · Institute · Department |
| WHY Section | 572 | **318** | Deep royal blue (`#003FA7`) — label box only; visual on white card |
| HOW Section | 890 | **318** | Cyan-teal (`#01708F`) — label box only; visual on white card |
| IMPACT Section | 1208 | **318** | **Purple** (`#4B3EAC`) — label box only; visual on white card |
| Contact Bar | 1526 | **84** | Email on dark navy (`#002D7A`) |
| Footer | 1610 | **310** | QR code (left) + PRISM URL (right) + hex pattern on dark blue (`#002B74`) |
| **Total** | | **1920** | |

The layout is **not** 1080×1920 symmetrically partitioned. The header is intentionally tall (440px) to give the long project titles (often 100+ chars) two visual lines, and the footer is intentionally tall (310px) to fit a 200×200 QR code, the 3 text lines, and a hex background pattern. The 3 sections are compact (318px each) because the AI-generated illustration carries the visual weight; the headline + 2-3 lines of detail text is all the section needs.

### 3.2 Color Palette (audited from samples)

```css
/* Section label-box backgrounds (only the LEFT label column, not the whole section) */
--why-bg:     #003FA7;   /* Deep royal blue */
--how-bg:     #01708F;   /* Cyan teal */
--impact-bg:  #4B3EAC;   /* Purple — NOT navy! The sample uses purple. */

/* Section accent colors for highlighted text in detail lines */
--why-accent:     #00729B;   /* Deep teal */
--how-accent:     #0059B8;   /* Blue */
--impact-accent:  #57812C;   /* Olive green */

/* Structure (audited) */
--header-bg:    #FFFFFF;
--pi-row-bg:    #EBF3FF;   /* light blue/lavender, slightly bluer than the spec's #EFF4FB */
--contact-bg:   #002D7A;   /* Deep blue, darker than the spec's #162060 */
--footer-bg:    #002B74;   /* Deep blue, darker than the spec's #1565C0 */

/* Text */
--dark-text:   #1A202C;
--mid-text:    #4A5568;
--white:       #FFFFFF;
```

**Why the visual column is WHITE, not section-colored:** the samples show the section color (`#003FA7`, `#01708F`, `#4B3EAC`) ONLY in the left label box (x: 0–~155px). The middle visual column and right text column sit on a **white card** that visually floats on the section-colored left bar. This is the look the agent should reproduce — a colored label box + a white "content card" + a colored "label text" overlay.

### 3.3 Header Zone (0–440px)

**Left logo block (x: 0–220, y: 0–440):**
- Contains the ANRF ARG PROJECT logo image: `assets/anrf-logo.png`
- Logo image: ~200×200px, centered, with 20px padding all around
- Background: white

**Vertical separator:**
- x: 220–223, y: 60–380
- Color: `#CBD5E0`
- Width: 3px, height: 320px, vertically centered

**Title block (x: 245–1060, y: 0–440):**
- Vertically centered within 440px
- Padding: 24px 36px
- Font: Nunito ExtraBold, 42px (scale down: 36px if > 100 chars, 28px if > 150 chars)
- Color: `#1A202C`
- Line height: 1.2
- Max 5 lines; overflow truncated with ellipsis

**Header hexagon background (REQUIRED, not optional):**
- Repeating hexagon SVG pattern at ~10% opacity, color `#3B82F6`, tiled over the right ~40% of the header (roughly x: 600–1060, y: 0–440). The samples clearly show this pattern as a visible (not faint) background element.
- See §3.10 for the inline SVG pattern.

### 3.4 PI Row (440–572px, height 132px)

Three equal columns (~360px each), separated by thin dividers, background `#EBF3FF`.

Each column (left-to-right): PI Name · Institute Name · Department

Each cell layout:
- Icon (SVG, 24×24): left-aligned, color `#2D3748`, vertically centered, at x=20 inside column
- Text: to the right of icon, font Nunito SemiBold 20px, color `#1A202C`, truncated at 2 lines (line-clamp: 2)
- Text starts at x=56 inside column
- Small **dot separator** (`•`) in the `#CBD5E0` color between cells at the top and bottom of the cell boundary (visible in the samples)

Icons (inline SVGs, no external request):
- PI Name: user silhouette SVG
- Institute: building/institution SVG (columns / facade)
- Department: flask/beaker SVG

### 3.5 WHY / HOW / IMPACT Section Layout (each 1080×318px)

Each section: `display: flex; flex-direction: row; height: 318px`

**Left label column (0–155px, width 155px):**
- Full height, background = section bg color (`#003FA7` / `#01708F` / `#4B3EAC`)
- A **white circle** (96×96px) centered horizontally at x=77, y=80, containing the section icon
- Label text "WHY" / "HOW" / "IMPACT" in Nunito Black 38px, white, centered at x=77, y=215
- A **dashed vertical line** at x=155, full height, color white at 30% opacity

Icons (white-on-white-circle, all inline, see §3.10 for SVG):
- WHY: `?` question mark inside circle
- HOW: lightbulb outline
- IMPACT: bar chart upward trend

**Middle visual column (155–555px, width 400px):**
- A **white card** background covering this column (NOT section-colored)
- AI-generated section image embedded here
- Image: ~360×298px, object-fit: cover, border-radius: 8px
- Centered in column with 10px top/bottom margin
- Image fallback (if generation fails): `rgba(255,255,255,1)` panel with a domain-appropriate emoji centered at 72px (e.g., 🧬 for biology, ⚗️ for chemistry)

**Right text column (555–1080px, width 525px):**
- Background: WHITE (continuation of the white card)
- Padding: 24px 32px 24px 24px
- Headline: Nunito ExtraBold 26px, color `#1A202C` (NOT white — this column is on white), margin-bottom 12px
- Detail: Nunito Regular 18px, color `#2D3748`, line-height 1.5
- Highlighted keywords (from script): `<span style="color: var(--section-accent); font-weight: 700">`
- The text is on a **white background** with the section's accent color used only for the highlighted words

### 3.6 Contact Bar (1526–1610px, height 84px)

- Background: `#002D7A`
- Email envelope SVG icon: 28×28px, white, at x=48, vertically centered
- Text at x=92: small "Email" label in Nunito Bold 14px white at 60% opacity; below it the PI email in Nunito SemiBold 20px `#FFFFFF`
- The email `[at]` and `[dot]` from PRISM are displayed as-is (obfuscated as in the template)

### 3.7 Footer (1610–1920px, height 310px)

The footer is **taller than the original spec** (200 → 310) to fit the QR code, 3 text lines, and hex pattern comfortably.

- Background: `#002B74`
- A faint hexagon SVG pattern (same as header, 6% opacity) over the right ~30% (x: 750–1060)
- **Left block (x: 40–280, y: 1660–1880):**
  - QR code image, 200×200px, generated with `qrcode[pil]` linking to `https://prism.serbonline.in/`
  - White background with 4px white border radius 8px
- **Right block (x: 320–1040, y: 1660–1880):**
  - Globe SVG icon: 40×40px, white, at x=320, y=1660
  - Line 1: "For more ANRF funded projects," — Nunito Bold 24px, white
  - Line 2: "visit ANRF PRISM portal:" — Nunito Regular 22px, white at 85% opacity
  - Line 3: "https://prism.serbonline.in/" — Nunito ExtraBold 24px, `#90CDF4` (light blue), underlined

The QR code is **REQUIRED**, not optional. Generate it at render time:

```python
import qrcode
from PIL import Image
qr = qrcode.QRCode(version=1, box_size=10, border=2)
qr.add_data("https://prism.serbonline.in/")
qr.make(fit=True)
qr_img = qr.make_image(fill_color="#002B74", back_color="white").convert("RGB")
qr_img = qr_img.resize((200, 200), Image.LANCZOS)
# Embed as base64 in the template
```

### 3.8 Logo Asset

The ANRF ARG PROJECT logo is **not an official downloadable asset**. The file `anrf_arg_new.png` in the repo root is the source — copy it to `backend/assets/anrf-logo.png`. If missing, the template renderer falls back to a programmatic SVG placeholder with "ANRF" text + diamond.

### 3.9 Font

Use **Nunito** (Google Fonts). The HTML template loads it from a local TTF bundled in `backend/assets/fonts/` (download offline from Google Fonts) so Playwright doesn't need network access at render time.

Weights to bundle: 400, 600, 700, 800, 900 (Regular, SemiBold, Bold, ExtraBold, Black).

### 3.10 Inline SVG Patterns & Icons

**Hexagon background pattern** (used in header right side and footer right side):

```html
<svg width="100%" height="100%" xmlns="http://www.w3.org/2000/svg" style="position:absolute; inset:0; opacity:0.10; pointer-events:none;">
  <defs>
    <pattern id="hex" x="0" y="0" width="56" height="48" patternUnits="userSpaceOnUse">
      <polygon points="28,2 52,16 52,40 28,54 4,40 4,16" fill="none" stroke="#3B82F6" stroke-width="1.4"/>
    </pattern>
  </defs>
  <rect width="100%" height="100%" fill="url(#hex)"/>
</svg>
```

**Section icons** (all white, drawn on a white circle in the label column):

```html
<!-- WHY: question mark in circle -->
<svg viewBox="0 0 96 96" width="96" height="96">
  <circle cx="48" cy="48" r="44" fill="white"/>
  <g transform="translate(20,20)" stroke="#003FA7" stroke-width="3" fill="none">
    <circle cx="28" cy="28" r="22"/>
    <path d="M21 24 a8 8 0 0 1 14 -3 c0 6 -7 7 -7 12"/>
    <circle cx="28" cy="40" r="1.5" fill="#003FA7"/>
  </g>
</svg>

<!-- HOW: lightbulb -->
<svg viewBox="0 0 96 96" width="96" height="96">
  <circle cx="48" cy="48" r="44" fill="white"/>
  <g transform="translate(22,18)" stroke="#01708F" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round">
    <path d="M26 6 a16 16 0 0 1 10 30 l-4 4 v6 h-12 v-6 l-4 -4 a16 16 0 0 1 10 -30 z"/>
    <line x1="18" y1="52" x2="34" y2="52"/>
    <line x1="20" y1="58" x2="32" y2="58"/>
  </g>
</svg>

<!-- IMPACT: bar chart upward trend -->
<svg viewBox="0 0 96 96" width="96" height="96">
  <circle cx="48" cy="48" r="44" fill="white"/>
  <g transform="translate(16,22)" stroke="#4B3EAC" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round">
    <line x1="4"  y1="50" x2="60" y2="50"/>
    <rect x="8"  y="36" width="10" height="14"/>
    <rect x="26" y="22" width="10" height="28"/>
    <rect x="44" y="10" width="10" height="40"/>
    <polyline points="13,28 31,14 49,22 58,8" stroke="#57812C" stroke-width="2.5"/>
    <polyline points="54,8 58,8 58,12"/>
  </g>
</svg>
```

---

## 4. Repository Structure

```
anrf-arg-poc/
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py           # FastAPI app, all routes
│   │   ├── config.py         # Settings from .env
│   │   ├── database.py       # SQLite init + helpers
│   │   ├── models.py         # Pydantic models (request/response)
│   │   ├── scraper.py        # PRISM detail page scraper
│   │   ├── script_gen.py     # Gemini WHY/HOW/IMPACT script
│   │   ├── image_gen.py      # Gemini section illustrations
│   │   ├── tts.py            # Sarvam TTS client
│   │   ├── compositor.py     # Playwright HTML → PNG renderer
│   │   ├── video_composer.py # FFmpeg MP4 assembler
│   │   └── pipeline.py       # Full pipeline orchestrator + SSE event bus
│   ├── assets/
│   │   ├── anrf-logo.png     # Screenshot of the ANRF ARG logo (you provide)
│   │   └── fonts/
│   │       ├── Nunito-Regular.ttf
│   │       ├── Nunito-SemiBold.ttf
│   │       ├── Nunito-Bold.ttf
│   │       ├── Nunito-ExtraBold.ttf
│   │       └── Nunito-Black.ttf
│   ├── templates/
│   │   └── infographic.html  # Jinja2 HTML template (see §11)
│   ├── data/
│   │   └── prism_anrf_arg.json  # The 485-project seed JSON (copy from your download)
│   ├── videos/               # Generated MP4s (gitignored)
│   ├── tmp/                  # Temp work dir for images/audio (gitignored)
│   ├── anrf_poc.db           # SQLite database (gitignored)
│   ├── requirements.txt
│   └── .env
├── frontend/
│   ├── src/
│   │   ├── main.jsx
│   │   ├── App.jsx
│   │   ├── api/
│   │   │   └── client.js     # Axios API client
│   │   ├── components/
│   │   │   ├── Header.jsx
│   │   │   ├── StatsBar.jsx
│   │   │   ├── FilterBar.jsx
│   │   │   ├── ProjectGrid.jsx
│   │   │   ├── ProjectCard.jsx
│   │   │   ├── ProjectSidePanel.jsx
│   │   │   ├── tabs/
│   │   │   │   ├── OverviewTab.jsx
│   │   │   │   ├── ScriptTab.jsx
│   │   │   │   └── VideoTab.jsx
│   │   │   ├── ScriptEditor.jsx
│   │   │   ├── SectionEditor.jsx
│   │   │   ├── ProgressTracker.jsx
│   │   │   └── VideoPlayer.jsx
│   │   └── styles/
│   │       └── index.css     # Tailwind + custom globals
│   ├── index.html
│   ├── package.json
│   ├── vite.config.js
│   └── tailwind.config.js
├── nginx/
│   └── anrf-poc.conf         # Nginx server block
├── systemd/
│   └── anrf-poc-backend.service
├── ecosystem.config.cjs      # PM2 config (optional, if needed)
├── .gitignore
└── README.md
```

---

## 5. System Dependencies

On the Debian VM, install these before anything else:

```bash
# Python 3.11
sudo apt update
sudo apt install -y python3.11 python3.11-venv python3.11-dev python3-pip

# FFmpeg (must have libx264 + libopus/aac support)
sudo apt install -y ffmpeg

# Playwright system deps (installs Chromium + needed libs)
pip install playwright
playwright install chromium
playwright install-deps chromium

# Node.js 20 LTS (for frontend)
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
sudo apt install -y nodejs

# Nginx
sudo apt install -y nginx

# Optional: PM2
sudo npm install -g pm2

# Git
sudo apt install -y git
```

### Python `requirements.txt`

```
fastapi==0.111.0
uvicorn[standard]==0.29.0
httpx==0.27.0
beautifulsoup4==4.12.3
lxml==5.2.2
google-genai>=1.0.0
python-dotenv==1.0.1
jinja2==3.1.4
playwright==1.44.0
qrcode[pil]==7.4.2
Pillow==10.3.0
aiofiles==23.2.1
python-multipart==0.0.9
sse-starlette==2.1.0
```

### Frontend `package.json` (key deps)

```json
{
  "dependencies": {
    "react": "^18.3.1",
    "react-dom": "^18.3.1",
    "axios": "^1.7.2",
    "lucide-react": "^0.383.0",
    "clsx": "^2.1.1"
  },
  "devDependencies": {
    "@vitejs/plugin-react": "^4.3.1",
    "autoprefixer": "^10.4.19",
    "postcss": "^8.4.38",
    "tailwindcss": "^3.4.4",
    "vite": "^5.3.1"
  }
}
```

---

## 6. Data Layer — PRISM Seed + Scraper

### 6.1 Seed JSON

Copy the file you downloaded (`prism_clean_anrf_response.json`) into `backend/data/prism_anrf_arg.json`. The key fields from `dataTableData[]` used by the app:

| JSON Field | Description |
|---|---|
| `numProposalId` | Integer, used as primary key |
| `encodedProposalId` | 184-char hex string, used to construct detail URL |
| `strFileNum` | e.g. `ANRF/ARG/2025/000074` |
| `strPIFullName` | PI name |
| `strProjectTitle` | Title |
| `strSubAreaDesc` | Domain (e.g. "Computer Science and Engineering") |
| `strPIState` | State |
| `strPIInstitute` | Institute name |
| `totalCost` | Integer string, in INR paise — divide by 100 for rupees, or treat as INR directly |
| `sanctionDate` | e.g. `05-Jun-2026` |
| `strStatus` | All entries are `"Ongoing"` in this batch |
| `strGender` | `"F"` / `"M"` / `"T"` |

**Note:** `totalCost` and `sanctionAmount` values are in INR (not paise). The amounts range from ₹13,09,000 to ₹4,90,59,920. Display them as `₹{amount/100000:.2f} L` (lakhs) or `₹{amount/10000000:.2f} Cr` (crores).

### 6.2 `database.py` — SQLite Init + Helpers

```python
import sqlite3, json, pathlib, logging
from contextlib import contextmanager
from app.config import settings

DB_PATH = settings.db_path
DATA_PATH = pathlib.Path(__file__).parent.parent / "data" / "prism_anrf_arg.json"
log = logging.getLogger("database")

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id              TEXT PRIMARY KEY,  -- numProposalId as string
    encoded_id      TEXT UNIQUE NOT NULL,
    file_num        TEXT,
    title           TEXT,
    pi_name         TEXT,
    pi_email        TEXT,
    pi_designation  TEXT,
    pi_department   TEXT,
    institute       TEXT,
    institute_addr  TEXT,
    state           TEXT,
    sub_area        TEXT,
    broad_area      TEXT,
    gender          TEXT,
    total_cost      INTEGER,
    sanction_date   TEXT,
    status          TEXT,
    -- Fetched from detail page
    rationale       TEXT,
    scraped_at      TEXT,
    -- AI-generated script
    script_why_headline     TEXT,
    script_why_detail       TEXT,
    script_why_highlights   TEXT,  -- JSON list of phrases for visual highlighting
    script_how_headline     TEXT,
    script_how_detail       TEXT,
    script_how_highlights   TEXT,
    script_impact_headline  TEXT,
    script_impact_detail    TEXT,
    script_impact_highlights TEXT,
    script_narration        TEXT,
    script_generated_at     TEXT,
    -- Video
    video_path      TEXT,
    video_status    TEXT DEFAULT 'none',  -- none/processing/done/failed
    video_error     TEXT,
    video_generated_at TEXT
);

CREATE TABLE IF NOT EXISTS pipeline_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  TEXT NOT NULL,
    step        TEXT NOT NULL,
    status      TEXT NOT NULL,  -- started/done/failed
    message     TEXT,
    ts          TEXT DEFAULT (datetime('now'))
);
"""

@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def init_db():
    with get_conn() as conn:
        conn.executescript(SCHEMA)
    seed_projects()
    log.info("DB initialised at %s", DB_PATH)

def seed_projects():
    """Insert all 485 projects from JSON if not already seeded."""
    with open(DATA_PATH) as f:
        raw = json.load(f)
    proposals = raw["dataTableData"]
    with get_conn() as conn:
        existing = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        if existing >= len(proposals):
            return  # already seeded
        for p in proposals:
            conn.execute("""
                INSERT OR IGNORE INTO projects
                  (id, encoded_id, file_num, title, pi_name, institute, state,
                   sub_area, broad_area, gender, total_cost, sanction_date, status)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                str(p["numProposalId"]),
                p["encodedProposalId"],
                p.get("strFileNum"),
                p.get("strProjectTitle"),
                p.get("strPIFullName", "").strip(),
                p.get("strPIInstitute", "").strip(),
                p.get("strPIState"),
                p.get("strSubAreaDesc", "").strip(),
                p.get("strBroadAreaDesc"),
                p.get("strGender"),
                int(p.get("totalCost") or 0),
                p.get("sanctionDate"),
                p.get("strStatus", "Ongoing"),
            ))
        # Backfill the Unicode-normalized PI name + institute on existing rows.
        # (Re-uses the same _normalize_text the scraper uses.)
        from app.scraper import _normalize_text
        for row in conn.execute("SELECT id, pi_name, institute FROM projects").fetchall():
            norm_name  = _normalize_text(row["pi_name"]  or "")
            norm_inst  = _normalize_text(row["institute"] or "")
            if norm_name != row["pi_name"] or norm_inst != row["institute"]:
                conn.execute(
                    "UPDATE projects SET pi_name=?, institute=? WHERE id=?",
                    (norm_name, norm_inst, row["id"]),
                )
    log.info("Seeded %d projects", len(proposals))
```

### 6.3 `scraper.py` — PRISM Detail Page Scraper

The detail page URL pattern is:
`https://prism.serbonline.in/SRProposalDetails/{encodedProposalId}`

This is a public GET (no auth required for the detail view; the session cookie may help with stability but is not mandatory).

```python
import re, unicodedata, logging
import httpx
from bs4 import BeautifulSoup

log = logging.getLogger("scraper")

DETAIL_BASE = "https://prism.serbonline.in/SRProposalDetails/{}"

# Polite headers to avoid being blocked
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/149.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-GB,en-US;q=0.9,en;q=0.8",
    "Referer": "https://prism.serbonline.in/FundingDetails",
}


# ── Unicode / whitespace normalization (critical) ────────────────────────
# PRISM scrapes include:
#   • PI names with double-spaces  e.g. "Sahely  Bhadra"  (2 spaces)
#   • Institute names with trailing U+2003 EM-SPACE  e.g. "IIT Palakkad  "
#     (Python's str.strip() does NOT remove U+2003, only ASCII whitespace)
# This helper normalizes both.
_WHITESPACE_RE = re.compile(r"\s+")


def _normalize_text(value: str) -> str:
    """NFKC normalize, strip all unicode whitespace, collapse runs of spaces."""
    if not value:
        return ""
    # NFKC converts compatibility characters (e.g. full-width, ligatures) to
    # their canonical forms. Doesn't fix U+2003 alone, but it's a sound base.
    text = unicodedata.normalize("NFKC", value)
    # Strip ALL unicode whitespace (covers U+2003 em-space, U+2002 en-space,
    # U+00A0 nbsp, etc.) by replacing with a regular space, then strip.
    text = "".join(ch if not ch.isspace() else " " for ch in text)
    # Collapse runs of 2+ spaces into one, then trim
    text = _WHITESPACE_RE.sub(" ", text).strip()
    return text


def _text_after_h5(soup: BeautifulSoup, label: str) -> str:
    """Find <h5>label</h5> and return the text of the next <p> sibling, normalized."""
    h5 = soup.find("h5", string=lambda t: t and label.lower() in t.lower())
    if not h5:
        return ""
    p = h5.find_next("p")
    return _normalize_text(p.get_text()) if p else ""


def _extract_rationale(soup: BeautifulSoup) -> str:
    """Find the paragraph starting with '[Rationale of Research]' and clean it."""
    for p in soup.find_all("p"):
        raw = p.get_text()
        if "[Rationale of Research]" in raw:
            text = raw.replace("[Rationale of Research]", "")
            return _normalize_text(text)
    return ""


async def fetch_project_details(encoded_id: str) -> dict:
    """
    Scrape the PRISM detail page and return a dict of extracted fields.
    Raises httpx.HTTPError on network failure.
    """
    url = DETAIL_BASE.format(encoded_id)
    log.info("Scraping %s", url)

    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
        resp = await client.get(url, headers=HEADERS)
        resp.raise_for_status()
        html = resp.text

    soup = BeautifulSoup(html, "lxml")

    # Project title — element with id="projectTitleHeader"
    title_h4 = soup.find(id="projectTitleHeader")
    title = ""
    if title_h4:
        raw_title = title_h4.get_text()
        # The HTML has the literal "Project Title:" prefix; strip it
        title = _normalize_text(raw_title.replace("Project Title:", ""))

    # PI fields — each <h5>Label</h5> is followed by a <p>value</p>
    pi_name        = _text_after_h5(soup, "Name")
    institute      = _text_after_h5(soup, "Institute Name")
    institute_addr = _text_after_h5(soup, "Institute Address")
    designation    = _text_after_h5(soup, "Designation")
    department     = _text_after_h5(soup, "Department")

    # Email — has id="email"; the portal already renders it with [at]/[dot]
    # Keep the obfuscation as-is (don't deobfuscate).
    email_elem = soup.find(id="email")
    email = _normalize_text(email_elem.get_text()) if email_elem else ""

    # File number — element with id="fileNo" (more reliable than iterating h4s)
    file_elem = soup.find(id="fileNo")
    file_num = _normalize_text(file_elem.get_text()) if file_elem else ""

    # Rationale / project summary
    rationale = _extract_rationale(soup)

    return {
        "pi_name":        pi_name,
        "pi_email":       email,
        "pi_designation": designation,
        "pi_department":  department,
        "institute":      institute,
        "institute_addr": institute_addr,
        "rationale":      rationale,
        "title":          title,    # may refine the listing title
        "file_num":       file_num,
    }
```

**Scraping etiquette:** Add a 2-second sleep between consecutive scrape calls if doing bulk operations. For the POC, scraping is triggered only when the user opens a project's detail view.

---

## 7. SQLite State Schema

Already defined in §6.2. The `video_status` column drives the UI:
- `none` — no video requested yet
- `processing` — pipeline is running
- `done` — `video_path` is populated with a valid MP4 path
- `failed` — `video_error` explains what went wrong

The `pipeline_events` table is used by the SSE endpoint to stream step progress to the frontend.

---

## 8. Gemini Script Generation

### 8.1 `script_gen.py`

```python
import json, logging, os
from google import genai as genai_sdk
from google.genai import types
from app.config import settings

log = logging.getLogger("script-gen")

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
  "why_headline": "<8–12 word punchy headline for WHY — the problem/motivation>",
  "why_detail": "<2–3 sentence expansion of WHY, max 60 words, plain language>",
  "why_highlight_words": ["<up to 3 important words/phrases to visually highlight>"],
  "how_headline": "<8–12 word headline for HOW — the methodology>",
  "how_detail": "<2–3 sentence expansion of HOW, max 60 words>",
  "how_highlight_words": ["<up to 3 important words/phrases>"],
  "impact_headline": "<8–12 word headline for IMPACT — the outcome/significance>",
  "impact_detail": "<2–3 sentence expansion of IMPACT, max 60 words>",
  "impact_highlight_words": ["<up to 3 important words/phrases>"],
  "narration": "<Complete spoken script for 60 seconds (~140–155 words). Structure:
                 • Opening hook (10s): state the problem compellingly
                 • WHY (15s): why this research matters
                 • HOW (15s): how the team is solving it
                 • IMPACT (15s): what difference it makes for India/world
                 • Closing (5s): 'This research is funded by ANRF — India's national research foundation.'
                 No section labels in narration — it must flow as natural spoken language.>"
}}

CONSTRAINTS:
- Do NOT invent facts not present in the rationale.
- Highlight words must appear verbatim in the corresponding detail text (lowercase-insensitive).
- The highlight phrases should be 1–3 word noun phrases — domain-specific terms, method names, or impact words.
  Examples: "generative models", "low-valent main-group species", "bone regeneration", "next-generation catalysts".
- Narration must be exactly 1–2 sentences per section plus the closing line.
- Target 140–155 words in narration (~60 seconds at Sarvam pace 0.92).
- Return ONLY the JSON object, no markdown fences, no preamble.
- Don't send back complex equations or complex formulas as-is that will be hard to render and hard for TTS.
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
    """Returns dict with why_headline, why_detail, why_highlight_words, ..., narration. Never raises."""
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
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
        rationale=rationale[:3000],  # cap at 3000 chars
    )

    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                temperature=0.7,
                max_output_tokens=2048,
            ),
        )
        raw = response.text.strip()
        # Strip any accidental markdown fences
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        return json.loads(raw)
    except Exception as e:
        log.error("Script gen failed: %s", e)
        raise
    finally:
        client.close()
```

### 8.2 Narration Word Budget

Target: **140–155 words** ≈ 60 seconds at Sarvam's default pace (roughly 2.4 words/sec). Validate word count after Gemini returns and warn if outside range. Sarvam allows **500 characters** at once in a single request (matches the `MAX_CHARS_PER_CHUNK = 500` in §10).

### 8.3 Highlight words persistence

The Gemini prompt returns three arrays (`why_highlight_words`, `how_highlight_words`, `impact_highlight_words`) — short noun phrases (1–3 words each) that the compositor wraps in a `<span class="*-hl">` to render in the section's accent color. The script generator returns them; the FastAPI route in §14 persists them as JSON strings in the new `script_*_highlights` TEXT columns; the React editor in §16 round-trips them; the Playwright renderer in §12 reads them from the DB and applies the highlight span wrap.

If a phrase Gemini returns does NOT appear verbatim in the corresponding `*_detail` text, the compositor's `_highlight_html` helper silently skips it (case-insensitive). This means editing the detail text can break highlights, which is acceptable — the editor will show the raw detail with the now-non-matching highlights as plain text.

---

## 9. Gemini Image Generation (nano-banana)

Three section images are generated per video — one each for WHY, HOW, and IMPACT. Each image is **square (1:1)** at 1:1 aspect ratio (the model renders to its native square size, e.g., 1024×1024; the compositor resizes to ~360×298 in the template).

**Goal of each illustration:** depict the **actual research subject** — a real molecule, a piece of equipment, a biological structure, a process diagram — not a generic editorial metaphor. The reference samples in the repo show this:
- WHY for project 542025007860 (CAAO chemistry) shows a **3D ball-and-stick model** of a carbene-analog molecule with an orbital ring around it
- WHY for project 542025011764 (OsteoThrive bone patch) shows an **anatomical rendering of a bone with labeled fibrous + cambium-like layers**

This is achievable with **rich, SARAL-style prompts** that include domain detection, palette spec, composition zones, and explicit anti-instructions against text/labels/dark backgrounds.

### 9.1 `image_gen.py`

```python
"""Composite section illustration generator for ANRF ARG videos.

Generates 3 square 1:1 illustrations (WHY/HOW/IMPACT) that depict the ACTUAL
research subject using gemini-3.1-flash-image with domain-aware palette
selection, composition zones, and Google Search grounding.

Each section gets a single rich composite illustration (not a generic
editorial metaphor). Domain keywords in the project sub_area drive a
palette choice, which is also passed to the compositor for cross-validation.
"""
from __future__ import annotations
import json, logging, os, time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout
from google import genai as genai_sdk
from google.genai import errors as genai_errors
from google.genai import types

log = logging.getLogger("image-gen")

MODEL = "gemini-3.1-flash-image"
ASPECT = "1:1"
TIMEOUT_S = 45.0          # nano-banana composite prompts run longer than editorial ones
MAX_ATTEMPTS = 2
BACKOFF_S = 2.0

# ── Domain-aware palette (matches the §3 spec's section accents) ──────────
# Each tuple: (bg_hint_for_prompt, primary_hex, accent_hex)
# The bg_hint is what the model is told to render as the background.
# The primary/accent hexes describe the section's color identity for
# the model (so the illustration feels thematically related to the
# section's color, not random).
_DOMAIN_PALETTES = {
    "biology":     ("clean white (#ffffff)",       "#00729B", "#003FA7"),  # WHY teal-on-blue
    "biomedical":  ("clean white (#ffffff)",       "#00729B", "#003FA7"),
    "health":      ("clean white (#ffffff)",       "#00729B", "#003FA7"),
    "chemistry":   ("clean white (#ffffff)",       "#00729B", "#003FA7"),
    "organic":     ("clean white (#ffffff)",       "#00729B", "#003FA7"),
    "inorganic":   ("clean white (#ffffff)",       "#00729B", "#003FA7"),
    "physics":     ("clean white (#ffffff)",       "#00729B", "#003FA7"),  # how-impact use teal/blue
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
    """Return (bg_hint, primary_hex, accent_hex) for the given sub-area string."""
    if not sub_area:
        return _DEFAULT_PALETTE
    s = sub_area.lower()
    for kw, pal in _DOMAIN_PALETTES.items():
        if kw in s:
            return pal
    return _DEFAULT_PALETTE


# ── Section role guidance ─────────────────────────────────────────────────
# Each section gets a role description for the model: WHY shows the
# problem/situation, HOW shows the method/process, IMPACT shows the outcome.
_SECTION_ROLES = {
    "why": (
        "WHY (the problem / motivation / status quo that this research challenges). "
        "Show the actual subject matter of the research: the molecule, structure, "
        "organism, device, or phenomenon the project is about. The illustration "
        "should make the viewer think 'this is what the project studies'."
    ),
    "how": (
        "HOW (the method / approach / process the team uses to address the WHY). "
        "Show the actual technique, tool, or process: a piece of equipment, a "
        "lab apparatus, a workflow diagram without text labels, a chemical "
        "reaction, a manufacturing process, a measurement setup, etc. "
        "If there are 3-4 sequential steps in the method, you may show them as "
        "small left-to-right vignettes connected by thin arrows, similar to a "
        "science textbook figure."
    ),
    "impact": (
        "IMPACT (the outcome / benefit / transformation enabled by the research). "
        "Show the positive real-world result: a healed bone, a working device, "
        "a flourishing plant, a synthesized material being used, a community "
        "benefiting, etc. Optimistic and forward-looking. "
        "If there are 2-3 stage snapshots (e.g., 'before / during / after'), "
        "you may show them as small left-to-right vignettes connected by thin "
        "arrows."
    ),
}


def _build_prompt(
    section: str,           # "why" | "how" | "impact"
    title: str,
    detail: str,            # why_detail / how_detail / impact_detail
    sub_area: str,
) -> str:
    """Build a rich composite prompt for nano-banana."""
    bg_hint, primary, accent = _detect_palette(sub_area)
    role = _SECTION_ROLES.get(section, _SECTION_ROLES["why"])

    # Truncate detail so the prompt stays under Gemini's input limit
    detail = (detail or "").strip()[:400]

    prompt = f"""You are creating a single composite scientific illustration for a research explainer video.

IMPORTANT: everything in this prompt — including any mention of zones, regions, fractions, measurements, or layout — is an instruction for how to compose the image. None of it is content to draw. Do not render any of these instructions, labels, numbers, or descriptions as text, captions, or annotations anywhere in the image. The image must contain the illustration only, with no writing at all.

Research project title: {title}
Section: {role}

Project description for this section: {detail}

ILLUSTRATION REQUIREMENTS:
- Create one composite scientific illustration that depicts the ACTUAL subject matter of the research.
- The subject must visually represent what this project is really about — not generic 'science' imagery.
- Use the actual objects, systems, organisms, devices, or environments that this research concerns. For a chemistry project, show the actual molecule or reaction; for a biomedical project, show the actual tissue or device; for an engineering project, show the actual apparatus.

COLOUR AND STYLE:
- Background: {bg_hint} — must be LIGHT (near white or very light pastel). NOT dark. NOT black.
- Primary illustration colour: {primary}
- Secondary accent colour: {accent}
- Style: clean scientific editorial illustration with a flat-vector feel — crisp edges, bold fills, no gradients beyond soft shading.
- Colours must be vivid on the light background so they POP.

COMPOSITION:
- The image is a 1:1 square, used as a section illustration inside a larger infographic card.
- Fill the square confidently — the illustration is the entire content, no large empty areas.
- For HOW and IMPACT sections, you may use up to 3 or 4 small left-to-right vignettes connected by thin arrows to show a sequence of steps or stages. This is the only 'diagram-like' element allowed. NO labels, NO text on the arrows.
- For WHY sections, prefer a single hero illustration rather than vignettes.

HARD CONSTRAINTS:
- No text, letters, numbers, labels, captions, watermarks, or any written characters anywhere in the image.
- No human faces or photographic elements (no stock photos).
- No dark or black backgrounds.
- No audio/podcast/microphone/waveform imagery.
- No dashboard, gauges, meters, or UI elements.
- No 'corporate presentation' clipart style.
- The illustration must look like a science magazine cover figure or a Nature paper figure, not like clipart.

Use Google Search and Image Search to research what the real SUBJECT MATTER of this research actually looks like in the real world — e.g., the real molecules, real organisms, real lab equipment, real field sites — not what generic academic diagrams of it look like.
"""
    return prompt


def _do_generate(api_key: str, prompt: str) -> bytes | None:
    client = genai_sdk.Client(api_key=api_key)
    try:
        response = client.models.generate_content(
            model=MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE"],
                image_config=types.ImageConfig(aspect_ratio=ASPECT),
                tools=[types.Tool(google_search=types.GoogleSearch(
                    search_types=types.SearchTypes(
                        web_search=types.WebSearch(),
                        image_search=types.ImageSearch(),
                    ),
                ))],
            ),
        )
    finally:
        client.close()

    if not response or not response.parts:
        return None
    for part in response.parts:
        if (part.inline_data and part.inline_data.mime_type
                and part.inline_data.mime_type.startswith("image/")):
            return part.inline_data.data
    return None


def _is_retryable(exc: Exception) -> bool:
    if isinstance(exc, genai_errors.APIError):
        return exc.code in (429, 500, 502, 503, 504)
    return not isinstance(exc, (TypeError, ValueError))


def generate_section_image(
    section: str,        # "why" | "how" | "impact"
    title: str,
    detail: str,
    sub_area: str,
    api_key: str | None = None,
) -> tuple[bytes | None, dict]:
    """
    Generate a 1:1 composite illustration for the given section.

    Returns (image_bytes_or_None, telemetry_dict). Telemetry contains the
    palette used so the caller can store it alongside for cross-validation.
    """
    bg_hint, primary, accent = _detect_palette(sub_area)
    telemetry = {
        "section": section,
        "palette_bg": bg_hint,
        "palette_primary": primary,
        "palette_accent": accent,
        "attempts": 0,
        "last_error": "",
    }

    if api_key is None:
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        log.warning("No Gemini API key; skipping image gen for section %s", section)
        telemetry["last_error"] = "no API key"
        return None, telemetry

    prompt = _build_prompt(section, title, detail, sub_area)
    last_error = ""

    for attempt in range(1, MAX_ATTEMPTS + 1):
        telemetry["attempts"] = attempt
        log.info("[%s] image-gen attempt %d/%d", section, attempt, MAX_ATTEMPTS)
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(_do_generate, api_key, prompt)
            try:
                data = fut.result(timeout=TIMEOUT_S)
                if data:
                    log.info("[%s] image-gen succeeded on attempt %d", section, attempt)
                    return data, telemetry
                last_error = "model returned no image"
                log.warning("[%s] %s", section, last_error)
            except FutTimeout:
                last_error = f"attempt {attempt} timed out (>{TIMEOUT_S}s)"
                log.warning("[%s] %s", section, last_error)
            except Exception as exc:
                if not _is_retryable(exc):
                    last_error = f"non-retryable: {exc}"
                    log.warning("[%s] %s", section, last_error)
                    break
                last_error = str(exc)
                log.warning("[%s] retryable error: %s", section, last_error)
        if attempt < MAX_ATTEMPTS:
            time.sleep(BACKOFF_S)

    telemetry["last_error"] = last_error
    log.warning("[%s] all image-gen attempts failed", section)
    return None, telemetry
```

### 9.2 Section image pipeline call (updated)

The pipeline in §15.1 calls the generator like this:

```python
why_img, why_tel    = generate_section_image("why",    title, why_detail,    sub_area, api_key)
how_img, how_tel    = generate_section_image("how",    title, how_detail,    sub_area, api_key)
impact_img, imp_tel  = generate_section_image("impact", title, impact_detail, sub_area, api_key)
# why_img / how_img / impact_img are PNG bytes (or None)
# The *_tel dicts contain the palette used; persist them to pipeline_events
# for debugging ("this image used bg_hint=clean white, primary=#00729B")
```

### 9.3 Fallback behaviour

If image generation returns `None` for a section, the compositor renders a **white panel** with a relevant emoji (chosen from the `sub_area` string) at 80px, plus a thin section-colored border to indicate the fallback. The pipeline does NOT fail.

Domain → emoji mapping (non-exhaustive):
```python
DOMAIN_EMOJI = {
    "computer": "💻", "software": "💻", "data": "📊",
    "biological": "🧬", "biomedical": "🩺", "health": "🏥",
    "chemistry": "⚗️", "chemical": "⚗️", "organic": "🧪",
    "physics": "⚛️", "condensed": "🔬", "material": "🔬",
    "mechanical": "⚙️", "manufacturing": "🏭", "robotics": "🤖",
    "earth": "🌍", "climate": "🌡️", "atmospheric": "🌤️",
    "plant": "🌿", "animal": "🦁", "agriculture": "🌾",
    "power": "⚡", "electric": "🔋", "energy": "⚡",
    "communication": "📡", "signal": "📡",
}
```

---

## 10. Sarvam TTS

### 10.1 `tts.py`

```python
"""Sarvam AI TTS client for ANRF video narration.

Uses Sarvam's /text-to-speech endpoint (bulbul:v1) with en-IN voice.
Returns raw WAV bytes (base64-decoded from API response).
"""
from __future__ import annotations
import base64, json, logging, os
import httpx

log = logging.getLogger("tts")

SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech"
MAX_CHARS_PER_CHUNK = 500   # Sarvam's documented single-request limit
SAMPLE_RATE = 22050


async def synthesize(text: str, api_key: str | None = None) -> bytes:
    """
    Convert text to speech using Sarvam bulbul:v1 (en-IN).
    For texts > MAX_CHARS_PER_CHUNK, splits on sentence boundaries and concatenates.
    Returns raw WAV bytes. Raises on API failure.
    """
    if api_key is None:
        api_key = os.environ.get("SARVAM_API_KEY")
    if not api_key:
        raise RuntimeError("SARVAM_API_KEY not set")

    chunks = _split_text(text)
    wav_chunks: list[bytes] = []

    async with httpx.AsyncClient(timeout=30.0) as client:
        for chunk in chunks:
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
                    "speaker": "meera",   # English female voice
                    "pitch": 0,
                    "pace": 0.92,         # Slightly slower for clarity
                    "loudness": 1.5,
                    "speech_sample_rate": SAMPLE_RATE,
                    "enable_preprocessing": True,
                    "model": "bulbul:v1",
                }),
            )
            resp.raise_for_status()
            data = resp.json()
            audio_b64 = data.get("audios", [None])[0]
            if not audio_b64:
                raise RuntimeError(f"Sarvam returned no audio: {data}")
            wav_chunks.append(base64.b64decode(audio_b64))

    return _concat_wav(wav_chunks) if len(wav_chunks) > 1 else wav_chunks[0]


def _split_text(text: str) -> list[str]:
    """Split on sentence boundaries, keeping chunks under MAX_CHARS_PER_CHUNK."""
    import re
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
    """
    Concatenate multiple WAV byte strings.
    All chunks must have the same format (22050 Hz, 16-bit mono from Sarvam).
    Strategy: strip headers from all but first, combine PCM data, fix header length.
    """
    import struct
    if not chunks:
        return b""
    if len(chunks) == 1:
        return chunks[0]

    # Parse first chunk header
    header = chunks[0][:44]
    pcm_parts = [chunks[0][44:]]
    for chunk in chunks[1:]:
        pcm_parts.append(chunk[44:])

    total_pcm = b"".join(pcm_parts)
    total_size = 36 + len(total_pcm)
    data_size = len(total_pcm)

    # Patch the RIFF header sizes
    header_list = bytearray(header)
    struct.pack_into("<I", header_list, 4, total_size)
    struct.pack_into("<I", header_list, 40, data_size)

    return bytes(header_list) + total_pcm
```

---

## 11. HTML Infographic Template

### 11.1 `templates/infographic.html`

This is a Jinja2 template rendered by Playwright at **1080×1920** viewport. All images are embedded as base64 data URIs so Playwright doesn't make network calls during render. The template is **pixel-audited against the two reference samples** in the repo.

Jinja variables the template expects:
- `font_dir` — `file:///` URI to the local Nunito TTF folder
- `logo_b64` — base64 PNG of the ANRF logo (or empty for fallback)
- `qr_b64` — base64 PNG of the 200×200 QR code linking to `https://prism.serbonline.in/`
- `title` — project title (string, may be 100+ chars)
- `title_size` — `38` / `34` / `28` / `24` (computed by compositor from title length)
- `pi_name`, `pi_email`, `institute`, `department` — strings, already normalized
- `why_headline`, `how_headline`, `impact_headline` — strings
- `why_detail_html`, `how_detail_html`, `impact_detail_html` — HTML strings with `<span class="why-hl">` etc. wrapping the highlight phrases
- `why_img_b64`, `how_img_b64`, `impact_img_b64` — base64 PNGs (or empty for fallback)
- `domain_emoji` — single emoji (e.g., `🧬`) used in the fallback panel

```html
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=1080">
<style>
/* ─── Font faces (local TTF, no network) ───────────────────────────────── */
@font-face { font-family:'Nunito'; font-weight:400; src:url('{{ font_dir }}/Nunito-Regular.ttf'); }
@font-face { font-family:'Nunito'; font-weight:600; src:url('{{ font_dir }}/Nunito-SemiBold.ttf'); }
@font-face { font-family:'Nunito'; font-weight:700; src:url('{{ font_dir }}/Nunito-Bold.ttf'); }
@font-face { font-family:'Nunito'; font-weight:800; src:url('{{ font_dir }}/Nunito-ExtraBold.ttf'); }
@font-face { font-family:'Nunito'; font-weight:900; src:url('{{ font_dir }}/Nunito-Black.ttf'); }

/* ─── Reset ─────────────────────────────────────────────────────────────── */
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

/* ─── Canvas ─────────────────────────────────────────────────────────────── */
body {
  font-family: 'Nunito', sans-serif;
  width: 1080px;
  height: 1920px;
  overflow: hidden;
  background: #ffffff;
  display: flex;
  flex-direction: column;
}

/* ─── Hexagon pattern (header + footer) ─────────────────────────────────── */
.hex-bg {
  position: absolute;
  inset: 0;
  pointer-events: none;
  opacity: 0.10;
}
.hex-bg svg { width: 100%; height: 100%; display: block; }

/* ─── Header (440px) ───────────────────────────────────────────────────── */
.header {
  position: relative;
  display: flex;
  align-items: stretch;
  height: 440px;
  background: #ffffff;
  border-bottom: 2px solid #E2E8F0;
  flex-shrink: 0;
  overflow: hidden;
}
.header .hex-bg { opacity: 0.18; }

.logo-block {
  width: 220px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
  position: relative;
  z-index: 2;
  background: #ffffff;
}

.logo-block img {
  max-width: 200px;
  max-height: 200px;
  object-fit: contain;
}

/* Fallback logo if PNG missing */
.logo-fallback {
  width: 200px;
  height: 200px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
}
.logo-diamond {
  width: 100px;
  height: 100px;
  background: linear-gradient(135deg, #1E40AF, #3B82F6);
  clip-path: polygon(50% 0%, 100% 50%, 50% 100%, 0% 50%);
}
.logo-anrf  { font-size: 36px; font-weight: 900; color: #1E3A8A; letter-spacing: 2px; }
.logo-arg   { font-size: 16px; font-weight: 700; color: #3B82F6; letter-spacing: 1px; }

.sep {
  width: 3px;
  background: #CBD5E0;
  margin: 60px 0;
  align-self: stretch;
  flex-shrink: 0;
  position: relative;
  z-index: 2;
}

.title-block {
  flex: 1;
  display: flex;
  align-items: center;
  padding: 24px 36px;
  position: relative;
  z-index: 2;
}

.project-title {
  font-size: {{ title_size }}px;
  font-weight: 800;
  color: #1A202C;
  line-height: 1.2;
  display: -webkit-box;
  -webkit-line-clamp: 5;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

/* ─── PI Row (132px) ───────────────────────────────────────────────────── */
.pi-row {
  display: flex;
  height: 132px;
  background: #EBF3FF;
  flex-shrink: 0;
  border-bottom: 1px solid #D1DCE9;
}

.pi-cell {
  flex: 1;
  display: flex;
  align-items: center;
  padding: 0 24px;
  gap: 16px;
  border-right: 1px solid #D1DCE9;
  position: relative;
}
.pi-cell:last-child { border-right: none; }
.pi-cell::after {
  content: '•';
  position: absolute;
  right: -7px;
  top: 50%;
  transform: translateY(-50%);
  color: #CBD5E0;
  font-size: 18px;
  z-index: 1;
}
.pi-cell:last-child::after { content: ''; }

.pi-icon {
  width: 36px;
  height: 36px;
  flex-shrink: 0;
  color: #2D3748;
}

.pi-text {
  font-size: 20px;
  font-weight: 700;
  color: #1A202C;
  line-height: 1.25;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

/* ─── WHY / HOW / IMPACT Sections (each 318px) ─────────────────────────── */
.section {
  position: relative;
  display: flex;
  height: 318px;
  flex-shrink: 0;
  overflow: hidden;
}

.section-why    { background: #003FA7; }
.section-how    { background: #01708F; }
.section-impact { background: #4B3EAC; }

/* Left label column (155px wide) */
.sec-label {
  width: 155px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 18px;
  position: relative;
  z-index: 2;
}

.sec-icon {
  width: 96px;
  height: 96px;
  color: #ffffff;
}

.sec-word {
  font-size: 38px;
  font-weight: 900;
  color: #ffffff;
  letter-spacing: 2px;
  writing-mode: horizontal-tb;
}

/* White card covering the visual+text columns (x: 155-1080) */
.sec-card {
  position: absolute;
  top: 12px;
  right: 12px;
  bottom: 12px;
  left: 155px;
  background: #ffffff;
  border-radius: 8px;
  display: flex;
  align-items: stretch;
  overflow: hidden;
  box-shadow: 0 2px 6px rgba(0,0,0,0.10);
  z-index: 1;
}

/* Dashed line at the section boundary between label and card */
.section::before {
  content: '';
  position: absolute;
  left: 155px;
  top: 12px;
  bottom: 12px;
  width: 1px;
  background: repeating-linear-gradient(
    to bottom,
    rgba(255,255,255,0.4) 0,
    rgba(255,255,255,0.4) 6px,
    transparent 6px,
    transparent 12px
  );
  z-index: 3;
}

/* Middle visual column (inside the white card) */
.sec-visual {
  width: 360px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 10px;
}

.sec-visual img {
  width: 100%;
  height: calc(100% - 0px);
  object-fit: cover;
  border-radius: 6px;
  max-height: 290px;
}

/* Fallback emoji panel */
.sec-visual-fallback {
  width: 100%;
  height: 280px;
  border-radius: 6px;
  background: #F7FAFC;
  border: 2px dashed var(--sec-fallback-border, #CBD5E0);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 80px;
}
.section-why    .sec-visual-fallback { --sec-fallback-border: #003FA7; }
.section-how    .sec-visual-fallback { --sec-fallback-border: #01708F; }
.section-impact .sec-visual-fallback { --sec-fallback-border: #4B3EAC; }

/* Right text column (inside the white card) */
.sec-text {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 20px 28px 20px 16px;
  gap: 14px;
  min-width: 0;
}

.sec-headline {
  font-size: 26px;
  font-weight: 800;
  color: #1A202C;
  line-height: 1.25;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.sec-detail {
  font-size: 18px;
  font-weight: 400;
  color: #2D3748;
  line-height: 1.5;
}

/* Highlighted keywords (from Gemini) */
.why-hl    { color: #00729B; font-weight: 700; }
.how-hl    { color: #0059B8; font-weight: 700; }
.impact-hl { color: #57812C; font-weight: 700; }

/* ─── Contact Bar (84px) ───────────────────────────────────────────────── */
.contact-bar {
  height: 84px;
  background: #002D7A;
  display: flex;
  align-items: center;
  padding: 0 48px;
  gap: 24px;
  flex-shrink: 0;
}

.contact-icon { width: 32px; height: 32px; color: rgba(255,255,255,0.85); }

.contact-text { display: flex; flex-direction: column; gap: 2px; }
.contact-label { font-size: 14px; font-weight: 700; color: rgba(255,255,255,0.55); text-transform: uppercase; letter-spacing: 1.5px; }
.contact-email { font-size: 20px; font-weight: 600; color: #FFFFFF; font-family: 'Courier New', monospace; }

/* ─── Footer (310px) ───────────────────────────────────────────────────── */
.footer {
  position: relative;
  flex: 1;
  height: 310px;
  background: #002B74;
  display: flex;
  align-items: center;
  padding: 0 48px;
  gap: 32px;
  overflow: hidden;
}
.footer .hex-bg { opacity: 0.08; }

.footer-qr {
  flex-shrink: 0;
  width: 200px;
  height: 200px;
  background: #ffffff;
  border-radius: 8px;
  padding: 6px;
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 2;
}
.footer-qr img { width: 100%; height: 100%; object-fit: contain; }

.footer-text {
  display: flex;
  flex-direction: column;
  gap: 8px;
  z-index: 2;
  flex: 1;
}
.footer-icon { width: 40px; height: 40px; color: rgba(255,255,255,0.95); flex-shrink: 0; margin-bottom: 4px; }
.footer-line1 { font-size: 24px; font-weight: 700; color: #ffffff; }
.footer-line2 { font-size: 22px; font-weight: 400; color: rgba(255,255,255,0.85); }
.footer-url   { font-size: 24px; font-weight: 800; color: #90CDF4; text-decoration: underline; margin-top: 4px; }
</style>
</head>
<body>

<!-- ── HEADER (with hexagon pattern bg) ───────────────────────────── -->
<div class="header">
  <!-- Hex pattern background, only on the right ~40% -->
  <div class="hex-bg" style="left: 600px;">
    <svg xmlns="http://www.w3.org/2000/svg" preserveAspectRatio="xMidYMid slice">
      <defs>
        <pattern id="hexHeader" x="0" y="0" width="56" height="48" patternUnits="userSpaceOnUse">
          <polygon points="28,2 52,16 52,40 28,54 4,40 4,16" fill="none" stroke="#3B82F6" stroke-width="1.4"/>
        </pattern>
      </defs>
      <rect width="100%" height="100%" fill="url(#hexHeader)"/>
    </svg>
  </div>

  <div class="logo-block">
    {% if logo_b64 %}
    <img src="data:image/png;base64,{{ logo_b64 }}" alt="ANRF ARG PROJECT">
    {% else %}
    <div class="logo-fallback">
      <div class="logo-diamond"></div>
      <div class="logo-anrf">ANRF</div>
      <div class="logo-arg">ARG PROJECT</div>
    </div>
    {% endif %}
  </div>
  <div class="sep"></div>
  <div class="title-block">
    <div class="project-title">{{ title }}</div>
  </div>
</div>

<!-- ── PI ROW ────────────────────────────────────────────────────────── -->
<div class="pi-row">
  <div class="pi-cell">
    <svg class="pi-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
      <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/>
      <circle cx="12" cy="7" r="4"/>
    </svg>
    <div class="pi-text">{{ pi_name }}</div>
  </div>
  <div class="pi-cell">
    <svg class="pi-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
      <rect x="3" y="3" width="18" height="18" rx="2"/>
      <path d="M3 9h18M9 21V9"/>
    </svg>
    <div class="pi-text">{{ institute }}</div>
  </div>
  <div class="pi-cell">
    <svg class="pi-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
      <path d="M9 3h6M10 3v6L5 19a1 1 0 0 0 .9 1.5h12.2a1 1 0 0 0 .9-1.5L14 9V3"/>
    </svg>
    <div class="pi-text">{{ department }}</div>
  </div>
</div>

<!-- ── WHY SECTION ───────────────────────────────────────────────────── -->
<div class="section section-why">
  <!-- Left label column (white-circle icon + WHY word) -->
  <div class="sec-label">
    <svg class="sec-icon" viewBox="0 0 96 96">
      <circle cx="48" cy="48" r="44" fill="white"/>
      <g transform="translate(20,20)" stroke="#003FA7" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="28" cy="28" r="22"/>
        <path d="M21 24 a8 8 0 0 1 14 -3 c0 6 -7 7 -7 12"/>
        <circle cx="28" cy="40" r="1.5" fill="#003FA7" stroke="none"/>
      </g>
    </svg>
    <div class="sec-word">WHY</div>
  </div>
  <!-- White card with visual + text -->
  <div class="sec-card">
    <div class="sec-visual">
      {% if why_img_b64 %}
      <img src="data:image/png;base64,{{ why_img_b64 }}" alt="WHY illustration">
      {% else %}
      <div class="sec-visual-fallback">{{ domain_emoji }}</div>
      {% endif %}
    </div>
    <div class="sec-text">
      <div class="sec-headline">{{ why_headline }}</div>
      <div class="sec-detail">{{ why_detail_html | safe }}</div>
    </div>
  </div>
</div>

<!-- ── HOW SECTION ───────────────────────────────────────────────────── -->
<div class="section section-how">
  <div class="sec-label">
    <svg class="sec-icon" viewBox="0 0 96 96">
      <circle cx="48" cy="48" r="44" fill="white"/>
      <g transform="translate(22,18)" stroke="#01708F" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round">
        <path d="M26 6 a16 16 0 0 1 10 30 l-4 4 v6 h-12 v-6 l-4 -4 a16 16 0 0 1 10 -30 z"/>
        <line x1="18" y1="52" x2="34" y2="52"/>
        <line x1="20" y1="58" x2="32" y2="58"/>
      </g>
    </svg>
    <div class="sec-word">HOW</div>
  </div>
  <div class="sec-card">
    <div class="sec-visual">
      {% if how_img_b64 %}
      <img src="data:image/png;base64,{{ how_img_b64 }}" alt="HOW illustration">
      {% else %}
      <div class="sec-visual-fallback">{{ domain_emoji }}</div>
      {% endif %}
    </div>
    <div class="sec-text">
      <div class="sec-headline">{{ how_headline }}</div>
      <div class="sec-detail">{{ how_detail_html | safe }}</div>
    </div>
  </div>
</div>

<!-- ── IMPACT SECTION ───────────────────────────────────────────────── -->
<div class="section section-impact">
  <div class="sec-label">
    <svg class="sec-icon" viewBox="0 0 96 96">
      <circle cx="48" cy="48" r="44" fill="white"/>
      <g transform="translate(16,22)" stroke="#4B3EAC" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round">
        <line x1="4"  y1="50" x2="60" y2="50"/>
        <rect x="8"  y="36" width="10" height="14"/>
        <rect x="26" y="22" width="10" height="28"/>
        <rect x="44" y="10" width="10" height="40"/>
        <polyline points="13,28 31,14 49,22 58,8" stroke="#57812C" stroke-width="2.5"/>
        <polyline points="54,8 58,8 58,12"/>
      </g>
    </svg>
    <div class="sec-word">IMPACT</div>
  </div>
  <div class="sec-card">
    <div class="sec-visual">
      {% if impact_img_b64 %}
      <img src="data:image/png;base64,{{ impact_img_b64 }}" alt="IMPACT illustration">
      {% else %}
      <div class="sec-visual-fallback">{{ domain_emoji }}</div>
      {% endif %}
    </div>
    <div class="sec-text">
      <div class="sec-headline">{{ impact_headline }}</div>
      <div class="sec-detail">{{ impact_detail_html | safe }}</div>
    </div>
  </div>
</div>

<!-- ── CONTACT BAR ─────────────────────────────────────────────────── -->
<div class="contact-bar">
  <svg class="contact-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
    <path d="M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z"/>
    <polyline points="22,6 12,13 2,6"/>
  </svg>
  <div class="contact-text">
    <div class="contact-label">Email</div>
    <div class="contact-email">{{ pi_email or "Contact via PRISM portal" }}</div>
  </div>
</div>

<!-- ── FOOTER (QR code + hex pattern bg) ──────────────────────────── -->
<div class="footer">
  <!-- Hex pattern background, only on the right ~30% -->
  <div class="hex-bg" style="left: 750px;">
    <svg xmlns="http://www.w3.org/2000/svg" preserveAspectRatio="xMidYMid slice">
      <defs>
        <pattern id="hexFooter" x="0" y="0" width="56" height="48" patternUnits="userSpaceOnUse">
          <polygon points="28,2 52,16 52,40 28,54 4,40 4,16" fill="none" stroke="#3B82F6" stroke-width="1.4"/>
        </pattern>
      </defs>
      <rect width="100%" height="100%" fill="url(#hexFooter)"/>
    </svg>
  </div>

  {% if qr_b64 %}
  <div class="footer-qr">
    <img src="data:image/png;base64,{{ qr_b64 }}" alt="PRISM portal QR code">
  </div>
  {% endif %}
  <div class="footer-text">
    <svg class="footer-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
      <circle cx="12" cy="12" r="10"/>
      <line x1="2" y1="12" x2="22" y2="12"/>
      <path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>
    </svg>
    <div class="footer-line1">For more ANRF funded projects,</div>
    <div class="footer-line2">visit ANRF PRISM portal:</div>
    <div class="footer-url">https://prism.serbonline.in/</div>
  </div>
</div>

</body>
</html>
```

---

## 12. Playwright Frame Renderer

### 12.1 `compositor.py`

```python
"""Renders the Jinja2 HTML infographic template to a PNG using Playwright."""
from __future__ import annotations
import asyncio, base64, logging, pathlib, re, tempfile
from jinja2 import Environment, FileSystemLoader
from playwright.async_api import async_playwright

log = logging.getLogger("compositor")

TEMPLATE_DIR = pathlib.Path(__file__).parent.parent / "templates"
ASSET_DIR    = pathlib.Path(__file__).parent.parent / "assets"
FONT_DIR     = ASSET_DIR / "fonts"
LOGO_PATH    = ASSET_DIR / "anrf-logo.png"


def _load_logo_b64() -> str:
    if LOGO_PATH.exists():
        return base64.b64encode(LOGO_PATH.read_bytes()).decode()
    return ""


def _img_to_b64(png_bytes: bytes | None) -> str:
    if not png_bytes:
        return ""
    return base64.b64encode(png_bytes).decode()


def _title_size(title: str) -> int:
    n = len(title)
    if n < 60:  return 38
    if n < 90:  return 32
    if n < 130: return 26
    return 22


def _domain_emoji(sub_area: str) -> str:
    DOMAIN_EMOJI = {
        "computer": "💻", "data": "📊", "software": "🖥️",
        "biological": "🧬", "biomedical": "🩺", "health": "🏥",
        "chemistry": "⚗️", "chemical": "🧪", "organic": "🧪",
        "physics": "⚛️", "material": "🔬", "condensed": "🔬",
        "mechanical": "⚙️", "manufacturing": "🏭", "robotics": "🤖",
        "earth": "🌍", "climate": "🌡️", "atmospheric": "🌤️",
        "plant": "🌿", "animal": "🦁",
        "power": "⚡", "electric": "🔋",
        "communication": "📡", "signal": "📡",
    }
    sub = sub_area.lower()
    for kw, emoji in DOMAIN_EMOJI.items():
        if kw in sub:
            return emoji
    return "🔬"


def _highlight_html(text: str, keywords: list[str], css_class: str) -> str:
    """Wrap keyword occurrences in text with a <span> for colour highlighting."""
    for kw in sorted(keywords, key=len, reverse=True):
        if kw and kw.lower() in text.lower():
            pattern = re.compile(re.escape(kw), re.IGNORECASE)
            text = pattern.sub(
                f'<span class="{css_class}">{kw}</span>', text, count=1
            )
    return text


async def render_infographic(
    title: str,
    pi_name: str,
    pi_email: str,
    pi_department: str,
    institute: str,
    sub_area: str,
    script: dict,
    why_img: bytes | None,
    how_img: bytes | None,
    impact_img: bytes | None,
    output_path: pathlib.Path,
) -> pathlib.Path:
    """
    Renders the infographic to a 1080×1920 PNG at output_path.
    Returns output_path.
    """
    env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)))
    template = env.get_template("infographic.html")

    html_content = template.render(
        font_dir=str(FONT_DIR.as_uri()),  # file:/// URI so Playwright can load fonts
        logo_b64=_load_logo_b64(),
        title=title,
        title_size=_title_size(title),
        pi_name=pi_name,
        pi_email=pi_email or "",
        institute=institute,
        department=pi_department or sub_area,
        why_headline=script.get("why_headline", ""),
        why_detail_html=_highlight_html(
            script.get("why_detail", ""),
            script.get("why_highlight_words", []),
            "why-hl",
        ),
        how_headline=script.get("how_headline", ""),
        how_detail_html=_highlight_html(
            script.get("how_detail", ""),
            script.get("how_highlight_words", []),
            "how-hl",
        ),
        impact_headline=script.get("impact_headline", ""),
        impact_detail_html=_highlight_html(
            script.get("impact_detail", ""),
            script.get("impact_highlight_words", []),
            "impact-hl",
        ),
        why_img_b64=_img_to_b64(why_img),
        how_img_b64=_img_to_b64(how_img),
        impact_img_b64=_img_to_b64(impact_img),
        domain_emoji=_domain_emoji(sub_area),
    )

    # Write HTML to a temp file so Playwright can use file:// (needed for local fonts)
    with tempfile.NamedTemporaryFile(suffix=".html", delete=False, mode="w", encoding="utf-8") as f:
        f.write(html_content)
        tmp_html = pathlib.Path(f.name)

    try:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-setuid-sandbox", "--font-render-hinting=none"],
            )
            page = await browser.new_page(viewport={"width": 1080, "height": 1920})
            await page.goto(tmp_html.as_uri())
            # Wait for fonts and any CSS animations to settle
            await asyncio.sleep(0.8)
            await page.screenshot(path=str(output_path), full_page=False, type="png")
            await browser.close()
    finally:
        tmp_html.unlink(missing_ok=True)

    log.info("Infographic rendered → %s (%d bytes)", output_path, output_path.stat().st_size)
    return output_path
```

---

## 13. FFmpeg Video Composer

### 13.1 `video_composer.py`

```python
"""Assembles the final MP4 from a static infographic PNG + WAV narration."""
from __future__ import annotations
import asyncio, logging, pathlib, subprocess

log = logging.getLogger("video-composer")


async def compose_video(
    png_path: pathlib.Path,
    wav_path: pathlib.Path,
    output_path: pathlib.Path,
) -> pathlib.Path:
    """
    Creates a portrait 1080×1920 MP4 from a static PNG + audio narration.

    NOTE: the two reference video samples in the repo (output_progressive_*.mp4)
    are at 640×960 — half this resolution. The samples were downscaled for
    easy sharing; the agent's render should target 1080×1920 to match the
    spec and produce a sharper output for modern displays.

    Strategy (POC baseline):
      - The infographic PNG is looped as a static video background.
      - The WAV narration is the audio track.
      - Video duration = audio duration (no silent padding).
      - Output: H.264 + AAC, CRF 23, yuv420p for broad compatibility.

    Returns output_path on success. Raises subprocess.CalledProcessError on failure.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Step 1: Get audio duration
    probe_cmd = [
        "ffprobe", "-v", "quiet",
        "-show_entries", "format=duration",
        "-of", "csv=p=0",
        str(wav_path),
    ]
    result = subprocess.run(probe_cmd, capture_output=True, text=True, check=True)
    duration_s = float(result.stdout.strip())
    log.info("Audio duration: %.2fs", duration_s)

    # Step 2: Compose video
    # -loop 1: loop the PNG as a video stream
    # -t {duration}: cut to audio length
    # scale filter: ensure dimensions are divisible by 2 (H.264 requirement)
    cmd = [
        "ffmpeg", "-y",
        "-loop", "1",
        "-i", str(png_path),
        "-i", str(wav_path),
        "-filter_complex",
        f"[0:v]scale=1080:1920:force_original_aspect_ratio=disable,"
        f"setsar=1[vout]",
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
    log.info("Video composed → %s (%.1f MB, %.1fs)", output_path, size_mb, duration_s)
    return output_path
```

### 13.2 Enhanced Version (Section Highlight Animation)

For a more polished output, generate **4 PNG variants** with CSS class toggling via Playwright, then use FFmpeg `xfade` to crossfade between them timed to the narration segments. This is implemented as an optional `animate=True` parameter in the pipeline and is described in Appendix A (not required for initial POC).

---

## 14. FastAPI Backend

### 14.1 `config.py`

```python
from pydantic_settings import BaseSettings
import pathlib

class Settings(BaseSettings):
    gemini_api_key: str = ""
    google_api_key: str = ""
    sarvam_api_key: str = ""
    db_path: str = str(pathlib.Path(__file__).parent.parent / "anrf_poc.db")
    videos_dir: str = str(pathlib.Path(__file__).parent.parent / "videos")
    tmp_dir: str = str(pathlib.Path(__file__).parent.parent / "tmp")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"

settings = Settings()
```

Add `pydantic-settings>=2.0` to `requirements.txt`.

### 14.2 `models.py`

```python
from pydantic import BaseModel
from typing import Optional

class ProjectSummary(BaseModel):
    id: str
    file_num: str
    title: str
    pi_name: str
    institute: str
    state: str
    sub_area: str
    total_cost: int
    sanction_date: Optional[str]
    has_details: bool      # rationale scraped?
    has_script: bool       # script generated?
    video_status: str      # none/processing/done/failed

class ProjectDetail(ProjectSummary):
    pi_email: Optional[str]
    pi_designation: Optional[str]
    pi_department: Optional[str]
    institute_addr: Optional[str]
    rationale: Optional[str]
    why_headline: Optional[str]
    why_detail: Optional[str]
    how_headline: Optional[str]
    how_detail: Optional[str]
    impact_headline: Optional[str]
    impact_detail: Optional[str]
    narration: Optional[str]
    video_path: Optional[str]

class ScriptPayload(BaseModel):
    why_headline: str
    why_detail: str
    why_highlight_words: list[str] = []
    how_headline: str
    how_detail: str
    how_highlight_words: list[str] = []
    impact_headline: str
    impact_detail: str
    impact_highlight_words: list[str] = []
    narration: str

class ProjectsListResponse(BaseModel):
    total: int
    projects: list[ProjectSummary]
```

### 14.3 `main.py` — All Routes

```python
import asyncio, json, logging, pathlib
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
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


# ── List all projects ──────────────────────────────────────────────────────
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
            clauses.append("(LOWER(title) LIKE ? OR LOWER(pi_name) LIKE ? OR LOWER(institute) LIKE ?)")
            like = f"%{search.lower()}%"
            params += [like, like, like]
        if sub_area:
            clauses.append("LOWER(sub_area) LIKE ?")
            params.append(f"%{sub_area.lower()}%")
        if state:
            clauses.append("LOWER(state) = ?")
            params.append(state.lower())

        where = " AND ".join(clauses)
        total = conn.execute(f"SELECT COUNT(*) FROM projects WHERE {where}", params).fetchone()[0]
        rows = conn.execute(
            f"""SELECT id, file_num, title, pi_name, institute, state, sub_area,
                       total_cost, sanction_date, video_status,
                       (rationale IS NOT NULL AND rationale != '') as has_details,
                       (script_narration IS NOT NULL) as has_script
                FROM projects WHERE {where}
                ORDER BY sanction_date DESC
                LIMIT ? OFFSET ?""",
            params + [limit, offset],
        ).fetchall()

    return {
        "total": total,
        "projects": [dict(r) for r in rows],
    }


# ── Get single project detail ──────────────────────────────────────────────
@app.get("/api/projects/{project_id}", response_model=ProjectDetail)
def get_project(project_id: str):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Project not found")
    d = dict(row)
    d["has_details"] = bool(d.get("rationale"))
    d["has_script"] = d.get("script_narration") is not None
    d["why_headline"]     = d.pop("script_why_headline", None)
    d["why_detail"]       = d.pop("script_why_detail", None)
    d["how_headline"]     = d.pop("script_how_headline", None)
    d["how_detail"]       = d.pop("script_how_detail", None)
    d["impact_headline"]  = d.pop("script_impact_headline", None)
    d["impact_detail"]    = d.pop("script_impact_detail", None)
    d["narration"]        = d.pop("script_narration", None)
    return d


# ── Fetch project details from PRISM ──────────────────────────────────────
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


# ── Generate script (Gemini) ───────────────────────────────────────────────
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
    )

    # Persist script
    with get_conn() as conn:
        conn.execute("""
            UPDATE projects SET
                script_why_headline   = ?,
                script_why_detail     = ?,
                script_how_headline   = ?,
                script_how_detail     = ?,
                script_impact_headline = ?,
                script_impact_detail  = ?,
                script_narration      = ?,
                script_generated_at   = datetime('now')
            WHERE id = ?
        """, (
            result.get("why_headline"), result.get("why_detail"),
            result.get("how_headline"), result.get("how_detail"),
            result.get("impact_headline"), result.get("impact_detail"),
            result.get("narration"),
            project_id,
        ))

    # Store full result (including highlight_words) in JSON column or pass to caller
    # For the POC, return it so the frontend can display immediately
    return result


# ── Save edited script ─────────────────────────────────────────────────────
@app.put("/api/projects/{project_id}/script")
def save_script(project_id: str, payload: ScriptPayload):
    with get_conn() as conn:
        conn.execute("""
            UPDATE projects SET
                script_why_headline   = ?,
                script_why_detail     = ?,
                script_how_headline   = ?,
                script_how_detail     = ?,
                script_impact_headline = ?,
                script_impact_detail  = ?,
                script_narration      = ?,
                script_generated_at   = datetime('now')
            WHERE id = ?
        """, (
            payload.why_headline, payload.why_detail,
            payload.how_headline, payload.how_detail,
            payload.impact_headline, payload.impact_detail,
            payload.narration, project_id,
        ))
    return {"ok": True}


# ── Trigger video pipeline ─────────────────────────────────────────────────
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


# ── SSE progress stream ─────────────────────────────────────────────────────
@app.get("/api/projects/{project_id}/status")
async def project_status(project_id: str):
    async def event_generator():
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


# ── Serve video file ────────────────────────────────────────────────────────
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
```

---

## 15. SSE Progress Events

### 15.1 `pipeline.py` — Orchestrator

```python
"""Full video generation pipeline with SSE event bus."""
from __future__ import annotations
import asyncio, logging, pathlib
from typing import Any

from app.config import settings
from app.database import get_conn
from app.image_gen import generate_section_image
from app.tts import synthesize
from app.compositor import render_infographic
from app.video_composer import compose_video

log = logging.getLogger("pipeline")

# SSE_BUS: project_id → list of asyncio.Queue instances (one per SSE connection)
SSE_BUS: dict[str, list[asyncio.Queue]] = {}

PIPELINE_STEPS = [
    "generate_images",
    "render_template",
    "synthesize_audio",
    "compose_video",
]


async def _emit(project_id: str, step: str, status: str, message: str = ""):
    """Push an SSE event to all listeners for this project."""
    event: dict[str, Any] = {"step": step, "status": status, "message": message}
    for q in SSE_BUS.get(project_id, []):
        await q.put(event)
    # Also persist to DB for clients that reconnect
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO pipeline_events (project_id, step, status, message) VALUES (?,?,?,?)",
            (project_id, step, status, message),
        )


async def run_pipeline(project_id: str):
    """
    Full pipeline:
      1. generate_images  (Gemini, 3 calls)
      2. render_template  (Playwright → PNG)
      3. synthesize_audio (Sarvam TTS → WAV)
      4. compose_video    (FFmpeg → MP4)
    """
    try:
        with get_conn() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not row:
            raise ValueError(f"Project {project_id} not found")
        p = dict(row)

        tmp = pathlib.Path(settings.tmp_dir)
        api_key = __import__("os").environ.get("GEMINI_API_KEY") or \
                  __import__("os").environ.get("GOOGLE_API_KEY")

        # ── Step 1: Generate section images ─────────────────────────────
        await _emit(project_id, "generate_images", "started",
                    "Generating WHY / HOW / IMPACT illustrations with Gemini…")

        # image_gen now takes (section, title, detail, sub_area) and returns
        # (bytes_or_None, telemetry_dict). The detail is the section's
        # *detail text (not the title prepended); the prompt is built internally.
        why_img, why_tel = generate_section_image(
            "why",
            p["title"],
            p.get("script_why_detail", ""),
            p.get("sub_area", ""),
            api_key=api_key,
        )
        await _emit(project_id, "generate_images", "progress",
                    f"WHY illustration done (palette={why_tel.get('palette_primary')})")

        how_img, how_tel = generate_section_image(
            "how",
            p["title"],
            p.get("script_how_detail", ""),
            p.get("sub_area", ""),
            api_key=api_key,
        )
        await _emit(project_id, "generate_images", "progress",
                    f"HOW illustration done (palette={how_tel.get('palette_primary')})")

        impact_img, imp_tel = generate_section_image(
            "impact",
            p["title"],
            p.get("script_impact_detail", ""),
            p.get("sub_area", ""),
            api_key=api_key,
        )
        await _emit(project_id, "generate_images", "done", "All illustrations generated")

        # ── Step 2: Render infographic PNG ──────────────────────────────
        await _emit(project_id, "render_template", "started",
                    "Rendering infographic template…")

        png_path = tmp / f"{project_id}_infographic.png"

        # Load highlight-word JSON arrays from the DB columns (persisted by
        # §8.3 and §14 generate-script/save-script). Fall back to [] if the
        # project was generated before the persistence fix.
        import json as _json
        def _load_highlights(raw):
            if not raw:
                return []
            try:
                v = _json.loads(raw)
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
            why_img=why_img,
            how_img=how_img,
            impact_img=impact_img,
            output_path=png_path,
        )
        await _emit(project_id, "render_template", "done", "Infographic rendered")

        # ── Step 3: Synthesize audio ─────────────────────────────────────
        await _emit(project_id, "synthesize_audio", "started",
                    "Synthesising narration with Sarvam TTS…")

        narration = p.get("script_narration", "")
        sarvam_key = __import__("os").environ.get("SARVAM_API_KEY")
        wav_bytes = await synthesize(narration, api_key=sarvam_key)
        wav_path = tmp / f"{project_id}_narration.wav"
        wav_path.write_bytes(wav_bytes)
        await _emit(project_id, "synthesize_audio", "done", "Audio synthesis complete")

        # ── Step 4: Compose video ────────────────────────────────────────
        await _emit(project_id, "compose_video", "started",
                    "Composing final video with FFmpeg…")

        videos_dir = pathlib.Path(settings.videos_dir)
        videos_dir.mkdir(parents=True, exist_ok=True)
        mp4_path = videos_dir / f"{project_id}.mp4"

        await compose_video(png_path, wav_path, mp4_path)

        # Cleanup temp files
        png_path.unlink(missing_ok=True)
        wav_path.unlink(missing_ok=True)

        # Persist result
        with get_conn() as conn:
            conn.execute(
                """UPDATE projects SET
                       video_status='done', video_path=?, video_generated_at=datetime('now')
                   WHERE id=?""",
                (str(mp4_path), project_id),
            )

        await _emit(project_id, "done", "done", "Video ready!")
        log.info("Pipeline complete for %s → %s", project_id, mp4_path)

    except Exception as exc:
        log.exception("Pipeline failed for %s: %s", project_id, exc)
        with get_conn() as conn:
            conn.execute(
                "UPDATE projects SET video_status='failed', video_error=? WHERE id=?",
                (str(exc), project_id),
            )
        await _emit(project_id, "error", "failed", str(exc))
```

### 15.2 SSE Event Shape

The frontend listens to `GET /api/projects/{id}/status` as an EventSource. Each event is a JSON object:

```json
{ "step": "generate_images", "status": "started", "message": "Generating WHY/HOW/IMPACT…" }
{ "step": "generate_images", "status": "progress", "message": "WHY illustration done" }
{ "step": "generate_images", "status": "done",     "message": "All illustrations generated" }
{ "step": "render_template", "status": "started",  "message": "Rendering infographic…" }
{ "step": "render_template", "status": "done",     "message": "Infographic rendered" }
{ "step": "synthesize_audio","status": "started",  "message": "Synthesising narration…" }
{ "step": "synthesize_audio","status": "done",     "message": "Audio synthesis complete" }
{ "step": "compose_video",   "status": "started",  "message": "Composing video…" }
{ "step": "done",            "status": "done",     "message": "Video ready!" }
```

---

## 16. React Frontend

### 16.1 UX Flow

```
┌─────────────────────────────────────────────────────────────────┐
│  ANRF ARG · Research to Reel            [Search] [Domain ▼]     │
│  485 projects · X videos generated                              │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐          │
│  │ [IBS]        │  │ [CSE]        │  │ [BHS]        │          │
│  │ Project title│  │ Project title│  │ Project title│          │
│  │ truncated... │  │ truncated... │  │ truncated... │          │
│  │              │  │              │  │              │          │
│  │ 👤 PI Name   │  │ 👤 PI Name   │  │ 👤 PI Name   │          │
│  │ 🏛 Institute │  │ 🏛 Institute │  │ 🏛 Institute │          │
│  │ ₹85.86L      │  │ ₹99.72L      │  │ ₹XX.XXL      │          │
│  │              │  │              │  │              │          │
│  │ [Generate →] │  │ [✓ Done ▶]   │  │ [Generate →] │          │
│  └──────────────┘  └──────────────┘  └──────────────┘          │
│                             ...                                 │
└─────────────────────────────────────────────────────────────────┘

When "Generate →" clicked, slide-over panel appears from the right:

┌─────────────────────────────────────────────────────────────────┐
│              ╔══════════════════════════════════╗               │
│              ║  Project Title (truncated)    ✕  ║               │
│              ╠══════════════════════════════════╣               │
│              ║  [Overview] [Script] [Video]      ║               │
│              ╠══════════════════════════════════╣               │
│              ║                                  ║               │
│  [Overview]  ║  PI: Dr. Name                    ║               │
│              ║  Designation, Department         ║               │
│              ║  Institute                        ║               │
│              ║  File #: ANRF/ARG/2025/000074    ║               │
│              ║  Funding: ₹85.86L                ║               │
│              ║  ─────────────────────────       ║               │
│              ║  Rationale of Research:           ║               │
│              ║  (scrollable text, or button     ║               │
│              ║   "Fetch Details" if not loaded) ║               │
│              ║                                  ║               │
│              ║  [Fetch Full Details ↓]          ║               │
│              ╚══════════════════════════════════╝               │
└─────────────────────────────────────────────────────────────────┘

[Script] tab:
  After fetch, shows "Generate Script with AI ✨" button.
  After generation: three accordion sections:

  ▼ WHY
    Headline: [editable single-line input]
    Detail:   [editable textarea, 3 rows]

  ▼ HOW
    Headline: [editable]
    Detail:   [editable textarea]

  ▼ IMPACT
    Headline: [editable]
    Detail:   [editable textarea]

  Narration (for TTS):
    [editable textarea, 8 rows]
    Word count: 147/150 words (~61 seconds)

  [Save Changes] [Generate Video →]

[Video] tab:
  Pipeline steps:
    ○ → ✓  Generate Images
    ○ → ✓  Render Template
    ○ → ✓  Synthesise Audio
    ○ → ✓  Compose Video

  Each step shows a spinner when active, checkmark when done,
  and the message text from SSE events.

  When done:
    [embedded video player - 300px height, aspect 9:16]
    [⬇ Download MP4] [↺ Regenerate]
```

### 16.2 Component Specs

#### `App.jsx`

```jsx
import { useState, useEffect } from "react";
import Header from "./components/Header";
import FilterBar from "./components/FilterBar";
import ProjectGrid from "./components/ProjectGrid";
import ProjectSidePanel from "./components/ProjectSidePanel";
import { fetchProjects } from "./api/client";

export default function App() {
  const [projects, setProjects]   = useState([]);
  const [total, setTotal]         = useState(0);
  const [loading, setLoading]     = useState(true);
  const [search, setSearch]       = useState("");
  const [subArea, setSubArea]     = useState("");
  const [offset, setOffset]       = useState(0);
  const [selected, setSelected]   = useState(null); // project id
  const LIMIT = 30;

  useEffect(() => {
    setLoading(true);
    fetchProjects({ search, subArea, offset, limit: LIMIT })
      .then(d => { setProjects(d.projects); setTotal(d.total); })
      .finally(() => setLoading(false));
  }, [search, subArea, offset]);

  return (
    <div className="min-h-screen bg-gray-50">
      <Header />
      <div className="max-w-screen-xl mx-auto px-4 py-6">
        <FilterBar
          search={search} onSearch={setSearch}
          subArea={subArea} onSubArea={setSubArea}
        />
        <p className="text-sm text-gray-500 mb-4">{total} projects</p>
        <ProjectGrid
          projects={projects}
          loading={loading}
          onSelect={setSelected}
        />
        {/* Pagination */}
        <div className="flex justify-center gap-4 mt-8">
          <button disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - LIMIT))}
            className="px-4 py-2 rounded-lg bg-white border disabled:opacity-40"
          >← Prev</button>
          <span className="py-2 text-gray-600">
            {Math.floor(offset/LIMIT)+1} / {Math.ceil(total/LIMIT)}
          </span>
          <button disabled={offset + LIMIT >= total}
            onClick={() => setOffset(offset + LIMIT)}
            className="px-4 py-2 rounded-lg bg-white border disabled:opacity-40"
          >Next →</button>
        </div>
      </div>
      {selected && (
        <ProjectSidePanel
          projectId={selected}
          onClose={() => setSelected(null)}
        />
      )}
    </div>
  );
}
```

#### `ProjectCard.jsx`

```jsx
// Color mapping for domain borders (left border color)
const DOMAIN_COLORS = {
  "computer": "#1E40AF",
  "biological": "#059669",
  "biomedical": "#0284C7",
  "health": "#0284C7",
  "mechanical": "#7C3AED",
  "chemistry": "#7C2D12",
  "chemical": "#7C2D12",
  "physics": "#B45309",
  "earth": "#065F46",
  "power": "#D97706",
  "communication": "#0369A1",
  "material": "#4338CA",
};

function getDomainColor(subArea) {
  const lower = subArea.toLowerCase();
  for (const [key, color] of Object.entries(DOMAIN_COLORS)) {
    if (lower.includes(key)) return color;
  }
  return "#6B7280";
}

function formatRupees(amount) {
  if (!amount) return "—";
  const n = Number(amount);
  if (n >= 10000000) return `₹${(n/10000000).toFixed(2)} Cr`;
  if (n >= 100000)   return `₹${(n/100000).toFixed(2)} L`;
  return `₹${n.toLocaleString("en-IN")}`;
}

export default function ProjectCard({ project, onSelect }) {
  const borderColor = getDomainColor(project.sub_area || "");

  return (
    <div
      className="bg-white rounded-xl shadow-sm border border-gray-100 p-5 flex flex-col gap-3
                 hover:shadow-md transition-shadow cursor-pointer"
      style={{ borderLeft: `4px solid ${borderColor}` }}
      onClick={() => onSelect(project.id)}
    >
      {/* Domain badge */}
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold px-2 py-1 rounded-full bg-gray-100 text-gray-600 truncate max-w-[70%]">
          {project.sub_area}
        </span>
        {project.video_status === "done" && (
          <span className="text-xs font-semibold px-2 py-1 rounded-full bg-green-100 text-green-700">
            ✓ Video
          </span>
        )}
        {project.video_status === "processing" && (
          <span className="text-xs font-semibold px-2 py-1 rounded-full bg-yellow-100 text-yellow-700 animate-pulse">
            ⏳ Generating
          </span>
        )}
      </div>

      {/* Title */}
      <h3 className="font-bold text-gray-900 text-sm leading-snug line-clamp-3">
        {project.title}
      </h3>

      {/* PI + Institute */}
      <div className="flex flex-col gap-1 text-xs text-gray-500">
        <span>👤 {project.pi_name}</span>
        <span className="truncate">🏛 {project.institute}</span>
        <span>💰 {formatRupees(project.total_cost)}
              {project.sanction_date && ` · ${project.sanction_date}`}</span>
      </div>

      {/* CTA */}
      <button
        className="mt-auto w-full py-2 rounded-lg text-sm font-semibold text-white
                   transition-colors"
        style={{ backgroundColor: borderColor }}
        onClick={e => { e.stopPropagation(); onSelect(project.id); }}
      >
        {project.video_status === "done" ? "▶ Watch Video" : "Generate Video →"}
      </button>
    </div>
  );
}
```

#### `ProjectSidePanel.jsx`

```jsx
import { useState, useEffect } from "react";
import { X } from "lucide-react";
import OverviewTab from "./tabs/OverviewTab";
import ScriptTab   from "./tabs/ScriptTab";
import VideoTab    from "./tabs/VideoTab";
import { getProject } from "../api/client";

const TABS = ["Overview", "Script", "Video"];

export default function ProjectSidePanel({ projectId, onClose }) {
  const [tab, setTab]       = useState("Overview");
  const [project, setProject] = useState(null);

  const refresh = () =>
    getProject(projectId).then(setProject);

  useEffect(() => { refresh(); }, [projectId]);

  if (!project) return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div className="w-full max-w-xl h-full bg-white shadow-2xl flex items-center justify-center">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-blue-600" />
      </div>
    </div>
  );

  return (
    <div className="fixed inset-0 z-50 flex">
      {/* Backdrop */}
      <div className="flex-1 bg-black/40" onClick={onClose} />

      {/* Panel */}
      <div className="w-full max-w-xl h-full bg-white shadow-2xl flex flex-col overflow-hidden">
        {/* Header */}
        <div className="px-6 py-4 border-b flex items-start gap-3">
          <div className="flex-1">
            <p className="text-xs text-gray-400 mb-1">{project.file_num}</p>
            <h2 className="font-bold text-gray-900 text-sm leading-snug line-clamp-2">
              {project.title}
            </h2>
          </div>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-700 mt-1">
            <X size={20} />
          </button>
        </div>

        {/* Tabs */}
        <div className="flex border-b px-6">
          {TABS.map(t => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className={`px-4 py-3 text-sm font-semibold border-b-2 transition-colors
                ${tab === t
                  ? "border-blue-600 text-blue-700"
                  : "border-transparent text-gray-500 hover:text-gray-700"}`}
            >
              {t}
            </button>
          ))}
        </div>

        {/* Tab content — scrollable */}
        <div className="flex-1 overflow-y-auto">
          {tab === "Overview" && (
            <OverviewTab project={project} onRefresh={refresh} onSwitchTab={setTab} />
          )}
          {tab === "Script" && (
            <ScriptTab project={project} onRefresh={refresh} onSwitchTab={setTab} />
          )}
          {tab === "Video" && (
            <VideoTab project={project} onRefresh={refresh} />
          )}
        </div>
      </div>
    </div>
  );
}
```

#### `tabs/OverviewTab.jsx`

```jsx
import { useState } from "react";
import { fetchDetails } from "../../api/client";

export default function OverviewTab({ project, onRefresh, onSwitchTab }) {
  const [loading, setLoading] = useState(false);

  const handleFetch = async () => {
    setLoading(true);
    try {
      await fetchDetails(project.id);
      await onRefresh();
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="p-6 flex flex-col gap-5">
      {/* PI Details */}
      <div>
        <h3 className="text-xs font-bold text-gray-400 uppercase mb-3">PI Details</h3>
        <div className="grid grid-cols-2 gap-2 text-sm">
          <Field label="Name"        value={project.pi_name} />
          <Field label="Designation" value={project.pi_designation} />
          <Field label="Department"  value={project.pi_department} />
          <Field label="Email"       value={project.pi_email} mono />
        </div>
      </div>

      {/* Institute */}
      <div>
        <h3 className="text-xs font-bold text-gray-400 uppercase mb-3">Institute</h3>
        <p className="text-sm font-semibold text-gray-800">{project.institute}</p>
        {project.institute_addr && (
          <p className="text-xs text-gray-500 mt-1">{project.institute_addr}</p>
        )}
      </div>

      {/* Funding */}
      <div>
        <h3 className="text-xs font-bold text-gray-400 uppercase mb-3">Grant Details</h3>
        <div className="grid grid-cols-2 gap-2 text-sm">
          <Field label="File #"       value={project.file_num} />
          <Field label="Sanction Date" value={project.sanction_date} />
          <Field label="Total Cost"   value={formatRupees(project.total_cost)} />
          <Field label="Domain"       value={project.sub_area} />
        </div>
      </div>

      {/* Rationale */}
      {project.rationale ? (
        <div>
          <h3 className="text-xs font-bold text-gray-400 uppercase mb-3">Project Summary</h3>
          <p className="text-sm text-gray-700 leading-relaxed whitespace-pre-wrap">
            {project.rationale}
          </p>
          <button
            onClick={() => onSwitchTab("Script")}
            className="mt-4 w-full py-2.5 rounded-lg bg-blue-600 text-white text-sm font-semibold hover:bg-blue-700"
          >
            {project.has_script ? "Edit Script →" : "Generate Script →"}
          </button>
        </div>
      ) : (
        <div>
          <p className="text-sm text-gray-500 mb-3">
            Project details haven't been loaded from the PRISM portal yet.
          </p>
          <button
            onClick={handleFetch}
            disabled={loading}
            className="w-full py-2.5 rounded-lg border-2 border-blue-600 text-blue-700 text-sm
                       font-semibold hover:bg-blue-50 disabled:opacity-60"
          >
            {loading ? "Fetching…" : "Fetch Full Details from PRISM ↓"}
          </button>
        </div>
      )}
    </div>
  );
}

function Field({ label, value, mono }) {
  return (
    <div>
      <p className="text-xs text-gray-400">{label}</p>
      <p className={`text-sm text-gray-800 font-medium ${mono ? "font-mono" : ""}`}>
        {value || "—"}
      </p>
    </div>
  );
}
```

#### `tabs/ScriptTab.jsx`

```jsx
import { useState } from "react";
import { generateScript, saveScript } from "../../api/client";

export default function ScriptTab({ project, onRefresh, onSwitchTab }) {
  const [loading, setLoading] = useState(false);
  const [saving,  setSaving]  = useState(false);
  const [script,  setScript]  = useState({
    why_headline:     project.why_headline    || "",
    why_detail:       project.why_detail      || "",
    how_headline:     project.how_headline    || "",
    how_detail:       project.how_detail      || "",
    impact_headline:  project.impact_headline || "",
    impact_detail:    project.impact_detail   || "",
    narration:        project.narration       || "",
  });

  const wordCount = script.narration.trim().split(/\s+/).filter(Boolean).length;

  const handleGenerate = async () => {
    setLoading(true);
    try {
      const result = await generateScript(project.id);
      setScript({
        why_headline:    result.why_headline    || "",
        why_detail:      result.why_detail      || "",
        how_headline:    result.how_headline    || "",
        how_detail:      result.how_detail      || "",
        impact_headline: result.impact_headline || "",
        impact_detail:   result.impact_detail   || "",
        narration:       result.narration       || "",
      });
      await onRefresh();
    } finally {
      setLoading(false);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      // Save edits including the highlight-word arrays (round-tripped via JSON
      // columns in SQLite). These are what the compositor uses to wrap
      // keywords in <span class="*-hl"> for visual highlighting.
      await saveScript(project.id, {
        why_headline:          script.why_headline,
        why_detail:            script.why_detail,
        why_highlight_words:   script.why_highlight_words   ?? [],
        how_headline:          script.how_headline,
        how_detail:            script.how_detail,
        how_highlight_words:   script.how_highlight_words   ?? [],
        impact_headline:       script.impact_headline,
        impact_detail:         script.impact_detail,
        impact_highlight_words: script.impact_highlight_words ?? [],
        narration:             script.narration,
      });
      await onRefresh();
    } finally {
      setSaving(false);
    }
  };

  if (!project.has_details) {
    return (
      <div className="p-6 text-center text-sm text-gray-500">
        Please fetch project details first (Overview tab).
      </div>
    );
  }

  return (
    <div className="p-6 flex flex-col gap-5">
      {/* Generate button */}
      <button
        onClick={handleGenerate}
        disabled={loading}
        className="w-full py-2.5 rounded-lg bg-indigo-600 text-white text-sm font-semibold
                   hover:bg-indigo-700 disabled:opacity-60"
      >
        {loading ? "Generating with Gemini…" : "✨ Generate Script with AI"}
      </button>

      {/* WHY */}
      <Section
        label="WHY" color="#1B2F94"
        headline={script.why_headline}
        detail={script.why_detail}
        onChange={(field, val) => setScript(s => ({ ...s, [`why_${field}`]: val }))}
      />

      {/* HOW */}
      <Section
        label="HOW" color="#0C6E62"
        headline={script.how_headline}
        detail={script.how_detail}
        onChange={(field, val) => setScript(s => ({ ...s, [`how_${field}`]: val }))}
      />

      {/* IMPACT */}
      <Section
        label="IMPACT" color="#0D2476"
        headline={script.impact_headline}
        detail={script.impact_detail}
        onChange={(field, val) => setScript(s => ({ ...s, [`impact_${field}`]: val }))}
      />

      {/* Narration */}
      <div>
        <div className="flex items-center justify-between mb-2">
          <label className="text-xs font-bold text-gray-600 uppercase">Narration (TTS Script)</label>
          <span className={`text-xs font-mono ${wordCount > 155 ? "text-red-500" : "text-gray-400"}`}>
            {wordCount} words (~{Math.round(wordCount/2.4)}s)
          </span>
        </div>
        <textarea
          rows={10}
          value={script.narration}
          onChange={e => setScript(s => ({ ...s, narration: e.target.value }))}
          className="w-full rounded-lg border border-gray-200 p-3 text-sm text-gray-700
                     focus:outline-none focus:ring-2 focus:ring-blue-500 resize-y"
          placeholder="The full narration script for the video…"
        />
        <p className="text-xs text-gray-400 mt-1">Target: 140–155 words for a ~60-second video</p>
      </div>

      {/* Save + Generate Video */}
      <div className="flex gap-3">
        <button
          onClick={handleSave}
          disabled={saving}
          className="flex-1 py-2.5 rounded-lg border-2 border-gray-300 text-gray-700 text-sm
                     font-semibold hover:border-gray-400 disabled:opacity-60"
        >
          {saving ? "Saving…" : "Save Changes"}
        </button>
        <button
          onClick={() => { handleSave().then(() => onSwitchTab("Video")); }}
          disabled={!script.narration || saving}
          className="flex-1 py-2.5 rounded-lg bg-blue-600 text-white text-sm font-semibold
                     hover:bg-blue-700 disabled:opacity-60"
        >
          Generate Video →
        </button>
      </div>
    </div>
  );
}

function Section({ label, color, headline, detail, onChange }) {
  const [open, setOpen] = useState(true);
  return (
    <div className="border rounded-lg overflow-hidden">
      <button
        onClick={() => setOpen(o => !o)}
        className="w-full flex items-center gap-3 px-4 py-3 text-left"
        style={{ background: color }}
      >
        <span className="font-black text-white text-lg">{label}</span>
        <span className="text-white/70 ml-auto">{open ? "▲" : "▼"}</span>
      </button>
      {open && (
        <div className="p-4 flex flex-col gap-3 bg-gray-50">
          <div>
            <label className="text-xs text-gray-500 mb-1 block">Headline</label>
            <input
              type="text"
              value={headline}
              onChange={e => onChange("headline", e.target.value)}
              className="w-full rounded border border-gray-200 px-3 py-2 text-sm font-semibold
                         focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
          <div>
            <label className="text-xs text-gray-500 mb-1 block">Detail</label>
            <textarea
              rows={3}
              value={detail}
              onChange={e => onChange("detail", e.target.value)}
              className="w-full rounded border border-gray-200 px-3 py-2 text-sm
                         focus:outline-none focus:ring-2 focus:ring-blue-500 resize-y"
            />
          </div>
        </div>
      )}
    </div>
  );
}
```

#### `tabs/VideoTab.jsx`

```jsx
import { useState, useEffect, useRef } from "react";
import { startVideoGen } from "../../api/client";

const STEPS = [
  { key: "generate_images",  label: "Generate AI Illustrations" },
  { key: "render_template",  label: "Render Infographic Frame" },
  { key: "synthesize_audio", label: "Synthesise Audio (Sarvam TTS)" },
  { key: "compose_video",    label: "Compose Final Video (FFmpeg)" },
];

export default function VideoTab({ project, onRefresh }) {
  const [status, setStatus]   = useState(project.video_status); // none/processing/done/failed
  const [events, setEvents]   = useState([]);  // SSE events
  const [starting, setStarting] = useState(false);
  const esRef = useRef(null);

  const subscribeSSE = () => {
    if (esRef.current) esRef.current.close();
    const es = new EventSource(`/api/projects/${project.id}/status`);
    es.onmessage = e => {
      const data = JSON.parse(e.data);
      if (data.step === "ping") return;
      setEvents(prev => [...prev, data]);
      if (data.step === "done") {
        setStatus("done");
        onRefresh();
        es.close();
      }
      if (data.status === "failed") {
        setStatus("failed");
        es.close();
      }
    };
    esRef.current = es;
  };

  useEffect(() => {
    if (status === "processing") subscribeSSE();
    return () => esRef.current?.close();
  }, []);

  const handleStart = async () => {
    setStarting(true);
    setEvents([]);
    try {
      await startVideoGen(project.id);
      setStatus("processing");
      subscribeSSE();
    } finally {
      setStarting(false);
    }
  };

  const getStepState = (key) => {
    const stepEvents = events.filter(e => e.step === key);
    if (!stepEvents.length) return "pending";
    const last = stepEvents[stepEvents.length - 1];
    if (last.status === "done") return "done";
    if (last.status === "failed") return "failed";
    return "active";
  };

  const lastMsg = events.length > 0 ? events[events.length - 1].message : "";

  return (
    <div className="p-6 flex flex-col gap-6">
      {/* Start button */}
      {status === "none" && (
        <button
          onClick={handleStart}
          disabled={starting || !project.has_script}
          className="w-full py-3 rounded-xl bg-blue-600 text-white font-bold text-sm
                     hover:bg-blue-700 disabled:opacity-60"
        >
          {starting ? "Starting pipeline…" : "🎬 Generate Video"}
        </button>
      )}

      {!project.has_script && status === "none" && (
        <p className="text-xs text-center text-orange-600">
          Please generate a script first (Script tab).
        </p>
      )}

      {/* Pipeline steps */}
      {(status === "processing" || status === "done" || status === "failed") && (
        <div className="flex flex-col gap-3">
          <h3 className="text-xs font-bold text-gray-400 uppercase">Pipeline Progress</h3>
          {STEPS.map(step => {
            const state = getStepState(step.key);
            const msgs = events.filter(e => e.step === step.key);
            return (
              <div key={step.key} className="flex items-start gap-3">
                <div className={`w-6 h-6 rounded-full flex-shrink-0 mt-0.5 flex items-center
                                 justify-center text-xs font-bold
                  ${state === "done"    ? "bg-green-100 text-green-700" :
                    state === "active"  ? "bg-blue-100 text-blue-700 animate-pulse" :
                    state === "failed"  ? "bg-red-100 text-red-700" :
                                         "bg-gray-100 text-gray-400"}`}>
                  {state === "done" ? "✓" : state === "active" ? "…" : state === "failed" ? "✗" : "○"}
                </div>
                <div>
                  <p className={`text-sm font-medium
                    ${state === "done" ? "text-gray-700" : state === "active" ? "text-blue-700" : "text-gray-400"}`}>
                    {step.label}
                  </p>
                  {msgs.length > 0 && (
                    <p className="text-xs text-gray-400 mt-0.5">
                      {msgs[msgs.length-1].message}
                    </p>
                  )}
                </div>
              </div>
            );
          })}
          {status === "processing" && (
            <p className="text-xs text-blue-600 animate-pulse mt-2">{lastMsg}</p>
          )}
        </div>
      )}

      {/* Done: video player + download */}
      {status === "done" && (
        <div className="flex flex-col gap-4">
          <div className="bg-black rounded-xl overflow-hidden" style={{ aspectRatio: "9/16", maxHeight: 360 }}>
            <video
              controls
              className="w-full h-full object-contain"
              src={`/api/videos/${project.id}`}
            />
          </div>
          <a
            href={`/api/videos/${project.id}`}
            download={`anrf-arg-${project.file_num}.mp4`}
            className="w-full py-2.5 rounded-lg bg-green-600 text-white text-sm font-semibold
                       text-center hover:bg-green-700 block"
          >
            ⬇ Download MP4
          </a>
          <button
            onClick={handleStart}
            className="w-full py-2 rounded-lg border border-gray-300 text-gray-600 text-sm
                       font-semibold hover:bg-gray-50"
          >
            ↺ Regenerate
          </button>
        </div>
      )}

      {/* Failed state */}
      {status === "failed" && (
        <div className="bg-red-50 border border-red-200 rounded-lg p-4 text-sm text-red-700">
          <p className="font-bold mb-1">Generation failed</p>
          <p>{project.video_error || "Unknown error. Check backend logs."}</p>
          <button onClick={handleStart} className="mt-3 text-red-600 underline text-xs">
            Try again
          </button>
        </div>
      )}
    </div>
  );
}
```

### 16.3 `api/client.js`

```js
import axios from "axios";

const api = axios.create({ baseURL: "/api" });

export const fetchProjects = (params) =>
  api.get("/projects", { params }).then(r => r.data);

export const getProject = (id) =>
  api.get(`/projects/${id}`).then(r => r.data);

export const fetchDetails = (id) =>
  api.post(`/projects/${id}/fetch-details`).then(r => r.data);

export const generateScript = (id) =>
  api.post(`/projects/${id}/generate-script`).then(r => r.data);

export const saveScript = (id, payload) =>
  api.put(`/projects/${id}/script`, payload).then(r => r.data);

export const startVideoGen = (id) =>
  api.post(`/projects/${id}/generate-video`).then(r => r.data);
```

### 16.4 `vite.config.js`

```js
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
    },
  },
});
```

### 16.5 `tailwind.config.js`

```js
export default {
  content: ["./index.html", "./src/**/*.{jsx,js}"],
  theme: { extend: {} },
  plugins: [],
};
```

### 16.6 `index.css`

```css
@tailwind base;
@tailwind components;
@tailwind utilities;

body { font-family: 'Inter', system-ui, sans-serif; }

.line-clamp-2 { overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
.line-clamp-3 { overflow: hidden; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; }
```

---

## 17. Environment Variables

`backend/.env`:

```dotenv
# Gemini (for script gen + image gen)
GEMINI_API_KEY=your_gemini_api_key_here
# GOOGLE_API_KEY=alternative_if_needed

# Sarvam (for TTS)
SARVAM_API_KEY=your_sarvam_subscription_key_here

# Paths (defaults are fine; override if needed)
# DB_PATH=/home/ubuntu/anrf-arg-poc/backend/anrf_poc.db
# VIDEOS_DIR=/home/ubuntu/anrf-arg-poc/backend/videos
# TMP_DIR=/home/ubuntu/anrf-arg-poc/backend/tmp
```

---

## 18. Deployment

### 18.1 Directory layout on the VM

```
/home/ubuntu/anrf-arg-poc/
├── backend/         (git clone)
├── frontend/        (git clone; npm run build → dist/)
├── logs/
│   └── backend.log
```

### 18.2 Python venv setup

```bash
cd /home/ubuntu/anrf-arg-poc/backend
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
playwright install-deps chromium
```

### 18.3 systemd service — `systemd/anrf-poc-backend.service`

```ini
[Unit]
Description=ANRF ARG Video POC Backend
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/home/ubuntu/anrf-arg-poc/backend
Environment="PATH=/home/ubuntu/anrf-arg-poc/backend/.venv/bin"
ExecStart=/home/ubuntu/anrf-arg-poc/backend/.venv/bin/uvicorn app.main:app \
    --host 127.0.0.1 \
    --port 8000 \
    --workers 1 \
    --log-level info
Restart=on-failure
RestartSec=5s
StandardOutput=append:/home/ubuntu/anrf-arg-poc/logs/backend.log
StandardError=append:/home/ubuntu/anrf-arg-poc/logs/backend.log

[Install]
WantedBy=multi-user.target
```

```bash
sudo cp systemd/anrf-poc-backend.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable anrf-poc-backend
sudo systemctl start anrf-poc-backend
sudo systemctl status anrf-poc-backend
```

**Note:** Use `workers 1` — the video pipeline uses asyncio tasks and the SSE bus is in-process memory. Multiple workers would split the SSE bus.

### 18.4 Frontend build

```bash
cd /home/ubuntu/anrf-arg-poc/frontend
npm install
npm run build
# dist/ is now ready to be served by Nginx
```

For re-deploys:
```bash
cd /home/ubuntu/anrf-arg-poc
git pull
cd frontend && npm run build
# No restart needed (Nginx serves static files)
cd ../backend && sudo systemctl restart anrf-poc-backend
```

### 18.5 Nginx config — `nginx/anrf-poc.conf`

```nginx
server {
    listen 80;
    server_name your-domain.example.com;

    # Frontend static files
    root /home/ubuntu/anrf-arg-poc/frontend/dist;
    index index.html;

    # API proxy → FastAPI backend
    location /api/ {
        proxy_pass         http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header   Upgrade $http_upgrade;
        proxy_set_header   Connection "upgrade";
        proxy_set_header   Host $host;
        proxy_set_header   X-Real-IP $remote_addr;
        proxy_read_timeout 300s;   # SSE needs a long timeout
        proxy_buffering    off;    # Required for SSE — disable response buffering
        proxy_cache        off;
    }

    # SPA fallback — all non-asset routes return index.html
    location / {
        try_files $uri $uri/ /index.html;
    }

    # Video files served directly (large files, bypass Nginx buffering)
    location /api/videos/ {
        proxy_pass         http://127.0.0.1:8000;
        proxy_buffering    off;
        proxy_read_timeout 60s;
    }

    # Gzip for assets
    gzip on;
    gzip_types text/plain text/css application/json application/javascript;
}
```

```bash
sudo cp nginx/anrf-poc.conf /etc/nginx/sites-available/anrf-poc
sudo ln -s /etc/nginx/sites-available/anrf-poc /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
```

For HTTPS (recommended even for a POC if it has a public domain):
```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d your-domain.example.com
```

---

## 19. Operational Notes & Gotchas

### PRISM Scraping

- **No live API key**: The project listing comes from the pre-fetched JSON (`data/prism_anrf_arg.json`). This snapshot covers April 2026–March 2027 ARG projects (485 total). To refresh, re-run the `curl` command from the original discovery, save the clean JSON, and re-seed the DB.
- **Detail page scraping**: The PRISM detail pages at `https://prism.serbonline.in/SRProposalDetails/{encodedProposalId}` appear publicly accessible without a session cookie. If the portal adds auth, you'll need to pass the `cdacid` session cookie from a browser session as an env var and add it to `HEADERS` in `scraper.py`.
- **Rate limiting**: Add a 2-second delay between scrape calls when batch-scraping. For the POC, details are scraped one at a time on user demand, so this is not an issue.
- **Graceful degradation**: If the scrape fails (network error, portal down), return a 502 from the endpoint with a user-friendly message. Do not crash the backend.

### Image Generation

- **API cost**: Three Gemini image-gen calls per video, at `gemini-3.1-flash-image` pricing. For a POC, this is negligible. For scale, cache generated images to disk keyed by `{project_id}_{section}_{script_hash}` and skip regeneration if the cache hit.
- **Timeout**: Each call has a 30s timeout with 2 retries. Total image gen phase: up to 3 × 60s = 3 minutes worst case. Typical: ~1.5–2 minutes.
- **Fallback**: If all 3 images fail, the pipeline continues with emoji fallbacks. The video will still render and have narration.

### Sarvam TTS

- **API key format**: The Sarvam key is passed as `api-subscription-key` header, NOT as `Authorization: Bearer`.
- **Language**: Use `en-IN` for English narration. Sarvam's `bulbul:v1` handles Indian English well.
- **Chunking**: Narrations targeting 140–155 words will typically be under 900 characters, so one call suffices. The `_split_text` function handles edge cases.
- **WAV concatenation**: If chunking is needed, the `_concat_wav` helper patches the RIFF header sizes after concatenation.

### Playwright

- **Fonts**: Fonts must be available locally. `font_dir` in the template is a `file:///` URI pointing to `backend/assets/fonts/`. Download Nunito TTF files from Google Fonts into that directory before first run.
- **Sandboxing**: On Debian/Ubuntu servers, Playwright needs `--no-sandbox` and `--disable-setuid-sandbox` flags (included in `compositor.py`).
- **Memory**: Playwright Chromium uses ~300–500MB RAM per page. Since the pipeline is single-worker and sequential, only one browser instance runs at a time.

### FFmpeg

- **Dimension parity**: H.264 requires dimensions divisible by 2. The scale filter in `video_composer.py` ensures this.
- **`-movflags +faststart`**: Makes the MP4 streamable immediately (metadata at the front of the file). This allows the video player in the frontend to start playing before the full file is downloaded.
- **Audio format**: Sarvam returns 22050Hz mono WAV. FFmpeg will resample to the standard 44100Hz AAC. This is fine.
- **Video duration**: The video is trimmed to exactly the audio duration via `-t $(ffprobe ...)`. No silent padding.

### Worker count

The backend runs with `workers=1`. This is intentional: the SSE event bus (`SSE_BUS` dict) is in-process memory. If you add workers, each worker has its own bus and SSE events from pipeline tasks in one worker won't reach clients connected to another. For the POC, single-worker is correct. If you need multiple workers later, move the bus to Redis Pub/Sub (same pattern as SARAL's SSE relay).

### Script highlight_words persistence (resolved)

The schema has three `TEXT` columns (`script_why_highlights`, `script_how_highlights`, `script_impact_highlights`) that store JSON-encoded arrays of highlight phrases from Gemini. The FastAPI route in §14 stores them on `generate-script` and `save-script`; the React ScriptTab editor round-trips them; the Playwright renderer reads them from the DB. Editing the script detail text can invalidate a highlight phrase (the renderer silently skips phrases not found verbatim in the detail), which is acceptable.

### QR code generation

The footer QR code (linking to `https://prism.serbonline.in/`) is generated **at render time** in the compositor (see §3.7 for the code snippet) and embedded as a base64 PNG in the template. This means the QR is in the static frame, not baked into the video. Regenerate per video so the QR can be regenerated if the URL changes.

### Hexagon background pattern

The header and footer each have a faint hexagon SVG pattern (the §11 template embeds them as inline SVG with `<defs><pattern>`). These are not images — they are vector SVGs that scale cleanly. The pattern is positioned absolutely on the right portion of the header (left: 600px) and the right portion of the footer (left: 750px) so the title and footer text are not visually obscured. Opacity is 0.18 for the header (slightly more visible to match the samples) and 0.08 for the footer (more subtle).

### Video file serving

The FastAPI `FileResponse` endpoint handles videos. For large files, ensure Nginx's `proxy_read_timeout` is long enough (300s) and `proxy_buffering off` is set (included in the config above).

### Database concurrency

SQLite with `check_same_thread=False` is used for simplicity. The single-worker setup means only one coroutine runs the pipeline at a time, so concurrent write conflicts are extremely unlikely. The `get_conn()` context manager commits on success and rolls back on error.

---

## Appendix A: Enhanced Animated Video (Optional)

For a more polished output, generate 4 PNG variants using different CSS active-section states rendered by Playwright, then crossfade between them with FFmpeg `xfade`.

**Variant rendering:**
```python
ACTIVE_SECTIONS = ["none", "why", "how", "impact"]
DIMMED_CSS = """
  [data-active="{active}"] .section:not(.section-{active}) {{
    filter: brightness(0.35) saturate(0.5);
    transition: filter 0.8s;
  }}
"""

for active in ACTIVE_SECTIONS:
    await page.evaluate(f"document.body.setAttribute('data-active', '{active}')")
    await asyncio.sleep(0.3)
    await page.screenshot(path=tmp / f"{pid}_frame_{active}.png")
```

**FFmpeg xfade command** (durations timed to narration segments — split audio via ffprobe):
```bash
ffmpeg -y \
  -loop 1 -t 3  -i frame_none.png \
  -loop 1 -t 19 -i frame_why.png  \
  -loop 1 -t 20 -i frame_how.png  \
  -loop 1 -t 18 -i frame_impact.png \
  -i narration.wav \
  -filter_complex "
    [0:v][1:v]xfade=transition=fade:duration=0.5:offset=2.5[v01];
    [v01][2:v]xfade=transition=fade:duration=0.5:offset=21.5[v12];
    [v12][3:v]xfade=transition=fade:duration=0.5:offset=41.5[vout]
  " \
  -map "[vout]" -map 4:a \
  -c:v libx264 -crf 21 -pix_fmt yuv420p -c:a aac -b:a 128k \
  -movflags +faststart output.mp4
```

---

## Appendix B: Quick Start Checklist

```
[ ] Clone repo, create .env with GEMINI_API_KEY and SARVAM_API_KEY
[ ] Copy prism_anrf_arg.json to backend/data/
[ ] Screenshot ANRF ARG logo → backend/assets/anrf-logo.png
[ ] Download Nunito fonts (5 weights) → backend/assets/fonts/
[ ] cd backend && python3.11 -m venv .venv && source .venv/bin/activate
[ ] pip install -r requirements.txt
[ ] playwright install chromium && playwright install-deps chromium
[ ] python -c "from app.database import init_db; init_db()" (verify DB + seed)
[ ] uvicorn app.main:app --reload  (test: curl localhost:8000/api/projects)
[ ] cd frontend && npm install && npm run dev  (verify UI at localhost:5173)
[ ] Test one project: fetch details → generate script → generate video
[ ] Verify MP4 plays in browser
[ ] Deploy: copy service file, reload systemd, build frontend, configure Nginx
```