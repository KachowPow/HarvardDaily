# The Harvard Daily — dining module

Step 1 of the project: fetch Harvard University Dining Services (HUDS) menus from Harvard's official Dining API, handle the JSON, hide the everyday staples, and output a clean per-day menu your frontend can render.

```
huds_client.py                     API client + parsing + staple filter + CLI
test_huds_client.py                17 tests, no network needed (pytest -q)
crimson_client.py                  The Crimson's "Most Read" headlines (+ test_crimson_client.py)
events_client.py                   This week's Harvard Gazette calendar events (+ test_events_client.py)
sports_client.py                   Upcoming Harvard varsity games from gocrimson.com (+ test_sports_client.py)
hours_client.py                    Library hours (LibCal) + MAC/Hemenway gym hours (+ test_hours_client.py)
weather_client.py                  NWS forecast + "what to wear" rules (+ test_weather_client.py)
app.py + templates/ + static/     the website (see below)
sample_recipes.json                INVENTED rows using the documented field names, for offline dev
requirements.txt
.github/workflows/refresh-menus.yml  daily scheduled refresh (see Hosting)
```

## 1. Get an API key (do this first — approval can take a while)

The data comes from **HUIT's Dining API v3** on the Harvard API Portal. It's free but gated behind HarvardKey:

1. Go to `portal.apis.huit.harvard.edu` and sign in with HarvardKey.
2. Register an app (e.g. "The Harvard Daily").
3. Request access to the **Dining API** for that app. The API's product owner is notified about your request.
4. Once approved, your app's **Client ID** is the key. It goes in the `X-Api-Key` header — never in the URL (the portal says query-string keys are blocked).

Facts from the portal docs that shape the design:

| | |
|---|---|
| Base URL | `https://go.apis.huit.harvard.edu/ats/dining/v3` |
| Endpoints | `GET /locations`, `GET /events?locationId=05`, `GET /recipes?date=…&locationId=…`, `GET /recipes/{id}` |
| `/recipes` fields | `Recipe_Number`, `Recipe_Name`, `Location_Number`, `Location_Name`, `Meal_Number`, `Meal_Name`, `Menu_Category_Name`, `Serve_Date`, `Allergens`, `Recipe_Print_As_Character`, `Calories`, `Serving_Size`, `Ingredient_List`, plus full nutrition |
| History | **None.** The API only has current data, loaded nightly from HUDS's FoodPro system. If you want "how often does this item appear", *you* have to store each day — that's what your SQLite step is for. |

Still waiting on approval? Two fallbacks: the public FoodPro menu pages (`foodpro.huds.harvard.edu`, which is what your BeautifulSoup step would scrape), or CS50's older Dining API (`api.cs50.io/dining`, no key) — I couldn't confirm the CS50 one still serves current data, so test it before relying on it.

## 2. See the website

```bash
pip install -r requirements.txt
python app.py
```

Then open **http://127.0.0.1:8000** in your browser. Stop the server with Ctrl+C.

With no API key the page shows the sample menus (and says so). Set `HUDS_API_KEY` and restart to see real ones. The page reads `data/today.json` first if the daily job has written one.

```
app.py              Flask server: /  (dining),  /sports,  /hours,  /events,  /news  (Crimson),  /api/menu?date=YYYY-MM-DD&staples=1,  /api/events,  /api/news,  /api/sports,  /api/hours,  /api/weather
templates/index.html
static/style.css    mobile-first, always light (white) theme
static/app.js       meal tabs, dining-hall dropdown, vegan/vegetarian/halal filters, day arrows
static/sports.js    the /sports page: every sport at a glance, sport/team/home filters, schedule
static/hours.js     the /hours page: weather + what to wear, gym and library hours
static/events.js    the /events page: this week's campus events, category dropdown
static/news.js      the /news page: Crimson Most Read headlines
```

