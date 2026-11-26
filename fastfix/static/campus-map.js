"use strict";

for (const container of document.querySelectorAll("[data-map]")) {
  const editable = container.dataset.map === "edit";
  const buildings = JSON.parse(container.dataset.buildings);
  const extent = [[0, 0], [550, 1000]];
  const map = L.map(container, {
    crs: L.CRS.Simple, minZoom: -4, maxZoom: 2, zoomSnap: 0.25,
    maxBounds: [[-180, -240], [730, 1240]], maxBoundsViscosity: 0.75,
    attributionControl: false, scrollWheelZoom: false, zoomControl: false,
  });
  L.control.zoom({position: "topright"}).addTo(map);
  const reset = L.control({position: "topright"});
  reset.onAdd = () => {
    const button = L.DomUtil.create("button", "map-reset");
    button.type = "button";
    button.title = "Fit campus map";
    button.setAttribute("aria-label", "Fit campus map");
    button.textContent = "⌂";
    L.DomEvent.disableClickPropagation(button);
    L.DomEvent.on(button, "click", () => map.fitBounds(extent));
    return button;
  };
  reset.addTo(map);

  L.rectangle(extent, {color: "#c6cdd6", weight: 1, fillColor: "#eff0eb", fillOpacity: 1, interactive: false}).addTo(map);
  const paths = [
    [[270, 82], [270, 915]], [[89, 240], [477, 240]], [[91, 728], [477, 728]],
    [[142, 595], [142, 725]], [[403, 690], [403, 728]],
  ];
  for (const path of paths) {
    L.polyline(path, {color: "#fffdfa", weight: 14, opacity: 1, interactive: false}).addTo(map);
    L.polyline(path, {color: "#c4c5bc", weight: 1, dashArray: "3 6", interactive: false}).addTo(map);
  }
  for (const [y, x] of [[475,145],[457,145],[478,172],[168,135],[139,157],[150,107],[322,864],[360,869],[366,904],[64,657],[52,685],[55,716],[490,833],[466,838]]) {
    L.circleMarker([y, x], {radius: 4, color: "#adc5b0", fillColor: "#c6d6bd", fillOpacity: 1, weight: 1, interactive: false}).addTo(map);
  }

  const layers = new Map();
  const mapMarker = L.divIcon({className: "campus-pin", html: "<span></span>", iconSize: [26, 32], iconAnchor: [13, 31]});
  let marker;
  const bounds = (b) => [[b.y_min, b.x_min], [b.y_max, b.x_max]];
  const contains = (b, x, y) => x >= b.x_min && x <= b.x_max && y >= b.y_min && y <= b.y_max;
  const baseStyle = (building, selected) => ({
    color: selected ? "#1c4baf" : building.active ? "#809bc1" : "#a7adb4",
    fillColor: selected ? "#bed2fa" : building.active ? "#e0e8f3" : "#e2e3e5",
    fillOpacity: 1,
    weight: selected ? 2 : 1,
  });

  for (const building of buildings) {
    const shape = L.rectangle(bounds(building), baseStyle(building, false)).addTo(map);
    layers.set(building.id, shape);
    const label = document.createElement("span");
    label.textContent = building.name;
    const labelIcon = L.divIcon({className: "campus-label", html: label, iconSize: [1, 1], iconAnchor: [0, 0]});
    L.marker([(building.y_min + building.y_max) / 2, (building.x_min + building.x_max) / 2],
      {icon: labelIcon, keyboard: false, interactive: false, zIndexOffset: 20}).addTo(map);
  }

  const highlight = (id) => {
    for (const building of buildings) layers.get(building.id).setStyle(baseStyle(building, building.id === id));
  };
  const putMarker = (x, y) => {
    if (marker) marker.setLatLng([y, x]);
    else marker = L.marker([y, x], {icon: mapMarker, interactive: false, keyboard: false, zIndexOffset: 100}).addTo(map);
  };
  map.fitBounds(extent);
  if (!editable) {
    highlight(Number(container.dataset.building));
    putMarker(Number(container.dataset.x), Number(container.dataset.y));
    continue;
  }

  const disclosure = container.closest(".location-editor");
  if (disclosure) disclosure.addEventListener("toggle", () => {
    if (disclosure.open) {
      map.invalidateSize({pan: false});
      map.fitBounds(extent);
    }
  });

  const form = container.closest("form");
  const select = form.elements.namedItem("building");
  const xInput = form.elements.namedItem("pin_x");
  const yInput = form.elements.namedItem("pin_y");
  const output = document.getElementById("map-message");
  const boundsHint = document.getElementById("bounds");
  const current = () => buildings.find((b) => b.id === Number(select.value));
  const describe = (text, error = false) => {
    output.textContent = text;
    output.classList.toggle("map-error", error);
  };
  const update = () => {
    const chosen = current();
    highlight(chosen?.id);
    if (chosen) boundsHint.textContent = `X ${chosen.x_min} to ${chosen.x_max} · Y ${chosen.y_min} to ${chosen.y_max}`;
    else boundsHint.textContent = "Choose a building to see its coordinate bounds.";
    const x = xInput.valueAsNumber;
    const y = yInput.valueAsNumber;
    if (chosen && Number.isInteger(x) && Number.isInteger(y) && contains(chosen, x, y)) {
      putMarker(x, y);
      describe(`Pin placed in ${chosen.name} · X ${x}, Y ${y}`);
      return true;
    }
    if (marker) {
      marker.remove();
      marker = null;
    }
    describe(chosen ? "Click inside the highlighted building to place a pin." : "Select a building on the map or from the list.");
    return false;
  };

  select.addEventListener("change", () => {
    xInput.value = "";
    yInput.value = "";
    update();
  });
  xInput.addEventListener("input", update);
  yInput.addEventListener("input", update);
  map.on("click", (event) => {
    const x = Math.round(event.latlng.lng);
    const y = Math.round(event.latlng.lat);
    const previous = current();
    const match = previous && contains(previous, x, y) ? previous : buildings.find((b) => contains(b, x, y));
    if (!match) {
      describe("Place the pin inside a building outline.", true);
      return;
    }
    select.value = String(match.id);
    xInput.value = String(x);
    yInput.value = String(y);
    update();
  });
  form.addEventListener("submit", (event) => {
    if (update()) return;
    event.preventDefault();
    describe("Place a map pin or enter valid coordinates before submitting.", true);
    container.focus();
  });
  update();
}
