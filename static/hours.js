// The Harvard Daily — hours page: weather + what to wear, gym hours, library hours.
// All text goes in through textContent (via el()), never innerHTML.

const state = { hours: null, search: "", openNow: false };

const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

// ---------------------------------------------------------------- Cambridge time

function cambridgeNow() {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-US", {
      timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23",
    }).formatToParts(new Date()).map((p) => [p.type, p.value])
  );
  return { date: `${parts.year}-${parts.month}-${parts.day}`, minutes: Number(parts.hour) * 60 + Number(parts.minute) };
}

function fmtMin(total) {
  total %= 1440;
  const h = Math.floor(total / 60), m = total % 60;
  const suffix = h < 12 ? "am" : "pm";
  const h12 = h % 12 || 12;
  return m ? `${h12}:${String(m).padStart(2, "0")} ${suffix}` : `${h12} ${suffix}`;
}

function dayName(iso, opts = { weekday: "short" }) {
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", { ...opts, timeZone: "UTC" });
}

// Is a place open right now, and when does that change? `days` starts today (index 0).
function openStatus(days) {
  if (!days?.length) return null;
  const now = cambridgeNow();
  const todayIdx = days.findIndex((d) => d.date === now.date);
  if (todayIdx === -1) return null;
  const today = days[todayIdx];

  // still open from last night (e.g. until 2 am)?
  const yesterday = days[todayIdx - 1];
  for (const [a, b] of yesterday?.ranges || []) {
    if (b > 1440 && now.minutes < b - 1440) return { open: true, until: b - 1440 };
  }
  if (today.ranges?.length) {
    for (const [a, b] of today.ranges) {
      if (a <= now.minutes && now.minutes < b) {
        if (a === 0 && b >= 1440) return { open: true, allDay: true };
        return { open: true, until: b };
      }
    }
  }
  if (!today.ranges?.length && !["Closed", null, undefined].includes(today.text) && !/closed/i.test(today.text)) {
    return null; // "By appointment" / free text: no open/closed claim
  }
  // next opening
  for (let i = todayIdx; i < days.length; i++) {
    for (const [a] of days[i].ranges || []) {
      if (i > todayIdx || a > now.minutes) {
        return { open: false, opens: a, opensDay: i === todayIdx ? "" : i === todayIdx + 1 ? "tomorrow" : dayName(days[i].date) };
      }
    }
  }
  return { open: false };
}

function statusChip(status) {
  if (!status) return null;
  if (status.open) {
    const text = status.allDay ? "Open now" : `Open until ${fmtMin(status.until)}`;
    return el("span", { class: "status status-open" }, text);
  }
  const text = status.opens != null ? `Closed · opens ${fmtMin(status.opens)}${status.opensDay ? ` ${status.opensDay}` : ""}` : "Closed now";
  return el("span", { class: "status status-closed" }, text);
}

// ---------------------------------------------------------------- weather

async function loadWeather() {
  const box = $("weather");
  try {
    const res = await fetch("/api/weather");
    const w = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(w.error || `The server answered ${res.status}.`);
    if (w.source_url) $("weather-link").href = w.source_url;

    const now = w.now;
    const hourLabel = (iso) => new Date(iso).toLocaleTimeString("en-US", { hour: "numeric", timeZone: "America/New_York" }).replace(" ", "").toLowerCase();
    box.replaceChildren(
      el("div", { class: "weather-now" },
        el("p", { class: "weather-label" }, "Cambridge right now"),
        el("div", { class: "weather-temp" }, `${now.temp}°`),
        el("p", { class: "weather-short" }, now.short),
        el("p", { class: "weather-meta" },
          [
            now.feels_like !== now.temp ? `Feels like ${Math.round(now.feels_like)}°` : null,
            `Next 12 hours ${w.low}°–${w.high}°`,
            w.max_precip ? `${w.max_precip}% chance of rain` : "No rain expected",
          ].filter(Boolean).join(" · ")
        )
      ),
      el("div", { class: "weather-wear" },
        el("h2", {}, "What to wear"),
        el("ul", {}, w.wear.map((line) => el("li", {}, line)))
      ),
      el("ol", { class: "weather-hours", "aria-label": "Next 12 hours" },
        w.next_hours.map((h, i) =>
          el("li", {},
            el("span", { class: "wh-time" }, i === 0 ? "Now" : hourLabel(h.time)),
            el("span", { class: "wh-temp" }, `${h.temp}°`),
            el("span", { class: h.precip >= 30 ? "wh-rain wet" : "wh-rain" }, h.precip ? `${h.precip}%` : "")
          )
        )
      )
    );
  } catch (err) {
    box.replaceChildren(el("p", { class: "empty" }, `Weather unavailable right now. ${err.message}`));
  }
}

// ---------------------------------------------------------------- hours

