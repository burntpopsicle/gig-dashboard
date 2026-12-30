#!/usr/bin/env python3
"""
Gig Radar scraper
-----------------
Pulls geospatial / GIS / survey / LiDAR / environmental AI-training job listings
from several public sources and writes docs/data/jobs.json for the static dashboard.

Sources
-------
* OpenTrain AI public listings (which mirror Handshake AI and other partners)
* Micro1 public job board (sitemap + job pages)
* Mercor public opportunities page
* Meridial (Invisible Technologies) public Greenhouse board
* AlignList public category pages (an aggregator of AI-training roles; used for
  companies not already scraped directly)

Stdlib + requests only. Run:  python scraper.py --out docs/data/jobs.json
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import html
import json
import os
import re
import sys
import time
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests

BASE = "https://www.opentrain.ai"
MICRO1_BASE = "https://jobs.micro1.ai"
MERCOR_JOBS_URL = "https://work.mercor.com/jobs"
MERIDIAL_BOARD_API = "https://boards-api.greenhouse.io/v1/boards/agency/jobs?content=true"
ALIGNLIST_BASE = "https://alignlist.com"
ALIGNLIST_CATEGORIES = [
    "gis", "geospatial-analysis", "cartography", "surveying", "geology", "geophysics",
    "environmental-science", "civil-engineering", "construction", "location-recommendations",
]
# Companies scraped directly from their own boards; skipped on AlignList to avoid
# duplicate and stale copies.
DIRECT_COMPANIES = {"micro1", "mercor", "meridial"}

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36 GigRadar/1.0"
)
HEADERS = {"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8"}

CORE_DOMAINS = ["geospatial", "gis", "environmental-science", "civil-engineering", "agriculture"]
BROAD_DOMAINS = ["engineering", "data-science", "architecture"]
SEARCH_QUERIES = [
    "geospatial", "GIS", "ArcGIS", "QGIS", "survey", "LiDAR", "photogrammetry", "drone",
    "mapping", "cartography", "remote sensing", "civil engineering", "environmental",
    "spatial data", "utilities", "renewable energy", "geology", "stormwater", "easement",
]

JOB_PATH_RE = re.compile(r"/jobs/([a-z0-9\-]+)--([a-z0-9]+)/")
KEEP_SLUG_RE = re.compile(
    r"(geo|gis|survey|lidar|photogramm|cartograph|mapp|spatial|drone|uas|cad|autocad|civil|"
    r"environment|geolog|geophys|geoscien|earth|climate|renewable|utilit|easement|property|land|bim|"
    r"revit|construction|infrastructure|agricultur|ocean|atmos|terrain|hydro|storm|coastal|"
    r"marine|mining|energy|solar|wind|pipeline|transportation|zoning|parcel|urban|planning|"
    r"sketchup|trimble|surveyor|pavement)"
)

TITLE_TERMS = [
    "geospatial", "gis", "arcgis", "qgis", "survey", "surveyor", "surveying", "lidar",
    "photogrammetry", "photogrammetrist", "photogrammetric", "cartography", "cartographer",
    "cartographic", "mapping", "map", "maps", "spatial", "drone", "drones", "uas", "uav", "uavs",
    "remote sensing", "cad", "autocad", "civil", "environmental", "geology", "geologist",
    "geophysics", "geophysicist", "geophysical", "geoscientist", "geoscience", "geosciences",
    "geoscience", "earth observation", "earth science", "earth sciences", "climate", "renewable",
    "utility", "utilities", "easement", "property", "land", "bim", "revit", "construction",
    "infrastructure", "agriculture", "ocean", "atmosphere", "marine", "terrain", "hydrology",
    "stormwater", "coastal", "solar", "wind", "pipeline", "transportation", "zoning", "parcel",
    "parcels", "urban", "planning", "sketchup", "trimble", "geomatics", "geodesy", "pavement",
    "geospatial analysis", "geospatial reasoning", "cadastral", "photogrammetrists",
    "geologic", "geological",
]

DESC_TERMS = [
    "geospatial", "gis", "arcgis", "qgis", "lidar", "photogrammetry", "photogrammetric",
    "cartography", "cartographer", "cartographic", "remote sensing", "geomatics", "cadastral",
    "surveyor", "surveying", "land survey", "land surveys", "easement", "easements", "parcel",
    "parcels", "autocad", "civil engineering", "civil 3d", "drone", "drones", "uas", "uav", "uavs",
    "spatial analysis", "spatial data", "spatial modeling", "mapping", "topographic", "topography",
    "orthophoto", "orthophotos", "point cloud", "point clouds", "coordinate system",
    "coordinate reference", "map projection", "map projections", "georeferencing", "georeferenced",
    "geodatabase", "geodatabases", "environmental", "geology", "geophysics", "geophysicist",
    "geophysical", "geoscientist", "geoscience", "geosciences", "geospatial data", "gps", "gnss",
    "utility", "utilities", "renewable energy", "solar", "wind", "stormwater", "hydrology",
    "site plan", "right-of-way", "right of way", "zoning", "land development", "construction",
    "earth observation", "satellite imagery", "aerial imagery", "aerial photograph",
    "aerial photographs", "bim", "revit", "infrastructure", "water resources", "wastewater",
    "transmission line", "substation", "geodesy", "geodetic", "photogrammetrists",
    "magnetic", "gravity", "radiometrics", "seismic", "subsurface", "geologic", "geological",
    "mining", "mineral exploration", "field mapping", "pavement", "roadway",
]

# Titles that are clearly outside the geospatial/civil/survey lane even if a keyword sneaks in.
NEG_TITLE_RE = re.compile(
    r"(?<![a-z0-9])("
    r"cargo|draft surveyor|cargo condition|drilling|directional surveyor|statistician|actuarial|"
    r"property law|real estate|legal|attorney|cbrn|teacher|teachers|education specialist|tutor|"
    r"recruiter|nurse|medical|clinical|agriculture expert|crop|auction|protection engineer|"
    r"atmospheric science|wildlife|fisheries|ecologist|nuclear|aerospace|automotive|"
    r"manufacturing|mechanical|electrical|petroleum|reservoir|well cost|accountant|tax|finance|"
    r"financial|deployment strategist|strategist|enterprise ai|sensors, electronics|claims|fraud|"
    r"insurance|supply chain|human data manager|fantasy|video creator|sales|marketing|hr |"
    r"project manager|program manager|product manager|trader|"
    r"customer service|billing|coding|transcription|truck|delivery|warehouse|security guard|"
    r"foreman|trades|survey research|research survey|consumer insights|market research|"
    r"paid research|clinicians survey|medicare|broker|underwriter|loan officer|devops|"
    r"site reliability|serverless|data center|policy lead|interior visualization|research study|"
    r"member of technical staff|infrastructure specialist|\bswe\b|video data capture|capture technician"
    r")(?![a-z0-9])",
    re.I,
)

TAG_RULES = {
    "GIS": ["gis", "geospatial", "arcgis", "qgis", "geodatabase", "geodatabases", "spatial analysis", "spatial data", "spatial modeling", "mapping", "cartography", "cartographic", "map projection", "coordinate system", "georeferencing", "remote sensing"],
    "Survey / Civil": ["survey", "surveyor", "surveying", "land survey", "civil", "civil engineering", "civil 3d", "easement", "easements", "parcel", "parcels", "cadastral", "right-of-way", "right of way", "zoning", "land development", "site plan", "topographic", "topography", "pavement", "roadway"],
    "LiDAR / UAS": ["lidar", "photogrammetry", "photogrammetric", "photogrammetrist", "drone", "drones", "uas", "uav", "uavs", "point cloud", "point clouds", "remote sensing", "aerial imagery", "aerial photograph", "aerial photographs", "orthophoto", "satellite imagery", "earth observation", "imagery analyst"],
    "Environmental": ["environmental", "geology", "geoscience", "geoscientist", "geophysics", "geophysicist", "geophysical", "climate", "ocean", "atmosphere", "hydrology", "stormwater", "sustainability", "ecology", "water resources", "wastewater", "geodesy"],
    "Energy / Utilities": ["renewable", "renewable energy", "solar", "wind", "utility", "utilities", "energy", "substation", "transmission line", "pipeline"],
    "CAD / BIM": ["cad", "autocad", "civil 3d", "bim", "revit", "microstation", "sketchup", "trimble", "3ds max"],
}

# Extra match weight for a GIS / land-survey / LiDAR / drone profile (like Michael's).
PROFILE_BONUS = {
    "arcgis": 4, "arcgis pro": 4, "qgis": 2, "gis": 3, "geospatial": 3, "survey": 3, "surveyor": 3,
    "surveying": 3, "land survey": 3, "lidar": 3, "photogrammetry": 3, "photogrammetric": 2,
    "pix4d": 2, "drone": 2, "drones": 2, "uas": 2, "uav": 2, "mapping": 2, "cartography": 2,
    "cartographer": 2, "civil engineering": 2, "environmental": 2, "remote sensing": 2,
    "geodatabase": 2, "geodatabases": 2, "easement": 2, "easements": 2, "point cloud": 2,
    "point clouds": 2, "coordinate system": 1, "autocad": 1, "civil 3d": 2, "georeferencing": 1,
    "topographic": 1, "topography": 1, "parcel": 1, "parcels": 1, "geology": 2, "geophysics": 2,
    "geophysicist": 2, "geoscientist": 2, "pavement": 1,
}

US_NAMES = {
    "US", "USA", "U.S.", "U.S.A.", "United States", "United States of America",
    "United States (USA)", "United States of America (USA)",
}

_RX_CACHE: dict[str, re.Pattern] = {}
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def term_rx(term: str) -> re.Pattern:
    rx = _RX_CACHE.get(term)
    if rx is None:
        parts = [re.escape(p) for p in re.split(r"[\s\-]+", term.strip())]
        rx = re.compile(r"(?<![a-z0-9])" + r"[\s\-]+".join(parts) + r"(?![a-z0-9])", re.I)
        _RX_CACHE[term] = rx
    return rx


def has_term(term: str, text: str) -> bool:
    return bool(term_rx(term).search(text))


def term_hits(terms: list[str], text: str) -> list[str]:
    return sorted({t for t in terms if term_rx(t).search(text)})


def now_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def iso(d: dt.datetime) -> str:
    return d.astimezone(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def clean_text(fragment: str) -> str:
    """HTML fragment -> single-line plain text with normalized unicode."""
    if not fragment:
        return ""
    fragment = re.sub(r"<script.*?</script>", " ", fragment, flags=re.S | re.I)
    fragment = re.sub(r"<style.*?</style>", " ", fragment, flags=re.S | re.I)
    fragment = re.sub(r"<br\s*/?>", " ", fragment, flags=re.I)
    fragment = re.sub(r"<li[^>]*>", " • ", fragment, flags=re.I)
    fragment = re.sub(r"</(p|div|h\d|li|ul|ol)>", " ", fragment, flags=re.I)
    fragment = re.sub(r"<[^>]+>", " ", fragment)
    fragment = html.unescape(fragment)
    for ch in ("\u00a0", "\u2007", "\u2009", "\u202f", "\u200b", "\u2060", "\ufeff"):
        fragment = fragment.replace(ch, " " if ch in ("\u00a0", "\u2007", "\u2009", "\u202f") else "")
    for ch in ("\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2015", "\u2212"):
        fragment = fragment.replace(ch, "-")
    fragment = fragment.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    fragment = fragment.replace("\u2022", "•")
    fragment = re.sub(r"[ \t]+", " ", fragment)
    fragment = re.sub(r"\s+", " ", fragment).strip()
    return fragment


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(HEADERS)
    return s


def get(session: requests.Session, url: str, timeout: int = 25) -> str | None:
    last_err = None
    for attempt in range(3):
        try:
            r = session.get(url, timeout=timeout)
            if r.status_code == 200:
                return r.content.decode("utf-8", "replace")
            if r.status_code in (404, 410):
                return None
            last_err = f"HTTP {r.status_code}"
        except Exception as e:
            last_err = str(e)
        time.sleep(0.6 * (attempt + 1))
    print(f"  ! fetch failed {url}: {last_err}", file=sys.stderr)
    return None


# ---------------------------------------------------------------------------
# Small generic helpers used by the non-OpenTrain sources
# ---------------------------------------------------------------------------

def fmt_num(v: float) -> str:
    return str(int(round(v))) if abs(v - round(v)) < 1e-9 else f"{v:.2f}".rstrip("0").rstrip(".")


def format_pay_text(pay_min: float | None, pay_max: float | None, unit: str = "hr") -> str:
    suffix = {"hr": "/hr", "mo": "/mo", "yr": "/yr", "task": "/task", "day": "/day"}.get(unit, f"/{unit}" if unit else "")
    if pay_min is not None and pay_max is not None:
        if abs(pay_min - pay_max) < 1e-9:
            return f"${fmt_num(pay_min)} USD{suffix}"
        return f"${fmt_num(pay_min)}-${fmt_num(pay_max)} USD{suffix}"
    if pay_max is not None:
        return f"Up to ${fmt_num(pay_max)} USD{suffix}"
    if pay_min is not None:
        return f"${fmt_num(pay_min)} USD{suffix}"
    return ""


def posted_text_from_iso(s: str) -> str:
    try:
        d = dt.date.fromisoformat((s or "")[:10])
        return f"{_MONTHS[d.month - 1]} {d.day}, {d.year}"
    except Exception:
        return s or ""


def is_us_name(value: str) -> bool:
    v = str(value or "").strip()
    return v in US_NAMES or v.upper() in {"US", "USA"}


def scope_from_countries(countries: list[str], worldwide_at: int = 100) -> tuple[str, bool]:
    """Return (location_scope, us_ok) from a list of country names/codes."""
    cleaned = [str(c).strip() for c in countries if str(c).strip()]
    n = len(cleaned)
    if n == 0:
        return "Remote", True
    us_ok = any(is_us_name(c) for c in cleaned)
    if n == 1:
        return ("US only" if us_ok else cleaned[0]), us_ok
    if n >= worldwide_at:
        return "Worldwide", us_ok
    return f"{n} countries", us_ok


def extract_hours(text: str) -> str:
    if not text:
        return "Not listed"
    m = re.search(r"(\d{1,2}(?:\s*(?:[-–—]|to)\s*\d{1,2})?)\s*(?:hours?|hrs?)\s*(?:a|per)\s*week", text, re.I)
    if m:
        s = re.sub(r"\s+", " ", m.group(0)).strip()
        return s[0].upper() + s[1:]
    m = re.search(r"(\d{1,2}(?:\s*(?:[-–—]|to)\s*\d{1,2})?)\s*(?:hours?|hrs?)\s*/\s*(?:wk|week)", text, re.I)
    if m:
        return re.sub(r"\s+", " ", m.group(0)).strip()
    return "Not listed"


def parse_pay_fragment(text: str) -> tuple[float | None, float | None, str, str]:
    """Find a pay range in a free-text sentence; returns (min, max, unit, pay_text)."""
    if not text:
        return None, None, "", ""
    # Normalize unicode dashes and "$6-to- $65" style ranges before matching.
    t = clean_text(text)
    t = re.sub(r"(?<=\d)\s*[-\u2013\u2014]?\s*to\s*[-\u2013\u2014]?\s*(?=\$?\s*\d)", " to ", t, flags=re.I)
    m = re.search(
        r"\$\s*[\d,]+(?:\.\d+)?(?:\s*(?:to|[-–—])\s*\$?\s*[\d,]+(?:\.\d+)?)?\s*"
        r"(?:per hour|/hr|hourly|per task|/task|per month|/mo|per year|/yr|annually)",
        t, re.I,
    )
    if not m:
        return None, None, "", ""
    before = t[max(0, m.start() - 16):m.start()].lower()
    frag = m.group(0)
    mn, mx, unit = parse_pay(("up to " if re.search(r"up to\s*$", before) else "") + frag)
    unit = unit or ("hr" if re.search(r"hour|hr", frag, re.I) else "")
    return mn, mx, unit, (format_pay_text(mn, mx, unit) if (mn is not None or mx is not None) else "")


# ---------------------------------------------------------------------------
# HTML / Markdown -> structured description blocks and sections
# ---------------------------------------------------------------------------

_SECTION_RULES = [
    ("pref", re.compile(r"^(preferred|nice to have|bonus|good to have|pluses)\b", re.I)),
    ("how", re.compile(r"^(how to apply|how it works|application process|next steps|hiring process|how to get started)\b", re.I)),
    ("work", re.compile(
        r"^(what you'?ll do|what you will do|(?:key |your |main |primary |core )?responsibilities|scope of work|the work|"
        r"about the (role|work|position|opportunity|project)|role overview|project overview|overview|"
        r"what you'?ll be doing|what this (?:opportunity|role|project) involves|day[- ]to[- ]day|key duties|"
        r"your role|what you'?ll work on|the opportunity|about the job|the role|position overview|"
        r"job overview|summary)\b", re.I)),
    ("req", re.compile(
        r"^(requirements|qualifications|who you'?re looking for|who we'?re looking for|"
        r"what we'?re looking for|what we look for|what you'?ll need|what you need|must[- ]have|"
        r"you'?re a good fit(?: if you)?|you may be a good fit(?: if)?|about you|who can apply|"
        r"eligibility|skills(?: & experience)?|required (?:skills|qualifications|experience)|"
        r"experience(?: & skills)?|what you bring|what you'?ll bring|minimum qualifications|"
        r"basic qualifications|ideal candidate|who this is for|your profile|candidate profile|"
        r"profile|what we need)\b", re.I)),
    ("skip", re.compile(
        r"^(benefits|perks|about (us|the company|micro1|mercor|meridial|invisible|afterquery|alignlist)|"
        r"equal opportunity|eeo|compensation|what we offer|why (join|work)|our (mission|team|culture)|"
        r"role highlights|what this covers|pay|location|commitment|important notes|disclaimer|"
        r"project time expectations|time expectations|important)\b", re.I)),
]

_META_LINE_RE = re.compile(
    r"^(role title|role type|location|job type|pay|pay range|rate|salary|compensation|commitment|"
    r"department|employment type|experience|duration|hours|schedule|engagement|client|company|"
    r"work arrangement|timezone|time zone|start date|please submit)\s*:", re.I)

_SKIP_SUMMARY_RE = re.compile(r"^(please submit your cv|apply now|scroll to top|chatgpt|you said|copy code)", re.I)


def _heading_category(text: str) -> str | None:
    t = clean_text(text).strip().strip("*_# ").rstrip(":").strip()
    if not t or len(t) > 80:
        return None
    for cat, rx in _SECTION_RULES:
        if rx.match(t):
            return cat
    return None


class _BlocksParser(HTMLParser):
    """Turn an HTML fragment into ('h'|'b'|'p', text) blocks, ignoring UI chrome."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks: list[tuple[str, str]] = []
        self.buf: list[str] = []
        self.kind = "p"
        self.skip_depth = 0

    def _flush(self):
        if not self.buf:
            return
        text = clean_text("".join(self.buf))
        kind = self.kind
        self.buf = []
        self.kind = "p"
        if not text:
            return
        if kind == "h":
            text = text.rstrip(":").strip()
        if text:
            self.blocks.append((kind, text))

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg"):
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._flush()
            self.kind = "h"
        elif tag == "li":
            self._flush()
            self.kind = "b"
        elif tag in ("br", "p", "div", "ul", "ol", "tr", "td", "th", "table", "section", "article", "blockquote"):
            self._flush()

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg"):
            if self.skip_depth:
                self.skip_depth -= 1
            return
        if self.skip_depth:
            return
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "li", "p", "div", "ul", "ol", "tr", "td", "th",
                   "table", "section", "article", "blockquote"):
            self._flush()

    def handle_data(self, data):
        if self.skip_depth or not data or data.isspace():
            return
        self.buf.append(data)

    def close(self):
        super().close()
        self._flush()


