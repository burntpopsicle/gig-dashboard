# Gig Radar — Geospatial Gig Tracker

A mobile-friendly static dashboard that tracks geospatial / GIS / land-survey / LiDAR / UAS / environmental **AI-training gig leads** for Michael's side-income search.

- **Live dashboard:** https://burntpopsicle.github.io/gig-dashboard/
- **Data refreshed:** automatically every ~3 hours by GitHub Actions
- **Source:** public job listings on [OpenTrain AI](https://www.opentrain.ai/jobs/) (which mirrors Handshake AI and other partner roles)

## What it does

1. `scraper.py` discovers job listings from OpenTrain's public domain pages (`geospatial`, `gis`, `environmental-science`, `civil-engineering`, `agriculture`, plus pre-filtered `engineering`, `data-science`, `architecture`) and its public site-search endpoint.
2. It fetches each job page, reads the structured `JobPosting` data + page facts, and keeps U.S.-eligible, non-expired roles relevant to a GIS/survey/LiDAR/drone profile.
3. Each lead gets: pay (normalized), hours, location scope, tags, degree/AI-experience flags, a 0–50+ **match score**, `first_seen`, and summary/work/requirements bullets.
4. GitHub Actions runs the scraper on a schedule, commits the refreshed `docs/data/jobs.json`, and redeploys the static site to GitHub Pages.
5. The dashboard (`docs/`) is dependency-free HTML/CSS/JS:
   - Filter chips: New, Strong fits, GIS, Survey/Civil, LiDAR/UAS, Environmental, Energy, CAD/BIM, No degree needed, U.S. only, Saved, Applied, Skipped, Archived
   - Search + sorting (match / newest / posted / pay)
   - **NEW** badges based on `first_seen` vs your last visit
   - Save / Applied / Skip statuses stored in `localStorage` on your device
   - Quick-launch links to login-required platforms (Handshake AI, OpenTrain, Prolific, Dscout, UserTesting, Outlier, Mindrift, Testlio)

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

- `CORE_DOMAINS` / `BROAD_DOMAINS` / `SEARCH_QUERIES` — where leads come from
- `TITLE_TERMS` / `DESC_TERMS` / `NEG_TITLE_RE` — relevance gate & junk filter
- `TAG_RULES` — category tags shown as chips
- `PROFILE_BONUS` and the bonus/penalty block in `parse_job()` — the match score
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

- Login-gated platforms (Handshake tasks, Prolific studies, Outlier queues, UserTesting tests) cannot be scraped without an account — the dashboard links to them instead.
- Statuses (Saved/Applied/Skipped) are stored per browser/device, not on a server.
- Job listings change and some OpenTrain pages redirect to Handshake AI to finish the application. Always confirm details on the listing page before applying.
- Scraping is polite/low-frequency: ~80 page fetches per run, every 3 hours.
