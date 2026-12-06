The Harvard Daily: Design
Overview
The Harvard Daily is a Flask app with three layers, and every page follows the same path through them. A Python client module fetches and cleans one outside source. A Flask route in app.py caches that client’s result and returns it as JSON. A JavaScript file builds the page in the browser from that JSON.
 Outside source            Python client            Flask (app.py)          Browser
 --------------            -------------            --------------          -------
 HUDS Dining API     -->   huds_client.py     -->   /api/menu         -->   static/app.js
 gocrimson.com .ics  -->   sports_client.py   -->   /api/sports       -->   static/sports.js
 LibCal + Recreation -->   hours_client.py    -->   /api/hours        -->   static/hours.js
 Weather Service     -->   weather_client.py  -->   /api/weather      -->   static/hours.js
 Gazette (Trumba)    -->   events_client.py   -->   /api/events       -->   static/events.js
 Crimson GraphQL     -->   crimson_client.py  -->   /api/news         -->   static/news.js
A page load works like this. The browser requests a page route such as /sports, and Flask returns templates/sports.html: a page shell with empty, id-labelled containers, which calls no outside source. Then static/sports.js calls fetch("/api/sports"). The route returns its cached copy if it is fresh enough; otherwise it calls sports_client.fetch_schedule(), stores the result and returns it. The script then builds the page from the JSON.
File
Responsibility
app.py
Five page routes (/, /sports, /hours, /events, /news) and six JSON routes (/api/menu, /api/sports, /api/hours, /api/weather, /api/events, /api/news). In-memory caches with a fixed age per source. load_menu() chooses between a saved menu file, the live API and sample data.
huds_client.py
HUDSClient calls the Dining API with retries. parse_item() turns each row into a frozen MenuItem dataclass. build_daily_menu() filters and groups rows into halls, meals and stations. Also a command-line tool.
sports_client.py
Parses the iCalendar feed (parse_ics_events()), splits each summary into team, opponent and home or away (parse_game()), and lists every varsity team in TEAMS.
hours_client.py
Library hours from LibCal’s JSON (parse_libraries()), and gym hours parsed with regular expressions from Harvard Recreation’s page (parse_gym_hours(), gym_days()).
weather_client.py
The Weather Service’s hourly and daily forecasts, wind chill (feels_like()) and clothing rules (what_to_wear()).
events_client.py
The Gazette’s Trumba JSON feed, cleaned of HTML (parse_event()) and grouped into days plus an “ongoing” list (build_week()).
crimson_client.py
One GraphQL query for The Crimson’s Most Read list (fetch_most_read()), validated by parse_most_read().
templates/*.html
Five page shells sharing one header and navigation.
static/*.js
One script per page. Each keeps a state object, rebuilds the page from it in render(), and creates elements with an el() helper that only ever sets text.
static/style.css
One mobile-first stylesheet for all pages.
test_*.py
50 pytest tests, one file per client, using hand-written samples and fake HTTP sessions.
sample_recipes.json
Invented menu rows with the Dining API’s real field names, so the site runs without a key.
.github/workflows/refresh-menus.yml
A daily GitHub Action that saves menus to data/today.json and data/menus/<date>.json.
render.yaml
Hosting settings for Render: one gunicorn worker with 8 threads.
Key design decisions
1. Read each site’s own data feed instead of scraping its pages
What we chose. Each client reads the structured data its site already publishes: the Gazette calendar’s Trumba JSON feed (events_client.FEED_URL), gocrimson.com’s single iCalendar file for every team (sports_client.FEED_URL), LibCal’s hours JSON (hours_client.LIBCAL_URL), the Weather Service’s grid forecast for Harvard Yard (weather_client.GRID_URL), The Crimson’s GraphQL API (crimson_client.GRAPHQL_URL) and Harvard’s Dining API.
Alternatives. Downloading each site’s HTML and extracting the data with a library like BeautifulSoup.
Why. HTML is laid out for people and changes when a site is redesigned; a renamed CSS class silently breaks a scraper. Feeds are meant to be read by programs. For The Crimson, scraping couldn’t work at all: its Most Read box is filled in by JavaScript after the page loads, so the list isn’t in the HTML. MOST_READ_QUERY sends the same query the homepage sends.
Tradeoffs. Some feeds, like The Crimson’s, are undocumented and could change without notice, so each query or address lives in one named constant. Gym hours have no feed, so hours_client.py does parse Harvard Recreation’s page, with regular expressions. Because that is the most fragile part, parse_gyms() reports whether parsing worked, and the page shows the posted text instead of wrong hours if it didn’t.
2. Fetch the menus once each morning, not on every visit
What we chose. .github/workflows/refresh-menus.yml runs at 09:17 UTC daily, runs huds_client.py today --json data/today.json, copies the result to data/menus/<date>.json and commits it. Render redeploys on each commit. app._saved_menu() reads that file before trying the live API.
Alternatives. A scheduler running inside the Flask app on Render’s free tier, storing menus in SQLite; or a paid host with a persistent disk, such as PythonAnywhere at about $5 a month.
Why. Menus change once a day and are the same for every visitor. Render’s free tier puts an app to sleep after 15 minutes without traffic, which stops an in-app scheduler, and wipes local files on restart, which would erase a SQLite database. Committing JSON to git keeps the data across restarts and builds a free history of every day’s menu.
Tradeoffs. The first visitor after a quiet spell waits about a minute while Render wakes the app. The menu data is public in the repository, which is acceptable because HUDS already publishes menus, but the API key must stay in GitHub Secrets. We ran the job at 17 minutes past the hour because GitHub’s scheduler is busiest on the hour.
3. Show each distinct menu once, and hide the staples
What we chose. In build_daily_menu(), each house’s menu becomes a frozenset of (meal, category, name) tuples, used as a dictionary key, so houses with identical menus share one card. is_staple() hides dishes whose station name contains words from STAPLE_CATEGORY_KEYWORDS, such as “salad bar” and “cereal”, except during Brain Break.
Alternatives. One card per house listing every row as the API returns it; or comparing each pair of houses’ menus directly.
Why. Most upperclass houses share one menu, so one card per house meant scrolling past the same food repeatedly, with the few rotating dishes buried under everyday items. A frozenset ignores row order and is hashable, so grouping takes one dictionary lookup per house instead of comparing every pair.
Tradeoffs. The staple keywords are guesses until we check them against real API data, so a staple might slip through or a real dish might be hidden. The page shows the count of hidden items and a checkbox (?staples=1) to show everything. is_staple() already accepts a frequency argument so a stored menu history can replace the keywords later.
4. Cache every source in memory, in one worker, and serve stale data on failure
What we chose. Each /api/ route keeps (timestamp, result) in a module-level dictionary, with an age matched to the source: sports 60 minutes, gyms 60, events 30, libraries 30, dining 30, The Crimson 15, weather 15. _cached_simple() returns the old value if a fresh fetch raises an error. render.yaml runs gunicorn with --workers 1 --threads 8.
Alternatives. No cache, calling each source on every page view; a shared cache such as Redis; or several gunicorn worker processes.
Why. gocrimson.com blocks addresses that send bursts of requests, and LibCal asks for a 10-second crawl delay, so we need to call them rarely no matter how many people visit. One worker means every request shares the same dictionaries, so one fetch serves everyone. Threads let that worker serve other requests while it waits on a slow source.
Tradeoffs. The cache is lost whenever the app restarts, so the first request after a restart fetches everything again. One process limits how many visitors we could handle at once, which is fine for a campus site because the work is mostly waiting on the network. Stale data can be up to a few hours old if a source is down for a long time.
5. Build pages in the browser from JSON, using only text
What we chose. The templates are empty shells. Each script fetches its /api/ route, keeps everything it knows in a state object, and redraws the page with render() after any change. Every element is made by el(), which adds text with createTextNode, never innerHTML. Links from feeds pass _safe_url() in Python, which allows only http and https.
Alternatives. Rendering the data into the templates on the server with Jinja; or a front-end framework such as React.
Why. Filters, meal tabs and the house picker change the view instantly without asking the server, because the data is already in the browser. Plain JavaScript needed no build step. Every page shows text from sites we don’t control, so adding it only as text means a title containing <script> can never run.
Tradeoffs. A page shows “Loading…” until its JSON arrives, and it needs JavaScript to work. The five scripts each define their own small el() helper, so that code is repeated rather than shared.
A challenge we overcame: the Dining page going blank
Symptom. The Dining page sometimes said “HUDS hasn’t posted menus for this day” even though HUDS had posted menus for that day. It stayed blank for up to half an hour, then fixed itself.
How we found the cause. [Describe what you actually did, for example: when it happened, what you saw in the raw API response or the server log, and what made you suspect the cache. Your check-in may ask about this, so write what really happened.]
Cause. HUDS reloads its data every night from its FoodPro system, and during the reload the API can briefly answer successfully with an empty list. app._live_menu() cached every answer for 30 minutes, keyed by (date, include_staples). It couldn’t tell “no menu exists” from “no menu right now”, so one empty answer was served to every visitor until the cache entry expired.
Fix. _live_menu() now treats an empty answer differently:
if menu["halls"]:
    _cache[key] = (time.time(), menu)
elif hit and hit[1]["halls"]:
    return hit[1]
return menu
A menu with halls is cached as before. An empty answer is never cached. If we already hold a real menu for that day, we keep showing it, without refreshing its timestamp, so the next request asks HUDS again. If we hold nothing, we return the empty menu uncached, so the next request retries instead of waiting 30 minutes.
Looking back
What we’d do differently.
• Pull real Dining API data before writing the parsing rules. The API’s documentation names its fields but not the formats inside them, so the date format sent as ?date= (DATE_PARAM_FORMAT), the dietary labels (TAG_PATTERNS) and the staple keywords (STAPLE_CATEGORY_KEYWORDS) are still educated guesses, kept as named settings at the top of huds_client.py so they’re easy to correct.
• Test the meal-tab logic on weekends. defaultMeal() in static/app.js picks a target meal from the clock and opens the first meal ranked at or after it in MEAL_ORDER. Brunch ranks before Lunch, so at noon on a Saturday, with only Brunch and Dinner served, the page opens on Dinner while brunch is still on. Treating Brunch as a match for a Lunch target would fix it.
What we’d add with more time.
• A SQLite history of daily menus, built from the files the morning job already saves in data/menus/. With a few weeks of data, a dish served on 80% or more of days would count as a staple, through the frequency argument is_staple() already has, replacing the keyword guesses.
• [Another feature you’d add]
AI disclosure
Fill this section in yourselves: it has to describe exactly what you did, and staff will ask about it at your check-in. The first part restates what your slides already say; the rest is a structure to complete.
Tools and what we used them for. We mainly used Claude Code to build out the design of the web pages, meaning the templates, the stylesheet and the page layout. We asked it to leave the important functions to us. Our prompt was along the lines of: “Please build the web design for our idea, but leave the important functions to us, and walk us through how to design the required backend functions if we’re stuck.” [Add any other tools, and other uses such as debugging, learning a library or writing tests.]
Representative examples. For each: what we asked, what we got back, and what we did with it (used as-is, changed, or rejected) and why.
1.  Page design. Asked: [the prompt above, for which page]. Got: [what it produced]. Did: [what you kept and what you changed].
2.  [A backend function where you were stuck.] Asked: […]. Got: […]. Did: […].
3.  Documentation and presentation. Asked Claude to explain our code, draft our presentation slides and speaking script, and draft this README.md and DESIGN.md from our code. Got: drafts with placeholders for facts only we know. Did: [how you checked and edited them].
Substantially AI-generated parts. [List the files or parts, for example static/style.css and the page templates, if that’s accurate. Say which important functions you wrote yourselves.]
Citations in the code. The course asks that substantial AI-generated code be cited in a comment where it appears, for example:
# The following layout was generated with the help of Claude Code and then modified to…
[Before submitting, add a comment like this to each file or block it applies to.]
