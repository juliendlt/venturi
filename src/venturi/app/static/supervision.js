// Onglet Supervision : lit /api/monitoring/* à l'ouverture puis toutes les 30 s.
(() => {
  const REFRESH_MS = 30000;
  const STATUS = {
    success: "Succès",
    failed: "Échec",
    running: "En cours",
    skipped: "Non lancé",
    never: "Jamais exécuté",
  };
  const ZONE_LABELS = { landing: "Landing (extraction)", bronze: "Bronze", silver: "Silver", gold: "Gold" };

  const root = document.getElementById("supervision-content");
  const drawer = document.getElementById("drawer");
  const drawerTitle = document.getElementById("drawer-title");
  const drawerBody = document.getElementById("drawer-body");
  let timer = null;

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

  function every(minutes) {
    if (!minutes) return "manuel";
    if (minutes % 1440 === 0) return minutes === 1440 ? "chaque jour" : `tous les ${minutes / 1440} jours`;
    if (minutes % 60 === 0) return minutes === 60 ? "toutes les heures" : `toutes les ${minutes / 60} h`;
    return `toutes les ${minutes} min`;
  }

  const badge = status => `<span class="badge ${status}">${STATUS[status] || esc(status)}</span>`;

  async function getJson(url) {
    const response = await fetch(url, { cache: "no-store" });
    if (!response.ok) throw new Error(`${url} : HTTP ${response.status}`);
    return response.json();
  }

  // --- Rendu -----------------------------------------------------------------

  function tiles(summary) {
    return `<div class="tiles">
      <div class="tile"><b>${int(summary.runs_24h)}</b><span>runs sur 24 h</span></div>
      <div class="tile ${summary.failed_24h ? "bad" : ""}"><b>${int(summary.failed_24h)}</b><span>échecs sur 24 h</span></div>
      <div class="tile"><b>${summary.success_rate_24h == null ? "–" : String(summary.success_rate_24h).replace(".", ",") + " %"}</b><span>taux de succès sur 24 h</span></div>
      <div class="tile"><b>${int(summary.rows_24h)}</b><span>lignes écrites sur 24 h</span></div>
      <div class="tile"><b>${age(summary.last_success_at)}</b><span>dernier run réussi</span></div>
    </div>`;
  }

  function errors(list) {
    if (!list.length) return "";
    return `<h2>Erreurs des dernières 24 h <small>${list.length}</small></h2>
      <div class="card errors">${list.map(run => `
        <div class="item">
          <span>${esc(when(run.started_at))}</span>
          <b>${esc(run.pipeline)}</b>
          <code>${esc(run.error)}</code>
          <button type="button" class="small" data-run="${esc(run.run_id)}">Logs</button>
        </div>`).join("")}
      </div>`;
  }

  function jobs(list) {
    return `<h2>Jobs <small>config/jobs.yaml</small></h2>
      <div class="jobs">${list.map(job => `
        <div class="card job">
          <h3>${esc(job.name)}</h3>
          <p>${esc(job.description)}</p>
          <dl>
            <dt>Fréquence</dt><dd>${every(job.every_minutes)}</dd>
            <dt>Dernier lancement</dt><dd>${esc(when(job.last_start))} (${age(job.last_start)})</dd>
            <dt>Prochain lancement</dt><dd>${job.every_minutes ? esc(when(job.next_start) === "–" ? "dès le démarrage du planificateur" : when(job.next_start)) : "manuel"}</dd>
            <dt>Pipelines</dt><dd>${job.pipelines.length}</dd>
          </dl>
        </div>`).join("")}
      </div>`;
  }

  function pipelines(list) {
    let rows = "";
    let zone = null;
    for (const p of list) {
      if (p.zone !== zone) {
        zone = p.zone;
        rows += `<tr class="zone"><td colspan="6">${esc(ZONE_LABELS[zone] || zone)}</td></tr>`;
      }
      const run = p.last_run;
      rows += `<tr class="clickable" tabindex="0" data-pipeline="${esc(p.name)}" title="Historique des runs">
        <td><b>${esc(p.name)}</b><div class="desc">${esc(p.description)}</div></td>
        <td>${badge(run ? run.status : "never")}</td>
        <td>${run ? esc(when(run.started_at)) : "–"}</td>
        <td class="num">${run && run.status !== "skipped" ? duration(run.duration_s) : "–"}</td>
        <td class="num">${run ? int(run.rows_written) : "–"}</td>
        <td>${p.jobs.length ? esc(p.jobs.join(", ")) : '<span class="desc">hors job</span>'}</td>
      </tr>`;
    }
    return `<h2>Pipelines <small>dernier run de chacun · cliquer pour l'historique</small></h2>
      <div class="card"><table class="grid">
        <thead><tr><th>Pipeline</th><th>Statut</th><th>Début</th><th>Durée</th><th>Lignes</th><th>Job</th></tr></thead>
        <tbody>${rows}</tbody>
      </table></div>`;
  }

  function freshness(data) {
    const sources = data.sources.map(s => {
      const state = !s.automatic && !s.freshness_minutes ? "manual" : s.late ? "late" : "fresh";
      const label = { manual: "Fichier versionné", late: "En retard", fresh: "À jour" }[state];
      return `<tr>
        <td><b>${esc(s.label)}</b><div class="desc"><a href="${esc(s.source_url)}" target="_blank" rel="noopener">${esc(s.license)}</a></div></td>
        <td><span class="badge ${state}">${label}</span></td>
        <td>${s.data_at ? esc(when(s.data_at)) + `<div class="desc">${age(s.data_at)}${s.freshness_minutes ? ` · seuil ${every(s.freshness_minutes).replace("toutes les ", "").replace("tous les ", "")}` : ""}</div>` : '<span class="desc">–</span>'}</td>
        <td>${esc(when(s.latest_at))}<div class="desc">${age(s.latest_at)} · ${int(s.file_count)} fichier(s)</div></td>
        <td class="num">${int(s.latest_rows)}</td>
      </tr>`;
    }).join("");
    const tables = data.tables.map(t => `<tr>
        <td><b>${esc(t.name)}</b></td>
        <td>${t.exists ? esc(when(t.updated_at)) + `<div class="desc">${age(t.updated_at)}</div>` : badge("never")}</td>
        <td class="num">${t.exists ? "v" + t.version : "–"}</td>
        <td class="num">${int(t.rows)}</td>
      </tr>`).join("");
    return `<div>
      <div><h2>Fraîcheur des sources <small>landing</small></h2>
        <div class="card"><table class="grid">
          <thead><tr><th>Source</th><th>État</th><th>Donnée la plus récente</th><th>Dernière extraction</th><th>Lignes extraites</th></tr></thead>
          <tbody>${sources || '<tr><td colspan="5" class="empty">Aucune source déclarée.</td></tr>'}</tbody>
        </table></div></div>
      <div><h2>Tables <small>Delta, dernière écriture</small></h2>
        <div class="card"><table class="grid">
          <thead><tr><th>Table</th><th>Mise à jour</th><th>Version</th><th>Lignes</th></tr></thead>
          <tbody>${tables}</tbody>
        </table></div></div>
    </div>`;
  }

  async function refresh() {
    try {
      const [overview, fresh, meta] = await Promise.all([
        getJson("api/monitoring/overview.json"), getJson("api/monitoring/freshness.json"), getJson("api/meta.json"),
      ]);
      const neverRun = overview.summary.runs_24h === 0 && overview.pipelines.every(p => !p.last_run);
      // Démo statique (GitHub Pages) : instantané publié par la CI après chaque exécution des jobs.
      const bar = meta.mode === "static"
        ? `Instantané publié par GitHub Actions le ${esc(when(meta.generated_at))} · jobs exécutés toutes les heures`
        : `Mis à jour ${esc(when(overview.generated_at))} · actualisation automatique toutes les 30 s`;
      root.innerHTML = `
        <div class="bar">${bar}
          <button type="button" class="small" id="sup-refresh">Actualiser</button></div>
        ${neverRun ? '<div class="card empty" style="margin-top:12px">Aucun run enregistré. Lancer un job : <code>uv run venturi --job oreol</code></div>' : ""}
        ${tiles(overview.summary)}
        ${errors(overview.errors_24h)}
        ${jobs(overview.jobs)}
        ${pipelines(overview.pipelines)}
        ${freshness(fresh)}`;
      document.getElementById("sup-refresh").addEventListener("click", refresh);
    } catch (error) {
      root.innerHTML = `<div class="card errors empty">Supervision indisponible : ${esc(error.message)}</div>`;
    }
  }

  // --- Tiroir de détail --------------------------------------------------------

  function openDrawer(title, html) {
    drawerTitle.textContent = title;
    drawerBody.innerHTML = html;
    drawer.hidden = false;
    document.getElementById("drawer-close").focus();
  }

  async function showHistory(pipeline) {
    openDrawer(`Historique · ${pipeline}`, '<div class="empty">Chargement…</div>');
    const runs = await getJson(`api/monitoring/pipelines/${encodeURIComponent(pipeline)}.json`);
    drawerBody.innerHTML = runs.length ? `<table class="grid">
        <thead><tr><th>Début</th><th>Statut</th><th>Durée</th><th>Lignes</th><th>Job</th></tr></thead>
        <tbody>${runs.map(run => `<tr class="clickable" tabindex="0" data-run="${esc(run.run_id)}" title="Voir les logs">
          <td>${esc(when(run.started_at))}</td><td>${badge(run.status)}</td>
          <td class="num">${duration(run.duration_s)}</td><td class="num">${int(run.rows_written)}</td><td>${esc(run.job)}</td>
        </tr>`).join("")}</tbody></table>
        <p class="desc">Cliquer sur un run pour ses logs.</p>`
      : '<div class="empty">Ce pipeline n\'a jamais été exécuté.</div>';
  }

  async function showRun(runId) {
    openDrawer("Run", '<div class="empty">Chargement…</div>');
    const { run, outputs, logs } = await getJson(`api/monitoring/runs/${encodeURIComponent(runId)}.json`);
    drawerTitle.textContent = `Run · ${run.pipeline}`;
    drawerBody.innerHTML = `
      ${run.error ? `<div class="error-box"><b>Erreur :</b> ${esc(run.error)}</div>` : ""}
      <dl>
        <dt>Statut</dt><dd>${badge(run.status)}</dd>
        <dt>Début</dt><dd>${esc(when(run.started_at))}</dd>
        <dt>Fin</dt><dd>${esc(when(run.ended_at))}</dd>
        <dt>Durée</dt><dd>${duration(run.duration_s)}</dd>
        <dt>Job</dt><dd>${esc(run.job || "lancement manuel")}</dd>
        <dt>Machine</dt><dd>${esc(run.host)}</dd>
        <dt>Identifiant</dt><dd><code>${esc(run.run_id)}</code></dd>
        ${outputs.map(o => `<dt>Écrit</dt><dd>${esc(o.target)} · ${int(o.rows)} lignes</dd>`).join("")}
      </dl>
      <h4 style="margin:0 0 6px">Logs <span class="desc">(${logs.length} lignes)</span></h4>
      <pre class="logs">${logs.length ? logs.map(l =>
        `<span class="t">${esc(dtf.format(new Date(l.logged_at)))}</span> <span class="${esc(l.level)}">${esc(l.level.padEnd(7))} ${esc(l.message)}</span>`
      ).join("\n") : "Aucun log enregistré."}</pre>`;
  }

  function onActivate(event) {
    if (event.type === "keydown" && event.key !== "Enter" && event.key !== " ") return;
    const runEl = event.target.closest("[data-run]");
    const pipelineEl = event.target.closest("[data-pipeline]");
    if (runEl) { event.preventDefault(); showRun(runEl.dataset.run).catch(e => openDrawer("Erreur", `<div class="empty">${esc(e.message)}</div>`)); }
    else if (pipelineEl) { event.preventDefault(); showHistory(pipelineEl.dataset.pipeline).catch(e => openDrawer("Erreur", `<div class="empty">${esc(e.message)}</div>`)); }
  }

  for (const element of [root, drawerBody]) {
    element.addEventListener("click", onActivate);
    element.addEventListener("keydown", onActivate);
  }
  document.getElementById("drawer-close").addEventListener("click", () => { drawer.hidden = true; });
  document.addEventListener("keydown", event => { if (event.key === "Escape") drawer.hidden = true; });

  // Appelé par la page quand l'onglet est affiché ou masqué.
  window.supervision = {
    show() { refresh(); clearInterval(timer); timer = setInterval(refresh, REFRESH_MS); },
    hide() { clearInterval(timer); timer = null; drawer.hidden = true; },
  };
})();