The **Crimson** page (`/news`) gets its Most Read list from the same public GraphQL endpoint (`api.thecrimson.com/graphql`, query `mostRead`) that thecrimson.com uses for its own Most Read box; the list loads after their page opens, so it can't be scraped from the homepage HTML. Their robots.txt allows crawling. `/api/news` caches it for 15 minutes. If The Crimson changes that endpoint, update `MOST_READ_QUERY` in `crimson_client.py`.

The **Events** page (`/events`) reads the Harvard Gazette Events Calendar. That calendar is a Trumba calendar named `gazette`, and Trumba publishes it as a JSON feed (`trumba.com/calendars/gazette.json?startdate=YYYYMMDD&days=7`), so nothing is scraped from HTML. It shows the next 7 days starting today. Exhibitions and anything that repeats on 3+ days are listed once under "Ongoing this week" instead of every day. `/api/events` caches the week for 30 minutes.

The **Sports** page (`/sports`) lists every upcoming Harvard varsity game. Harvard Athletics (gocrimson.com) runs on SIDEARM Sports, which publishes the whole season for every team as one iCalendar feed (`gocrimson.com/calendar.ashx/calendar.ics?sport_id=0`), so nothing is scraped from HTML.

* The page opens on an overview card for each sport with its next game per team, then the next two weeks of games day by day. Pick a sport (chips at the top, or a card) to see its whole season. Men's / Women's and "Home games only" filters apply everywhere. Filters are kept in the URL (`/sports?sport=Ice+Hockey&team=women&home=1`).
* Every varsity team is listed in `TEAMS` in `sports_client.py`, so out-of-season sports still get a filter. A team that shows up in the feed but isn't in that list still gets one automatically.
* Home / away / neutral: "at" games are away; "vs" games are home when the location is in Cambridge/Allston or names a Harvard venue (`HOME_PLACES`), otherwise neutral.
* gocrimson.com sits behind a bot filter that starts refusing an address after a burst of requests, so `/api/sports` fetches the feed at most once an hour and serves the last good copy if a fetch fails.

## 3. Run the data module on its own

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -q                                              # everything should pass

# offline, no key needed
python huds_client.py today --sample sample_recipes.json

