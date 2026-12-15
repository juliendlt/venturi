// Onglet Supervision : lit api/monitoring.json, instantané écrit par `venturi export`.
(() => {
  const STATUS = {
    success: "Succès",
    failed: "Échec",
    skipped: "Non lancé",
    never: "Jamais exécuté",
  };
  const LAYERS = { landing: "Landing", bronze: "Bronze", silver: "Silver", gold: "Gold" };

  const root = document.getElementById("supervision-content");
  const drawer = document.getElementById("drawer");
  const drawerTitle = document.getElementById("drawer-title");
  const drawerBody = document.getElementById("drawer-body");
  let data = null;

  const esc = v => String(v ?? "–").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const nf = new Intl.NumberFormat("fr-FR");
  const dtf = new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "medium", timeZone: "Europe/Paris" });
  const int = v => v == null ? "–" : nf.format(v);
  const when = v => v ? dtf.format(new Date(v)) : "–";

  function age(v) {
    if (!v) return "–";
    const minutes = Math.round((Date.now() - new Date(v).getTime()) / 60000);
    if (minutes < 1) return "à l'instant";
    if (minutes < 60) return `il y a ${minutes} min`;
    const hours = Math.round(minutes / 60);
    if (hours < 48) return `il y a ${hours} h`;
    return `il y a ${Math.round(hours / 24)} j`;
  }

  function duration(seconds) {
    if (seconds == null) return "–";
    if (seconds < 60) return `${seconds.toFixed(1).replace(".", ",")} s`;
    const m = Math.floor(seconds / 60);
    return `${m} min ${Math.round(seconds % 60)} s`;
  }

  const badge = status => `<span class="badge ${status}">${STATUS[status] || esc(status)}</span>`;
  const logLink = url => url ? `<a href="${esc(url)}" target="_blank" rel="noopener">logs</a>` : "";

  // --- Rendu -----------------------------------------------------------------

  function tiles(summary) {
    return `<div class="tiles">
      <div class="tile"><b>${int(summary.runs_24h)}</b><span>étapes sur 24 h</span></div>
      <div class="tile ${summary.failed_24h ? "bad" : ""}"><b>${int(summary.failed_24h)}</b><span>échecs sur 24 h</span></div>
      <div class="tile"><b>${summary.success_rate_24h == null ? "–" : String(summary.success_rate_24h).replace(".", ",") + " %"}</b><span>taux de succès sur 24 h</span></div>
      <div class="tile"><b>${int(summary.rows_24h)}</b><span>lignes écrites sur 24 h</span></div>
      <div class="tile"><b>${age(summary.last_success_at)}</b><span>dernière étape réussie</span></div>
    </div>`;
  }

  function errors(list) {
    if (!list.length) return "";
    return `<h2>Erreurs des dernières 24 h <small>${list.length}</small></h2>
      <div class="card errors">${list.map(run => `
        <div class="item">
          <span>${esc(when(run.started_at))}</span>
          <b>${esc(run.step)}</b>
          <code>${esc(run.error)}</code>
          ${logLink(run.log_url)}
        </div>`).join("")}
      </div>`;
  }

  function steps(list) {
    let rows = "";
    let source = null;
    for (const step of list) {
      if (step.source !== source) {
        source = step.source;
        rows += `<tr class="zone"><td colspan="5">Job ${esc(source)}</td></tr>`;
      }
      const run = step.history[0];
      rows += `<tr class="clickable" tabindex="0" data-step="${esc(step.name)}" title="Historique des runs">
        <td><b>${esc(LAYERS[step.layer] || step.layer)}</b> · ${esc(step.table)}</td>
        <td>${badge(run ? run.status : "never")}</td>
        <td>${run ? esc(when(run.started_at)) : "–"}</td>
        <td class="num">${run && run.status !== "skipped" ? duration(run.duration_s) : "–"}</td>
        <td class="num">${run ? int(run.rows) : "–"}</td>
      </tr>`;
    }
    return `<h2>Étapes <small>dernier run de chacune · cliquer pour l'historique</small></h2>
      <div class="card"><table class="grid">
        <thead><tr><th>Étape</th><th>Statut</th><th>Début</th><th>Durée</th><th>Lignes</th></tr></thead>
        <tbody>${rows}</tbody>
      </table></div>`;
  }

  function freshness(sources, tables) {
    const sourceRows = sources.map(s => {
      const state = !s.automatic ? "manual" : s.late ? "late" : "fresh";
      const label = { manual: "Fichier versionné", late: "En retard", fresh: "À jour" }[state];
      return `<tr>
        <td><b>${esc(s.label)}</b><div class="desc"><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.license)}</a></div></td>
        <td><span class="badge ${state}">${label}</span></td>
        <td>${s.data_at ? esc(when(s.data_at)) + `<div class="desc">${age(s.data_at)}${s.freshness_minutes ? ` · seuil ${s.freshness_minutes / 60} h` : ""}</div>` : '<span class="desc">–</span>'}</td>
      </tr>`;
    }).join("");
    const tableRows = tables.map(t => `<tr>
        <td><b>${esc(t.name)}</b></td>
        <td>${t.exists ? esc(when(t.updated_at)) + `<div class="desc">${age(t.updated_at)}</div>` : badge("never")}</td>
        <td class="num">${t.exists ? "v" + t.version : "–"}</td>
        <td class="num">${int(t.rows)}</td>
      </tr>`).join("");
    return `<div>
      <div><h2>Fraîcheur des sources</h2>
        <div class="card"><table class="grid">
          <thead><tr><th>Source</th><th>État</th><th>Donnée la plus récente</th></tr></thead>
          <tbody>${sourceRows}</tbody>
        </table></div></div>
      <div><h2>Tables <small>Delta, dernière écriture</small></h2>
        <div class="card"><table class="grid">
          <thead><tr><th>Table</th><th>Mise à jour</th><th>Version</th><th>Lignes</th></tr></thead>
          <tbody>${tableRows}</tbody>
        </table></div></div>
    </div>`;
  }

  function render() {
    const neverRun = data.steps.every(step => !step.history.length);
    root.innerHTML = `
      <div class="bar">Instantané du ${esc(when(data.generated_at))} · dernière exécution ${logLink(data.last_log_url) || "locale"}</div>
      ${neverRun ? '<div class="card empty" style="margin-top:12px">Aucune étape enregistrée. Lancer les jobs : <code>uv run venturi run</code></div>' : ""}
      ${tiles(data.summary)}
      ${errors(data.errors_24h)}
      ${steps(data.steps)}
      ${freshness(data.sources, data.tables)}`;
  }

  async function load() {
    try {
      const response = await fetch("api/monitoring.json", { cache: "no-store" });
      if (!response.ok) throw new Error(`api/monitoring.json : HTTP ${response.status}`);
      data = await response.json();
      render();
    } catch (error) {
      root.innerHTML = `<div class="card errors empty">Supervision indisponible : ${esc(error.message)}</div>`;
    }
  }

  // --- Tiroir : historique d'une étape ------------------------------------------

  function showHistory(name) {
    const step = data.steps.find(s => s.name === name);
    drawerTitle.textContent = `Historique · ${name}`;
    drawerBody.innerHTML = step.history.length ? `<table class="grid">
        <thead><tr><th>Début</th><th>Statut</th><th>Durée</th><th>Lignes</th><th></th></tr></thead>
        <tbody>${step.history.map(run => `<tr>
          <td>${esc(when(run.started_at))}</td><td>${badge(run.status)}</td>
          <td class="num">${duration(run.duration_s)}</td><td class="num">${int(run.rows)}</td><td>${logLink(run.log_url)}</td>
        </tr>${run.error ? `<tr><td colspan="5"><code>${esc(run.error)}</code></td></tr>` : ""}`).join("")}</tbody></table>`
      : '<div class="empty">Cette étape n\'a jamais été exécutée.</div>';
    drawer.hidden = false;
    document.getElementById("drawer-close").focus();
  }

  function onActivate(event) {
    if (event.type === "keydown" && event.key !== "Enter" && event.key !== " ") return;
    const stepEl = event.target.closest("[data-step]");
    if (stepEl) { event.preventDefault(); showHistory(stepEl.dataset.step); }
  }

  root.addEventListener("click", onActivate);
  root.addEventListener("keydown", onActivate);
  document.getElementById("drawer-close").addEventListener("click", () => { drawer.hidden = true; });
  document.addEventListener("keydown", event => { if (event.key === "Escape") drawer.hidden = true; });

  // Appelé par la page quand l'onglet est affiché ou masqué.
  window.supervision = {
    show() { load(); },
    hide() { drawer.hidden = true; },
  };
})();