def html_to_blocks(fragment: str) -> list[tuple[str, str]]:
    if not fragment:
        return []
    parser = _BlocksParser()
    try:
        parser.feed(fragment)
        parser.close()
    except Exception:
        pass
    return parser.blocks


def markdown_to_blocks(md: str) -> list[tuple[str, str]]:
    if not md:
        return []
    blocks: list[tuple[str, str]] = []
    para: list[str] = []

    def flush():
        nonlocal para
        if para:
            text = clean_text(" ".join(para))
            if text:
                blocks.append(("p", text))
            para = []

    for raw in md.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            flush()
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            flush()
            blocks.append(("h", clean_text(m.group(2)).rstrip(":").strip()))
            continue
        m = re.match(r"^[-*•]\s+(.*)$", line) or re.match(r"^\d+[.)]\s+(.*)$", line)
        if m:
            flush()
            blocks.append(("b", m.group(1)))
            continue
        m = re.match(r"^\*\*([^*]{2,80})\*\*:?$", line)
        if m:
            flush()
            blocks.append(("h", m.group(1).rstrip(":").strip()))
            continue
        para.append(line)
    flush()

    out: list[tuple[str, str]] = []
    for kind, text in blocks:
        text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
        text = text.replace("**", "").replace("__", "").replace("`", "")
        text = clean_text(text)
        if text:
            out.append((kind, text))
    return out


