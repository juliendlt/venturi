// Couches temps réel de la carte : production éolienne RTE par région (choroplèthe)
// et vent Open-Meteo par département (flèches). Les indicateurs viennent du gold ;
// cette page ne fait que les mettre en forme.
(() => {
  // Les flèches de vent n'apparaissent qu'à partir du niveau « Parcs » : le point
  // Open-Meteo est le centre de la bulle du département, qu'elles masqueraient.
  const WIND_MIN_ZOOM = 9;
  // Au-delà de 3 h, une valeur est « donnée ancienne » (US-04) : eco2mix temps réel
  // est publié avec environ 1 h de retard et les jobs tournent toutes les heures.
  const STALE_MS = 3 * 3600 * 1000;
  // Écart entre les deux taux de charge au-delà duquel la fiche l'explique (US-03).
  const GAP_WARNING_PCT = 20;

  // Taux de charge éolien (%) : classes et palette séquentielle.
  const LOAD_CLASSES = [
    { max: 10, color: "#edf8b1" },
    { max: 20, color: "#c7e9b4" },
    { max: 30, color: "#7fcdbb" },
    { max: 40, color: "#41b6c4" },
    { max: 60, color: "#1d91c0" },
    { max: Infinity, color: "#225ea8" },
  ];
  const NO_DATA_COLOR = "#c9ced4";

  // Vent à 100 m (m/s) : classes alignées sur les régimes de production du gold
  // (pipeline/gold/department_weather.py : CUT_IN, RATED, CUT_OUT) ; les modifier ensemble.
  const WIND_CLASSES = [
    { max: 3, color: "#8c96a1", label: "< 3" },
    { max: 6, color: "#74b3d8", label: "3 – 6" },
    { max: 9, color: "#3a87c2", label: "6 – 9" },
    { max: 12, color: "#1f5aa6", label: "9 – 12" },
    { max: 25, color: "#6a3d9a", label: "12 – 25" },
    { max: Infinity, color: "#c62828", label: "≥ 25" },
  ];
  const CARDINALS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSO", "SO", "OSO", "O", "ONO", "NO", "NNO"];

  const esc = v => String(v ?? "–").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const nf1 = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 });
  const nf0 = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 });
  const num = (v, unit, digits = 1) => v == null ? "–" : (digits ? nf1 : nf0).format(v) + (unit ? " " + unit : "");
  const timeFmt = new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "short", timeZone: "Europe/Paris" });
  const when = v => v ? timeFmt.format(new Date(v)) : "–";
  const isStale = v => !v || Date.now() - new Date(v).getTime() > STALE_MS;
  const staleTag = v => isStale(v) ? ' <span class="stale">donnée ancienne</span>' : "";
  const classColor = (classes, value) => classes.find(c => value < c.max).color;

  const state = {
    map: null,
    sources: {},
    energy: new Map(),
    weather: [],
    boundaries: null,
    regionLayer: null,
    windLayer: null,
    onRegionClick: null,
    windWanted: false,
  };

  function refreshWind() {
    if (!state.windLayer) return;
    const show = state.windWanted && state.map.getZoom() >= WIND_MIN_ZOOM;
    if (show && !state.map.hasLayer(state.windLayer)) state.windLayer.addTo(state.map);
    if (!show && state.map.hasLayer(state.windLayer)) state.windLayer.remove();
  }

  const source = key => state.sources[key] || { label: key, license: "", url: "#" };
  const sourceLink = key => `<a href="${esc(source(key).url)}" target="_blank" rel="noopener">${esc(source(key).label)}</a>`;

  // --- Production éolienne RTE par région -----------------------------------

  function sparkline(series) {
    if (!series || series.length < 2) return "";
    const w = 220, h = 44, values = series.map(p => p[1]);
    const max = Math.max(...values, 1);
    const t0 = new Date(series[0][0]).getTime(), t1 = new Date(series[series.length - 1][0]).getTime();
    const x = t => ((new Date(t).getTime() - t0) / Math.max(t1 - t0, 1)) * (w - 2) + 1;
    const y = v => h - 2 - (v / max) * (h - 6);
    const path = series.map((p, i) => `${i ? "L" : "M"}${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join("");
    return `<div class="spark"><svg width="${w}" height="${h}" role="img" aria-label="Production éolienne des dernières 24 heures">
        <path d="${path}" fill="none" stroke="#0b6e8a" stroke-width="1.6"/></svg>
      <span>24 h · max ${num(max, "MW", 0)}</span></div>`;
  }

  // Bloc « production RTE » de la fiche région, croisé avec la puissance OREOL.
  function energyBlock(code) {
    const e = state.energy.get(code);
    if (!e) {
      return `<div class="block"><h3>Production éolienne (RTE)</h3>
        <p class="muted">Donnée non disponible pour cette région${state.energy.size ? " (non couverte par eco2mix régional)" : " : lancer le job eco2mix"}.</p></div>`;
    }
    const gap = e.load_factor_gap_pct;
    const gapNote = gap != null && Math.abs(gap) > GAP_WARNING_PCT
      ? `<p class="note">Écart relatif de ${num(Math.abs(gap), "%", 0)} entre les deux taux de charge : RTE rapporte la production
         à sa propre capacité raccordée (environ ${num(e.rte_implied_capacity_mw, "MW", 0)}), alors que le registre OREOL recense
         ${num(e.oreol_capacity_mw, "MW", 0)} terrestres en exploitation. Les périmètres diffèrent : dates de recensement, et
         parcs en mer probablement inclus dans la production RTE de certaines régions côtières.</p>`
      : "";
    return `<div class="block"><h3>Production éolienne · ${when(e.measured_at)}${staleTag(e.measured_at)}</h3>
      <table>
        <tr><td>Production éolienne</td><td><b>${num(e.wind_mw, "MW", 0)}</b> <span class="src">RTE</span></td></tr>
        <tr><td>Consommation</td><td>${num(e.consumption_mw, "MW", 0)} <span class="src">RTE</span></td></tr>
        <tr><td>Taux de couverture</td><td>${num(e.wind_coverage_pct, "%")} de la consommation <span class="src">RTE</span></td></tr>
        <tr><td>Taux de charge RTE</td><td><b>${num(e.rte_load_factor_pct, "%")}</b> <span class="src">RTE · capacité RTE</span></td></tr>
        <tr><td>Taux de charge recalculé</td><td><b>${num(e.oreol_load_factor_pct, "%")}</b> <span class="src">RTE / puissance OREOL</span></td></tr>
      </table>
      ${gapNote}
      ${sparkline(e.series)}
      <p class="muted">Sources : ${sourceLink("odre.eco2mix_regional")} · ${sourceLink("oreol.wind_farm")}</p></div>`;
  }

  function regionStyle(feature) {
    const e = state.energy.get(feature.properties.code);
    const value = e ? e.rte_load_factor_pct : null;
    return {
      weight: 1.2,
      color: "#ffffff",
      fillColor: value == null ? NO_DATA_COLOR : classColor(LOAD_CLASSES, value),
      fillOpacity: value == null ? 0.35 : 0.6,
      // Hachures impossibles en canvas : le gris et la mention écrite signalent l'absence de donnée.
      dashArray: value == null ? "4 3" : null,
    };
  }

  function regionTooltip(feature) {
    const e = state.energy.get(feature.properties.code);
    const name = esc(feature.properties.nom);
    if (!e) return `<b>${name}</b><br>Production éolienne : donnée non disponible <span class="src">RTE</span>`;
    return `<b>${name}</b><br>
      Production éolienne : <b>${num(e.wind_mw, "MW", 0)}</b><br>
      Taux de charge (RTE) : <b>${num(e.rte_load_factor_pct, "%")}</b> · couverture ${num(e.wind_coverage_pct, "%")}<br>
      <span class="muted">Quart d'heure du ${when(e.measured_at)} (heure de Paris) · source RTE eco2mix</span>${staleTag(e.measured_at)}`;
  }

  function buildRegionLayer() {
    state.regionLayer = L.geoJSON(state.boundaries, {
      style: regionStyle,
      onEachFeature: (feature, layer) => {
        layer.bindTooltip(() => regionTooltip(feature), { sticky: true, className: "region-tip" });
        layer.on("click", event => state.onRegionClick && state.onRegionClick(feature.properties.code, event.latlng));
        layer.on("mouseover", () => layer.setStyle({ weight: 2.5, color: "#12303d" }));
        layer.on("mouseout", () => state.regionLayer.resetStyle(layer));
      },
    });
  }

  // --- Vent par département ---------------------------------------------------

  function cardinal(deg) {
    return deg == null ? "–" : CARDINALS[Math.round(deg / 22.5) % 16];
  }

  function windPopup(w) {
    return `<div class="popup">
      <h2>Vent · ${esc(window.departmentName ? window.departmentName(w.code) : w.code)}</h2>
      <table>
        <tr><td>Vent à 100 m</td><td><b>${num(w.wind_100m_ms, "m/s")}</b></td></tr>
        <tr><td>Vent à 10 m</td><td>${num(w.wind_10m_ms, "m/s")}</td></tr>
        <tr><td>Rafales à 10 m</td><td>${num(w.gusts_ms, "m/s")}</td></tr>
        <tr><td>Direction</td><td>${num(w.direction_deg, "°", 0)} (vient du ${cardinal(w.direction_deg)})</td></tr>
        <tr><td>Température</td><td>${num(w.temperature_c, "°C")}</td></tr>
        <tr><td>Régime attendu</td><td>${esc(w.regime)}</td></tr>
        <tr><td>Parc du département</td><td>${num(w.turbine_count, "", 0)} éoliennes · ${num(w.capacity_mw, "MW", 0)} en exploitation</td></tr>
        <tr><td>Heure du modèle</td><td>${when(w.observed_at)}${staleTag(w.observed_at)}</td></tr>
      </table>
      <p class="muted">Modèle météo au centre des éoliennes du département, pas une mesure au mât des parcs.
        Régime indicatif : démarrage vers 3 m/s, pleine puissance vers 12 m/s, coupure à 25 m/s.<br>
        Source : ${sourceLink("open_meteo.department_weather")}</p>
    </div>`;
  }

  function windMarker(w) {
    const color = classColor(WIND_CLASSES, w.wind_100m_ms ?? 0);
    // La direction météo indique d'où vient le vent : la flèche pointe là où il va.
    const rotation = ((w.direction_deg ?? 0) + 180) % 360;
    const size = 26;
    const html = `<svg width="${size}" height="${size}" viewBox="-13 -13 26 26" style="transform:rotate(${rotation}deg)" aria-hidden="true">
        <path d="M0,-11 L7,5 L0,1.5 L-7,5 Z" fill="${color}" stroke="#ffffff" stroke-width="1.5" stroke-linejoin="round"/></svg>`;
    return L.marker([w.lat, w.lon], {
      pane: "windPane",
      icon: L.divIcon({ className: "wind-icon", html, iconSize: [size, size], iconAnchor: [size / 2, size / 2] }),
      keyboard: false,
    })
      .bindTooltip(`${num(w.wind_100m_ms, "m/s")} à 100 m · ${cardinal(w.direction_deg)} · Open-Meteo, ${when(w.observed_at)}`)
      .bindPopup(() => windPopup(w));
  }

  function buildWindLayer() {
    state.windLayer = L.layerGroup(state.weather.filter(w => w.lat != null && w.lon != null).map(windMarker));
  }

  // --- Légendes, fraîcheur, attribution ----------------------------------------

  function legendHtml(kind) {
    if (kind === "energy") {
      let low = 0;
      const items = LOAD_CLASSES.map(c => {
        const label = c.max === Infinity ? `≥ ${low} %` : `${low} – ${c.max} %`;
        low = c.max;
        return `<span class="swatch" style="background:${c.color}"></span>${label}`;
      });
      items.push(`<span class="swatch" style="background:${NO_DATA_COLOR}"></span>non disponible`);
      return `<div class="legend-title">Taux de charge éolien (RTE)</div><div class="scale">${items.map(i => `<span>${i}</span>`).join("")}</div>`;
    }
    return `<div class="legend-title">Vent à 100 m (m/s), à partir du niveau Parcs</div><div class="scale">${WIND_CLASSES.map(c =>
      `<span><span class="swatch" style="background:${c.color}"></span>${c.label}</span>`).join("")}</div>`;
  }

  function latest(values) {
    return values.reduce((max, v) => (v && (!max || v > max) ? v : max), null);
  }

  function freshnessHtml(farmsUpdatedAt) {
    const energyAt = latest([...state.energy.values()].map(e => e.measured_at));
    const weatherAt = latest(state.weather.map(w => w.observed_at));
    const line = (label, value, live) => `<li><span>${label}</span><span>${value ? when(value) : "aucune donnée"}${live && value ? staleTag(value) : ""}</span></li>`;
    return `<ul class="freshness">
      ${line("Registre OREOL (mise à jour)", farmsUpdatedAt, false)}
      ${line("Production RTE (quart d'heure)", energyAt, true)}
      ${line("Vent Open-Meteo (heure du modèle)", weatherAt, true)}
    </ul>`;
  }

  function attributionHtml() {
    // Une mention par source (les deux jeux OREOL partagent la leur), avec sa licence (US-05).
    const seen = new Set();
    const items = Object.values(state.sources).filter(s => !seen.has(s.attribution) && seen.add(s.attribution)).map(s =>
      `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.attribution)}</a> (${esc(s.license)})`);
    return `&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> · ${items.join(" · ")}`;
  }

  async function getJson(url) {
    const response = await fetch(url);
    if (!response.ok) throw new Error(`${url} : HTTP ${response.status}`);
    return response.json();
  }

  window.layers = {
    legendHtml,
    energyBlock,
    freshnessHtml,
    attributionHtml,

    // Charge les données ; une source en échec n'empêche pas l'affichage des autres.
    async load(map, onRegionClick) {
      state.map = map;
      state.onRegionClick = onRegionClick;
      // Sous les marqueurs (600) : les bulles et les points restent cliquables.
      map.createPane("windPane").style.zIndex = 550;
      const [sources, energy, weather, boundaries] = await Promise.allSettled([
        getJson("/api/sources"), getJson("/api/energy"), getJson("/api/weather"), getJson("/api/geo/regions"),
      ]);
      if (sources.status === "fulfilled") state.sources = sources.value;
      if (energy.status === "fulfilled") state.energy = new Map(energy.value.map(e => [e.code, e]));
      if (weather.status === "fulfilled") state.weather = weather.value;
      state.boundaries = boundaries.status === "fulfilled" ? boundaries.value : { type: "FeatureCollection", features: [] };
      buildRegionLayer();
      buildWindLayer();
      map.on("zoomend", refreshWind);
      return { energyCount: state.energy.size, weatherCount: state.weather.length };
    },

    setVisible(kind, visible) {
      if (kind === "wind") {
        state.windWanted = visible;
        refreshWind();
      } else if (state.regionLayer) {
        if (visible) state.regionLayer.addTo(state.map).bringToBack(); else state.regionLayer.remove();
      }
    },

    // Les régions partagent le canvas des parcs et éoliennes : elles restent dessous,
    // pour que les points au-dessus gardent leurs clics.
    sendRegionsBack() {
      if (state.regionLayer && state.map && state.map.hasLayer(state.regionLayer)) state.regionLayer.bringToBack();
    },
  };
})();
