import sqlite3
import json
import pathlib
import logging
from contextlib import contextmanager
from app.config import settings

log = logging.getLogger("database")

DB_PATH = settings.db_path
DATA_PATH = pathlib.Path(__file__).parent.parent / "data" / "prism_anrf_arg.json"

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id              TEXT PRIMARY KEY,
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
    scheme_name     TEXT,
    rationale       TEXT,
    scraped_at      TEXT,
    script_why_headline     TEXT,
    script_why_detail       TEXT,
    script_why_highlights   TEXT,
    script_how_headline     TEXT,
    script_how_detail       TEXT,
    script_how_highlights   TEXT,
    script_impact_headline  TEXT,
    script_impact_detail    TEXT,
    script_impact_highlights TEXT,
    script_narration        TEXT,
    script_generated_at     TEXT,
    video_path      TEXT,
    video_status    TEXT DEFAULT 'none',
    video_error     TEXT,
    video_generated_at TEXT
);

CREATE TABLE IF NOT EXISTS pipeline_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  TEXT NOT NULL,
    step        TEXT NOT NULL,
    status      TEXT NOT NULL,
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

def _normalize_text(value: str) -> str:
    import re
    import unicodedata
    if not value:
        return ""
    text = unicodedata.normalize("NFKC", value)
    text = "".join(ch if not ch.isspace() else " " for ch in text)
    text = re.sub(r"\s+", " ", text).strip()
    return text

def init_db():
    with get_conn() as conn:
        conn.executescript(SCHEMA)
        # Migration: add scheme_name column (graceful if already exists)
        try:
            conn.execute("ALTER TABLE projects ADD COLUMN scheme_name TEXT")
        except sqlite3.OperationalError:
            pass
    seed_projects()
    log.info("DB initialised at %s", DB_PATH)

def seed_projects():
    with open(DATA_PATH) as f:
        raw = json.load(f)
    proposals = raw["dataTableData"]
    with get_conn() as conn:
        # Backfill scheme_name for any existing rows that lack it
        for p in proposals:
            pid = str(p["numProposalId"])
            scheme = p.get("strSchemeName", "Advanced Research Grant").strip()
            conn.execute(
                "UPDATE projects SET scheme_name=? WHERE id=? AND (scheme_name IS NULL OR scheme_name='')",
                (scheme, pid),
            )

        existing = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        if existing >= len(proposals):
            return
        for p in proposals:
            conn.execute("""
                INSERT OR IGNORE INTO projects
                  (id, encoded_id, file_num, title, pi_name, institute, state,
                   sub_area, broad_area, gender, total_cost, sanction_date, status,
                   scheme_name)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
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
                p.get("strSchemeName", "Advanced Research Grant").strip(),
            ))
        for row in conn.execute("SELECT id, pi_name, institute FROM projects").fetchall():
            norm_name = _normalize_text(row["pi_name"] or "")
            norm_inst = _normalize_text(row["institute"] or "")
            if norm_name != row["pi_name"] or norm_inst != row["institute"]:
                conn.execute(
                    "UPDATE projects SET pi_name=?, institute=? WHERE id=?",
                    (norm_name, norm_inst, row["id"]),
                )
    log.info("Seeded %d projects", len(proposals))