def split_sections(blocks: list[tuple[str, str]]) -> tuple[list[str], list[str], list[str], list[str], list[str]]:
    """Return (intro, work, requirements, preferred, how_to_apply)."""
    intro: list[str] = []
    work: list[str] = []
    reqs: list[str] = []
    pref: list[str] = []
    how: list[str] = []
    buckets = {"work": work, "req": reqs, "pref": pref, "how": how}
    current = intro
    for kind, text in blocks:
        cat = None
        if kind == "h":
            cat = _heading_category(text) or "skip"
        elif kind == "p" and len(text) <= 80 and _heading_category(text):
            cat = _heading_category(text)
        if cat:
            current = buckets.get(cat, [])
            if cat == "skip":
                current = []
            continue
        if kind in ("b", "p") and text:
            if text not in current:
                current.append(text)
    desc_plain = " ".join(t for _, t in blocks)
    if not work and not reqs:
        # No recognized headings: treat non-meta paragraphs/bullets as the work description.
        work = [t for t in intro if not _META_LINE_RE.match(t)][:8]
    return intro, work, reqs, pref, how


def make_summary(intro: list[str], work: list[str], desc_plain: str, limit: int = 240) -> str:
    cands = [t for t in intro if not _META_LINE_RE.match(t) and not _SKIP_SUMMARY_RE.match(t) and len(t) >= 30]
    cands += [t for t in work if not _META_LINE_RE.match(t) and not _SKIP_SUMMARY_RE.match(t) and len(t) >= 30]
    # Prefer an informative statement over a rhetorical opening question.
    plain = [t for t in cands if not re.match(r"^[^.!?]*\?", t)]
    if plain:
        cands = plain
    else:
        stripped = []
        for t in cands:
            s = re.sub(r"^(?:[^.!?]*\?\s*)+", "", t).strip()
            if len(s) >= 30:
                stripped.append(s)
        if stripped:
            cands = stripped
    if not cands and desc_plain:
        cands = [desc_plain]
    if not cands:
        return ""
    text = cands[0]
    # Prefer a complete first sentence, adding the second when it fits.
    sentences = re.split(r"(?<=[.!?])\s+", text)
    out = sentences[0] if sentences else text
    if len(out) < 110 and len(sentences) > 1:
        two = out + " " + sentences[1]
        if len(two) <= limit:
            out = two
    if len(out) > limit:
        cut = out[:limit].rsplit(" ", 1)[0].rstrip(",;:-")
        out = cut + "…"
    return out


# ---------------------------------------------------------------------------
# JSON-LD / flight payload helpers
# ---------------------------------------------------------------------------

def rsc_flight_text(page_html: str) -> str:
    """Join Next.js App Router flight pushes into one decoded string."""
    pushes = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', page_html, re.S)
    out = []
    for p in pushes:
        try:
            out.append(json.loads('"' + p + '"'))
        except Exception:
            continue
    return "".join(out)


def _balanced_json_at(text: str, start: int) -> str | None:
    depth = 0
    in_str = False
    esc = False
    for k in range(start, len(text)):
        c = text[k]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        else:
            if c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return text[start:k + 1]
    return None


def extract_jobposting_json(flight_text: str) -> dict | None:
    for m in re.finditer(r'"@type"\s*:\s*"JobPosting"', flight_text):
        start = flight_text.rfind("{", 0, m.start())
        if start < 0:
            continue
        raw = _balanced_json_at(flight_text, start)
        if not raw:
            continue
        try:
            obj = json.loads(raw)
        except Exception:
            continue
        if isinstance(obj, dict) and obj.get("@type") == "JobPosting" and obj.get("title"):
            return obj
    return None


# ---------------------------------------------------------------------------
# Scoring / final job record
# ---------------------------------------------------------------------------

