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
    video_status: str

class ProjectDetail(ProjectSummary):
    pi_email: Optional[str] = None
    pi_designation: Optional[str] = None
    scraped_at: Optional[str] = None
    pi_department: Optional[str] = None
    institute_addr: Optional[str] = None
    rationale: Optional[str] = None
    why_headline: Optional[str] = None
    why_detail: Optional[str] = None
    why_highlight_words: Optional[list[str]] = None
    how_headline: Optional[str] = None
    how_detail: Optional[str] = None
    how_highlight_words: Optional[list[str]] = None
    impact_headline: Optional[str] = None
    impact_detail: Optional[str] = None
    impact_highlight_words: Optional[list[str]] = None
    narration: Optional[str] = None
    video_path: Optional[str] = None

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
