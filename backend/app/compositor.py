from __future__ import annotations
import asyncio
import base64
import logging
import pathlib
import re
import tempfile
import io
from jinja2 import Environment, FileSystemLoader
from playwright.async_api import async_playwright
import qrcode
from PIL import Image as PILImage

log = logging.getLogger("compositor")

TEMPLATE_DIR = pathlib.Path(__file__).parent.parent / "templates"
ASSET_DIR    = pathlib.Path(__file__).parent.parent / "assets"
FONT_DIR     = ASSET_DIR / "fonts"
LOGO_PATH    = ASSET_DIR / "anrf-logo.png"

DOMAIN_EMOJI = {
    "computer": "💻", "software": "💻", "data": "📊",
    "biological": "🧬", "biomedical": "🩺", "health": "🏥",
    "chemistry": "⚗️", "chemical": "🧪", "organic": "🧪",
    "physics": "⚛️", "condensed": "🔬", "material": "🔬",
    "mechanical": "⚙️", "manufacturing": "🏭", "robotics": "🤖",
    "earth": "🌍", "climate": "🌡️", "atmospheric": "🌤️",
    "plant": "🌿", "animal": "🦁", "agriculture": "🌾",
    "power": "⚡", "electric": "🔋", "energy": "⚡",
    "communication": "📡", "signal": "📡",
}

def _load_logo_b64() -> str:
    if LOGO_PATH.exists():
        return base64.b64encode(LOGO_PATH.read_bytes()).decode()
    return ""

def _generate_qr_b64() -> str:
    qr = qrcode.QRCode(version=1, box_size=10, border=2)
    qr.add_data("https://prism.serbonline.in/")
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#002B74", back_color="white").convert("RGB")
    qr_img = qr_img.resize((200, 200), PILImage.LANCZOS)
    buf = io.BytesIO()
    qr_img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()

def _img_to_b64(png_bytes: bytes | None) -> str:
    if not png_bytes:
        return ""
    return base64.b64encode(png_bytes).decode()

def _title_size(title: str) -> int:
    # Dynamic sizing: longer titles get a smaller font so they always fit
    # in the 4-line clamp.  Roughly 60 chars per line at the largest size.
    n = len(title)
    if n < 40:
        return 80
    if n < 60:
        return 74
    if n < 80:
        return 64
    if n < 110:
        return 54
    if n < 150:
        return 44
    if n < 200:
        return 36
    return 30

def _domain_emoji(sub_area: str) -> str:
    sub = sub_area.lower()
    for kw, emoji in DOMAIN_EMOJI.items():
        if kw in sub:
            return emoji
    return "🔬"

def _highlight_html(text: str, keywords: list[str], css_class: str) -> str:
    for kw in sorted(keywords, key=len, reverse=True):
        if kw and kw.lower() in text.lower():
            pattern = re.compile(re.escape(kw), re.IGNORECASE)
            text = pattern.sub(f'<span class="{css_class}">{kw}</span>', text, count=1)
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
    env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)))
    template = env.get_template("infographic.html")
    html_content = template.render(
        font_dir=str(FONT_DIR.as_uri()),
        logo_b64=_load_logo_b64(),
        qr_b64=_generate_qr_b64(),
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
            await asyncio.sleep(0.8)
            await page.screenshot(path=str(output_path), full_page=False, type="png")
            await browser.close()
    finally:
        tmp_html.unlink(missing_ok=True)
    log.info("Infographic rendered -> %s (%d bytes)", output_path, output_path.stat().st_size)
    return output_path


def render_section_zoom_pngs(
    full_png: pathlib.Path,
    out_dir: pathlib.Path,
    zoom_factor: float = 1.55,
) -> list[pathlib.Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    full = PILImage.open(full_png)
    W, H = full.size  # 1080 × 1920
    cw = int(W / zoom_factor)
    ch = int(H / zoom_factor)
    cx = W // 2  # 540
    section_centers = {
        "intro":   H // 2,
        "why":     731,
        "how":     1049,
        "impact":  1367,
        "closing": H // 2,
    }
    out_paths: list[pathlib.Path] = []
    for label, cy in section_centers.items():
        left = cx - cw // 2
        top  = cy - ch // 2
        if top < 0:
            top = 0
        if top + ch > H:
            top = H - ch
        if top < 0:
            top = 0
        right = left + cw
        bottom = top + ch
        section = full.crop((left, top, right, bottom))
        zoomed = section.resize((W, H), PILImage.LANCZOS)
        out = out_dir / f"{full_png.stem}_{label}.png"
        zoomed.save(out)
        out_paths.append(out)
    log.info(
        "Rendered %d zoom PNGs (%.1fx) in %s",
        len(out_paths), zoom_factor, out_dir,
    )
    return out_paths
