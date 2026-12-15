// Carte par niveaux (US-16) : France → région → département → parc → éoliennes.
// Un clic descend d'un niveau et cadre la carte sur la zone choisie ; le fil d'Ariane,
// le bouton « Retour », la touche Échap, un clic hors de la zone ou un dézoom
// remontent d'un niveau.
(() => {
  const rt = window.realtime;

  // --- Référentiel des territoires --------------------------------------------

  const REGION_NAMES = {
    "11": "Île-de-France", "24": "Centre-Val de Loire", "27": "Bourgogne-Franche-Comté",
    "28": "Normandie", "32": "Hauts-de-France", "44": "Grand Est", "52": "Pays de la Loire",
    "53": "Bretagne", "75": "Nouvelle-Aquitaine", "76": "Occitanie",
    "84": "Auvergne-Rhône-Alpes", "93": "Provence-Alpes-Côte d'Azur", "94": "Corse",
  };
  // Départements de chaque région (découpage de 2016) : les contours n'en portent pas la région.
  const REGION_DEPARTMENTS = {
    "11": ["75", "77", "78", "91", "92", "93", "94", "95"],
    "24": ["18", "28", "36", "37", "41", "45"],
    "27": ["21", "25", "39", "58", "70", "71", "89", "90"],
    "28": ["14", "27", "50", "61", "76"],
    "32": ["02", "59", "60", "62", "80"],
    "44": ["08", "10", "51", "52", "54", "55", "57", "67", "68", "88"],
    "52": ["44", "49", "53", "72", "85"],
    "53": ["22", "29", "35", "56"],
    "75": ["16", "17", "19", "23", "24", "33", "40", "47", "64", "79", "86", "87"],
    "76": ["09", "11", "12", "30", "31", "32", "34", "46", "48", "65", "66", "81", "82"],
    "84": ["01", "03", "07", "15", "26", "38", "42", "43", "63", "69", "73", "74"],
    "93": ["04", "05", "06", "13", "83", "84"],
    "94": ["2A", "2B"],
  };
  const DEPARTMENT_REGION = Object.fromEntries(
    Object.entries(REGION_DEPARTMENTS).flatMap(([region, codes]) => codes.map(code => [code, region])));

  const NO_STATE = "Non renseigné";
  const STATES = [
    { key: "En exploitation",            color: "#1a8f5c" },
    { key: "En construction",            color: "#e08a00" },
    { key: "En attente de construction", color: "#2f6fd0" },
    { key: "En démantèlement",           color: "#7a8591" },
    { key: NO_STATE,                     color: "#9a5bc4" },
  ];
  const COLOR = Object.fromEntries(STATES.map(s => [s.key, s.color]));
  const activeStates = new Set(STATES.map(s => s.key));

  // France métropolitaine, Corse comprise.
  const FRANCE_BOUNDS = L.latLngBounds([41.3, -5.2], [51.1, 9.6]);

  // --- Formats ------------------------------------------------------------------

  const fmt = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 });
  const fmt0 = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 });
  const esc = v => String(v ?? "–").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const num = (v, unit) => v == null ? "–" : fmt.format(v) + (unit ? " " + unit : "");
  const int = (v, unit) => v == null ? "–" : fmt0.format(v) + (unit ? " " + unit : "");
  const pct = v => v == null ? "n.d." : fmt0.format(v) + " %";
  const stateOf = farm => (farm && farm.state) || NO_STATE;

  // --- Données ------------------------------------------------------------------

  const data = {
    regions: new Map(),        // agrégats OREOL par région
    departments: new Map(),    // agrégats OREOL par département
    regionShapes: new Map(),   // contours GeoJSON
    departmentShapes: new Map(),
    departmentNames: new Map(),
    farms: [],
    farmById: new Map(),
    farmsByDepartment: new Map(),
    turbinesByFarm: new Map(),
    updatedAt: null,
  };
  const regionName = code => REGION_NAMES[code] || `Région ${code ?? "inconnue"}`;
  const departmentName = code => data.departmentNames.has(code) ? `${data.departmentNames.get(code)} (${code})` : `Département ${code ?? "inconnu"}`;
  const oreolSource = () => `<p class="muted">Source : registre OREOL, mis à jour le ${
    data.updatedAt ? new Date(data.updatedAt).toLocaleDateString("fr-FR", { timeZone: "Europe/Paris" }) : "–"}</p>`;

  // --- Carte --------------------------------------------------------------------

  const map = L.map("map", { zoomControl: false, zoomSnap: 0.25, minZoom: 5 });
  L.control.zoom({ position: "topright" }).addTo(map);
  L.control.scale({ imperial: false, position: "bottomright" }).addTo(map);
  // Fond OpenStreetMap, désaturé par la feuille de style pour laisser ressortir les données.
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19 }).addTo(map);

  // Contours, puis parcs et éoliennes au-dessus, en SVG dans deux volets : un contour
  // survolé passe au premier plan (bringToFront) sans couvrir les points, et un clic
  // hors d'un point atteint le contour situé dessous (un canvas couvrirait toute la carte).
  map.createPane("pointsPane").style.zIndex = 450;
  const shapeRenderer = L.svg({ padding: 0.5 });
  const pointRenderer = L.svg({ pane: "pointsPane", padding: 0.5 });
  const shapeLayer = L.layerGroup().addTo(map);
  const pointLayer = L.layerGroup().addTo(map);
  const cardLayer = L.layerGroup().addTo(map);

  // --- Navigation ---------------------------------------------------------------

  // Sélection courante. `baseZoom` est le zoom atteint en arrivant sur le niveau : un
  // dézoom d'un cran en dessous remonte au niveau supérieur.
  const nav = { level: "france", region: null, department: null, farm: null, baseZoom: null };
  const zoomStack = [];
  let moving = false;

  function viewPadding() {
    // Sur écran étroit, le panneau occupe le bas de la carte (voir la feuille de style).
    const narrow = window.innerWidth < 760;
    const panelHeight = document.getElementById("panel").offsetHeight;
    return narrow ? { paddingTopLeft: [20, 70], paddingBottomRight: [20, panelHeight + 30] }
                  : { paddingTopLeft: [360, 70], paddingBottomRight: [40, 30] };
  }

  // Cadre la carte sur une emprise, puis note le zoom d'arrivée.
  function frame(bounds, maxZoom = 15) {
    moving = true;
    const done = () => { moving = false; nav.baseZoom = map.getZoom(); };
    map.once("moveend", done);
    map.flyToBounds(bounds, { ...viewPadding(), maxZoom, duration: 0.7 });
    setTimeout(() => { if (moving) done(); }, 1500);
  }

  function shapeBounds(shapes, code) {
    const shape = shapes.get(code);
    return shape ? L.geoJSON(shape).getBounds() : null;
  }

  function goFrance(refit = true) {
    Object.assign(nav, { level: "france", region: null, department: null, farm: null });
    zoomStack.length = 0;
    render();
    if (refit) frame(FRANCE_BOUNDS);
  }

  function goRegion(code, refit = true) {
    if (!data.regionShapes.has(code)) return;
    Object.assign(nav, { level: "region", region: code, department: null, farm: null });
    zoomStack.length = 1;
    render();
    if (refit) frame(shapeBounds(data.regionShapes, code));
  }

  function goDepartment(code, refit = true) {
    Object.assign(nav, { level: "department", region: DEPARTMENT_REGION[code], department: code, farm: null });
    zoomStack.length = 2;
    render();
    if (refit) frame(shapeBounds(data.departmentShapes, code));
  }

  function goFarm(farm) {
    Object.assign(nav, { level: "farm", region: farm.region || DEPARTMENT_REGION[farm.department], department: farm.department, farm });
    zoomStack.length = 3;
    render();
    const points = (data.turbinesByFarm.get(farm.id) || []).map(t => [t.lat, t.lon]);
    frame(points.length ? L.latLngBounds(points).pad(0.4) : L.latLng(farm.lat, farm.lon).toBounds(1500), 15);
  }

  // Remonte d'un niveau. Sans recadrage (dézoom manuel), la vue reste où elle est.
  function goUp(refit = true) {
    if (nav.level === "farm") goDepartment(nav.department, refit);
    else if (nav.level === "department") goRegion(nav.region, refit);
    else if (nav.level === "region") goFrance(refit);
  }

  // Enregistre le zoom d'arrivée du niveau quitté, pour le dézoom (voir zoomend).
  function down(next) {
    return (...args) => { zoomStack.push(nav.baseZoom); next(...args); };
  }

  map.on("zoomend", () => {
    if (moving || nav.level === "france" || nav.baseZoom == null) return;
    if (map.getZoom() <= nav.baseZoom - 1) {
      const parentZoom = zoomStack[zoomStack.length - 1];
      goUp(false);
      nav.baseZoom = parentZoom ?? map.getZoom();
    }
  });
  map.on("click", () => goUp());
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !document.getElementById("view-map").hidden) goUp();
  });

  // --- Dessin -------------------------------------------------------------------

  // Centre visuel d'un contour : barycentre de son plus grand anneau.
  function centroid(feature) {
    const geometry = feature.geometry;
    const polygons = geometry.type === "MultiPolygon" ? geometry.coordinates : [geometry.coordinates];
    let best = null;
    for (const polygon of polygons) {
      const ring = polygon[0];
      let area = 0, x = 0, y = 0;
      for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
        const cross = ring[j][0] * ring[i][1] - ring[i][0] * ring[j][1];
        area += cross;
        x += (ring[j][0] + ring[i][0]) * cross;
        y += (ring[j][1] + ring[i][1]) * cross;
      }
      if (!best || Math.abs(area) > Math.abs(best.area)) best = { area, lon: x / (3 * area), lat: y / (3 * area) };
    }
    return [best.lat, best.lon];
  }

  // `hover: false` : zone choisie, qui garde son trait et absorbe les clics entre les
  // points (sans remonter d'un niveau).
  function shape(feature, style, { onClick, tooltip, interactive = true, hover = true } = {}) {
    const layer = L.geoJSON(feature, { renderer: shapeRenderer, style, interactive, bubblingMouseEvents: false });
    if (interactive) {
      if (hover) {
        layer.on("mouseover", event => { event.layer.setStyle({ weight: style.weight + 1.5, color: "#12303d" }); event.layer.bringToFront(); });
        layer.on("mouseout", event => event.layer.setStyle(style));
      }
      if (onClick) layer.on("click", event => { L.DomEvent.stopPropagation(event); onClick(); });
      if (tooltip) layer.bindTooltip(tooltip, { sticky: true, className: "shape-tip" });
    }
    return layer.addTo(shapeLayer);
  }

  // Étiquette posée au centre d'une zone : son nom et ses trois chiffres clés.
  function card(latlng, name, kpis, onClick, small = false, priority = 0) {
    const html = `<div class="zone${small ? " small" : ""}"><div class="zone-name">${esc(name)}</div>
      <div class="zone-kpis">${kpis.length ? kpis.map(([value, label]) => `<span><b>${value}</b>${label}</span>`).join("") : "<span>aucune éolienne en exploitation</span>"}</div></div>`;
    const marker = L.marker(latlng, {
      icon: L.divIcon({ className: "zone-icon", html, iconSize: [0, 0] }),
      keyboard: true, riseOnHover: true, bubblingMouseEvents: false, priority,
    });
    marker.on("click", event => { L.DomEvent.stopPropagation(event); onClick(); });
    return marker.addTo(cardLayer);
  }

  // Écarte les étiquettes qui se chevauchent, les plus grosses zones gardant leur
  // place. Seul le dessin bouge : l'ancre reste au centre de la zone. Sans place
  // libre, l'étiquette se réduit au nom, puis disparaît ; l'info-bulle de la zone
  // garde ses chiffres.
  function declutter() {
    const placed = [];
    const overlaps = box => placed.some(o => box.x < o.x + o.w && o.x < box.x + box.w && box.y < o.y + o.h && o.y < box.y + box.h);
    // Décalage libre le plus proche du centre, par pas de 6 px, jusqu'à 120 px.
    const freeSpot = base => {
      let best = null;
      for (let dy = -120; dy <= 120; dy += 6) {
        for (let dx = -120; dx <= 120; dx += 6) {
          const d = dx * dx + dy * dy;
          if ((!best || d < best.d) && !overlaps({ ...base, x: base.x + dx, y: base.y + dy })) best = { dx, dy, d };
        }
      }
      return best;
    };
    const markers = cardLayer.getLayers().sort((a, b) => b.options.priority - a.options.priority);
    for (const marker of markers) {
      const element = marker.getElement() && marker.getElement().firstElementChild;
      if (!element) continue;
      element.style.transform = "";
      element.hidden = false;
      element.classList.remove("collapsed");
      for (const collapsed of [false, true]) {
        element.classList.toggle("collapsed", collapsed);
        if (!element.offsetWidth) break;
        // Emplacement réel à l'écran, sans décalage, avec une marge de 3 px.
        const rect = element.getBoundingClientRect();
        const base = { x: rect.left - 3, y: rect.top - 3, w: rect.width + 6, h: rect.height + 6 };
        const spot = freeSpot(base);
        if (spot) {
          placed.push({ ...base, x: base.x + spot.dx, y: base.y + spot.dy });
          element.style.transform = `translate(calc(-50% + ${spot.dx}px), calc(-50% + ${spot.dy}px))`;
          break;
        }
        if (collapsed) element.hidden = true;
      }
    }
  }
  map.on("zoomend", declutter);

  const regionKpis = code => {
    const r = data.regions.get(code);
    return [[int(r?.operating_capacity_mw), "MW expl."], [int(r?.operating_turbine_count), "éoliennes"], [pct(rt.loadFactor(code)), "charge"]];
  };
  const departmentKpis = code => {
    const d = data.departments.get(code);
    const wind = rt.windSpeed(code);
    return [[int(d?.operating_capacity_mw), "MW expl."], [int(d?.operating_turbine_count), "éoliennes"],
            [wind == null ? "n.d." : `${num(wind)} ${rt.windArrow(code, 11)}`, "m/s"]];
  };

  // Zones voisines, en retrait mais cliquables : un clic y mène directement.
  const zoneTip = (name, kpis, action) =>
    `<b>${esc(name)}</b><br>${kpis.map(([value, label]) => `${value} ${label}`).join(" · ")}<br><span class="muted">Cliquer pour ${action}</span>`;

  const muted = { weight: 1, color: "#8d9aa6", fillColor: "#b8c1ca", fillOpacity: 0.3 };

  function drawFrance() {
    for (const [code, feature] of data.regionShapes) {
      const style = { weight: 1.2, color: "#4a5d6b", fillColor: rt.loadColor(code), fillOpacity: 0.75 };
      shape(feature, style, { onClick: down(() => goRegion(code)), tooltip: zoneTip(regionName(code), regionKpis(code), "voir les départements") });
      card(centroid(feature), regionName(code), regionKpis(code), down(() => goRegion(code)), code === "11", data.regions.get(code)?.operating_capacity_mw || 0);
    }
  }

  function drawRegion() {
    for (const [code, feature] of data.regionShapes) {
      if (code !== nav.region) shape(feature, muted, { onClick: () => goRegion(code), tooltip: esc(regionName(code)) });
    }
    for (const code of REGION_DEPARTMENTS[nav.region] || []) {
      const feature = data.departmentShapes.get(code);
      if (!feature) continue;
      const style = { weight: 1.2, color: "#4a5d6b", fillColor: rt.windColor(code), fillOpacity: 0.8 };
      shape(feature, style, { onClick: down(() => goDepartment(code)), tooltip: zoneTip(departmentName(code), departmentKpis(code), "voir les parcs") });
      const hasTurbines = (data.departments.get(code)?.operating_turbine_count || 0) > 0;
      card(centroid(feature), departmentName(code), hasTurbines ? departmentKpis(code) : [], down(() => goDepartment(code)),
        !hasTurbines, data.departments.get(code)?.operating_capacity_mw || 0);
    }
    shape(data.regionShapes.get(nav.region), { weight: 3, color: "#12303d", fill: false }, { interactive: false });
  }

  function drawDepartmentContext() {
    for (const [code, feature] of data.regionShapes) {
      if (code !== nav.region) shape(feature, muted, { onClick: () => goRegion(code), tooltip: esc(regionName(code)) });
    }
    for (const code of REGION_DEPARTMENTS[nav.region] || []) {
      const feature = data.departmentShapes.get(code);
      if (feature && code !== nav.department) {
        shape(feature, { ...muted, fillOpacity: 0.2 }, { onClick: () => goDepartment(code), tooltip: esc(departmentName(code)) });
      }
    }
    const own = data.departmentShapes.get(nav.department);
    if (own) shape(own, { weight: 3, color: "#12303d", fillColor: "#ffffff", fillOpacity: 0.15 }, { onClick: () => {}, hover: false });
  }

  function drawDepartment() {
    drawDepartmentContext();
    for (const farm of data.farmsByDepartment.get(nav.department) || []) {
      if (!activeStates.has(stateOf(farm)) || farm.lat == null) continue;
      L.circleMarker([farm.lat, farm.lon], {
        renderer: pointRenderer, bubblingMouseEvents: false,
        radius: Math.max(5, Math.sqrt(farm.capacity_mw || 1) * 2.2),
        weight: 1.5, color: "#ffffff", fillColor: COLOR[stateOf(farm)], fillOpacity: 0.9,
      })
        .bindTooltip(`<b>${esc(farm.name)}</b><br>${num(farm.capacity_mw, "MW")} · ${int(farm.located_turbine_count)} éoliennes<br><span class="muted">cliquer pour voir les éoliennes</span>`)
        .on("click", event => { L.DomEvent.stopPropagation(event); down(goFarm)(farm); })
        .addTo(pointLayer);
    }
  }

  function turbinePopup(turbine, farm) {
    return `<div class="popup">
      <h2>${esc(turbine.name)}</h2>
      <table>
        <tr><td>Parc</td><td>${esc(farm.name)}</td></tr>
        <tr><td>Constructeur</td><td>${esc(turbine.manufacturer)}</td></tr>
        <tr><td>Modèle</td><td>${esc(turbine.model)}</td></tr>
        <tr><td>Puissance unitaire</td><td><b>${num(turbine.capacity_mw, "MW")}</b></td></tr>
        <tr><td>Hauteur en bout de pale</td><td>${num(turbine.tip_height_m, "m")}</td></tr>
        <tr><td>Hauteur du moyeu</td><td>${num(turbine.hub_height_m, "m")}</td></tr>
        <tr><td>Diamètre du rotor</td><td>${num(turbine.rotor_diameter_m, "m")}</td></tr>
        <tr><td>Commune</td><td>${esc(turbine.commune)}</td></tr>
      </table>${oreolSource()}
    </div>`;
  }

  function drawFarm() {
    drawDepartmentContext();
    const farm = nav.farm;
    // Les autres parcs du département restent visibles, en retrait, pour situer celui-ci.
    for (const other of data.farmsByDepartment.get(nav.department) || []) {
      if (other.id === farm.id || other.lat == null) continue;
      L.circleMarker([other.lat, other.lon], {
        renderer: pointRenderer, bubblingMouseEvents: false, radius: 5,
        weight: 1, color: "#ffffff", fillColor: "#8a97a4", fillOpacity: 0.6,
      }).bindTooltip(esc(other.name)).on("click", event => { L.DomEvent.stopPropagation(event); goFarm(other); }).addTo(pointLayer);
    }
    const turbines = data.turbinesByFarm.get(farm.id) || [];
    for (const turbine of turbines) {
      L.circleMarker([turbine.lat, turbine.lon], {
        renderer: pointRenderer, bubblingMouseEvents: false, radius: 8,
        weight: 2, color: "#ffffff", fillColor: COLOR[stateOf(farm)], fillOpacity: 0.95,
      })
        .bindTooltip(`${esc(turbine.name)} · ${esc(turbine.model)} · ${num(turbine.capacity_mw, "MW")}`)
        .bindPopup(() => turbinePopup(turbine, farm), { maxWidth: 340 })
        .on("click", event => L.DomEvent.stopPropagation(event))
        .addTo(pointLayer);
    }
    // Nom du parc au-dessus de son éolienne la plus au nord.
    if (turbines.length) {
      const lon = turbines.reduce((sum, t) => sum + t.lon, 0) / turbines.length;
      L.tooltip({ permanent: true, direction: "top", offset: [0, -14], className: "farm-label", interactive: false })
        .setLatLng([Math.max(...turbines.map(t => t.lat)), lon])
        .setContent(esc(farm.name))
        .addTo(pointLayer);
    }
  }

  // --- Panneau ------------------------------------------------------------------

  function breadcrumb() {
    const items = [["France", nav.level === "france" ? null : () => goFrance()]];
    if (nav.region) items.push([regionName(nav.region), nav.level === "region" ? null : () => goRegion(nav.region)]);
    if (nav.department) items.push([departmentName(nav.department), nav.level === "department" ? null : () => goDepartment(nav.department)]);
    if (nav.farm) items.push([nav.farm.name || nav.farm.id, null]);
    const crumbs = document.getElementById("crumbs");
    crumbs.innerHTML = "";
    items.forEach(([label, action], index) => {
      if (index) crumbs.insertAdjacentHTML("beforeend", '<span class="sep" aria-hidden="true">›</span>');
      const element = document.createElement(action ? "button" : "span");
      element.textContent = label;
      if (action) { element.type = "button"; element.addEventListener("click", action); }
      else element.setAttribute("aria-current", "location");
      crumbs.appendChild(element);
    });
    document.getElementById("back").hidden = nav.level === "france";
  }

  const kpiBoxes = kpis => `<div class="stats">${kpis.map(([value, label]) =>
    `<div class="stat"><b>${value}</b><span>${label}</span></div>`).join("")}</div>`;

  // Liste cliquable des zones ou parcs du niveau, triée par puissance.
  function list(title, rows) {
    if (!rows.length) return "";
    return `<div class="section-title">${title}</div><ol class="list">${rows.map((row, i) =>
      `<li><button type="button" data-index="${i}"><span>${esc(row.label)}</span><span class="value">${row.value}</span></button></li>`).join("")}</ol>`;
  }

  function stateLegend(farms) {
    const counts = {};
    for (const farm of farms) counts[stateOf(farm)] = (counts[stateOf(farm)] || 0) + 1;
    return `<div class="section-title">État des parcs <span class="src">OREOL</span></div><div class="legend">${STATES.map(s =>
      `<label><input type="checkbox" data-state="${esc(s.key)}" ${activeStates.has(s.key) ? "checked" : ""}>
        <span class="dot" style="background:${s.color}"></span><span>${esc(s.key)}</span><span class="count">${int(counts[s.key] || 0)}</span></label>`).join("")}</div>`;
  }

  function panelContent() {
    if (nav.level === "france") {
      const regions = [...data.regions.values()].filter(r => REGION_NAMES[r.code]).sort((a, b) => b.operating_capacity_mw - a.operating_capacity_mw);
      const total = key => regions.reduce((s, r) => s + (r[key] || 0), 0);
      return {
        title: "France métropolitaine", sub: "Éolien terrestre du registre OREOL",
        kpis: [[int(total("operating_capacity_mw")), "MW en exploitation"], [int(total("operating_turbine_count")), "éoliennes en exploitation"], [int(total("farm_count")), "parcs recensés"]],
        recorded: { capacity: total("capacity_mw"), turbines: total("turbine_count") },
        body: `<div class="hint">Cliquez sur une région pour voir ses départements.</div>${rt.legendHtml("energy")}`,
        rows: regions.map(r => ({ label: regionName(r.code), value: int(r.operating_capacity_mw, "MW"), go: down(() => goRegion(r.code)) })),
        rowsTitle: "Régions par puissance en exploitation",
      };
    }
    if (nav.level === "region") {
      const r = data.regions.get(nav.region);
      const departments = (REGION_DEPARTMENTS[nav.region] || []).map(code => data.departments.get(code)).filter(Boolean)
        .sort((a, b) => b.operating_capacity_mw - a.operating_capacity_mw);
      return {
        title: regionName(nav.region), sub: `Région · ${int(r?.farm_count)} parcs recensés`,
        kpis: [[int(r?.operating_capacity_mw), "MW en exploitation"], [int(r?.operating_turbine_count), "éoliennes en exploitation"], [pct(rt.loadFactor(nav.region)), "taux de charge RTE"]],
        recorded: { capacity: r?.capacity_mw, turbines: r?.turbine_count },
        body: `<div class="hint">Cliquez sur un département pour voir ses parcs.</div>${rt.legendHtml("wind")}${rt.energyBlock(nav.region)}`,
        rows: departments.map(d => ({ label: departmentName(d.code), value: int(d.operating_capacity_mw, "MW"), go: down(() => goDepartment(d.code)) })),
        rowsTitle: "Départements par puissance en exploitation",
      };
    }
    if (nav.level === "department") {
      const d = data.departments.get(nav.department);
      const farms = [...(data.farmsByDepartment.get(nav.department) || [])].sort((a, b) => (b.capacity_mw || 0) - (a.capacity_mw || 0));
      const wind = rt.windSpeed(nav.department);
      return {
        title: departmentName(nav.department), sub: `Département · ${regionName(nav.region)}`,
        kpis: [[int(d?.operating_capacity_mw), "MW en exploitation"], [int(d?.operating_turbine_count), "éoliennes en exploitation"], [wind == null ? "n.d." : num(wind, "m/s"), "vent à 100 m"]],
        recorded: { capacity: d?.capacity_mw, turbines: d?.turbine_count },
        body: `<div class="hint">${farms.length ? "Cliquez sur un parc pour voir ses éoliennes. Taille du point : puissance du parc." : "Aucun parc éolien recensé dans ce département."}</div>
          ${farms.length ? stateLegend(farms) : ""}${rt.windBlock(nav.department)}`,
        rows: farms.map(f => ({ label: f.name || f.id, value: `${num(f.capacity_mw, "MW")} · ${int(f.located_turbine_count)} éol.`, go: () => down(goFarm)(f) })),
        rowsTitle: "Parcs par puissance",
      };
    }
    const farm = nav.farm;
    const turbines = data.turbinesByFarm.get(farm.id) || [];
    return {
      title: farm.name || farm.id, sub: `Parc · ${departmentName(farm.department)}`,
      kpis: [[num(farm.capacity_mw), "MW"], [int(farm.turbine_count), "éoliennes déclarées"], [esc(farm.commissioning_date ? farm.commissioning_date.slice(0, 4) : null), "mise en service"]],
      body: `<div class="hint">Cliquez sur une éolienne pour sa fiche.</div>
        <div class="block"><table>
          <tr><td>État</td><td><span class="dot" style="background:${COLOR[stateOf(farm)]}"></span> ${esc(stateOf(farm))}</td></tr>
          <tr><td>Statut</td><td>${esc(farm.permit_status)}</td></tr>
          <tr><td>Constructeur principal</td><td>${esc(farm.manufacturer)}</td></tr>
          <tr><td>Éoliennes localisées</td><td>${int(farm.located_turbine_count)} sur ${int(farm.turbine_count)}</td></tr>
        </table>${oreolSource()}</div>`,
      rows: turbines.map(t => ({ label: t.name || t.id, value: `${esc(t.model)} · ${num(t.capacity_mw, "MW")}`, go: () => openTurbine(t) })),
      rowsTitle: "Éoliennes du parc",
      level: "farm",
    };
  }

  function openTurbine(turbine) {
    pointLayer.eachLayer(layer => {
      if (layer.getLatLng && layer.getPopup && layer.getPopup() && layer.getLatLng().equals([turbine.lat, turbine.lon])) layer.openPopup();
    });
  }

  function renderPanel() {
    const content = panelContent();
    const body = document.getElementById("panel-body");
    // Total tous états (construction, attente, démantèlement compris), en second plan.
    const recorded = content.recorded
      ? `<p class="muted">Recensé tous états : ${int(content.recorded.capacity, "MW")} · ${int(content.recorded.turbines)} éoliennes.</p>` : "";
    body.innerHTML = `<h1>${esc(content.title)}</h1><div class="sub">${esc(content.sub)}</div>
      ${kpiBoxes(content.kpis)}${recorded}${content.level === "farm" ? "" : oreolSource()}${content.body}${list(content.rowsTitle, content.rows)}`;
    body.querySelectorAll(".list button").forEach(button =>
      button.addEventListener("click", () => content.rows[Number(button.dataset.index)].go()));
    body.querySelectorAll("input[data-state]").forEach(box => box.addEventListener("change", () => {
      if (box.checked) activeStates.add(box.dataset.state); else activeStates.delete(box.dataset.state);
      render();
    }));
    body.scrollTop = 0;
  }

  function render() {
    map.closePopup();
    shapeLayer.clearLayers();
    pointLayer.clearLayers();
    cardLayer.clearLayers();
    if (nav.level === "france") drawFrance();
    else if (nav.level === "region") drawRegion();
    else if (nav.level === "department") drawDepartment();
    else drawFarm();
    breadcrumb();
    renderPanel();
    declutter();
    // Lien partageable vers le niveau affiché : #r=<région>, #d=<département>, #p=<parc>.
    const hash = nav.farm ? `#p=${encodeURIComponent(nav.farm.id)}` : nav.department ? `#d=${nav.department}` : nav.region ? `#r=${nav.region}` : "";
    if (!document.getElementById("view-map").hidden) history.replaceState(null, "", location.pathname + hash);
  }

  // Ouvre le niveau désigné par le lien (#r=, #d=, #p=), sinon la France.
  function openFromHash() {
    const [key, value] = decodeURIComponent(location.hash.slice(1)).split("=");
    const farm = key === "p" ? data.farmById.get(value) : null;
    if (farm && farm.department) goFarm(farm);
    else if (key === "d" && data.departmentShapes.has(value)) goDepartment(value);
    else if (key === "r" && data.regionShapes.has(value)) goRegion(value);
    else { goFrance(false); nav.baseZoom = map.getZoom(); }
  }

  // --- Recherche ------------------------------------------------------------------

  function buildSearch() {
    const byLabel = new Map();
    const options = document.getElementById("farm-names");
    const sorted = [...data.farms].sort((a, b) => (a.name || "").localeCompare(b.name || "", "fr"));
    for (const farm of sorted) {
      // Plusieurs parcs peuvent porter le même nom : le département les distingue.
      let label = `${farm.name || farm.id}${farm.department ? " (" + farm.department + ")" : ""}`;
      if (byLabel.has(label)) label += ` – ${farm.id}`;
      byLabel.set(label, farm);
      options.insertAdjacentHTML("beforeend", `<option value="${esc(label)}">`);
    }
    const search = document.getElementById("search");
    search.addEventListener("change", () => {
      const farm = byLabel.get(search.value);
      if (farm && farm.department) { zoomStack.length = 0; goFarm(farm); search.value = ""; }
    });
  }

  // --- Chargement -------------------------------------------------------------------

  async function fetchJson(url) {
    const response = await fetch(url);
    if (!response.ok) throw new Error(`${url} : HTTP ${response.status}`);
    return response.json();
  }

  async function start() {
    map.fitBounds(FRANCE_BOUNDS, viewPadding());
    const [regions, departments, farms, turbines, regionShapes, departmentShapes] = await Promise.all([
      fetchJson("api/regions.json"), fetchJson("api/departments.json"), fetchJson("api/farms.json"), fetchJson("api/turbines.json"),
      fetchJson("api/geo/regions.json"), fetchJson("api/geo/departments.json"),
    ]);
    if (!farms.length) {
      document.getElementById("status").innerHTML =
        "Aucune donnée OREOL. Lancer le job puis exporter : <code>uv run venturi run oreol</code>, <code>uv run venturi export _site</code>.";
      return;
    }
    for (const r of regions) data.regions.set(r.code, r);
    for (const d of departments) data.departments.set(d.code, d);
    for (const f of regionShapes.features) data.regionShapes.set(f.properties.code, f);
    for (const f of departmentShapes.features) {
      data.departmentShapes.set(f.properties.code, f);
      data.departmentNames.set(f.properties.code, f.properties.nom);
    }
    data.farms = farms;
    for (const farm of farms) {
      data.farmById.set(farm.id, farm);
      if (!data.farmsByDepartment.has(farm.department)) data.farmsByDepartment.set(farm.department, []);
      data.farmsByDepartment.get(farm.department).push(farm);
    }
    for (const turbine of turbines) {
      if (!data.turbinesByFarm.has(turbine.farm_id)) data.turbinesByFarm.set(turbine.farm_id, []);
      data.turbinesByFarm.get(turbine.farm_id).push(turbine);
    }
    data.updatedAt = farms.reduce((max, f) => (f.updated_at && (!max || f.updated_at > max) ? f.updated_at : max), null);

    try {
      await rt.load();
    } catch (error) {
      // Les données temps réel sont un plus : leur échec laisse la carte OREOL utilisable.
      console.error(error);
    }
    buildSearch();
    openFromHash();
    document.getElementById("status").remove();
    document.getElementById("freshness").innerHTML = rt.freshnessHtml(data.updatedAt);
    const attribution = rt.attributionHtml();
    map.attributionControl.setPrefix('<a href="https://leafletjs.com" target="_blank" rel="noopener">Leaflet</a>');
    map.attributionControl.addAttribution(attribution);
    document.getElementById("sup-attribution").innerHTML = "Sources : " + attribution;
  }

  document.getElementById("back").addEventListener("click", () => goUp());

  window.carte = {
    invalidate: () => { map.invalidateSize(); declutter(); },
    start: () => start().catch(error => {
      console.error(error);
      document.getElementById("status").textContent = "Erreur de chargement : " + error.message;
    }),
  };
})();
