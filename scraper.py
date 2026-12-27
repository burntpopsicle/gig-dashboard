#!/usr/bin/env python3
"""
Gig Radar scraper
-----------------
Pulls geospatial / GIS / survey / LiDAR / environmental AI-training job listings
from OpenTrain AI's public pages (which mirror openings from Handshake AI and
other partners) and writes docs/data/jobs.json for the static dashboard.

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

import requests

BASE = "https://www.opentrain.ai"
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
    r"environment|geolog|geoscien|earth|climate|renewable|utilit|easement|property|land|bim|"
    r"revit|construction|infrastructure|agricultur|ocean|atmos|terrain|hydro|storm|coastal|"
    r"marine|mining|energy|solar|wind|pipeline|transportation|zoning|parcel|urban|planning|"
    r"sketchup|trimble|surveyor)"
)

TITLE_TERMS = [
    "geospatial", "gis", "arcgis", "qgis", "survey", "surveyor", "surveying", "lidar",
    "photogrammetry", "photogrammetrist", "photogrammetric", "cartography", "cartographer",
    "cartographic", "mapping", "map", "maps", "spatial", "drone", "drones", "uas",
    "remote sensing", "cad", "autocad", "civil", "environmental", "geology", "geologist",
    "geoscience", "geoscientist", "geoscientists", "earth observation", "climate", "renewable",
    "utility", "utilities", "easement", "property", "land", "bim", "revit", "construction",
    "infrastructure", "agriculture", "ocean", "atmosphere", "marine", "terrain", "hydrology",
    "stormwater", "coastal", "solar", "wind", "pipeline", "transportation", "zoning", "parcel",
    "parcels", "urban", "planning", "sketchup", "trimble", "geospatial", "geomatics", "geodesy",
]

DESC_TERMS = [
    "geospatial", "gis", "arcgis", "qgis", "lidar", "photogrammetry", "photogrammetric",
    "cartography", "cartographer", "cartographic", "remote sensing", "geomatics", "cadastral",
    "surveyor", "surveying", "land survey", "land surveys", "easement", "easements", "parcel",
    "parcels", "autocad", "civil engineering", "civil 3d", "drone", "drones", "uas",
    "spatial analysis", "spatial data", "mapping", "topographic", "topography", "orthophoto",
    "orthophotos", "point cloud", "point clouds", "coordinate system", "coordinate reference",
    "map projection", "map projections", "georeferencing", "georeferenced", "geodatabase",
    "geodatabases", "environmental", "geology", "geospatial data", "gps", "gnss", "utility",
    "utilities", "renewable energy", "solar", "wind", "stormwater", "hydrology", "site plan",
    "right-of-way", "right of way", "zoning", "land development", "construction",
    "earth observation", "satellite imagery", "aerial imagery", "aerial photograph",
    "aerial photographs", "bim", "revit", "infrastructure", "water resources", "wastewater",
    "transmission line", "substation", "geodesy", "geodetic", "photogrammetrists",
]

# Titles that are clearly outside the geospatial/civil/survey lane even if a keyword sneaks in.
NEG_TITLE_RE = re.compile(
    r"(?<![a-z0-9])("
    r"cargo|draft surveyor|cargo condition|drilling|directional surveyor|statistician|actuarial|"
    r"property law|real estate|legal|attorney|cbrn|teacher|teachers|education specialist|tutor|"
    r"recruiter|nurse|medical|clinical|agriculture expert|crop|auction|protection engineer|"
    r"atmospheric science|wildlife|fisheries|ecologist|nuclear|aerospace|automotive|robotics|"
    r"manufacturing|mechanical|electrical|petroleum|reservoir|well cost|accountant|tax|finance|"
    r"financial|deployment strategist|strategist|enterprise ai|sensors, electronics|claims|fraud|"
    r"insurance|supply chain|human data manager|fantasy|video creator|sales|marketing|hr |"
    r"project manager|program manager|product manager|trader|"
    r"customer service|billing|coding|transcription|truck|delivery|warehouse|security guard"
    r")(?![a-z0-9])",
    re.I,
)

TAG_RULES = {
    "GIS": ["gis", "geospatial", "arcgis", "qgis", "geodatabase", "geodatabases", "spatial analysis", "spatial data", "mapping", "cartography", "cartographic", "map projection", "coordinate system", "georeferencing", "remote sensing"],
    "Survey / Civil": ["survey", "surveyor", "surveying", "land survey", "civil", "civil engineering", "civil 3d", "easement", "easements", "parcel", "parcels", "cadastral", "right-of-way", "right of way", "zoning", "land development", "site plan", "topographic", "topography"],
    "LiDAR / UAS": ["lidar", "photogrammetry", "photogrammetric", "photogrammetrist", "drone", "drones", "uas", "point cloud", "point clouds", "remote sensing", "aerial imagery", "aerial photograph", "aerial photographs", "orthophoto", "satellite imagery", "earth observation"],
    "Environmental": ["environmental", "geology", "geoscience", "geoscientist", "climate", "ocean", "atmosphere", "hydrology", "stormwater", "sustainability", "ecology", "water resources", "wastewater", "geodesy"],
    "Energy / Utilities": ["renewable", "renewable energy", "solar", "wind", "utility", "utilities", "energy", "substation", "transmission line", "pipeline"],
    "CAD / BIM": ["cad", "autocad", "civil 3d", "bim", "revit", "microstation", "sketchup", "trimble", "3ds max"],
}

# Extra match weight for a GIS / land-survey / LiDAR / drone profile (like Michael's).
PROFILE_BONUS = {
    "arcgis": 4, "arcgis pro": 4, "qgis": 2, "gis": 3, "geospatial": 3, "survey": 3, "surveyor": 3,
    "surveying": 3, "land survey": 3, "lidar": 3, "photogrammetry": 3, "photogrammetric": 2,
    "pix4d": 2, "drone": 2, "drones": 2, "uas": 2, "mapping": 2, "cartography": 2,
    "cartographer": 2, "civil engineering": 2, "environmental": 2, "remote sensing": 2,
    "geodatabase": 2, "geodatabases": 2, "easement": 2, "easements": 2, "point cloud": 2,
    "point clouds": 2, "coordinate system": 1, "autocad": 1, "civil 3d": 2, "georeferencing": 1,
    "topographic": 1, "topography": 1, "parcel": 1, "parcels": 1,
}

_RX_CACHE: dict[str, re.Pattern] = {}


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
    all_section_text = " ".join(work + reqs + preferred + how)

    # ---- meta description ----
    meta_desc = ""
    m = re.search(r'<meta[^>]*name=["\']description["\'][^>]*content=["\'](.*?)["\']', s, re.S | re.I)
    if m:
        meta_desc = clean_text(html.unescape(m.group(1)))
    summary = meta_desc or (work[0] if work else desc_plain[:200])

    title_l = title.lower()
    haystack = (title_l + " " + desc_plain.lower() + " " + all_section_text.lower())
    req_text = " ".join(reqs).lower()

    # ---- relevance ----
    title_hits = term_hits(TITLE_TERMS, title_l)
    desc_hits = term_hits(DESC_TERMS, desc_plain.lower())
    is_core = any(src in {f"domain:{d}" for d in CORE_DOMAINS} for src in sources)
    relevance = 5 * len(title_hits) + min(len(desc_hits), 10) + (4 if is_core else 0)
    keep = bool(title_hits) or len(desc_hits) >= 3 or (is_core and len(desc_hits) >= 2)
    if not keep:
        return None

    # ---- flags ----
    degree_required = False
    for bullet in reqs:
        bl = bullet.lower()
        if not re.search(r"degree", bl) or not re.search(r"bachelor|master|ph\.?d|doctorate|associate", bl):
            continue
        if re.search(r"not required|no degree|preferred|a plus|nice to have|or equivalent (experience|work)|equivalent experience", bl):
            continue
        if re.search(r"bachelor|master|ph\.?d|doctorate|associate", bl):
            degree_required = True
            break
    no_ai_needed = bool(re.search(
        r"(prior )?ai (training |evaluation )?experience (is )?not required|no (prior )?ai experience (is )?(needed|required)|no ai experience",
        haystack))
    ai_exp_required = bool(re.search(r"(prior )?ai (training |evaluation )?experience[^.]{0,30}required", req_text)) and not no_ai_needed
    has_python = has_term("python", haystack)

    # ---- tags ----
    tags: list[str] = []
    for tag, kws in TAG_RULES.items():
        if any(has_term(k, haystack) for k in kws):
            tags.append(tag)
    if not tags:
        tags = ["Other"]

    # ---- expiry ----
    today = now_utc().date().isoformat()
    expired = bool(valid_through and valid_through < today)

    # ---- match score tailored to a GIS/survey/LiDAR/UAS profile ----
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
    if re.search(r"ph\.?d", req_text):
        match -= 4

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
        "tags": tags,
        "degree_required": degree_required,
        "ai_experience_required": ai_exp_required,
        "no_ai_experience_needed": no_ai_needed,
        "python_mentioned": has_python,
        "relevance": relevance,
        "match": match,
        "apply_hint": apply_hint,
        "partner_apply": partner_apply,
        "first_seen": first_seen,
        "last_seen": iso(now_utc()),
        "active": True,
    }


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
    args = ap.parse_args()

    out_path = args.out
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    prev = load_previous(out_path)
    run_at = now_utc()
    run_iso = iso(run_at)

    session = make_session()
    print("Discovering jobs on OpenTrain ...")
    found = discover(session)
    print(f"Candidates: {len(found)} unique job pages")

    results: list[dict] = []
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

    with cf.ThreadPoolExecutor(max_workers=args.workers) as ex:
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
                    results.append(old)
                continue
            results.append(job)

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
                results.append(o)

    results.sort(key=lambda j: (j.get("active", False), j.get("match", 0), j.get("posted", "")), reverse=True)

    active = [j for j in results if j.get("active")]
    new_count = sum(1 for j in active if j.get("first_seen") == run_iso)
    payload = {
        "meta": {
            "generated_at": run_iso,
            "generator": "gig-radar-scraper",
            "source": "OpenTrain AI public listings (https://www.opentrain.ai/jobs/) - includes Handshake AI and partner roles",
            "active_count": len(active),
            "new_count": new_count,
            "total_count": len(results),
            "skipped_not_us": not_us,
            "skipped_expired": expired_ct,
        },
        "jobs": results,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print(f"Wrote {out_path}: {len(active)} active ({new_count} new), {len(results)} total, skipped {not_us} non-US, {expired_ct} expired")
    for j in active[:18]:
        flag = "NEW" if j.get("first_seen") == run_iso else "   "
        print(f"  [{j.get('match', 0):>3}] {flag} {j['title'][:56]:<56} | {str(j.get('pay_text',''))[:22]:<22} | {str(j.get('hours',''))[:18]:<18} | {j.get('location_scope','')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