def score_job(title: str, desc_plain: str, work: list[str], reqs: list[str],
              preferred: list[str], how: list[str], is_core: bool = False,
              degree_bullets: list[str] | None = None, require_title_hit: bool = False) -> dict:
    title_l = title.lower()
    all_section_text = " ".join(work + reqs + preferred + how)
    haystack = (title_l + " " + desc_plain.lower() + " " + all_section_text.lower())
    req_text = " ".join(reqs).lower()

    title_hits = term_hits(TITLE_TERMS, title_l)
    desc_hits = term_hits(DESC_TERMS, desc_plain.lower())
    relevance = 5 * len(title_hits) + min(len(desc_hits), 10) + (4 if is_core else 0)
    if require_title_hit:
        # Secondary boards are large and noisy: require a domain term in the title.
        keep = bool(title_hits)
    else:
        keep = bool(title_hits) or len(desc_hits) >= 3 or (is_core and len(desc_hits) >= 2)

    degree_required = False
    bullets = reqs if degree_bullets is None else degree_bullets
    degree_word_re = re.compile(r"\bdegree\b|\bbachelor'?s?\b|\bmaster'?s?\b|\bph\.?\s?d\.?\b|\bdoctorate\b|\bassociate'?s?\b", re.I)
    degree_qual_re = re.compile(r"bachelor|master|ph\.?\s?d|doctorate|associate|\bdegree\s+(?:in|or)\b", re.I)
    degree_exempt_re = re.compile(
        r"not required|no degree|preferred|a plus|nice to have|is ideal|ideally|ideal candidate|a bonus|"
        r"helpful background|suitable background|backgrounds? include|\bstudents?\b|postdoc|"
        r"or equivalent|equivalent (?:professional |practical |work )?experience", re.I)
    for bullet in bullets:
        clauses = [c.strip() for c in re.split(r";|(?<=[.!?])\s+", bullet) if c.strip()]
        for ci, clause in enumerate(clauses):
            bl = clause.lower()
            if not degree_word_re.search(bl) or not degree_qual_re.search(bl):
                continue
            if degree_exempt_re.search(bl):
                continue
            # "Bachelor's required; or equivalent experience" is not a hard degree gate.
            if ci + 1 < len(clauses) and re.match(r"^or\b", clauses[ci + 1], re.I) and degree_exempt_re.search(clauses[ci + 1]):
                continue
            degree_required = True
            break
        if degree_required:
            break

    no_ai_needed = bool(re.search(
        r"(prior )?ai (training |evaluation )?experience (is )?not required|no (prior )?ai experience (is )?(needed|required)|no ai experience|no prior experience in ai",
        haystack))
    ai_exp_required = bool(re.search(r"(prior )?ai (training |evaluation )?experience[^.]{0,30}required", req_text)) and not no_ai_needed
    has_python = has_term("python", haystack)

    tags: list[str] = []
    for tag, kws in TAG_RULES.items():
        if any(has_term(k, haystack) for k in kws):
            tags.append(tag)
    if not tags:
        tags = ["Other"]

    match = relevance
    for term, w in PROFILE_BONUS.items():
        if has_term(term, haystack):
            match += w
    if not degree_required:
        match += 4
    else:
        match -= 8
    if no_ai_needed:
        match += 2
    if ai_exp_required:
        match -= 6
    if re.search(r"part[- ]time|flexible|asynchronous", haystack):
        match += 1
    if re.search(r"ph\.?\s?d", req_text):
        match -= 4

    return {
        "relevance": relevance,
        "keep": keep,
        "degree_required": degree_required,
        "no_ai_experience_needed": no_ai_needed,
        "ai_experience_required": ai_exp_required,
        "python_mentioned": has_python,
        "tags": tags,
        "match": match,
    }


def finalize_job(*, jid: str, slug: str, title: str, url: str, source: str, sources: list[str],
                 company: str = "", posted: str = "", valid_through: str = "", expired: bool = False,
                 pay_text: str = "", pay_min: float | None = None, pay_max: float | None = None,
                 pay_unit: str = "", hours: str = "Not listed", engagement: str = "Contract",
                 location_scope: str = "Remote", country_codes: list[str] | None = None, us_ok: bool = True,
                 summary: str = "", work: list[str] | None = None, requirements: list[str] | None = None,
                 preferred: list[str] | None = None, how_to_apply: list[str] | None = None,
                 desc_plain: str = "", apply_hint: str = "Open listing to apply",
                 partner_apply: bool = False, is_core: bool = False, first_seen: str = "",
                 require_title_hit: bool = False) -> dict | None:
    title = clean_text(title)
    if not title or NEG_TITLE_RE.search(title):
        return None
    work = work or []
    requirements = requirements or []
    preferred = preferred or []
    how_to_apply = how_to_apply or []
    sc = score_job(title, desc_plain, work, requirements, preferred, how_to_apply,
                   is_core=is_core, degree_bullets=(requirements if requirements else work),
                   require_title_hit=require_title_hit)
    if not sc["keep"]:
        return None
    country_codes = country_codes or []
    return {
        "id": jid,
        "slug": slug,
        "title": title,
        "url": url,
        "source": source,
        "sources": sources,
        "company": company,
        "posted": (posted or "")[:10],
        "posted_text": posted_text_from_iso(posted),
        "valid_through": valid_through,
        "expired": expired,
        "pay_text": pay_text,
        "pay_min": pay_min,
        "pay_max": pay_max,
        "pay_unit": pay_unit,
        "hours": hours or "Not listed",
        "engagement": engagement or "Contract",
        "location_scope": location_scope,
        "country_codes": country_codes[:80],
        "countries_count": len(country_codes),
        "us_ok": us_ok,
        "summary": summary,
        "work": work[:10],
        "requirements": requirements[:14],
        "preferred": preferred[:8],
        "how_to_apply": how_to_apply[:3],
        "tags": sc["tags"],
        "degree_required": sc["degree_required"],
        "ai_experience_required": sc["ai_experience_required"],
        "no_ai_experience_needed": sc["no_ai_experience_needed"],
        "python_mentioned": sc["python_mentioned"],
        "relevance": sc["relevance"],
        "match": sc["match"],
        "apply_hint": apply_hint,
        "partner_apply": partner_apply,
        "also_sources": [],
        "first_seen": first_seen,
        "last_seen": iso(now_utc()),
        "active": True,
    }


def parse_pay(pay_text: str) -> tuple[float | None, float | None, str]:
    """Return (min, max, unit) from strings like 'Up to $125 USD/hr', '$50-$123/hr', '$300 USD/task'."""
    if not pay_text:
        return None, None, ""
    t = pay_text.replace(",", "")
    unit = ""
    if re.search(r"/\s*hr|per hour|hourly", t, re.I):
        unit = "hr"
    elif re.search(r"/\s*task|per task", t, re.I):
        unit = "task"
    elif re.search(r"/\s*mo|per month|monthly", t, re.I):
        unit = "mo"
    elif re.search(r"/\s*(yr|year)|per year|annual", t, re.I):
        unit = "yr"
    body = t.split("USD")[0].split("/")[0]
    raw = re.findall(r"\$\s*(\d+(?:\.\d+)?)|(?<![\d.])(\d+(?:\.\d+)?)", body)
    nums = [float(a or b) for a, b in raw]
    if not nums:
        return None, None, unit
    if re.search(r"\bup to\b", t, re.I) and len(nums) == 1:
        return None, nums[0], unit
    if len(nums) >= 2:
        return min(nums[0], nums[1]), max(nums[0], nums[1]), unit
    return nums[0], nums[0], unit


# ---------------------------------------------------------------------------
# OpenTrain AI
# ---------------------------------------------------------------------------

def discover(session: requests.Session) -> dict[str, set[str]]:
    """Return {job_path: {sources...}} for candidate jobs."""
    found: dict[str, set[str]] = {}

    def add(path: str, source: str):
        if path.startswith("http"):
            m = JOB_PATH_RE.search(path)
            if not m:
                return
            path = path[path.index("/jobs/"):]
        if not path.endswith("/"):
            path += "/"
        found.setdefault(path, set()).add(source)

    for d in CORE_DOMAINS + BROAD_DOMAINS:
        h = get(session, f"{BASE}/jobs/domain/{d}/")
        if not h:
            continue
        paths = sorted(set(m.group(0) for m in JOB_PATH_RE.finditer(h)))
        for p in paths:
            slug = p.split("--")[0].strip("/").split("/")[-1]
            if d in CORE_DOMAINS or KEEP_SLUG_RE.search(slug):
                add(p, f"domain:{d}")
        print(f"  domain {d}: {len(paths)} listed")
        time.sleep(0.2)

    for q in SEARCH_QUERIES:
        url = f"{BASE}/.well-known/search?q=" + requests.utils.quote(q)
        txt = get(session, url)
        if not txt:
            continue
        refs = sorted(set(re.findall(r"https://www\.opentrain\.ai(/jobs/[a-z0-9\-]+--[a-z0-9]+/)", txt)))
        for r in refs:
            add(r, f"search:{q}")
        print(f"  search {q!r}: {len(refs)} job refs")
        time.sleep(0.25)

    return found


