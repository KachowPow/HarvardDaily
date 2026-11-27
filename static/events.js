// The Harvard Daily — events page.
// Fetches /api/events and renders this week's Gazette calendar. All rendering uses
// textContent, never innerHTML, so nothing in the feed can inject markup into the page.

const state = { week: null, category: "" };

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
// Feed times are already Cambridge local time ("2026-11-27T16:00:00"), so read the
// numbers straight off the string instead of letting the browser shift time zones.

function clock(iso) {
  const h = Number(iso.slice(11, 13));
  const m = Number(iso.slice(14, 16));
  return { h12: h % 12 || 12, m, pm: h >= 12 };
}

function clockText(c, withMeridiem) {
  const base = c.m ? `${c.h12}:${String(c.m).padStart(2, "0")}` : String(c.h12);
  return withMeridiem ? `${base} ${c.pm ? "pm" : "am"}` : base;
}

function timeRange(event) {
  if (event.all_day) return "All day";
  const start = clock(event.start);
  if (!event.end || event.end.slice(0, 10) !== event.start.slice(0, 10) || event.end === event.start) {
    return clockText(start, true);
  }
  const end = clock(event.end);
  return `${clockText(start, start.pm !== end.pm)} – ${clockText(end, true)}`;
}

function dayName(iso, opts) {
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", { ...opts, timeZone: "UTC" });
}

// ---------------------------------------------------------------- data

async function load() {
  try {
    const res = await fetch("/api/events");
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `The server answered ${res.status}.`);
    state.week = data;
    renderCategoryPicker();
    render();
  } catch (err) {
    $("event-days").replaceChildren();
    const notice = $("notice");
    notice.className = "notice error";
    notice.replaceChildren(el("strong", {}, "Couldn't load events. "), err.message);
    notice.hidden = false;
  }
}

function allEvents() {
  return [...state.week.days.flatMap((d) => d.events), ...state.week.ongoing];
}

function matches(event) {
  return !state.category || event.categories.includes(state.category);
}

// ---------------------------------------------------------------- render

function renderCategoryPicker() {
  const counts = new Map();
  for (const e of allEvents()) for (const c of e.categories) counts.set(c, (counts.get(c) || 0) + 1);
  const categories = [...counts.keys()].sort((a, b) => a.localeCompare(b));

  const select = $("category-select");
  select.replaceChildren(
    el("option", { value: "" }, "All events"),
    ...categories.map((c) => el("option", { value: c }, `${c} (${counts.get(c)})`))
  );
  select.value = state.category;
}

function render() {
  const week = state.week;
  $("week-label").textContent =
    `${dayName(week.start, { month: "long", day: "numeric" })} – ${dayName(week.end, { month: "long", day: "numeric" })} · Harvard Gazette Events Calendar`;
  if (week.calendar_url) $("calendar-link").href = week.calendar_url;

  const days = week.days.map((day, i) => ({ ...day, events: day.events.filter(matches), index: i }));
  const shownDays = state.category ? days.filter((d) => d.events.length) : days;

  const container = $("event-days");
  if (!shownDays.length) {
    container.replaceChildren(el("p", { class: "empty" }, `No dated ${state.category.toLowerCase()} events this week.`));
  } else {
    container.replaceChildren(...shownDays.map(renderDay));
  }

  const ongoing = week.ongoing.filter(matches);
  $("ongoing-section").hidden = !ongoing.length;
  $("ongoing").replaceChildren(...ongoing.map(renderOngoing));
}

function renderDay(day) {
  const label = day.index === 0 ? "Today" : day.index === 1 ? "Tomorrow" : dayName(day.date, { weekday: "long" });
  return el("section", { class: "event-day" },
    el("h2", {},
      label,
      el("span", { class: "event-day-date" }, dayName(day.date, { weekday: day.index < 2 ? "long" : undefined, month: "long", day: "numeric" }))
    ),
    day.events.length
      ? el("ul", { class: "event-list" }, day.events.map(renderEvent))
      : el("p", { class: "empty" }, "No events listed.")
  );
}

function link(event, ...children) {
  return el("a", { href: event.url, target: "_blank", rel: "noopener" }, ...children);
}

function placeLine(event) {
  const place = event.location.split("\n")[0];
  if (event.location_type === "Online") return "Online";
  if (event.location_type === "Hybrid") return place ? `${place} · also online` : "Hybrid";
  return place;
}

function badges(event) {
  const out = [];
  if (/^free/i.test(event.cost)) out.push(el("span", { class: "tag tag-vegan" }, "Free"));
  if (event.harvard_key) out.push(el("span", { class: "tag" }, "HarvardKey"));
  return out;
}

function renderEvent(event) {
  const place = placeLine(event);
  return el("li", { class: "event" },
    el("div", { class: "event-time" }, timeRange(event)),
    el("div", { class: "event-main" },
      el("h3", {}, link(event, event.title), badges(event)),
      place || event.sponsor
        ? el("p", { class: "event-meta" }, [place, event.sponsor].filter(Boolean).join(" · "))
        : null,
      event.summary ? el("p", { class: "event-summary" }, event.summary) : null
    )
  );
}

function renderOngoing(event) {
  const endDay = event.end ? event.end.slice(0, 10) : null;
  const through = endDay && endDay > state.week.end
    ? `Through ${dayName(endDay, { month: "long", day: "numeric", year: endDay.slice(0, 4) !== state.week.end.slice(0, 4) ? "numeric" : undefined })}`
    : null;
  const place = placeLine(event);
  return el("article", { class: "ongoing-card" },
    event.image ? link(event, el("img", { src: event.image, alt: "", loading: "lazy" })) : null,
    el("h3", {}, link(event, event.title)),
    el("p", { class: "event-meta" }, [place, through].filter(Boolean).join(" · ")),
    badges(event).length ? el("div", { class: "ongoing-badges" }, badges(event)) : null
  );
}

// ---------------------------------------------------------------- wire up

$("category-select").addEventListener("change", (e) => {
  state.category = e.target.value;
  if (state.week) render();
});

load();
