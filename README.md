# Gig Radar — Geospatial Gig Tracker

A mobile-friendly static dashboard that tracks geospatial / GIS / land-survey / LiDAR / UAS / environmental **AI-training gig leads** for Michael's side-income search.

- **Live dashboard:** https://burntpopsicle.github.io/gig-dashboard/
- **Data refreshed:** automatically every ~3 hours by GitHub Actions
- **Sources:** public job listings from
  - [OpenTrain AI](https://www.opentrain.ai/jobs/) (includes Handshake AI and partner roles)
  - [Micro1](https://jobs.micro1.ai/) (open posts from their sitemap)
  - [Mercor](https://work.mercor.com/jobs)
  - [Meridial by Invisible](https://www.meridial.ai/) (Greenhouse board `agency`)
  - [AlignList](https://alignlist.com/) (aggregator; used for companies not scraped directly, e.g. AfterQuery, SME Careers, Mindrift)

## What it does

1. `scraper.py` discovers relevant, U.S.-eligible listings from each source:
   - **OpenTrain AI:** domain pages (`geospatial`, `gis`, `environmental-science`, `civil-engineering`, `agriculture`, plus pre-filtered `engineering`, `data-science`, `architecture`) and its public site-search endpoint; reads JSON-LD + page facts.
   - **Micro1:** the public sitemap (only currently open posts) and each job page's structured data (status, pay range, description).
   - **Mercor:** the public opportunities page (embedded listing data, 300+ roles).
   - **Meridial:** its public Greenhouse board (800+ posts, U.S.-eligible ones only).
   - **AlignList:** relevant category pages (`gis`, `geospatial-analysis`, `cartography`, `surveying`, `geology`, `geophysics`, `environmental-science`, `civil-engineering`, `construction`, `location-recommendations`); skips Micro1/Mercor/Meridial copies, then de-duplicates country variants.
2. Secondary sources require a geospatial/survey/LiDAR/CAD/earth-science term in the **job title** (these boards are large and noisy), then apply the same relevance/negative filters.
3. Duplicate roles across sources are merged by normalized title (keeping the better-paying copy and noting e.g. "Also listed on Micro1"). Each lead gets: pay (normalized), hours, location scope, tags, source, degree/AI-experience flags, a 0–50+ **match score**, `first_seen`, and summary/work/requirements bullets.
4. GitHub Actions runs the scraper on a schedule, commits the refreshed `docs/data/jobs.json`, and redeploys the static site to GitHub Pages.
5. The dashboard (`docs/`) is dependency-free HTML/CSS/JS:
   - Filter chips: New, Strong fits, GIS, Survey/Civil, LiDAR/UAS, Environmental, Energy, CAD/BIM, No degree needed, U.S. only, Saved, Applied, Skipped, Archived
   - Each card shows a **via <source>** tag; details include company (when known) and "Also listed on …"
   - Search + sorting (match / newest / posted / pay)
   - **NEW** badges based on `first_seen` vs your last visit
   - Save / Applied / Skip statuses stored in `localStorage` on your device
   - Quick-launch links to platforms/networks not in the automated feed (Handshake AI, OpenTrain, AfterQuery, Begun, Terac, Snorkel AI, Gray Swan, Prolific, Dscout, UserTesting, Outlier, Mindrift, Testlio)

## Desktop shortcut

A **Gig Radar** shortcut (radar icon) is on your Desktop and in the Start Menu. It opens the live dashboard in your default browser. If you ever move the repo folder, update the shortcut's icon path (or recreate it with `docs/icons/gig-radar.ico`).

## Install on iPhone (home-screen app)

1. Open https://burntpopsicle.github.io/gig-dashboard/ in Safari.
2. Tap **Share → Add to Home Screen**.
3. It opens full-screen like an app. Pull it up with coffee; new leads since your last visit are flagged.

## Run locally

```powershell
# from the repo folder
pip install requests
python scraper.py --out docs/data/jobs.json
python -m http.server 8765 --directory docs
# open http://127.0.0.1:8765/
```

## Tuning

All in `scraper.py`:

- `CORE_DOMAINS` / `BROAD_DOMAINS` / `SEARCH_QUERIES` — where OpenTrain leads come from; `ALIGNLIST_CATEGORIES` — AlignList category pages
- `TITLE_TERMS` / `DESC_TERMS` / `NEG_TITLE_RE` — relevance gate & junk filter
- `TAG_RULES` — category tags shown as chips
- `PROFILE_BONUS` and `score_job()` — the match score
- `--sources opentrain,micro1,mercor,meridial,alignlist` — run a subset while testing
- `--max-age-days` (default 21) — how long inactive jobs stay in the archive
- `STRONG_FIT` in `docs/app.js` (default 24) — threshold for "Strong fit"

## Files

| Path | Purpose |
|---|---|
| `scraper.py` | Discovery, fetching, parsing, scoring, JSON output |
| `docs/index.html`, `style.css`, `app.js` | Static dashboard |
| `docs/data/jobs.json` | Generated data (active + recently archived leads) |
| `docs/manifest.webmanifest`, `docs/icons/` | PWA / home-screen icons |
| `.github/workflows/update.yml` | Scheduled scrape + commit + GitHub Pages deploy |
| `tools/inspect_jobs.py` | Quick CLI table of the current data |

## Notes & limits

- Login-gated platforms (Handshake tasks, Prolific studies, Outlier queues, UserTesting tests, AfterQuery/Begun/Terac profiles) cannot be scraped — the dashboard links to them instead.
- Statuses (Saved/Applied/Skipped) are stored per browser/device, not on a server.
- Job listings change and some OpenTrain pages redirect to Handshake AI to finish the application. AlignList is an aggregator and can occasionally lag behind a company closing a role, so confirm details on the listing page before applying.
- Scraping is polite/low-frequency: roughly 500 small public page fetches per run (mostly Micro1's ~370 open job pages), every 3 hours. If a source is down or unreachable, the run continues with the others.
- Micro1 blocks GitHub Actions' cloud IPs (HTTP 403), so the scheduled workflow carries forward the last locally-confirmed Micro1 leads (their details say the source couldn't be re-checked) instead of dropping them. Run `python scraper.py --out docs/data/jobs.json` on the PC now and then, commit and push, to refresh Micro1 (and all other sources).