def parse_job(job_html: str, path: str, sources: set[str], first_seen: str) -> dict | None:
    s = job_html

    # ---- JSON-LD JobPosting ----
    posting = None
    for block in re.findall(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', s, re.S):
        try:
            data = json.loads(block)
        except Exception:
            continue
        nodes = data.get("@graph", [data]) if isinstance(data, dict) else data
        if isinstance(nodes, dict):
            nodes = [nodes]
        if isinstance(nodes, list):
            for node in nodes:
                if isinstance(node, dict) and node.get("@type") == "JobPosting":
                    posting = node
                    break
        if posting:
            break
    if not posting:
        return None

    title = clean_text(posting.get("title") or "")
    if not title or NEG_TITLE_RE.search(title):
        return None
    desc_html = posting.get("description") or ""
    desc_plain = clean_text(desc_html)
    date_posted = (posting.get("datePosted") or "")[:10]
    valid_through = (posting.get("validThrough") or "")[:10]

    # ---- facts from the page ----
    facts: dict[str, str] = {}
    for heading, value in re.findall(
        r'data-job-fact-heading[^>]*>(.*?)</h3>.*?data-job-fact-value[^>]*>(.*?)</p>', s, re.S
    ):
        k = clean_text(heading).rstrip(":").strip()
        v = clean_text(value)
        if k and v and k not in facts:
            facts[k] = v

    pay_text = facts.get("Pay", "")
    if not pay_text:
        m = re.search(r"Pay[:\s]*(?:is\s+)?(?:up to\s+)?(\$[\d,]+(?:\s*(?:to|-)\s*\$[\d,]+)?(?:\s*USD)?\s*(?:/hr|per hour)?(?:\s*equivalent)?)", desc_plain, re.I)
        pay_text = m.group(1).strip() if m else ""
    pay_min, pay_max, pay_unit = parse_pay(pay_text)
    hours = facts.get("Hours", "")
    engagement = facts.get("Engagement", "")
    where = facts.get("Where you can work", "")
    posted_text = facts.get("Posted", "")

    # ---- countries ----
    codes = list(dict.fromkeys(re.findall(r'data-country-code="([A-Z]{2})"', s)))
    if not codes:
        for req in posting.get("applicantLocationRequirements") or []:
            if isinstance(req, dict) and req.get("@type") == "Country" and req.get("name"):
                codes.append(str(req["name"]))
    us_ok = (not codes) or ("US" in codes) or ("United States" in codes)
    country_count = len(codes)
    if country_count == 1 and ("US" in codes or "United States" in codes):
        location_scope = "US only"
    elif country_count > 1:
        location_scope = f"{country_count} countries"
    else:
        location_scope = where or "Remote"

    # ---- description sections ----
    sections: dict[str, list[str]] = {}
    parts = re.split(r"<h3[^>]*>(.*?)</h3>", desc_html, flags=re.S | re.I)
    for i in range(1, len(parts) - 1, 2):
        head = clean_text(parts[i]).rstrip(":").strip()
        body = parts[i + 1]
        items = [clean_text(li) for li in re.findall(r"<li[^>]*>(.*?)</li>", body, flags=re.S | re.I)]
        items = [x for x in items if x]
        if not items:
            paras = [clean_text(p) for p in re.findall(r"<p[^>]*>(.*?)</p>", body, flags=re.S | re.I)]
            items = [x for x in paras if x]
        if head and items:
            sections[head] = items

    def find_section(*names) -> list[str]:
        for key in names:
            for h, items in sections.items():
                if key in h.lower():
                    return items
        return []

    work = find_section("the work", "responsibilities", "what you'll do", "what you will do", "overview")
    reqs = find_section("qualifications", "requirements", "what it pays and takes", "who you are")
    preferred = find_section("preferred", "nice to have", "bonus")
    how = find_section("how it works", "how to apply")

    # ---- meta description ----
    meta_desc = ""
    m = re.search(r'<meta[^>]*name=["\']description["\'][^>]*content=["\'](.*?)["\']', s, re.S | re.I)
    if m:
        meta_desc = clean_text(html.unescape(m.group(1)))
    summary = meta_desc or (work[0] if work else desc_plain[:200])

    is_core = any(src in {f"domain:{d}" for d in CORE_DOMAINS} for src in sources)
    sc = score_job(title, desc_plain, work, reqs, preferred, how, is_core=is_core)
    if not sc["keep"]:
        return None

    today = now_utc().date().isoformat()
    expired = bool(valid_through and valid_through < today)

    slug, job_id = path.strip("/").split("/")[-1].split("--", 1)
    public_url = f"{BASE}/jobs/{path.strip('/').split('/')[-1]}/"
    sources_sorted = sorted(sources)
    partner_apply = "apply on the company" in s.lower()
    apply_hint = "Apply via hiring partner (usually Handshake AI)" if partner_apply else "Apply on OpenTrain"

    return {
        "id": job_id,
        "slug": slug,
        "title": title,
        "url": public_url,
        "source": "OpenTrain AI",
        "sources": sources_sorted,
        "company": "",
        "posted": date_posted,
        "posted_text": posted_text,
        "valid_through": valid_through,
        "expired": expired,
        "pay_text": pay_text,
        "pay_min": pay_min,
        "pay_max": pay_max,
        "pay_unit": pay_unit,
        "hours": hours or "Not listed",
        "engagement": engagement or "Contract",
        "location_scope": location_scope,
        "country_codes": codes[:80],
        "countries_count": country_count,
        "us_ok": us_ok,
        "summary": summary,
        "work": work[:10],
        "requirements": reqs[:14],
        "preferred": preferred[:8],
        "how_to_apply": how[:3],
        "tags": sc["tags"],
        "degree_required": sc["degree_required"],
        "ai_experience_required": sc["ai_experience_required"],
        "no_ai_experience_needed": sc["no_ai_experience_needed"],
        "python_mentioned": sc["python_mentioned"],
        "relevance": sc["relevance"],
        "match": sc["match"],
        "apply_hint": apply_hint,
        "partner_apply": partner_apply,
        "also_sources": [],
        "first_seen": first_seen,
        "last_seen": iso(now_utc()),
        "active": True,
    }


def scrape_opentrain(session: requests.Session, prev: dict[str, dict], run_iso: str, workers: int):
    print("Discovering jobs on OpenTrain ...")
    found = discover(session)
    print(f"Candidates: {len(found)} unique job pages")

    active: list[dict] = []
    inactive: list[dict] = []
    not_us = 0
    expired_ct = 0

    def work(path: str):
        page = get(session, f"{BASE}{path}")
        if not page:
            return ("failed", path, None)
        jid = path.rstrip("/").split("--")[-1]
        rec = prev.get(jid)
        fs = (rec.get("first_seen") if rec else None) or run_iso
        job = parse_job(page, path, found[path], fs)
        return ("ok", path, job)

    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        for kind, path, job in ex.map(work, sorted(found)):
            if kind != "ok" or not job:
                continue
            if not job["us_ok"]:
                not_us += 1
                continue
            if job["expired"]:
                expired_ct += 1
                old = prev.get(job["id"])
                if old:
                    old = dict(old)
                    old["active"] = False
                    old["expired"] = True
                    old["also_sources"] = old.get("also_sources") or []
                    inactive.append(old)
                continue
            active.append(job)
    print(f"OpenTrain: {len(active)} active, skipped {not_us} non-US, {expired_ct} expired")
    return active, inactive, not_us, expired_ct


# ---------------------------------------------------------------------------
# Micro1
# ---------------------------------------------------------------------------

def _micro1_parse_page(page_html: str, url: str, first_seen: str) -> dict | None:
    flight = rsc_flight_text(page_html)
    if not flight:
        return None
    jp = extract_jobposting_json(flight)
    data: dict = {}
    s_i = flight.find('"job_status"')
    if s_i >= 0:
        d_i = flight.rfind('"data":{', 0, s_i)
        if d_i >= 0:
            st = d_i + len('"data":')
            raw = _balanced_json_at(flight, st)
            if raw:
                try:
                    data = json.loads(raw)
                except Exception:
                    data = {}
    status = str(data.get("job_status") or "").strip().lower()
    if status and status != "open":
        return None
    title = clean_text((data.get("job_role_name") or (jp or {}).get("title") or ""))
    if not title:
        return None
    job_uuid = url.rstrip("/").rsplit("/", 1)[-1]
    cid = str(data.get("client_job_id") or "")
    if cid and cid != job_uuid:
        return None

    countries: list[str] = []
    if jp:
        for req in jp.get("applicantLocationRequirements") or []:
            if isinstance(req, dict) and req.get("name"):
                countries.append(str(req["name"]))
    location_scope, us_ok = scope_from_countries(countries)
    if len(countries) == 0 and jp and jp.get("jobLocationType") == "TELECOMMUTE":
        location_scope = "Remote"

    hr = data.get("ideal_hourly_rate") or {}
    pay_min = pay_max = None
    pay_unit = ""
    pay_text = ""
    if isinstance(hr, dict) and (hr.get("min") is not None or hr.get("max") is not None):
        try:
            pay_min = float(hr["min"]) if hr.get("min") is not None else None
            pay_max = float(hr["max"]) if hr.get("max") is not None else None
        except Exception:
            pay_min = pay_max = None
        if pay_min is not None or pay_max is not None:
            pay_unit = "hr"
            pay_text = format_pay_text(pay_min, pay_max, "hr")
    if not pay_text:
        for key, unit in (("ideal_monthly_salary_min", "mo"), ("ideal_monthly_salary_max", "mo"),
                          ("ideal_yearly_compensation", "yr")):
            v = data.get(key)
            if v not in (None, "", 0):
                try:
                    val = float(v)
                    pay_unit = unit
                    pay_text = format_pay_text(val, val, unit)
                    pay_min = pay_max = val
                    break
                except Exception:
                    pass

    posted = ((jp or {}).get("datePosted") or str(data.get("create_datetime") or "")[:10])[:10]
    valid_through = ""
    vt = (jp or {}).get("validThrough") or ""
    if vt:
        vt_date = str(vt)[:10]
        try:
            if dt.date.fromisoformat(vt_date) >= now_utc().date():
                valid_through = vt_date
        except Exception:
            pass

    desc_html = (jp or {}).get("description") or ""
    blocks = html_to_blocks(desc_html)
    intro, work, reqs, pref, how = split_sections(blocks)
    if not reqs and data.get("required_skills"):
        skills = [clean_text(str(s)) for s in data["required_skills"] if str(s).strip()]
        if skills:
            reqs = ["Skills: " + ", ".join(skills)]
    desc_plain = " ".join(t for _, t in blocks)
    summary = make_summary(intro, work, desc_plain)
    hours = clean_text(str((jp or {}).get("workHours") or "")) or "Not listed"
    return finalize_job(
        jid=f"micro1-{job_uuid}",
        slug=f"micro1-{job_uuid}",
        title=title,
        url=url,
        source="Micro1",
        sources=["micro1:sitemap"],
        company="Micro1",
        posted=posted,
        valid_through=valid_through,
        expired=False,
        pay_text=pay_text,
        pay_min=pay_min,
        pay_max=pay_max,
        pay_unit=pay_unit,
        hours=hours,
        engagement="Contract",
        location_scope=location_scope,
        country_codes=countries,
        us_ok=us_ok,
        summary=summary,
        work=work,
        requirements=reqs,
        preferred=pref,
        how_to_apply=how,
        desc_plain=desc_plain,
        apply_hint="Apply on Micro1",
        partner_apply=False,
        first_seen=first_seen,
        require_title_hit=True,
    )


def scrape_micro1(session: requests.Session, prev: dict[str, dict], run_iso: str, workers: int):
    sm = get(session, f"{MICRO1_BASE}/sitemap.xml")
    if not sm:
        print("Micro1: sitemap unavailable", file=sys.stderr)
        return None
    urls = [u for u in re.findall(r"<loc>(.*?)</loc>", sm) if "/post/" in u]
    if not urls:
        print("Micro1: sitemap returned no job URLs", file=sys.stderr)
        return None

    def work(url: str):
        page = get(session, url)
        if not page:
            return None
        jid = "micro1-" + url.rstrip("/").rsplit("/", 1)[-1]
        fs = (prev.get(jid) or {}).get("first_seen") or run_iso
        try:
            return _micro1_parse_page(page, url, fs)
        except Exception as e:
            print(f"  ! micro1 parse error {url}: {e}", file=sys.stderr)
            return None

    out = []
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        for job in ex.map(work, urls):
            if job:
                out.append(job)
    print(f"Micro1: {len(urls)} posts scanned, {len(out)} relevant active")
    return out


# ---------------------------------------------------------------------------
# Mercor
# ---------------------------------------------------------------------------

def _mercor_location(listing: dict) -> tuple[bool, str, list[str]]:
    """Return (us_ok, location_scope, country_codes)."""
    codes: list[str] = []
    for key in ("eligibleResidenceLocation", "eligibleLocation"):
        arr = listing.get(key) or []
        if arr:
            codes = [str(x).upper() for x in arr if str(x).strip()]
            break
    if codes:
        us_ok = any(c in ("USA", "US") for c in codes)
        if not us_ok:
            return False, "", codes
        if len(codes) == 1:
            return True, "US only", codes
        return True, f"{len(codes)} countries", codes
    for key in ("ineligibleResidenceLocation", "ineligibleLocation"):
        arr = listing.get(key) or []
        if arr and any(str(x).upper() in ("USA", "US") for x in arr):
            return False, "", []

    loc = str(listing.get("location") or "").strip()
    if not loc:
        return True, "Remote", []
    l = loc.lower()
    us_tokens = bool(re.search(r"\b(united states|u\.?s\.?(?:a\.?)?|usa)\b", l)) or "bay area, ca" in l or "us-based" in l or "us market" in l
    has_remote = "remote" in l
    if us_tokens:
        other = re.search(
            r"worldwide|global|preferred|open|canada|europe|uk\b|london|india|asia|africa|latin|"
            r"south america|mexico|brazil|germany|france|spain|australia|japan|singapore", l)
        if not other:
            return True, "US only", ["US"]
        return True, loc, ["US"]
    if has_remote:
        m = re.search(r"remote\s*[\(\-–—]\s*([^)]+)", l)
        if m:
            detail = m.group(1)
            if re.search(r"preferred|worldwide|global|open", detail):
                return True, loc, []
            return False, "", []
        return True, loc, []
    if l in ("us", "usa", "u.s.", "u.s.a."):
        return True, "US only", ["US"]
    return False, "", []


def _mercor_pay(listing: dict) -> tuple[float | None, float | None, str, str]:
    mn = listing.get("rateMin")
    mx = listing.get("rateMax")
    try:
        mn = float(mn) if mn is not None else None
        mx = float(mx) if mx is not None else None
    except Exception:
        mn = mx = None
    freq = str(listing.get("payRateFrequency") or "").lower()
    unit = {"hourly": "hr", "per-task": "task", "one-time": "task", "yearly": "yr", "monthly": "mo", "daily": "day"}.get(freq, "")
    if unit == "yr" and mn and mx and mn < 1000 and mx < 1000:
        unit = "hr"
    pay_text = format_pay_text(mn, mx, unit) if (mn is not None or mx is not None) else ""
    return mn, mx, unit, pay_text


def _mercor_parse_listing(listing: dict, first_seen: str) -> dict | None:
    if str(listing.get("status") or "").lower() != "active" or listing.get("deletedAt") or listing.get("disableApplications"):
        return None
    title = clean_text(str(listing.get("title") or ""))
    if not title:
        return None
    us_ok, location_scope, country_codes = _mercor_location(listing)
    if not us_ok:
        return None

    md = str(listing.get("description") or "")
    blocks = markdown_to_blocks(md)
    intro, work, reqs, pref, how = split_sections(blocks)
    desc_plain = " ".join(t for _, t in blocks)

    mn, mx, unit, pay_text = _mercor_pay(listing)
    posted = str(listing.get("postedAt") or listing.get("createdAt") or "")[:10]
    hpw = listing.get("hoursPerWeek")
    commitment = str(listing.get("commitment") or "").strip().lower()
    hours = "Not listed"
    if hpw:
        try:
            hpw_i = int(float(hpw))
            if commitment == "part-time":
                hours = f"Up to {hpw_i} hours a week"
            else:
                hours = f"{hpw_i} hours a week"
        except Exception:
            pass
    eng_map = {"part-time": "Part-time", "full-time": "Full-time", "hourly": "Hourly contract", "task-based": "Task-based contract"}
    engagement = eng_map.get(commitment, "Contract")
    listing_id = str(listing.get("listingId") or "")
    if not listing_id:
        return None
    slug_part = re.sub(r"[^a-z0-9]+", "-", title.lower().replace("&", " ")).strip("-") or "role"
    url = f"https://work.mercor.com/jobs/{listing_id}/{slug_part}"
    summary = make_summary(intro, work, desc_plain)
    if not summary:
        summary = make_summary([], [], desc_plain)
    return finalize_job(
        jid=f"mercor-{listing_id}",
        slug=listing_id,
        title=title,
        url=url,
        source="Mercor",
        sources=["mercor:jobs"],
        company="Mercor",
        posted=posted,
        valid_through="",
        expired=False,
        pay_text=pay_text,
        pay_min=mn,
        pay_max=mx,
        pay_unit=unit,
        hours=hours,
        engagement=engagement,
        location_scope=location_scope,
        country_codes=country_codes,
        us_ok=us_ok,
        summary=summary,
        work=work,
        requirements=reqs,
        preferred=pref,
        how_to_apply=how,
        desc_plain=desc_plain,
        apply_hint="Apply on Mercor",
        partner_apply=False,
        first_seen=first_seen,
        require_title_hit=True,
    )


def scrape_mercor(session: requests.Session, prev: dict[str, dict], run_iso: str):
    page = get(session, MERCOR_JOBS_URL, timeout=40)
    if not page:
        print("Mercor: jobs page unavailable", file=sys.stderr)
        return None
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    if not m:
        print("Mercor: __NEXT_DATA__ not found", file=sys.stderr)
        return None
    try:
        nd = json.loads(m.group(1))
    except Exception as e:
        print(f"Mercor: could not parse __NEXT_DATA__: {e}", file=sys.stderr)
        return None
    listings: list = []
    queries = nd.get("props", {}).get("pageProps", {}).get("dehydratedState", {}).get("queries", []) or []
    for q in queries:
        data = (q.get("state") or {}).get("data")
        if isinstance(data, dict) and isinstance(data.get("listings"), list) and len(data["listings"]) > len(listings):
            listings = data["listings"]
    out = []
    skipped_non_us = 0
    for listing in listings:
        if not isinstance(listing, dict):
            continue
        us_ok, _, _ = _mercor_location(listing)
        if not us_ok:
            skipped_non_us += 1
            continue
        jid = f"mercor-{listing.get('listingId') or ''}"
        fs = (prev.get(jid) or {}).get("first_seen") or run_iso
        try:
            job = _mercor_parse_listing(listing, fs)
        except Exception as e:
            print(f"  ! mercor parse error {jid}: {e}", file=sys.stderr)
            job = None
        if job:
            out.append(job)
    print(f"Mercor: {len(listings)} listings scanned, {len(out)} relevant active (skipped {skipped_non_us} non-US)")
    return out


# ---------------------------------------------------------------------------
# Meridial (Greenhouse board "agency")
# ---------------------------------------------------------------------------

def _meridial_location(loc_name: str) -> tuple[bool, str]:
    l = str(loc_name or "").strip()
    ll = l.lower()
    if "united states" in ll or ll in ("us", "usa", "u.s.", "u.s.a."):
        return True, "US only"
    if "world wide" in ll or "worldwide" in ll or ll in ("remote", "remote - worldwide", "global - remote"):
        return True, "Worldwide"
    if "remote" in ll and ("world" in ll or "global" in ll):
        return True, "Worldwide"
    return False, ""


def scrape_meridial(session: requests.Session, prev: dict[str, dict], run_iso: str):
    txt = get(session, MERIDIAL_BOARD_API, timeout=60)
    if not txt:
        print("Meridial: Greenhouse API unavailable", file=sys.stderr)
        return None
    try:
        data = json.loads(txt)
    except Exception as e:
        print(f"Meridial: could not parse Greenhouse JSON: {e}", file=sys.stderr)
        return None
    jobs = data.get("jobs") or []
    # Group by normalized title; keep only US-eligible locations.
    groups: dict[str, list[dict]] = {}
    skipped_non_us = 0
    for j in jobs:
        if not isinstance(j, dict):
            continue
        loc = (j.get("location") or {}).get("name") if isinstance(j.get("location"), dict) else str(j.get("location") or "")
        us_ok, scope = _meridial_location(loc)
        if not us_ok:
            skipped_non_us += 1
            continue
        key = title_key(str(j.get("title") or ""))
        if not key:
            continue
        item = dict(j)
        item["_scope"] = scope
        groups.setdefault(key, []).append(item)

    out = []
    for key, variants in groups.items():
        # Prefer a US-only posting over a Worldwide one, then higher data completeness.
        variants.sort(key=lambda x: (0 if x.get("_scope") == "US only" else 1))
        j = variants[0]
        jid = f"meridial-{j.get('id')}"
        fs = (prev.get(jid) or {}).get("first_seen") or run_iso
        try:
            title = clean_text(str(j.get("title") or ""))
            content = html.unescape(str(j.get("content") or ""))
            blocks = html_to_blocks(content)
            intro, work, reqs, pref, how = split_sections(blocks)
            desc_plain = " ".join(t for _, t in blocks)
            summary = make_summary(intro, work, desc_plain)
            mn, mx, unit, pay_text = parse_pay_fragment(desc_plain)
            hours = extract_hours(desc_plain)
            posted = str(j.get("first_published") or j.get("updated_at") or "")[:10]
            job = finalize_job(
                jid=jid,
                slug=str(j.get("id") or key),
                title=title,
                url=str(j.get("absolute_url") or ""),
                source="Meridial",
                sources=["greenhouse:agency"],
                company="Meridial",
                posted=posted,
                valid_through="",
                expired=False,
                pay_text=pay_text,
                pay_min=mn,
                pay_max=mx,
                pay_unit=unit,
                hours=hours,
                engagement="Contract",
                location_scope=j.get("_scope") or "Remote",
                country_codes=["US"] if j.get("_scope") == "US only" else [],
                us_ok=True,
                summary=summary,
                work=work,
                requirements=reqs,
                preferred=pref,
                how_to_apply=how,
                desc_plain=desc_plain,
                apply_hint="Apply on Meridial (Greenhouse)",
                partner_apply=False,
                first_seen=fs,
                require_title_hit=True,
            )
        except Exception as e:
            print(f"  ! meridial parse error {jid}: {e}", file=sys.stderr)
            job = None
        if job:
            out.append(job)
    print(f"Meridial: {len(jobs)} Greenhouse posts, {len(groups)} US-eligible title groups, {len(out)} relevant active (skipped {skipped_non_us} non-US)")
    return out


# ---------------------------------------------------------------------------
# AlignList (aggregator - used for companies not scraped directly)
# ---------------------------------------------------------------------------

def _strip_tracking(url: str) -> str:
    try:
        parts = urlsplit(url)
        drop = {"ref", "referral", "referralcode", "referral_code", "utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term"}
        q = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k.lower() not in drop]
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(q), ""))
    except Exception:
        return url


