// The Harvard Daily — dining page.
// Code below is AI generated
// Fetches /api/menu and renders it. All rendering uses textContent, never innerHTML,
// so nothing in the menu data can inject markup into the page.

const MEAL_ORDER = ["Breakfast", "Brunch", "Lunch", "Dinner", "Brain Break"];
const FILTERS = [
  ["vegan", "Vegan"],
  ["vegetarian", "Vegetarian"],
  ["halal", "Halal"],
];
const TAG_LABELS = { vegan: "Vegan", vegetarian: "Vegetarian", halal: "Halal", local: "Local", "gluten-free": "Gluten-free" };

const state = {
  date: null,          // YYYY-MM-DD; null means "today" on the server
  meal: null,
  filters: new Set(),
  staples: false,
  menu: null,
  hall: readSavedHall(), // a single house like "Eliot House", or "" for all halls
};

const $ = (id) => document.getElementById(id);

// Remember the chosen house between visits. Storage can be blocked, so never rely on it.
function readSavedHall() {
  try { return localStorage.getItem("harvard-daily-hall") || ""; } catch { return ""; }
}
function saveHall(hall) {
  try { hall ? localStorage.setItem("harvard-daily-hall", hall) : localStorage.removeItem("harvard-daily-hall"); } catch {}
}

// Dropdown value for "every house, no Annenberg". Can't clash with a real house name.
const UPPERCLASS = "__upperclass";

function isAnnenberg(hall) {
  return hall.locations.some((loc) => loc.toLowerCase().includes("annenberg"));
}

// HUDS names shared kitchens like "Eliot and Kirkland House"; split them into one entry per house.
function housesIn(location) {
  const m = location.match(/^(.*) House$/);
  if (!m) return [location];
  return m[1].split(/\s*,\s*|\s+and\s+/).filter(Boolean).map((name) => `${name} House`);
}

function hallHouses(hall) {
  return hall.locations.flatMap(housesIn);
}

function allHouses(menu) {
  const houses = new Set(menu.halls.flatMap(hallHouses));
  return [...houses].sort((a, b) =>
    (b.startsWith("Annenberg") - a.startsWith("Annenberg")) || a.localeCompare(b)
  );
}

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

// ---------------------------------------------------------------- data

// This function was written by us but assisted with Claude
async function load() {
  const params = new URLSearchParams();
  if (state.date) params.set("date", state.date);
  if (state.staples) params.set("staples", "1");

  $("halls").setAttribute("aria-busy", "true");
  try {
    const res = await fetch(`/api/menu?${params}`);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `The server answered ${res.status}.`);

    state.menu = data;
    state.date = data.date;
    const meals = mealsIn(data);
    if (!meals.includes(state.meal)) state.meal = defaultMeal(meals, data.date);
    render(true);
  } catch (err) {
    state.menu = null;
    renderError(err.message);
  } finally {
    $("halls").removeAttribute("aria-busy");
  }
}

function mealsIn(menu) {
  const found = new Set();
  for (const hall of menu.halls) for (const meal of hall.meals) found.add(meal.meal);
  return [...found].sort((a, b) => rank(a) - rank(b));
}

function rank(meal) {
  const i = MEAL_ORDER.indexOf(meal);
  return i === -1 ? 50 : i;
}

// Pick the meal that's being served (or next up) right now, in Cambridge time.
function defaultMeal(meals, isoDate) {
  if (!meals.length) return null;
  const now = new Date(new Date().toLocaleString("en-US", { timeZone: "America/New_York" }));
  const todayIso = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  if (isoDate !== todayIso) return meals[0];

  const hour = now.getHours() + now.getMinutes() / 60;
  const target = hour < 10.5 ? "Breakfast" : hour < 14.5 ? "Lunch" : hour < 20.5 ? "Dinner" : "Brain Break";
  return meals.find((m) => rank(m) >= rank(target)) || meals[meals.length - 1];
}

// This function was written by us and assisted with Claude
function shiftDate(iso, days) {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

function formatDate(iso) {
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", {
    weekday: "long", month: "long", day: "numeric", timeZone: "UTC",
  });
}

// ---------------------------------------------------------------- render

function render(fresh = false) {
  const menu = state.menu;
  const meals = mealsIn(menu);

  $("date-label").textContent = formatDate(menu.date);
  const isSample = menu.source === "sample";
  $("prev-day").hidden = isSample;
  $("next-day").hidden = isSample;

  $("meal-title").textContent = state.meal || "No menus";
  $("meal-tabs").replaceChildren(
    ...meals.map((meal) =>
      el("button", {
        type: "button",
        class: "meal-tab",
        "aria-pressed": String(meal === state.meal),
        onclick: () => { state.meal = meal; render(true); },
      }, meal)
    )
  );

  renderNotice(menu);
  renderHallPicker(menu);
  renderFilters();
  renderHalls(fresh);

  $("foot-note").textContent = state.staples
    ? "Showing every item, including the ones served every day."
    : `${menu.hidden_staples} everyday items hidden.`;
}

function renderNotice(menu) {
  const notice = $("notice");
  notice.className = "notice";
  if (menu.source === "sample") {
    notice.replaceChildren(
      el("strong", {}, "These are sample menus, not today's food. "),
      "Set HUDS_API_KEY in your terminal and restart the server to load real menus."
    );
    notice.hidden = false;
  } else {
    notice.hidden = true;
  }
}

