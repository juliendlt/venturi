// Données temps réel de la carte : production éolienne RTE par région et vent
// Open-Meteo par département. Les indicateurs viennent du gold ; ce module ne fait que
// les charger et les mettre en forme (couleurs, fiches, légendes, fraîcheur).
(() => {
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
    { max: 3, color: "#d9dee3", label: "< 3" },
    { max: 6, color: "#b3d4ea", label: "3 – 6" },
    { max: 9, color: "#74b3d8", label: "6 – 9" },
    { max: 12, color: "#3a87c2", label: "9 – 12" },
    { max: 25, color: "#1f5aa6", label: "12 – 25" },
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

  const state = { sources: {}, energy: new Map(), weather: new Map() };

  const source = key => state.sources[key] || { label: key, license: "", url: "#" };
  const sourceLink = key => `<a href="${esc(source(key).url)}" target="_blank" rel="noopener">${esc(source(key).label)}</a>`;

  // --- Production éolienne RTE par région -----------------------------------

  function sparkline(series) {
    if (!series || series.length < 2) return "";
    const w = 260, h = 44, values = series.map(p => p[1]);
    const max = Math.max(...values, 1);
    const t0 = new Date(series[0][0]).getTime(), t1 = new Date(series[series.length - 1][0]).getTime();
    const x = t => ((new Date(t).getTime() - t0) / Math.max(t1 - t0, 1)) * (w - 2) + 1;
    const y = v => h - 2 - (v / max) * (h - 6);
    const path = series.map((p, i) => `${i ? "L" : "M"}${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join("");
    return `<div class="spark"><svg width="${w}" height="${h}" role="img" aria-label="Production éolienne des dernières 24 heures">
        <path d="${path}" fill="none" stroke="#0b6e8a" stroke-width="1.6"/></svg>
      <span>24 h · max ${num(max, "MW", 0)}</span></div>`;
  }

  // Bloc « production RTE » d'une région, croisé avec la puissance OREOL (US-03).
  function energyBlock(code) {
    const e = state.energy.get(code);
    if (!e) {
      return `<div class="block"><h3>Production éolienne <span class="src">RTE</span></h3>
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
        <tr><td>Taux de couverture</td><td>${num(e.wind_coverage_pct, "%")} de la consommation</td></tr>
        <tr><td>Taux de charge RTE</td><td><b>${num(e.rte_load_factor_pct, "%")}</b> <span class="src">capacité RTE</span></td></tr>
        <tr><td>Taux de charge recalculé</td><td><b>${num(e.oreol_load_factor_pct, "%")}</b> <span class="src">RTE / OREOL</span></td></tr>
      </table>
      ${gapNote}
      ${sparkline(e.series)}
      <p class="muted">Sources : ${sourceLink("odre.eco2mix_regional")} · ${sourceLink("oreol.wind_farm")}</p></div>`;
  }

  const loadFactor = code => state.energy.get(code)?.rte_load_factor_pct ?? null;
  const loadColor = code => loadFactor(code) == null ? NO_DATA_COLOR : classColor(LOAD_CLASSES, loadFactor(code));

  // --- Vent par département ---------------------------------------------------

  const cardinal = deg => deg == null ? "–" : CARDINALS[Math.round(deg / 22.5) % 16];
  const windSpeed = code => state.weather.get(code)?.wind_100m_ms ?? null;
  const windColor = code => windSpeed(code) == null ? NO_DATA_COLOR : classColor(WIND_CLASSES, windSpeed(code));

  // Flèche orientée là où va le vent (la direction météo indique d'où il vient).
  function windArrow(code, size = 14) {
    const w = state.weather.get(code);
    if (!w || w.direction_deg == null) return "";
    const rotation = (w.direction_deg + 180) % 360;
    return `<svg class="arrow" width="${size}" height="${size}" viewBox="-7 -7 14 14" style="transform:rotate(${rotation}deg)" aria-hidden="true">
      <path d="M0,6 V-5 M-3.5,-1.5 L0,-5.5 L3.5,-1.5" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  }

  function windBlock(code) {
    const w = state.weather.get(code);
    if (!w) {
      return `<div class="block"><h3>Vent <span class="src">Open-Meteo</span></h3>
        <p class="muted">Donnée non disponible${state.weather.size ? " (département sans éolienne en exploitation)" : " : lancer le job weather"}.</p></div>`;
    }
    return `<div class="block"><h3>Vent · ${when(w.observed_at)}${staleTag(w.observed_at)}</h3>
      <table>
        <tr><td>Vent à 100 m</td><td><b>${num(w.wind_100m_ms, "m/s")}</b> ${windArrow(code)} vient du ${cardinal(w.direction_deg)}</td></tr>
        <tr><td>Vent à 10 m</td><td>${num(w.wind_10m_ms, "m/s")} · rafales ${num(w.gusts_ms, "m/s")}</td></tr>
        <tr><td>Température</td><td>${num(w.temperature_c, "°C")}</td></tr>
        <tr><td>Régime attendu</td><td><b>${esc(w.regime)}</b></td></tr>
      </table>
      <p class="muted">Modèle météo au centre des éoliennes du département, pas une mesure au mât.
        Régime indicatif : démarrage vers 3 m/s, pleine puissance vers 12 m/s, coupure à 25 m/s.
        Source : ${sourceLink("open_meteo.department_weather")}</p></div>`;
  }

  // --- Légendes, fraîcheur, attribution ----------------------------------------

  const latest = values => values.reduce((max, v) => (v && (!max || v > max) ? v : max), null);
  const energyAt = () => latest([...state.energy.values()].map(e => e.measured_at));
  const weatherAt = () => latest([...state.weather.values()].map(w => w.observed_at));

  function legendHtml(kind) {
    if (kind === "energy") {
      let low = 0;
      const items = LOAD_CLASSES.map(c => {
        const label = c.max === Infinity ? `≥ ${low} %` : `${low} – ${c.max} %`;
        low = c.max;
        return `<span class="swatch" style="background:${c.color}"></span>${label}`;
      });
      items.push(`<span class="swatch" style="background:${NO_DATA_COLOR}"></span>n.d.`);
      const at = energyAt();
      return `<div class="legend-title">Couleur : taux de charge éolien <span class="src">RTE</span>
        ${at ? `· quart d'heure du ${when(at)}${staleTag(at)}` : "· aucune donnée"}</div>
        <div class="scale">${items.map(i => `<span>${i}</span>`).join("")}</div>`;
    }
    const at = weatherAt();
    return `<div class="legend-title">Couleur : vent à 100 m (m/s) <span class="src">Open-Meteo</span>
      ${at ? `· modèle du ${when(at)}${staleTag(at)}` : "· aucune donnée"}</div>
      <div class="scale">${WIND_CLASSES.map(c => `<span><span class="swatch" style="background:${c.color}"></span>${c.label}</span>`).join("")}
      <span><span class="swatch" style="background:${NO_DATA_COLOR}"></span>n.d.</span></div>`;
  }

  function freshnessHtml(farmsUpdatedAt) {
    const line = (label, value, live) => `<li><span>${label}</span><span>${value ? when(value) : "aucune donnée"}${live && value ? staleTag(value) : ""}</span></li>`;
    return `<ul class="freshness">
      ${line("Registre OREOL (mise à jour)", farmsUpdatedAt, false)}
      ${line("Production RTE (quart d'heure)", energyAt(), true)}
      ${line("Vent Open-Meteo (heure du modèle)", weatherAt(), true)}
    </ul>`;
  }

  function attributionHtml() {
    // Une mention par source (les jeux d'une même source partagent la leur), avec sa licence (US-05).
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

  window.realtime = {
    energyBlock, windBlock, windArrow, legendHtml, freshnessHtml, attributionHtml,
    loadFactor, loadColor, windSpeed, windColor, staleTag, when,
    hasEnergy: () => state.energy.size > 0,
    hasWeather: () => state.weather.size > 0,
    weatherAt: code => state.weather.get(code)?.observed_at ?? null,

    // Charge les données ; une source en échec n'empêche pas l'affichage des autres.
    async load() {
      const [sources, energy, weather] = await Promise.allSettled([
        getJson("api/sources.json"), getJson("api/energy.json"), getJson("api/weather.json"),
      ]);
      if (sources.status === "fulfilled") state.sources = sources.value;
      if (energy.status === "fulfilled") state.energy = new Map(energy.value.map(e => [e.code, e]));
      if (weather.status === "fulfilled") state.weather = new Map(weather.value.map(w => [w.code, w]));
      for (const result of [sources, energy, weather]) if (result.status === "rejected") console.error(result.reason);
    },
  };
})();
