import re
import unicodedata
import logging
import httpx
from bs4 import BeautifulSoup

log = logging.getLogger("scraper")

DETAIL_BASE = "https://prism.serbonline.in/SRProposalDetails/{}"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/149.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-GB,en-US;q=0.9,en;q=0.8",
    "Referer": "https://prism.serbonline.in/FundingDetails",
}

_WHITESPACE_RE = re.compile(r"\s+")

def _normalize_text(value: str) -> str:
    if not value:
        return ""
    text = unicodedata.normalize("NFKC", value)
    text = "".join(ch if not ch.isspace() else " " for ch in text)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    return text

def _text_after_h5(soup: BeautifulSoup, label: str) -> str:
    h5 = soup.find("h5", string=lambda t: t and label.lower() in t.lower())
    if not h5:
        return ""
    p = h5.find_next("p")
    return _normalize_text(p.get_text()) if p else ""

def _extract_rationale(soup: BeautifulSoup) -> str:
    # Primary path: the project summary div exists on every detail page
    div = soup.find(id="projectSummaryContentDiv")
    if div:
        text = div.get_text()
        # Strip leading bracketed prefixes like [Rationale of Research] / [Scientific Objectives]
        text = re.sub(r'^\s*(\[[^\]]+\]\s*)+', '', text)
        return _normalize_text(text)
    # Fallback: scan all <p> for the bracket prefix (kept for edge cases)
    for p in soup.find_all("p"):
        raw = p.get_text()
        if "[Rationale of Research]" in raw:
            text = raw.replace("[Rationale of Research]", "")
            return _normalize_text(text)
    return ""

async def fetch_project_details(encoded_id: str) -> dict:
    url = DETAIL_BASE.format(encoded_id)
    log.info("Scraping %s", url)
    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
        resp = await client.get(url, headers=HEADERS)
        resp.raise_for_status()
        html = resp.text
    soup = BeautifulSoup(html, "lxml")
    title_h4 = soup.find(id="projectTitleHeader")
    title = ""
    if title_h4:
        raw_title = title_h4.get_text()
        title = _normalize_text(raw_title.replace("Project Title:", ""))
    pi_name        = _text_after_h5(soup, "Name")
    institute      = _text_after_h5(soup, "Institute Name")
    institute_addr = _text_after_h5(soup, "Institute Address")
    designation    = _text_after_h5(soup, "Designation")
    department     = _text_after_h5(soup, "Department")
    email_elem = soup.find(id="email")
    email = _normalize_text(email_elem.get_text()) if email_elem else ""
    file_elem = soup.find(id="fileNo")
    file_num = _normalize_text(file_elem.get_text()) if file_elem else ""
    rationale = _extract_rationale(soup)
    return {
        "pi_name": pi_name,
        "pi_email": email,
        "pi_designation": designation,
        "pi_department": department,
        "institute": institute,
        "institute_addr": institute_addr,
        "rationale": rationale,
        "title": title,
        "file_num": file_num,
    }
