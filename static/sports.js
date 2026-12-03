// The Harvard Daily — sports page.
// Fetches /api/sports (every upcoming Harvard varsity game) and renders an overview of
// every sport, filters for each one, and a day-by-day schedule. All rendering uses
// textContent, never innerHTML, so nothing in the feed can inject markup into the page.

const OVERVIEW_DAYS = 14;
const state = { data: null, sport: "", gender: "", homeOnly: false, showAll: false };

const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else node.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

// ---------------------------------------------------------------- dates & times
// The server sends Cambridge local time ("2026-12-04T18:00:00", or "2026-12-04" for
// all-day events), so read the numbers off the string instead of shifting time zones.

function clockText(iso) {
  const h = Number(iso.slice(11, 13));
  const m = Number(iso.slice(14, 16));
  const base = m ? `${h % 12 || 12}:${String(m).padStart(2, "0")}` : String(h % 12 || 12);
  return `${base} ${h >= 12 ? "pm" : "am"}`;
}

function dayName(isoDate, opts) {
  return new Date(`${isoDate.slice(0, 10)}T12:00:00Z`).toLocaleDateString("en-US", { ...opts, timeZone: "UTC" });
}

function addDays(isoDate, n) {
  const d = new Date(`${isoDate}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

function daysBetween(a, b) {
  return Math.round((new Date(`${b}T12:00:00Z`) - new Date(`${a}T12:00:00Z`)) / 86400000);
}

function shortDate(isoDate) {
  const today = state.data.today;
  const diff = daysBetween(today, isoDate.slice(0, 10));
  if (diff === 0) return "Today";
  if (diff === 1) return "Tomorrow";
  const sameYear = isoDate.slice(0, 4) === today.slice(0, 4);
  return dayName(isoDate, { weekday: "short", month: "short", day: "numeric", year: sameYear ? undefined : "numeric" });
}

// A meet that started yesterday and runs through Saturday belongs under today.
function gameDay(game) {
  const start = game.start.slice(0, 10);
  return start < state.data.today ? state.data.today : start;
}

function timeText(game) {
  if (!game.all_day) return clockText(game.start);
  if (game.end) return `Through ${dayName(game.end, { month: "short", day: "numeric" })}`;
  return "All day";
}

// ---------------------------------------------------------------- filtering

function sports() {
  const bySport = new Map();
  for (const team of state.data.teams) {
    if (!bySport.has(team.sport)) bySport.set(team.sport, []);
    bySport.get(team.sport).push(team);
  }
  return [...bySport.entries()]
    .map(([name, teams]) => ({ name, teams }))
    .sort((a, b) => a.name.localeCompare(b.name));
}

function teamMatches(gender) {
  return !state.gender || !gender || gender === state.gender;
}

// Everything except the sport filter, so chips and the overview can count per sport.
function baseGames() {
  return state.data.games.filter((g) => teamMatches(g.gender) && (!state.homeOnly || g.site === "home"));
}

function shownGames() {
  return baseGames().filter((g) => !state.sport || g.sport === state.sport);
}

// "Women's Ice Hockey" in Ice Hockey -> "Women's"; "Men's Lightweight Rowing" -> "Men's Lightweight"
function teamLabel(team, sport) {
  const label = team.replace(sport, "").trim();
  return label || team;
}

// ---------------------------------------------------------------- data

async function load() {
  try {
    const res = await fetch("/api/sports");
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `The server answered ${res.status}.`);
    state.data = data;
    if (state.sport && !data.teams.some((t) => t.sport === state.sport)) state.sport = "";
    if (data.calendar_url) $("calendar-link").href = data.calendar_url;
    render();
  } catch (err) {
    $("game-days").replaceChildren();
    const notice = $("notice");
    notice.className = "notice error";
    notice.replaceChildren(el("strong", {}, "Couldn't load the schedule. "), err.message);
    notice.hidden = false;
  }
}

// ---------------------------------------------------------------- render

function render() {
  const base = baseGames();
  const teamCount = new Set(state.data.games.map((g) => g.team)).size;
  $("sports-label").textContent =
    `${state.data.games.length} upcoming games · ${teamCount} teams in season · Harvard Athletics`;

  renderChips(base);
  renderGenderButtons();
  $("home-only").checked = state.homeOnly;

  $("overview-section").hidden = !!state.sport;
  if (!state.sport) renderOverview(base);
  renderSchedule();
  syncUrl();
}

function renderChips(base) {
  const counts = new Map();
  for (const g of base) counts.set(g.sport, (counts.get(g.sport) || 0) + 1);

  const chip = (value, label, count) =>
    el("button", {
      type: "button",
      class: `filter${count ? "" : " is-empty"}`,
      "aria-pressed": String(state.sport === value),
      "data-sport": value,
    }, label, el("span", { class: "chip-count" }, String(count)));

  $("sport-chips").replaceChildren(
    chip("", "All sports", base.length),
    ...sports().map((s) => chip(s.name, s.name, counts.get(s.name) || 0))
  );
}

function renderGenderButtons() {
  for (const button of document.querySelectorAll("[data-gender]")) {
    button.setAttribute("aria-pressed", String(button.dataset.gender === state.gender));
  }
}

function renderOverview(base) {
  const cards = [];
  const quiet = [];
  for (const sport of sports()) {
    const games = base.filter((g) => g.sport === sport.name);
    if (!games.length) {
      if (sport.teams.some((t) => teamMatches(t.gender))) quiet.push(sport.name);
      continue;
    }
    cards.push({ sport, games });
  }
  cards.sort((a, b) => a.games[0].start.localeCompare(b.games[0].start) || a.sport.name.localeCompare(b.sport.name));

  $("overview").replaceChildren(...cards.map(({ sport, games }) => renderSportCard(sport, games)));
  const offseason = $("offseason");
  offseason.hidden = !quiet.length;
  offseason.replaceChildren(
    el("strong", {}, state.homeOnly ? "No home games scheduled: " : "No games scheduled: "),
    quiet.join(", "),
    state.homeOnly ? "." : ". Out of season, or the schedule isn't posted yet."
  );
}

function renderSportCard(sport, games) {
  // the next game for each team in this sport
  const next = [];
  const seen = new Set();
  for (const g of games) {
    if (seen.has(g.team)) continue;
    seen.add(g.team);
    next.push(g);
  }
  const home = games.filter((g) => g.site === "home").length;

  return el("button", { type: "button", class: "sport-card", "data-sport": sport.name },
    el("span", { class: "sport-card-head" },
      el("span", { class: "sport-card-name" }, sport.name),
      el("span", { class: "sport-card-count" },
        `${games.length} game${games.length === 1 ? "" : "s"}${home && !state.homeOnly ? ` · ${home} at home` : ""}`)
    ),
    el("span", { class: "sport-card-next" },
      next.map((g) => el("span", { class: "sport-card-line" },
        next.length > 1 || teamLabel(g.team, sport.name) !== g.team
          ? el("span", { class: "sport-card-team" }, teamLabel(g.team, sport.name))
          : null,
        `${shortDate(gameDay(g))}${g.all_day ? "" : `, ${clockText(g.start)}`} · ${g.at_vs} ${g.opponent}`
      ))
    )
  );
}

function renderSchedule() {
  let games = shownGames();
  const sport = sports().find((s) => s.name === state.sport);
  const cutoff = addDays(state.data.today, OVERVIEW_DAYS);
  let hidden = 0;
  if (!state.sport && !state.showAll) {
    const soon = games.filter((g) => gameDay(g) < cutoff);
    hidden = games.length - soon.length;
    games = soon;
  }

  $("schedule-title").textContent = sport
    ? `${sport.name} schedule`
    : state.showAll ? "Every upcoming game" : "The next two weeks";
  const sub = $("schedule-sub");
  sub.replaceChildren(`${games.length} ${state.homeOnly ? "home " : ""}game${games.length === 1 ? "" : "s"}`);
  if (sport) {
    const teams = sport.teams.filter((t) => teamMatches(t.gender));
    sub.append(" · Full schedules: ", ...teams.flatMap((t, i) => [
      i ? ", " : "",
      el("a", { href: t.url, target: "_blank", rel: "noopener" }, t.name),
    ]));
  }

  const container = $("game-days");
  if (!games.length) {
    const what = sport ? `${state.homeOnly ? "home games" : "games"} posted for ${sport.name}` : "games match these filters";
    container.replaceChildren(el("p", { class: "empty" },
      `No upcoming ${what}${sport && !state.homeOnly ? " — it's out of season or the schedule isn't up yet" : ""}.`));
  } else {
    const days = new Map();
    for (const g of games) {
      const day = gameDay(g);
      if (!days.has(day)) days.set(day, []);
      days.get(day).push(g);
    }
    container.replaceChildren(...[...days.entries()].map(([day, list]) => renderDay(day, list)));
  }

  const more = $("show-more");
  more.hidden = !hidden;
  more.textContent = `Show the rest of the season (${hidden} more game${hidden === 1 ? "" : "s"})`;
}

function renderDay(day, games) {
  const diff = daysBetween(state.data.today, day);
  const label = diff === 0 ? "Today" : diff === 1 ? "Tomorrow" : dayName(day, { weekday: "long" });
  const sameYear = day.slice(0, 4) === state.data.today.slice(0, 4);
  return el("section", { class: "event-day" },
    el("h2", {},
      label,
      el("span", { class: "event-day-date" },
        dayName(day, { weekday: diff < 2 ? "long" : undefined, month: "long", day: "numeric", year: sameYear ? undefined : "numeric" }))
    ),
    el("ul", { class: "event-list" }, games.map(renderGame))
  );
}

const SITE_LABEL = { home: "Home", away: "Away", neutral: "Neutral site" };

function renderGame(game) {
  const meta = [game.location || "Location TBA", game.note, game.tv && `TV: ${game.tv}`].filter(Boolean);
  const links = [
    game.tickets && el("a", { href: game.tickets, target: "_blank", rel: "noopener" }, "Tickets"),
    game.watch && el("a", { href: game.watch, target: "_blank", rel: "noopener" }, "Watch"),
  ].filter(Boolean);

  return el("li", { class: "event game" },
    el("div", { class: "event-time" }, timeText(game)),
    el("div", { class: "event-main" },
      el("h3", {},
        el("a", { href: game.url, target: "_blank", rel: "noopener" }, `${game.team} ${game.at_vs} ${game.opponent}`),
        game.site ? el("span", { class: `tag tag-${game.site}` }, SITE_LABEL[game.site]) : null,
        game.result ? el("span", { class: "tag tag-result" }, game.result) : null
      ),
      el("p", { class: "event-meta" }, meta.join(" · ")),
      links.length ? el("p", { class: "game-links" }, links) : null
    )
  );
}

// ---------------------------------------------------------------- URL state
// ?sport=Ice+Hockey&team=women&home=1 so a filtered view can be bookmarked or shared.

function readUrl() {
  const q = new URLSearchParams(location.search);
  state.sport = q.get("sport") || "";
  state.gender = ["men", "women"].includes(q.get("team")) ? q.get("team") : "";
  state.homeOnly = q.get("home") === "1";
}

function syncUrl() {
  const q = new URLSearchParams();
  if (state.sport) q.set("sport", state.sport);
  if (state.gender) q.set("team", state.gender);
  if (state.homeOnly) q.set("home", "1");
  const query = q.toString();
  history.replaceState(null, "", query ? `?${query}` : location.pathname);
}

// ---------------------------------------------------------------- wire up

function pickSport(sport) {
  state.sport = sport;
  state.showAll = false;
  render();
}

$("sport-chips").addEventListener("click", (e) => {
  const button = e.target.closest("[data-sport]");
  if (button && state.data) pickSport(button.dataset.sport);
});

$("overview").addEventListener("click", (e) => {
  const card = e.target.closest("[data-sport]");
  if (!card || !state.data) return;
  pickSport(card.dataset.sport);
  $("sport-chips").scrollIntoView({ block: "start", behavior: "smooth" });
});

for (const button of document.querySelectorAll("[data-gender]")) {
  button.addEventListener("click", () => {
    state.gender = button.dataset.gender;
    if (state.data) render();
  });
}

$("home-only").addEventListener("change", (e) => {
  state.homeOnly = e.target.checked;
  if (state.data) render();
});

$("show-more").addEventListener("click", () => {
  state.showAll = true;
  render();
});

readUrl();
load();
