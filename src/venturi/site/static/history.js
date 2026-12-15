// Onglet Historique : lit api/history.json, écrit par `venturi export` (site/history.py).
// Tous les chiffres affichés viennent de ce fichier : la page choisit le périmètre et la
// période, puis met en forme ; elle ne calcule aucune moyenne, aucun extremum ni écart.
(() => {
  const PERIOD_LABELS = { "14": "14 jours", "30": "30 jours", all: "Tout l'historique" };
  const TREND = {
    up: { arrow: "↑", label: "Hausse" },
    down: { arrow: "↓", label: "Baisse" },
    stable: { arrow: "→", label: "Stable" },
  };
  // Couverture d'un KPI selon son agrégat (`table`), à défaut selon sa source.
  // Sources citées en pied d'onglet : OREOL fournit les puissances des facteurs de
  // charge et la pondération du vent.
  const TAB_SOURCES = ["eco2mix", "oreol", "weather"];

  // Courbe : hauteur en px, marges hautes et basses pour les repères min et max, marge
  // horizontale en % pour que les points des bords restent entiers.
  const CHART_HEIGHT = 170;
  const PLOT_TOP = 22;
  const PLOT_BOTTOM = 22;
  const X_PAD = 1.5;

  const NBSP = " ";
  const root = document.getElementById("history-content");
  const attribution = document.getElementById("history-attribution");
  const state = { data: null, sources: {}, scope: "FR", period: "14", loading: null };
  const charts = new Map();

  const esc = v => String(v ?? "–").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const nfInt = new Intl.NumberFormat("fr-FR");
  const dtf = new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "short", timeZone: "Europe/Paris" });
  // Les jours sont des dates calendaires (heure de Paris) sans heure : lus à minuit UTC
  // et formatés en UTC, ils gardent leur date quel que soit le fuseau du navigateur.
  const dayFmt = new Intl.DateTimeFormat("fr-FR", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  const shortDayFmt = new Intl.DateTimeFormat("fr-FR", { day: "numeric", month: "short", timeZone: "UTC" });
  const longDayFmt = new Intl.DateTimeFormat("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
  const toDate = day => new Date(`${day}T00:00:00Z`);
  const day = v => v ? dayFmt.format(toDate(v)) : "–";
  const shortDay = v => v ? shortDayFmt.format(toDate(v)) : "–";
  const longDay = v => v ? longDayFmt.format(toDate(v)) : "–";
  const when = v => v ? dtf.format(new Date(v)) : "–";

  const formatters = new Map();
  function formatter(decimals, signed) {
    const key = `${decimals}:${signed}`;
    if (!formatters.has(key)) {
      formatters.set(key, new Intl.NumberFormat("fr-FR", {
        minimumFractionDigits: decimals, maximumFractionDigits: decimals, signDisplay: signed ? "exceptZero" : "auto",
      }));
    }
    return formatters.get(key);
  }
  const decimals = kpi => kpi.decimals ?? 1;
  const amount = (v, kpi) => v == null ? "–" : formatter(decimals(kpi), false).format(v) + NBSP + kpi.unit;
  // Écart à une moyenne : en points pour un KPI déjà en %, sinon dans l'unité du KPI.
  const deltaUnit = kpi => kpi.delta === "points" ? "pts" : kpi.unit;
  const signed = (v, kpi) => formatter(decimals(kpi), true).format(v) + NBSP + deltaUnit(kpi);
  const signedPercent = v => formatter(1, true).format(v) + NBSP + "%";

  const source = key => state.sources[key] || { label: key, attribution: key, license: "", url: "" };
  const sourceLink = key => {
    const s = source(key);
    const name = s.url ? `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.label)}</a>` : esc(s.label);
    return s.license ? `${name} (${esc(s.license)})` : name;
  };
  const coverageOf = kpi => state.data.coverage?.[kpi.table] ?? null;

  // --- En-tête : filtres et période couverte ---------------------------------------

  function filtersHtml() {
    const { data } = state;
    const [france, ...regions] = data.scopes;
    const option = scope => `<option value="${esc(scope.code)}"${scope.code === state.scope ? " selected" : ""}>${esc(scope.name)}</option>`;
    const periods = data.periods.map(period => `<label class="seg">
        <input type="radio" name="history-period" value="${esc(period)}"${period === state.period ? " checked" : ""}>
        <span>${esc(PERIOD_LABELS[period] || period)}</span></label>`).join("");
    return `<div class="hist-filters">
        <label class="hist-field">Périmètre
          <select id="history-scope">${option(france)}${regions.length ? `<optgroup label="Régions">${regions.map(option).join("")}</optgroup>` : ""}</select>
        </label>
        <fieldset class="hist-field hist-periods"><legend>Période</legend><div class="segs">${periods}</div></fieldset>
      </div>`;
  }

  function coverageHtml() {
    const { energy, weather } = state.data.coverage || {};
    const energyText = energy
      ? `du ${esc(day(energy.first_day))} au ${esc(day(energy.last_day))}, ${esc(nfInt.format(energy.day_count))} jours complets`
      : "aucun jour complet";
    const weatherText = weather
      ? `depuis la mise en service du ${esc(day(weather.first_day))} (${esc(nfInt.format(weather.day_count))} jours complets, jusqu'au ${esc(day(weather.last_day))})`
      : "aucun jour complet";
    return `<ul class="hist-coverage">
        <li><span>Historique ${esc(source("eco2mix").attribution)}</span> ${energyText}</li>
        <li><span>Historique ${esc(source("weather").attribution)}</span> ${weatherText}</li>
      </ul>
      <p class="hist-help">Jour calendaire, heure de Paris. Valeur actuelle : dernier jour complet.
        Un jour absent ou incomplet (jour en cours compris) n'a pas de valeur : il apparaît comme un trou dans la courbe.
        Tendance et écarts : par rapport à la moyenne des 7 et des 30 jours qui précèdent la valeur actuelle.</p>`;
  }

  // --- Carte d'un KPI ---------------------------------------------------------------

  function trendHtml(trend) {
    const t = TREND[trend];
    if (!t) return '<span class="trend none" title="Moyenne des 7 jours précédents indisponible">Tendance indisponible</span>';
    return `<span class="trend ${trend}" title="Par rapport à la moyenne des 7 jours précédents"><span aria-hidden="true">${t.arrow}</span> ${t.label}</span>`;
  }

  function comparisonHtml(label, comparison, kpi) {
    if (!comparison) return `<div><dt>${label}</dt><dd class="insufficient">historique insuffisant</dd></div>`;
    const percent = comparison.percent == null ? "" : ` (${esc(signedPercent(comparison.percent))})`;
    return `<div><dt>${label}</dt><dd><b>${esc(amount(comparison.average, kpi))}</b>
        <span class="delta">écart ${esc(signed(comparison.difference, kpi))}${percent}</span></dd></div>`;
  }

  function extremesHtml(stats, kpi) {
    const label = PERIOD_LABELS[state.period] ? PERIOD_LABELS[state.period].toLowerCase() : state.period;
    if (!stats) return `<p class="muted">Aucun jour complet sur la période (${esc(label)}).</p>`;
    return `<dl class="hist-extremes">
        <div><dt>Minimum</dt><dd><b>${esc(amount(stats.min.value, kpi))}</b> le ${esc(day(stats.min.day))}</dd></div>
        <div><dt>Maximum</dt><dd><b>${esc(amount(stats.max.value, kpi))}</b> le ${esc(day(stats.max.day))}</dd></div>
        <div><dt>Moyenne de la période</dt><dd><b>${esc(amount(stats.average, kpi))}</b> sur ${esc(nfInt.format(stats.day_count))} jours complets</dd></div>
      </dl>`;
  }

  function cardHtml(kpi, series) {
    const coverage = coverageOf(kpi);
    const current = series?.current;
    const id = `kpi-${kpi.key}`;
    return `<article class="kpi-card" aria-labelledby="${esc(id)}">
        <header><h3 id="${esc(id)}">${esc(kpi.label)}</h3>${trendHtml(series?.trend)}</header>
        <div class="kpi-current">
          <b>${esc(amount(current?.value, kpi))}</b>
          <span>${current ? `le ${esc(longDay(current.day))}, dernier jour complet` : "aucun jour complet"}</span>
        </div>
        <dl class="kpi-compare">
          ${comparisonHtml("Moyenne des 7 jours précédents", series?.avg_7d, kpi)}
          ${comparisonHtml("Moyenne des 30 jours précédents", series?.avg_30d, kpi)}
        </dl>
        ${chartHtml(kpi, series)}
        ${extremesHtml(series?.periods?.[state.period], kpi)}
        <p class="note">${esc(kpi.note)}</p>
        <p class="kpi-source">Source : ${(kpi.sources || []).map(sourceLink).join(" + ")} · dernière donnée reçue : ${coverage ? esc(when(coverage.last_data_at)) : "aucune"}</p>
      </article>`;
  }

  // --- Courbe journalière en SVG ------------------------------------------------------

  // Jours, valeurs et moyenne glissante de la période choisie : les N derniers éléments.
  function periodSlice(series) {
    const days = state.data.days;
    const size = state.period === "all" ? days.length : Math.min(Number(state.period) || days.length, days.length);
    return {
      days: days.slice(-size),
      values: (series?.values || []).slice(-size),
      rolling: (series?.rolling_7d || []).slice(-size),
    };
  }

  const xPos = (index, count) => count === 1 ? 50 : X_PAD + (index / (count - 1)) * (100 - 2 * X_PAD);
  const pct = v => `${v.toFixed(2)}%`;

  function chartHtml(kpi, series) {
    const { days, values, rolling } = periodSlice(series);
    const stats = series?.periods?.[state.period];
    if (!stats || !values.some(v => v != null)) {
      return '<div class="hist-chart empty-chart">Aucune valeur à tracer sur la période.</div>';
    }
    charts.set(kpi.key, { kpi, days, values, rolling });

    // Échelle verticale du dessin : englobe les valeurs et la moyenne glissante affichées.
    const drawn = [...values, ...rolling].filter(v => v != null);
    let low = Math.min(...drawn);
    let high = Math.max(...drawn);
    const span = high - low || Math.abs(high) || 1;
    low -= span * 0.06;
    high += span * 0.06;
    const y = v => (PLOT_TOP + ((high - v) / (high - low)) * (CHART_HEIGHT - PLOT_TOP - PLOT_BOTTOM)).toFixed(1);
    const x = index => pct(xPos(index, days.length));
    const step = days.length > 1 ? (100 - 2 * X_PAD) / (days.length - 1) : 100 - 2 * X_PAD;

    // Bande grise sur chaque jour sans valeur, bornée à la zone de tracé.
    const gapBand = i => {
      const left = Math.max(0, xPos(i, days.length) - step / 2);
      const right = Math.min(100, xPos(i, days.length) + step / 2);
      return `<rect x="${pct(left)}" width="${pct(right - left)}" y="${PLOT_TOP / 2}" height="${CHART_HEIGHT - PLOT_TOP}"/>`;
    };
    const gaps = values.map((v, i) => v == null ? gapBand(i) : "").join("");
    const lines = list => list.map((v, i) => i && v != null && list[i - 1] != null
      ? `<line x1="${x(i - 1)}" y1="${y(list[i - 1])}" x2="${x(i)}" y2="${y(v)}"/>` : "").join("");
    const dots = values.map((v, i) => v == null ? "" : `<circle cx="${x(i)}" cy="${y(v)}" r="2.6"/>`).join("");
    const zero = low < 0 && high > 0 ? `<line class="zero" x1="0" x2="100%" y1="${y(0)}" y2="${y(0)}"/>` : "";
    const sameExtremes = stats.min.value === stats.max.value;
    const ref = (v, cls, label, below) => `<line class="ref" x1="0" x2="100%" y1="${y(v)}" y2="${y(v)}"/>
        <text class="ref-label ${cls}" x="2" y="${(Number(y(v)) + (below ? 13 : -5)).toFixed(1)}">${esc(label)}</text>`;
    const middle = Math.floor((days.length - 1) / 2);

    const description = `${kpi.label} : courbe journalière du ${day(days[0])} au ${day(days[days.length - 1])}, `
      + `minimum ${amount(stats.min.value, kpi)} le ${day(stats.min.day)}, maximum ${amount(stats.max.value, kpi)} le ${day(stats.max.day)}. `
      + "Flèches gauche et droite : lire la valeur de chaque jour.";

    return `<figure class="hist-chart">
        <div class="plot" tabindex="0" role="img" data-key="${esc(kpi.key)}" aria-label="${esc(description)}">
          <svg width="100%" height="${CHART_HEIGHT}" aria-hidden="true" focusable="false">
            <g class="gaps">${gaps}</g>
            ${zero}
            ${ref(stats.max.value, "max", `max ${amount(stats.max.value, kpi)} · ${shortDay(stats.max.day)}`, false)}
            ${sameExtremes ? "" : ref(stats.min.value, "min", `min ${amount(stats.min.value, kpi)} · ${shortDay(stats.min.day)}`, true)}
            <g class="rolling">${lines(rolling)}</g>
            <g class="daily">${lines(values)}</g>
            <g class="dots">${dots}</g>
            <line class="cursor" x1="0" x2="0" y1="0" y2="100%" visibility="hidden"/>
            <circle class="cursor-dot" cx="0" cy="0" r="4.5" visibility="hidden"/>
          </svg>
          <div class="tip" hidden></div>
        </div>
        <div class="x-axis" aria-hidden="true">
          <span style="left:${x(0)}">${esc(shortDay(days[0]))}</span>
          ${days.length > 2 ? `<span class="mid" style="left:${x(middle)}">${esc(shortDay(days[middle]))}</span>` : ""}
          ${days.length > 1 ? `<span class="end" style="left:${x(days.length - 1)}">${esc(shortDay(days[days.length - 1]))}</span>` : ""}
        </div>
        <figcaption class="legend-line">
          <span><i class="key daily"></i>valeur du jour</span>
          <span><i class="key rolling"></i>moyenne glissante 7 jours</span>
          <span><i class="key gap"></i>jour absent ou incomplet</span>
        </figcaption>
        <p class="sr-only" aria-live="polite"></p>
      </figure>`;
  }

  // Curseur de lecture d'une courbe : survol à la souris, flèches au clavier.
  function attachChart(plot) {
    const chart = charts.get(plot.dataset.key);
    if (!chart) return;
    const { kpi, days, values, rolling } = chart;
    const svg = plot.querySelector("svg");
    const cursor = svg.querySelector(".cursor");
    const dot = svg.querySelector(".cursor-dot");
    const tip = plot.querySelector(".tip");
    const live = plot.parentElement.querySelector("[aria-live]");
    const dotOf = index => svg.querySelectorAll(".dots circle")[values.slice(0, index).filter(v => v != null).length];
    let index = null;

    function show(i, announce) {
      index = Math.max(0, Math.min(days.length - 1, i));
      const position = xPos(index, days.length);
      cursor.setAttribute("x1", pct(position));
      cursor.setAttribute("x2", pct(position));
      cursor.setAttribute("visibility", "visible");
      if (values[index] != null) {
        dot.setAttribute("cx", pct(position));
        dot.setAttribute("cy", dotOf(index).getAttribute("cy"));
        dot.setAttribute("visibility", "visible");
      } else {
        dot.setAttribute("visibility", "hidden");
      }
      const value = values[index] == null ? "pas de valeur (jour absent ou incomplet)" : amount(values[index], kpi);
      const text = `${day(days[index])} : ${value} · moyenne glissante 7 jours : ${rolling[index] == null ? "indisponible" : amount(rolling[index], kpi)}`;
      tip.textContent = text;
      tip.hidden = false;
      tip.style.left = pct(position);
      tip.dataset.side = position < 25 ? "left" : position > 75 ? "right" : "center";
      if (announce) live.textContent = text;
    }

    function hide() {
      cursor.setAttribute("visibility", "hidden");
      dot.setAttribute("visibility", "hidden");
      tip.hidden = true;
    }

    plot.addEventListener("pointermove", event => {
      const box = svg.getBoundingClientRect();
      const position = ((event.clientX - box.left) / box.width) * 100;
      const fraction = days.length === 1 ? 0 : (position - X_PAD) / (100 - 2 * X_PAD);
      show(Math.round(fraction * (days.length - 1)), false);
    });
    plot.addEventListener("pointerleave", () => { if (document.activeElement !== plot) hide(); });
    plot.addEventListener("focus", () => {
      let last = values.length - 1;
      while (last > 0 && values[last] == null) last -= 1;
      show(index ?? last, true);
    });
    plot.addEventListener("blur", hide);
    plot.addEventListener("keydown", event => {
      const moves = { ArrowLeft: -1, ArrowRight: 1 };
      if (event.key in moves) show((index ?? days.length - 1) + moves[event.key], true);
      else if (event.key === "Home") show(0, true);
      else if (event.key === "End") show(days.length - 1, true);
      else return;
      event.preventDefault();
    });
  }

  // --- Rendu ------------------------------------------------------------------------

  function renderCards() {
    const scope = state.data.scopes.find(s => s.code === state.scope) || state.data.scopes[0];
    state.scope = scope.code;
    charts.clear();
    const cards = document.getElementById("history-cards");
    cards.innerHTML = state.data.kpis.map(kpi => cardHtml(kpi, scope.kpis?.[kpi.key])).join("");
    cards.querySelectorAll(".plot").forEach(attachChart);
    document.getElementById("history-scope-name").textContent = scope.name;
    document.getElementById("history-status").textContent =
      `Affichage : ${scope.name}, ${(PERIOD_LABELS[state.period] || state.period).toLowerCase()}.`;
  }

  function render() {
    const { data } = state;
    if (!data.days.length || !data.scopes.length) {
      root.innerHTML = `<div class="card empty hist-empty">Aucune donnée historique. Lancer les jobs :
          <code>uv run venturi run oreol eco2mix weather</code>, puis l'export : <code>uv run venturi export _site</code>.</div>`;
      return;
    }
    if (!data.periods.includes(state.period)) state.period = data.periods[0];
    root.innerHTML = `
      <div class="hist-head">
        <h2>Historique journalier · <span id="history-scope-name"></span></h2>
        ${filtersHtml()}
        ${coverageHtml()}
      </div>
      <p class="sr-only" id="history-status" aria-live="polite"></p>
      <div class="kpi-grid" id="history-cards"></div>`;
    document.getElementById("history-scope").addEventListener("change", event => {
      state.scope = event.target.value;
      renderCards();
    });
    root.querySelector(".hist-periods").addEventListener("change", event => {
      state.period = event.target.value;
      renderCards();
    });
    renderCards();
  }

  function attributionHtml() {
    // Une mention par source avec sa licence (US-05), comme sur la carte.
    const items = TAB_SOURCES.filter(key => state.sources[key]).map(key => {
      const s = state.sources[key];
      return `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.attribution)}</a> (${esc(s.license)})`;
    });
    return items.length ? `Sources : ${items.join(" · ")}` : "";
  }

  async function getJson(url) {
    const response = await fetch(url, { cache: "no-store" });
    if (!response.ok) throw new Error(`${url} : HTTP ${response.status}`);
    return response.json();
  }

  // Chargé à la première ouverture de l'onglet ; rechargé à l'ouverture suivante après une erreur.
  async function load() {
    root.innerHTML = '<div class="empty">Chargement de l\'historique…</div>';
    const [history, sources] = await Promise.allSettled([getJson("api/history.json"), getJson("api/sources.json")]);
    if (sources.status === "fulfilled") state.sources = sources.value;
    else console.error(sources.reason);
    attribution.innerHTML = attributionHtml();
    if (history.status === "rejected") {
      root.innerHTML = `<div class="card errors empty">Historique indisponible : ${esc(history.reason.message)}</div>`;
      return;
    }
    state.data = history.value;
    try {
      render();
    } catch (error) {
      console.error(error);
      state.data = null;
      root.innerHTML = `<div class="card errors empty">Historique illisible : ${esc(error.message)}</div>`;
    }
  }

  // Appelé par la page quand l'onglet est affiché ou masqué. Pas `window.history`,
  // réservé à l'historique de navigation du navigateur.
  window.historyTab = {
    show() {
      if (state.data || state.loading) return;
      state.loading = load().finally(() => { state.loading = null; });
    },
    hide() {},
  };
})();