def _alignlist_parse_page(page_html: str, href: str, cats: set[str], first_seen: str) -> dict | None:
    flight = rsc_flight_text(page_html)
    if not flight:
        return None
    jp = extract_jobposting_json(flight)
    if not jp:
        return None
    title = clean_text(str(jp.get("title") or ""))
    if not title:
        return None
    org = jp.get("hiringOrganization") or {}
    company = clean_text(str(org.get("name") if isinstance(org, dict) else org or ""))
    if company.lower() in DIRECT_COMPANIES:
        return None
    countries: list[str] = []
    for req in jp.get("applicantLocationRequirements") or []:
        if isinstance(req, dict) and req.get("name"):
            countries.append(str(req["name"]))
    location_scope, us_ok = scope_from_countries(countries)
    if not countries:
        location_scope = "Remote"
    if not us_ok:
        return None

    m = re.search(r'"applyUrl"\s*:\s*"(https?://[^"]+)"', flight)
    apply_url = _strip_tracking(m.group(1)) if m else ""
    page_url = f"{ALIGNLIST_BASE}{href}"
    url = apply_url or page_url

    pay_min = pay_max = None
    pay_unit = ""
    pay_text = ""
    bs = jp.get("baseSalary")
    if isinstance(bs, dict):
        val = bs.get("value") if isinstance(bs.get("value"), dict) else {}
        try:
            if val.get("minValue") is not None:
                pay_min = float(val["minValue"])
            if val.get("maxValue") is not None:
                pay_max = float(val["maxValue"])
            if pay_min is None and pay_max is None and val.get("value") is not None:
                pay_min = pay_max = float(val["value"])
        except Exception:
            pay_min = pay_max = None
        unit_text = str(val.get("unitText") or "").upper()
        pay_unit = {"HOUR": "hr", "DAY": "day", "MONTH": "mo", "YEAR": "yr", "TASK": "task"}.get(unit_text, unit_text.lower())
        if pay_min is not None or pay_max is not None:
            pay_text = format_pay_text(pay_min, pay_max, pay_unit)

    desc_html = str(jp.get("description") or "")
    blocks = html_to_blocks(desc_html)
    intro, work, reqs, pref, how = split_sections(blocks)
    desc_plain = " ".join(t for _, t in blocks)
    if not pay_text:
        mn, mx, unit, pay_text = parse_pay_fragment(desc_plain)
        if pay_text:
            pay_min, pay_max, pay_unit = mn, mx, unit
    summary = make_summary(intro, work, desc_plain)
    hours = extract_hours(desc_plain)
    posted = str(jp.get("datePosted") or "")[:10]
    emp = str(jp.get("employmentType") or "").upper()
    engagement = {"CONTRACTOR": "Contract", "FULL_TIME": "Full-time", "PART_TIME": "Part-time", "TEMPORARY": "Temporary", "INTERN": "Internship"}.get(emp, "Contract")

    slug = href.rstrip("/").rsplit("/", 1)[-1]
    apply_hint = f"Apply on {company} (found via AlignList)" if apply_url else "Open listing on AlignList"
    return finalize_job(
        jid=f"alignlist-{slug}",
        slug=slug,
        title=title,
        url=url,
        source="AlignList",
        sources=sorted(f"alignlist:{c}" for c in cats),
        company=company,
        posted=posted,
        valid_through="",
        expired=False,
        pay_text=pay_text,
        pay_min=pay_min,
        pay_max=pay_max,
        pay_unit=pay_unit,
        hours=hours,
        engagement=engagement,
        location_scope=location_scope,
        country_codes=countries,
        us_ok=us_ok,
        summary=summary,
        work=work,
        requirements=reqs,
        preferred=pref,
        how_to_apply=how,
        desc_plain=desc_plain,
        apply_hint=apply_hint,
        partner_apply=False,
        first_seen=first_seen,
        require_title_hit=True,
    )


