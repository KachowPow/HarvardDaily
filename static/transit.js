// The Harvard Daily — transit map.
// /api/transit/map draws the shuttle routes and stops once; /api/transit/live is polled for
// shuttle positions, shuttle arrival predictions and MBTA arrivals at Harvard.
// All text goes in through textContent (via el()), never innerHTML.

const REFRESH_MS = 15000;

const state = {
  map: null,          // {routes, stops, mbta_station}
  live: null,         // last /api/transit/live answer
  clockOffset: 0,     // server_time - browser time, in seconds
  routeLayers: new Map(),   // route id -> {line, hit}
  stopLayers: new Map(),    // stop id -> circle marker
  vehicleLayer: null,
  stationLayer: null,
  leaflet: null,
};

const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key === "style") node.style.cssText = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

// ---------------------------------------------------------------- time helpers

function nowSeconds() {
  return Date.now() / 1000 + state.clockOffset;
}

function eta(epoch) {
  const minutes = Math.round((epoch - nowSeconds()) / 60);
  if (minutes <= 0) return "now";
  if (minutes < 60) return `${minutes} min`;
  return new Date(epoch * 1000).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: "America/New_York" });
}

function etaList(arrivals) {
  return arrivals.map((a) => eta(a.time)).join(", ");
}

// ---------------------------------------------------------------- lookups

const routeById = (id) => state.map.routes.find((r) => r.id === id);
const vehicles = () => state.live?.shuttles?.vehicles || [];
const arrivals = () => state.live?.shuttles?.arrivals || [];

function arrivalsFor(routeId, stopId) {
  return arrivals().filter((a) => a.route_id === routeId && a.stop_id === stopId);
}

function nearestStop(vehicle) {
  const route = routeById(vehicle.route_id);
  const ids = route ? route.stops : Object.keys(state.map.stops);
  let best = null, bestDist = Infinity;
  for (const id of ids) {
    const s = state.map.stops[id];
    const d = (s.lat - vehicle.lat) ** 2 + ((s.lng - vehicle.lng) * Math.cos(s.lat * Math.PI / 180)) ** 2;
    if (d < bestDist) { best = s; bestDist = d; }
  }
  return best;
}

function nextStopFor(vehicle) {
  if (vehicle.stop_id && state.map.stops[vehicle.stop_id]) return { stop: state.map.stops[vehicle.stop_id], label: "Next stop" };
  const mine = arrivals().filter((a) => a.vehicle && a.vehicle === vehicle.label && state.map.stops[a.stop_id]);
  if (mine.length) return { stop: state.map.stops[mine[0].stop_id], label: "Next stop", time: mine[0].time };
  const near = nearestStop(vehicle);
  return near ? { stop: near, label: "Near" } : null;
}

// ---------------------------------------------------------------- tooltip content

function swatch(color) {
  return el("span", { class: "swatch", style: `background:${color}` });
}

function routeStatus(route) {
  const n = vehicles().filter((v) => v.route_id === route.id).length;
  return n ? `${n} shuttle${n === 1 ? "" : "s"} running` : "No shuttles running right now";
}

function routeTip(route) {
  const buses = vehicles().filter((v) => v.route_id === route.id);
  const anyArrivals = arrivals().some((a) => a.route_id === route.id);

  return el("div", { class: "tip" },
    el("div", { class: "tip-title" }, swatch(route.color), route.name, route.short_name ? el("span", { class: "tip-code" }, route.short_name) : null),
    el("p", { class: "tip-sub" }, routeStatus(route)),
    buses.length
      ? el("ul", { class: "tip-buses" }, buses.map((b) => {
          const next = nextStopFor(b);
          return el("li", {}, el("strong", {}, `Shuttle ${b.label}`), next ? ` · ${next.label.toLowerCase()} ${next.stop.name}` : "");
        }))
      : null,
    el("table", { class: "tip-stops" },
      el("tbody", {}, route.stops.map((id) => {
        const due = arrivalsFor(route.id, id);
        return el("tr", {},
          el("td", {}, state.map.stops[id].name),
          el("td", { class: "tip-eta" }, due.length ? etaList(due) : "—")
        );
      }))
    ),
    buses.length && !anyArrivals ? el("p", { class: "tip-note" }, "The tracker isn't publishing arrival times right now.") : null
  );
}