# real data
export HUDS_API_KEY=your-client-id
python huds_client.py locations                        # see real location ids/names
python huds_client.py today --raw data/raw.json        # dump the untouched response
python huds_client.py today --json data/today.json     # grouped menu for the frontend
python huds_client.py today --date 2026-12-01 --include-staples
```

From Flask/FastAPI later:

```python
from huds_client import HUDSClient, fetch_daily_menu
menu = fetch_daily_menu(HUDSClient())   # dict, ready for jsonify()
```

### First real pull — check these four things

The field **names** are from the docs; some value **formats** aren't documented, so the code makes sensible guesses you should confirm against `data/raw.json`:

1. **Date format.** `?date=` is sent as `MM/DD/YYYY` (FoodPro's own format). If results come back empty or for the wrong day, set `HUDS_DATE_FORMAT` (e.g. `export HUDS_DATE_FORMAT=%Y-%m-%d`).
2. **Staple categories.** Look at the real `Menu_Category_Name` values and edit `STAPLE_CATEGORY_KEYWORDS`.
3. **Dietary labels.** See what `Recipe_Print_As_Character` actually contains (words? codes?) and edit `TAG_PATTERNS`.
4. **Location names.** `UNDERGRAD_KEYWORDS` matches house names. HUDS's public menu site lists only three undergrad menus (Annenberg, Quincy, and one shared menu for every other house), so expect the "Upperclass Houses" collapse below to do a lot of work.

## 4. What the code does

- **HTTP:** one `requests.Session` with the key header, a 15 s timeout, and automatic retries with backoff on 429/5xx. 401/403 → `HUDSAuthError` with a hint about approval; non-JSON or other errors → `HUDSError` with a response snippet. Wrapped payloads like `{"data": [...]}` are unwrapped.
- **Parsing:** each row → a typed `MenuItem`; bad rows are skipped and counted, never crash the run. Several `Serve_Date` formats are accepted.
- **Filtering:** rows for other dates and non-undergrad locations are dropped; staples are hidden by category keyword. **Brain Break is never treated as a staple.** `is_staple()` already accepts a `frequency` argument — once SQLite has a few weeks of history, pass "share of days this item appeared" and it overrides the keyword list (≥ 80% by default).
- **Grouping:** halls → meals → stations. Houses whose menus are identical are collapsed into one card listing every house that shares it, so students don't scroll past the same menu 11 times.

Output shape (`--json`):

```json
{
  "date": "2026-11-30",
  "halls": [
    {"name": "Annenberg Hall", "locations": ["Annenberg Hall"],
     "meals": [{"meal": "Lunch", "stations": [
       {"category": "Entrees", "items": [
         {"id": "100201", "name": "Chicken Tikka Masala", "allergens": ["Milk"],
          "tags": ["halal"], "calories": "380", "serving_size": "6 oz"}]}]}]}
  ],
  "hidden_staples": 5
}
```

## 5. Hosting — cheapest setup that actually works

Your data changes once a day and is the same for every user. That points to: **fetch on a schedule, store the result, serve it fast.** The catch is that the obvious "free Flask app on Render with SQLite and a background scheduler" quietly breaks:

- Render's free web services **spin down after 15 minutes without traffic** and take about a minute to wake up — a background scheduler inside the app just stops while it's asleep.
- Render's filesystem is **ephemeral**: a local SQLite file is wiped whenever the service restarts, redeploys, or spins down, and free services can't attach a persistent disk.

### Recommended: $0 — GitHub Actions + Render free

```
GitHub Actions (daily cron, free)            Render free web service
  └─ python huds_client.py today --json  ──►  Flask reads data/*.json (later dashboard.db)
     commits data/ to the repo                 auto-redeploys on each push
```

1. Push this folder to a GitHub repo. Add `HUDS_API_KEY` under Settings → Secrets and variables → Actions.
2. The included workflow runs every morning (~4–5am Eastern), writes `data/today.json` plus a dated copy in `data/menus/`, and commits it. Trigger it by hand from the Actions tab to test.
3. Deploy Flask on Render's free tier with auto-deploy on push. Since the data arrives through git, ephemeral storage doesn't matter.
4. When you add SQLite, have the **workflow** update `data/dashboard.db` and commit it, and have Flask open it read-only. The database lives in git, so history survives forever.

The only cost is the ~1 minute cold start for the first visitor after a quiet stretch. If that bothers you, serve `today.json` from a static frontend on GitHub Pages instead (no cold starts) and keep Flask for later features.

Before publishing data in a public repo, read the Dining API's terms of use in the portal. The menus are already public on HUDS's site, but your API key must only ever live in GitHub Secrets / Render environment variables — never in the repo.

### If you'd rather pay a little for simplicity

| Option | Cost | Why / why not |
|---|---|---|
| **PythonAnywhere paid** | ~$5/mo | Classic Flask + SQLite on a real disk + scheduled tasks, all in one place. The *free* tier won't work: outbound requests are limited to an allowlist, and free accounts created after Jan 15, 2026 don't get a scheduled task. |
| **Heroku via GitHub Student Pack** | $0 for 2 years | Students get $13/mo of Heroku credit for 24 months — enough for a small dyno + Postgres. Filesystem is ephemeral here too, so use Postgres instead of SQLite. |
| **Render paid + disk** | Starter instance + $0.25/GB/mo | No spin-down, SQLite on a persistent disk, in-app scheduler works. Check render.com/pricing for the current Starter price. |

Skip DigitalOcean's student credit — it was removed from the GitHub Student Pack after July 31, 2026.

## Sources

- HUIT Dining API: portal.apis.huit.harvard.edu/docs/ats-dining/1/overview and …/routes/recipes/get
- HUDS undergraduate menus: dining.harvard.edu/weeks-undergraduate-menus
- CS50 Dining API: cs50.readthedocs.io/api/dining/
- Render free tier: render.com/docs/free · persistent disks: render.com/docs/disks
- PythonAnywhere free features: help.pythonanywhere.com/pages/FreeAccountsFeatures/
- Heroku student offer: heroku.com/github-students