async function loadHours() {
  try {
    const res = await fetch("/api/hours");
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `The server answered ${res.status}.`);
    state.hours = data;
    $("today-label").textContent = `${dayName(data.start, { weekday: "long", month: "long", day: "numeric" })} · libraries and gyms`;
    if (data.gyms_url) $("gyms-link").href = data.gyms_url;
    renderGyms();
    renderLibraries();
  } catch (err) {
    const n = $("notice");
    n.className = "notice error";
    n.replaceChildren(el("strong", {}, "Couldn't load hours. "), err.message);
    n.hidden = false;
    $("gyms").replaceChildren();
    $("libraries").replaceChildren();
  }
}

function weekTable(days, { markSpecial = false } = {}) {
  const today = cambridgeNow().date;
  return el("table", { class: "week-table" },
    el("tbody", {}, days.map((d) =>
      el("tr", { class: d.date === today ? "is-today" : "" },
        el("th", { scope: "row" }, d.date === today ? "Today" : dayName(d.date, { weekday: "short", month: "short", day: "numeric" })),
        el("td", {},
          d.text ? el("span", { class: "hours-text" }, d.text) : el("span", { class: "muted" }, "Not posted"),
          markSpecial && d.special ? el("span", { class: "tag tag-gluten-free" }, "Holiday hours") : null,
          d.note ? el("span", { class: "day-note" }, d.note) : null
        )
      )
    ))
  );
}

function renderGyms() {
  const box = $("gyms");
  const { gyms, gyms_error: error } = state.hours;
  if (!gyms) {
    box.replaceChildren(el("p", { class: "empty" }, `Gym hours unavailable right now. ${error || ""}`));
    return;
  }
  box.replaceChildren(...gyms.map((gym) => {
    if (!gym.parsed) {
      return el("article", { class: "gym-card" },
        el("h3", {}, gym.name),
        el("p", { class: "empty" }, "Couldn't read the hours automatically. Here's what Recreation posted:"),
        el("ul", { class: "posted" }, gym.posted.map((line) => el("li", {}, line)))
      );
    }
    const today = gym.days[0];
    return el("article", { class: "gym-card" },
      el("h3", {}, gym.name),
      el("div", { class: "gym-today" },
        el("span", { class: "gym-today-hours" }, today.text || "Not posted"),
        statusChip(openStatus(gym.days))
      ),
      weekTable(gym.days.slice(1), { markSpecial: true })
    );
  }));
}

function libraryMatches(lib) {
  if (state.search && !lib.name.toLowerCase().includes(state.search)) return false;
  if (state.openNow && !openStatus(lib.days)?.open) return false;
  return true;
}

function libraryRow(lib) {
  const today = lib.days[0];
  return el("details", { class: "library" },
    el("summary", {},
      el("span", { class: "library-name" }, lib.name),
      el("span", { class: "library-today" },
        today.text || el("span", { class: "muted" }, "Not posted"),
        today.note ? el("span", { class: "day-note" }, today.note) : null
      ),
      statusChip(openStatus(lib.days))
    ),
    el("div", { class: "library-more" },
      el("div", {},
        el("h4", {}, "This week"),
        weekTable(lib.days)
      ),
      lib.departments.length
        ? el("div", {},
            el("h4", {}, "Desks and reading rooms today"),
            el("table", { class: "week-table" },
              el("tbody", {}, lib.departments.map((d) =>
                el("tr", {},
                  el("th", { scope: "row" }, d.name),
                  el("td", {}, d.days[0].text || el("span", { class: "muted" }, "Not posted"))
                )
              ))
            )
          )
        : null,
      el("p", {}, el("a", { href: lib.url, target: "_blank", rel: "noopener" }, "Library website ›"))
    )
  );
}

function renderLibraries() {
  const box = $("libraries");
  const { libraries, libraries_error: error } = state.hours;
  if (!libraries) {
    box.replaceChildren(el("p", { class: "empty" }, `Library hours unavailable right now. ${error || ""}`));
    return;
  }
  const shown = libraries.filter(libraryMatches);
  const featured = shown.filter((l) => l.featured);
  const rest = shown.filter((l) => !l.featured);

  if (!shown.length) {
    box.replaceChildren(el("p", { class: "empty" },
      state.openNow ? "No libraries match that are open right now." : "No libraries match that search."));
    return;
  }
  box.replaceChildren(
    featured.length ? el("h3", { class: "library-group" }, "Most used") : null,
    ...featured.map(libraryRow),
    rest.length ? el("h3", { class: "library-group" }, featured.length ? "All other libraries" : "Libraries") : null,
    ...rest.map(libraryRow)
  );
}

// ---------------------------------------------------------------- wire up

$("library-search").addEventListener("input", (e) => {
  state.search = e.target.value.trim().toLowerCase();
  if (state.hours) renderLibraries();
});
$("open-now").addEventListener("click", (e) => {
  state.openNow = !state.openNow;
  e.currentTarget.setAttribute("aria-pressed", String(state.openNow));
  if (state.hours) renderLibraries();
});
// keep "open now" chips honest if the page stays open
setInterval(() => { if (state.hours && !document.hidden) { renderGyms(); renderLibraries(); } }, 60_000);

loadWeather();
loadHours();