function stopTip(stop) {
  const routes = state.map.routes.filter((r) => r.stops.includes(stop.id));
  return el("div", { class: "tip" },
    el("div", { class: "tip-title" }, stop.name),
    el("table", { class: "tip-stops" },
      el("tbody", {}, routes.map((r) => {
        const due = arrivalsFor(r.id, stop.id);
        const running = vehicles().some((v) => v.route_id === r.id);
        return el("tr", {},
          el("td", {}, swatch(r.color), r.name),
          el("td", { class: "tip-eta" }, due.length ? etaList(due) : running ? "—" : "not running")
        );
      }))
    )
  );
}

function vehicleTip(vehicle) {
  const route = routeById(vehicle.route_id);
  const next = nextStopFor(vehicle);
  const age = vehicle.updated ? Math.max(0, Math.round(nowSeconds() - vehicle.updated)) : null;
  return el("div", { class: "tip" },
    el("div", { class: "tip-title" }, route ? swatch(route.color) : null, `Shuttle ${vehicle.label}`),
    el("p", { class: "tip-sub" }, route ? route.name : "Route unknown"),
    next ? el("p", {}, `${next.label}: `, el("strong", {}, next.stop.name), next.time ? ` · ${eta(next.time)}` : "") : null,
    age != null ? el("p", { class: "tip-note" }, `Position from ${age < 60 ? `${age}s` : `${Math.round(age / 60)} min`} ago`) : null
  );
}

function mbtaRows(limitPerKind = Infinity) {
  if (state.live?.mbta_error && !state.live?.mbta) return el("p", { class: "empty" }, "MBTA arrivals unavailable right now.");
  const rows = state.live?.mbta || [];
  if (!rows.length) return el("p", { class: "empty" }, "No MBTA arrivals predicted right now.");

  const groups = new Map();
  for (const r of rows) {
    if (!groups.has(r.group)) groups.set(r.group, { ...r, times: [] });
    groups.get(r.group).times.push(r.time);
  }
  const subway = [...groups.values()].filter((g) => g.kind === "subway");
  const bus = [...groups.values()].filter((g) => g.kind === "bus").sort((a, b) => a.times[0] - b.times[0]).slice(0, limitPerKind);
  const row = (g) => el("tr", {},
    el("td", {}, el("span", { class: g.kind === "subway" ? "mbta-chip mbta-red" : "mbta-chip mbta-bus" }, g.kind === "subway" ? "Red" : g.route),
      ` ${g.headsign || g.group}`),
    el("td", { class: "tip-eta" }, g.times.map(eta).join(", "))
  );
  return el("table", { class: "tip-stops mbta-table" },
    el("tbody", {},
      subway.map(row),
      bus.length ? el("tr", { class: "mbta-sep" }, el("td", { colspan: "2" }, "Buses from Harvard")) : null,
      bus.map(row)
    )
  );
}

function stationTip() {
  return el("div", { class: "tip" },
    el("div", { class: "tip-title" }, el("span", { class: "t-logo" }, "T"), "Harvard station"),
    mbtaRows(6)
  );
}

// ---------------------------------------------------------------- map drawing

// ---------------------------------------------------------------- hover card
// Details show in a card pinned to the map's corner rather than a tooltip at the cursor:
// a route's card lists every stop, which is too tall to float without being clipped.

const card = { el: null, content: null, pinned: false, hideTimer: null };

function showCard(content, pin = false) {
  clearTimeout(card.hideTimer);
  if (card.pinned && !pin) return;     // a tapped/clicked card stays until dismissed
  card.content = content;
  card.pinned = pin;
  card.el.replaceChildren(content());
  if (pin) {
    card.el.append(el("button", {
      type: "button", class: "card-close", "aria-label": "Close",
      onclick: (e) => { e.stopPropagation(); hideCard(true); },
    }, "×"));
  }
  card.el.hidden = false;
}