def scrape_alignlist(session: requests.Session, prev: dict[str, dict], run_iso: str, workers: int):
    cards: dict[str, dict] = {}
    for cat in ALIGNLIST_CATEGORIES:
        page = get(session, f"{ALIGNLIST_BASE}/{cat}-jobs")
        if not page:
            continue
        items = re.findall(
            r'href="(/jobs/[^"]+)"[^>]*>.*?<h3[^>]*>(.*?)</h3>\s*<p[^>]*>(.*?)</p>',
            page, re.S)
        n_new = 0
        for href, t_html, c_html in items:
            company = clean_text(c_html)
            if company.lower() in DIRECT_COMPANIES:
                continue
            rec = cards.setdefault(href, {"cats": set(), "company": company, "title": clean_text(t_html)})
            if cat not in rec["cats"]:
                rec["cats"].add(cat)
                n_new += 1
        print(f"  alignlist {cat}: {len(items)} cards ({n_new} new)")
        time.sleep(0.15)

    if not cards:
        print("AlignList: no job cards found", file=sys.stderr)
        return None

    def work(href: str):
        page = get(session, f"{ALIGNLIST_BASE}{href}")
        if not page:
            return None
        rec = cards[href]
        jid = "alignlist-" + href.rstrip("/").rsplit("/", 1)[-1]
        fs = (prev.get(jid) or {}).get("first_seen") or run_iso
        try:
            return _alignlist_parse_page(page, href, rec["cats"], fs)
        except Exception as e:
            print(f"  ! alignlist parse error {href}: {e}", file=sys.stderr)
            return None

    parsed: list[dict] = []
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        for job in ex.map(work, sorted(cards)):
            if job:
                parsed.append(job)

    # Collapse country variants of the same role (same company + normalized title).
    groups: dict[tuple[str, str], list[dict]] = {}
    for job in parsed:
        key = ((job.get("company") or "").lower(), title_key(job["title"]))
        groups.setdefault(key, []).append(job)
    out: list[dict] = []
    for key, variants in groups.items():
        variants.sort(key=lambda j: (
            0 if j.get("location_scope") == "US only" else 1,
            -(j.get("pay_max") or -1),
        ))
        out.append(variants[0])
    print(f"AlignList: {len(cards)} detail pages fetched, {len(parsed)} relevant, {len(out)} after collapsing duplicates")
    return out