// The <select> lives in the page and is only refilled here, never replaced,
// so it keeps keyboard focus while you arrow through houses.
function renderHallPicker(menu) {
  const select = $("hall-select");
  const houses = allHouses(menu);
  const options = [
    el("option", { value: "" }, "All dining halls"),
    el("option", { value: UPPERCLASS }, "Upperclassmen dining only"),
  ];
  for (const house of houses) options.push(el("option", { value: house }, house));
  if (state.hall && state.hall !== UPPERCLASS && !houses.includes(state.hall)) {
    options.push(el("option", { value: state.hall }, `${state.hall} (no menu)`));
  }
  select.replaceChildren(...options);
  select.value = state.hall;
}

function renderFilters() {
  $("filters").replaceChildren(
    ...FILTERS.map(([tag, label]) =>
      el("button", {
        type: "button",
        class: "filter",
        "aria-pressed": String(state.filters.has(tag)),
        onclick: () => {
          state.filters.has(tag) ? state.filters.delete(tag) : state.filters.add(tag);
          render();
        },
      }, label)
    )
  );
}

function matchesFilters(item) {
  for (const tag of state.filters) if (!item.tags.includes(tag)) return false;
  return true;
}

function renderHalls(fresh) {
  const container = $("halls");
  container.classList.toggle("is-fresh", fresh);

  if (!state.menu.halls.length) {
    container.replaceChildren(
      el("p", { class: "empty" }, "HUDS hasn't posted menus for this day. Try another day with the arrows above.")
    );
    return;
  }

  if (state.hall === UPPERCLASS) {
    const halls = state.menu.halls.filter((h) => !isAnnenberg(h));
    container.classList.remove("single");
    container.replaceChildren(
      ...(halls.length
        ? halls.map((h) => renderHall(h))
        : [el("p", { class: "empty" }, "No upperclass house menus are posted for this day. Pick another day.")])
    );
    return;
  }

  if (state.hall) {
    const hall = state.menu.halls.find((h) => hallHouses(h).includes(state.hall));
    container.classList.add("single");
    container.replaceChildren(
      hall
        ? renderHall(hall, state.hall)
        : el("p", { class: "empty" }, `${state.hall} has no menu posted for this day. Pick another hall or day.`)
    );
    return;
  }

  container.classList.remove("single");
  container.replaceChildren(...state.menu.halls.map((h) => renderHall(h)));
}

function renderHall(hall, house = null) {
  const meal = hall.meals.find((m) => m.meal === state.meal);
  const stations = (meal ? meal.stations : [])
    .map((s) => ({ ...s, items: s.items.filter(matchesFilters) }))
    .filter((s) => s.items.length);

  let body;
  if (stations.length) {
    body = stations.map((s) =>
      el("div", { class: "station" },
        el("h3", {}, s.category),
        el("ul", { class: "items" }, s.items.map(renderItem))
      )
    );
  } else {
    const what = state.filters.size
      ? `${[...state.filters].map((t) => TAG_LABELS[t].toLowerCase()).join(" + ")} dishes`
      : "rotating dishes";
    body = el("p", { class: "empty" }, `No ${what} at ${(state.meal || "this meal").toLowerCase()}.`);
  }

  let shared = null;
  if (house) {
    const others = hallHouses(hall).filter((h) => h !== house);
    if (others.length) shared = `Same menu as ${others.map((h) => h.replace(/ House$/, "")).join(", ")}`;
  } else if (hall.locations.length > 1) {
    shared = `Same menu at ${hall.locations.join(", ")}`;
  }

  return el("article", { class: "hall" },
    el("h2", {}, house || hall.name),
    shared ? el("p", { class: "shared" }, shared) : null,
    body
  );
}

function renderItem(item) {
  const meta = [];
  if (item.allergens.length) meta.push(`Contains ${item.allergens.join(", ").toLowerCase()}`);
  if (item.calories) meta.push(`${item.calories} cal`);

  return el("li", { class: "item" },
    el("div", { class: "item-top" },
      el("span", { class: "item-name" }, item.name),
      item.tags.map((t) => el("span", { class: `tag tag-${t}` }, TAG_LABELS[t] || t))
    ),
    meta.length ? el("div", { class: "item-meta" }, meta.join(". ")) : null
  );
}

function renderError(message) {
  $("meal-title").textContent = "Menus unavailable";
  $("meal-tabs").replaceChildren();
  $("filters").replaceChildren();
  $("halls").replaceChildren();
  const notice = $("notice");
  notice.className = "notice error";
  notice.replaceChildren(el("strong", {}, "Couldn't load menus. "), message);
  notice.hidden = false;
}

// ---------------------------------------------------------------- wire up

$("prev-day").addEventListener("click", () => { if (state.date) { state.date = shiftDate(state.date, -1); load(); } });
$("next-day").addEventListener("click", () => { if (state.date) { state.date = shiftDate(state.date, 1); load(); } });
$("staples").addEventListener("change", (e) => { state.staples = e.target.checked; load(); });
$("hall-select").addEventListener("change", (e) => {
  state.hall = e.target.value;
  saveHall(state.hall);
  if (state.menu) render(true);
});

load();