function hideCard(force = false) {
  if (card.pinned && !force) return;
  card.hideTimer = setTimeout(() => {
    card.el.hidden = true;
    card.content = null;
    card.pinned = false;
    highlight(null, false);
  }, force ? 0 : 120);
}

function bindTip(layer, content, routeId = null) {
  layer.on("mouseover", () => { showCard(content); if (routeId && !card.pinned) highlight(routeId(), true); });
  layer.on("mouseout", () => { if (!card.pinned) { hideCard(); if (routeId) highlight(routeId(), false); } });
  layer.on("click", (e) => {               // click / tap pins the card (touch screens have no hover)
    window.L.DomEvent.stopPropagation(e);
    showCard(content, true);
    if (routeId) highlight(routeId(), true);
  });
  layer.on("keypress", (e) => { if (e.originalEvent.key === "Enter") showCard(content, true); });
}

function highlight(routeId, on) {
  if (!routeId) on = false;
  for (const [id, layers] of state.routeLayers) {
    const active = id === routeId;
    layers.line.setStyle({
      weight: on && active ? 8 : 5,
      opacity: on && !active ? 0.25 : 0.9,
    });
    if (on && active) layers.line.bringToFront();
  }
  for (const marker of state.stopLayers.values()) marker.bringToFront();
}

function drawMap() {
  const L = window.L;
  const map = L.map("transit-map", { zoomControl: true, scrollWheelZoom: false, zoomSnap: 0.25 });
  state.leaflet = map;
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    className: "map-tiles",
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  }).addTo(map);

  const InfoCard = L.Control.extend({
    onAdd() {
      card.el = L.DomUtil.create("div", "map-card");
      card.el.hidden = true;
      L.DomEvent.disableClickPropagation(card.el);
      L.DomEvent.disableScrollPropagation(card.el);
      card.el.addEventListener("mouseenter", () => clearTimeout(card.hideTimer));
      card.el.addEventListener("mouseleave", () => hideCard());
      return card.el;
    },
  });
  new InfoCard({ position: "topright" }).addTo(map);
  map.on("click", () => hideCard(true));

  const bounds = L.latLngBounds([]);
  for (const route of state.map.routes) {
    const line = L.polyline(route.paths, { color: route.color, weight: 5, opacity: 0.9, interactive: false }).addTo(map);
    // a wide invisible copy makes the line easy to hover
    const hit = L.polyline(route.paths, { color: route.color, weight: 22, opacity: 0 }).addTo(map);
    bindTip(hit, () => routeTip(route), () => route.id);
    state.routeLayers.set(route.id, { line, hit });
    bounds.extend(line.getBounds());
  }

  for (const stop of Object.values(state.map.stops)) {
    const marker = L.circleMarker([stop.lat, stop.lng], {
      radius: 6, color: "#1D1F24", weight: 2, fillColor: "#FFFFFF", fillOpacity: 1,
    }).addTo(map);
    bindTip(marker, () => stopTip(stop));
    state.stopLayers.set(stop.id, marker);
  }

  const st = state.map.mbta_station;
  state.stationLayer = L.marker([st.lat, st.lng], {
    icon: L.divIcon({ className: "t-marker", html: "T", iconSize: [26, 26] }),
    keyboard: true, title: "Harvard MBTA station",
  }).addTo(map);
  bindTip(state.stationLayer, stationTip);
  bounds.extend([st.lat, st.lng]);

  state.vehicleLayer = L.layerGroup().addTo(map);
  // leave room on the right for the info card when the map is wide enough
  const wide = map.getSize().x >= 640;
  map.fitBounds(bounds, wide ? { paddingTopLeft: [24, 24], paddingBottomRight: [300, 24] } : { padding: [16, 16] });
}

function busIcon(v) {
  const route = routeById(v.route_id);
  const color = /^#[0-9A-Fa-f]{6}$/.test(route?.color || "") ? route.color : "#5B6270";
  const bearing = Number(v.bearing);
  const rotate = v.bearing != null && Number.isFinite(bearing) ? `transform:rotate(${bearing}deg)` : "display:none";
  return window.L.divIcon({
    className: "bus-marker",
    // only a checked #hex color and a number go into this markup
    html: `<span class="bus-dot" style="background:${color}"></span><span class="bus-arrow" style="${rotate};border-bottom-color:${color}"></span>`,
    iconSize: [24, 24],
  });
}