# ---------------------------------------------------------------------------
# Dedupe / merge helpers
# ---------------------------------------------------------------------------

_TITLE_STOPWORDS = {"and", "the", "of", "a", "an", "for", "in", "to", "with", "or"}


def title_key(t: str) -> str:
    """Order-insensitive normalized title used to spot the same role across sources."""
    t = re.sub(r"\s*\([A-Z]{2,6}\)\s*", " ", t or "")
    t = clean_text(t).lower().replace("&", " and ")
    words = [w for w in re.split(r"[^a-z0-9]+", t) if w and w not in _TITLE_STOPWORDS]
    return " ".join(sorted(words))


def merge_into(primary: dict, other: dict) -> dict:
    names = set(primary.get("also_sources") or [])
    if other.get("source") and other["source"] != primary.get("source"):
        names.add(other["source"])
    names |= set(other.get("also_sources") or [])
    names.discard(primary.get("source"))
    primary["also_sources"] = sorted(n for n in names if n)
    try:
        if other.get("first_seen") and other["first_seen"] < primary.get("first_seen", "9999"):
            primary["first_seen"] = other["first_seen"]
    except Exception:
        pass
    return primary


def dedupe_jobs(jobs: list[dict]) -> list[dict]:
    """Collapse duplicates across sources by normalized title.

    Different named companies with the same generic title are kept separate; an
    unnamed OpenTrain copy is merged with whichever source lists the same role.
    Within a duplicate group the higher-paying copy is kept as the primary.
    """
    groups: list[list[dict]] = []
    by_key: dict[str, list[list[dict]]] = {}
    for job in jobs:
        tk = title_key(job.get("title", "")) or f"__id__{job.get('id')}"
        company = (job.get("company") or "").strip().lower()
        target = None
        for g in by_key.get(tk, []):
            comps = {(j.get("company") or "").strip().lower() for j in g if (j.get("company") or "").strip()}
            if not company or not comps or company in comps:
                target = g
                break
        if target is None:
            g = [job]
            groups.append(g)
            by_key.setdefault(tk, []).append(g)
        else:
            target.append(job)
    out: list[dict] = []
    for g in groups:
        primary = g[0]
        for other in g[1:]:
            if (other.get("pay_max") or -1) > (primary.get("pay_max") or -1):
                primary = merge_into(other, primary)
            else:
                primary = merge_into(primary, other)
        out.append(primary)
    return out


# ---------------------------------------------------------------------------
# Persistence / main
# ---------------------------------------------------------------------------

def load_previous(path: str) -> dict[str, dict]:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return {j["id"]: j for j in data.get("jobs", [])}
    except Exception as e:
        print(f"  ! could not read previous data: {e}", file=sys.stderr)
        return {}


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="docs/data/jobs.json")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--max-age-days", type=int, default=21, help="keep inactive jobs this long")
    ap.add_argument("--no-keep-archived", action="store_true", help="when set, archived jobs are not written")
    ap.add_argument("--sources", default="opentrain,micro1,mercor,meridial,alignlist",
                    help="comma-separated subset of sources (default: all)")
    args = ap.parse_args()
    enabled = {s.strip().lower() for s in args.sources.split(",") if s.strip()}

    out_path = args.out
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    prev = load_previous(out_path)
    run_at = now_utc()
    run_iso = iso(run_at)
    session = make_session()

    active_jobs: list[dict] = []
    inactive_results: list[dict] = []
    skipped_not_us = 0
    skipped_expired = 0

    source_meta = {
        "micro1": ("micro1-", "Micro1"),
        "mercor": ("mercor-", "Mercor"),
        "meridial": ("meridial-", "Meridial"),
        "alignlist": ("alignlist-", "AlignList"),
    }

    def carried_forward(name: str) -> list[dict]:
        """When a source is unreachable (e.g. blocked from CI IPs), keep its last-known leads active."""
        prefix, label = source_meta.get(name, ("", ""))
        out = []
        for jid, old in prev.items():
            if old.get("source") == label or str(jid).startswith(prefix):
                if old.get("active"):
                    o = dict(old)
                    o["active"] = True
                    o["stale"] = False
                    o["source_carried"] = True
                    out.append(o)
        return out

    def run_source(name: str, fn):
        if name not in enabled:
            return []
        t0 = time.time()
        try:
            res = fn()
        except Exception as e:
            print(f"! {name} failed: {e}", file=sys.stderr)
            res = None
        print(f"  ({name} finished in {time.time() - t0:.1f}s)")
        if res is None:
            carried = carried_forward(name)
            if carried:
                print(f"  {name}: source unavailable - carrying forward {len(carried)} previous lead(s)")
            return carried
        return res

    if "opentrain" in enabled:
        try:
            ot_active, ot_inactive, ot_not_us, ot_expired = scrape_opentrain(session, prev, run_iso, args.workers)
            active_jobs.extend(ot_active)
            inactive_results.extend(ot_inactive)
            skipped_not_us += ot_not_us
            skipped_expired += ot_expired
        except Exception as e:
            print(f"! opentrain failed: {e}", file=sys.stderr)

    micro1_jobs = run_source("micro1", lambda: scrape_micro1(session, prev, run_iso, args.workers))
    active_jobs.extend(micro1_jobs)

    mercor_jobs = run_source("mercor", lambda: scrape_mercor(session, prev, run_iso))
    active_jobs.extend(mercor_jobs)

    meridial_jobs = run_source("meridial", lambda: scrape_meridial(session, prev, run_iso))
    active_jobs.extend(meridial_jobs)

    alignlist_jobs = run_source("alignlist", lambda: scrape_alignlist(session, prev, run_iso, args.workers))
    active_jobs.extend(alignlist_jobs)

    active_jobs = dedupe_jobs(active_jobs)
    results: list[dict] = list(active_jobs) + inactive_results

    # Merge inactive history (jobs seen before but not in this crawl)
    seen_ids = {j["id"] for j in results}
    cutoff = run_at - dt.timedelta(days=args.max_age_days)
    if not args.no_keep_archived:
        for jid, old in prev.items():
            if jid in seen_ids:
                continue
            try:
                last = dt.datetime.fromisoformat(old.get("last_seen", "").replace("Z", "+00:00"))
            except Exception:
                continue
            if last >= cutoff:
                o = dict(old)
                o["active"] = False
                o["stale"] = True
                o.setdefault("also_sources", [])
                results.append(o)

    results.sort(key=lambda j: (j.get("active", False), j.get("match", 0), j.get("posted", "")), reverse=True)

    active = [j for j in results if j.get("active")]
    new_count = sum(1 for j in active if j.get("first_seen") == run_iso)
    by_source: dict[str, int] = {}
    for j in active:
        by_source[j.get("source", "?")] = by_source.get(j.get("source", "?"), 0) + 1
    payload = {
        "meta": {
            "generated_at": run_iso,
            "generator": "gig-radar-scraper",
            "source": "OpenTrain AI, Micro1, Mercor, Meridial (Invisible), and AlignList public job listings",
            "by_source": by_source,
            "active_count": len(active),
            "new_count": new_count,
            "total_count": len(results),
            "skipped_not_us": skipped_not_us,
            "skipped_expired": skipped_expired,
        },
        "jobs": results,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print(f"Wrote {out_path}: {len(active)} active ({new_count} new), {len(results)} total, skipped {skipped_not_us} non-US, {skipped_expired} expired")
    print(f"  by source: {by_source}")
    for j in active[:24]:
        flag = "NEW" if j.get("first_seen") == run_iso else "   "
        print(f"  [{j.get('match', 0):>3}] {flag} {j['title'][:52]:<52} | {str(j.get('source',''))[:10]:<10} | {str(j.get('pay_text',''))[:20]:<20} | {str(j.get('location_scope',''))[:14]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