// Markers are moved in place, not recreated, so a hover card stays open across refreshes.
const vehicleMarkers = new Map(); // vehicle key -> {marker, vehicle}

function drawVehicles() {
  const seen = new Set();
  vehicles().forEach((v, i) => {
    const key = v.id || v.label || `#${i}`;
    seen.add(key);
    const existing = vehicleMarkers.get(key);
    if (existing) {
      existing.vehicle = v;
      existing.marker.setLatLng([v.lat, v.lng]);
      existing.marker.setIcon(busIcon(v));
      return;
    }
    const entry = { vehicle: v };
    entry.marker = window.L.marker([v.lat, v.lng], { icon: busIcon(v), zIndexOffset: 1000, title: `Shuttle ${v.label}` });
    bindTip(entry.marker, () => vehicleTip(entry.vehicle), () => entry.vehicle.route_id);
    state.vehicleLayer.addLayer(entry.marker);
    vehicleMarkers.set(key, entry);
  });
  for (const [key, entry] of vehicleMarkers) {
    if (!seen.has(key)) {
      state.vehicleLayer.removeLayer(entry.marker);
      vehicleMarkers.delete(key);
    }
  }
}

// ---------------------------------------------------------------- side panel

function renderPanel() {
  $("route-list").replaceChildren(...state.map.routes.map((route) => {
    const nextAnywhere = arrivals().filter((a) => a.route_id === route.id)[0];
    return el("li", {
      class: "route-item",
      tabindex: "0",
      onmouseenter: () => { highlight(route.id, true); showCard(() => routeTip(route)); },
      onmouseleave: () => { highlight(route.id, false); hideCard(); },
      onfocus: () => { highlight(route.id, true); showCard(() => routeTip(route)); },
      onblur: () => { highlight(route.id, false); hideCard(); },
    },
      el("div", { class: "route-name" }, swatch(route.color), route.name),
      el("div", { class: "route-meta" },
        routeStatus(route),
        nextAnywhere ? ` · next: ${state.map.stops[nextAnywhere.stop_id]?.name || "stop"} ${eta(nextAnywhere.time)}` : "")
    );
  }));
  $("mbta-list").replaceChildren(mbtaRows());

  const running = vehicles().length;
  const when = new Date(nowSeconds() * 1000).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: "America/New_York" });
  $("transit-status").textContent = `${running ? `${running} shuttle${running === 1 ? "" : "s"} running` : "No shuttles running right now"} · updated ${when}`;
}

// re-render the open card so its times stay current
function refreshOpenTooltips() {
  if (card.el && !card.el.hidden && card.content) showCard(card.content, card.pinned);
}

// ---------------------------------------------------------------- data

function showNotice(strong, text) {
  const n = $("notice");
  n.className = "notice error";
  n.replaceChildren(el("strong", {}, strong), text);
  n.hidden = false;
}

async function getJSON(url) {
  const res = await fetch(url);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `The server answered ${res.status}.`);
  return data;
}

async function refreshLive() {
  try {
    const live = await getJSON("/api/transit/live");
    state.clockOffset = live.server_time - Date.now() / 1000;
    state.live = live;
    $("notice").hidden = true;
    if (live.shuttles_error && !live.shuttles) showNotice("Shuttle tracker unavailable. ", live.shuttles_error);
  } catch (err) {
    showNotice("Couldn't refresh live data. ", err.message);
  }
  drawVehicles();
  renderPanel();
  refreshOpenTooltips();
}

async function start() {
  if (!window.L) {
    showNotice("The map library didn't load. ", "Check your internet connection and reload.");
    return;
  }
  try {
    state.map = await getJSON("/api/transit/map");
  } catch (err) {
    showNotice("Couldn't load the shuttle map. ", err.message);
    return;
  }
  drawMap();
  await refreshLive();
  setInterval(() => { if (!document.hidden) refreshLive(); }, REFRESH_MS);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshLive(); });
}

start();
