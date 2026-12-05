/* Historique et statistiques : courbes Chart.js + tableaux, filtres zone / période. */
"use strict";

(() => {
  const ZONES = JSON.parse(document.getElementById("sis-zones").textContent);
  // Couleur fixe par zone (palette catégorielle validée, jamais recyclée selon le rang).
  const ZONE_COLOR = {Z01: "#257de0", Z02: "#f47230", Z03: "#00b894", Z04: "#f2a600", Z05: "#ee7fac"};
  const SINGLE = "#257de0";
  const INK = "#495057", GRID = "rgba(0,0,0,.06)", SURFACE = "#ffffff";
  const $ = (id) => document.getElementById(id);

  Chart.defaults.color = INK;
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.plugins.legend.labels.usePointStyle = true;

  const state = {hours: 24, from: "", to: "", zone: ""};

  // ------------------------------------------------------------ helpers
  const fmtAxisTime = (ms, spanH) => {
    const d = new Date(ms);
    return spanH > 48
      ? d.toLocaleDateString("fr-FR", {day: "2-digit", month: "2-digit"}) + " " +
        d.toLocaleTimeString("fr-FR", {hour: "2-digit", minute: "2-digit"})
      : d.toLocaleTimeString("fr-FR", {hour: "2-digit", minute: "2-digit"});
  };
  const query = (extra = {}) => {
    const p = new URLSearchParams();
    if (state.from) p.set("from", state.from);
    if (state.to) p.set("to", state.to);
    if (!state.from && !state.to) p.set("hours", state.hours);
    if (state.zone) p.set("zone", state.zone);
    for (const [k, v] of Object.entries(extra)) p.set(k, v);
    return p.toString();
  };

  let period = {min: null, max: null};          // l'axe couvre toute la période choisie

  function timeAxis(spanH) {
    return {
      type: "linear", min: period.min, max: period.max,
      grid: {color: GRID},
      ticks: {maxTicksLimit: 8, includeBounds: false, callback: (v) => fmtAxisTime(v, spanH)},
    };
  }

  function lineOptions(spanH, yTitle, yMin, yMax) {
    return {
      responsive: true, maintainAspectRatio: false, animation: false, parsing: false,
      interaction: {mode: "index", intersect: false},          // tooltip "crosshair"
      scales: {
        x: timeAxis(spanH),
        y: {min: yMin, max: yMax, grid: {color: GRID}, title: {display: !!yTitle, text: yTitle}},
      },
      plugins: {
        tooltip: {callbacks: {title: (items) => items.length
          ? new Date(items[0].parsed.x).toLocaleString("fr-FR") : ""}},
      },
      elements: {line: {borderWidth: 2, tension: .25},
                 point: {radius: 0, hoverRadius: 4, hitRadius: 8, hoverBorderWidth: 2,
                         hoverBorderColor: SURFACE}},
    };
  }

  const charts = {};
  function draw(key, config) {
    if (charts[key]) charts[key].destroy();
    charts[key] = new Chart($(key), config);
  }

  const toPoints = (pairs) => pairs.map(([x, y]) => ({x, y}));

  // ------------------------------------------------------------ rendu
  function renderSoil(series, spanH) {
    const codes = state.zone ? [state.zone] : ZONES.map((z) => z.code);
    const datasets = codes.filter((c) => series.soil[c]).map((c) => ({
      label: c + " — " + ZONES.find((z) => z.code === c).crop_name,
      data: toPoints(series.soil[c]),
      borderColor: ZONE_COLOR[c], backgroundColor: ZONE_COLOR[c],
      pointRadius: series.soil[c].length < 30 ? 3 : 0,
    }));
    // Une seule zone : repères des seuils (lignes de référence grises, étiquetées).
    if (state.zone && datasets.length) {
      const z = ZONES.find((zz) => zz.code === state.zone);
      const ref = (label, y, dash) => ({
        label, data: [{x: period.min, y}, {x: period.max, y}],
        borderColor: "#6c757d", backgroundColor: "#6c757d", borderDash: dash, borderWidth: 1.5,
        pointRadius: 0, pointHoverRadius: 0,
      });
      datasets.push(ref(`Seuil min (${z.min_threshold} %)`, z.min_threshold, [6, 4]));
      datasets.push(ref(`Seuil cible (${z.target_threshold} %)`, z.target_threshold, [2, 3]));
    }
    $("soil-empty").classList.toggle("d-none", datasets.length > 0);
    $("soil-sub").textContent = `Moyenne par intervalle de ${series.bucket_s >= 120
      ? Math.round(series.bucket_s / 60) + " min" : series.bucket_s + " s"}`;
    const opts = lineOptions(spanH, null, 0, 100);
    opts.plugins.legend = {display: datasets.length > 1, position: "top"};
    draw("chart-soil", {type: "line", data: {datasets}, options: opts});
  }

  function renderClimate(series, spanH) {
    const single = (key, label, data, yTitle) => {
      const opts = lineOptions(spanH, yTitle);
      opts.plugins.legend = {display: false};                  // une seule série : le titre la nomme
      draw(key, {type: "line", data: {datasets: [{
        label, data: toPoints(data.filter((p) => p[1] !== null)),
        borderColor: SINGLE, backgroundColor: SINGLE,
        pointRadius: data.length < 30 ? 3 : 0,
      }]}, options: opts});
    };
    single("chart-temp", "Température (°C)", series.temperature, "°C");
    single("chart-hum", "Humidité de l'air (%)", series.air_humidity, "%");
  }

  function renderWater(stats) {
    const days = stats.water_by_day.map((d) => d.date);
    const codes = state.zone ? [state.zone] : ZONES.map((z) => z.code);
    const datasets = codes.map((c) => ({
      label: c,
      data: stats.water_by_day.map((d) => d.volumes[c] || 0),
      backgroundColor: ZONE_COLOR[c],
      borderColor: SURFACE, borderWidth: 2,                    // espace de 2 px entre segments
      borderRadius: 4, borderSkipped: false, maxBarThickness: 48,
    }));
    draw("chart-water", {
      type: "bar",
      data: {labels: days.map((d) => new Date(d + "T00:00").toLocaleDateString("fr-FR",
        {weekday: "short", day: "2-digit", month: "2-digit"})), datasets},
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        scales: {x: {stacked: true, grid: {display: false}},
                 y: {stacked: true, beginAtZero: true, grid: {color: GRID}, title: {display: true, text: "L"}}},
        plugins: {
          legend: {display: datasets.length > 1, position: "top"},
          tooltip: {mode: "index", callbacks: {
            label: (it) => ` ${it.dataset.label} : ${it.parsed.y.toFixed(2)} L`,
            footer: (items) => "Total : " + items.reduce((s, i) => s + i.parsed.y, 0).toFixed(2) + " L"}},
        },
      },
    });
  }

  function renderStats(stats) {
    const t = stats.totals;
    $("t-volume").textContent = `${SIS.fmtNum(t.total_volume_l, 1)} L`;
    $("t-activations").textContent = t.activations;
    $("t-duration").textContent = SIS.fmtDuration(t.total_duration_s);
    $("t-temp").textContent = stats.climate.avg_temperature === null ? "—"
      : `${SIS.fmtNum(stats.climate.avg_temperature)} / ${SIS.fmtNum(stats.climate.max_temperature)} °C`;
    $("stats-body").innerHTML = stats.zones.map((z) => `
      <tr>
        <td><span class="dot" style="background:${ZONE_COLOR[z.zone]}"></span><strong>${SIS.esc(z.zone)}</strong>
            <span class="small-muted">${SIS.esc(z.crop_name)}</span></td>
        <td class="text-end">${z.avg_moisture === null ? "—" : SIS.fmtNum(z.avg_moisture) + " %"}</td>
        <td class="text-end small">${z.min_moisture === null ? "—" : SIS.fmtNum(z.min_moisture) + " / " + SIS.fmtNum(z.max_moisture)}</td>
        <td class="text-end">${z.activations}</td>
        <td class="text-end small">${SIS.fmtDuration(z.total_duration_s)}</td>
        <td class="text-end fw-semibold">${SIS.fmtNum(z.total_volume_l, 2)} L</td>
      </tr>`).join("") || `<tr><td colspan="6" class="text-muted">Aucune donnée.</td></tr>`;
  }

  function renderIrrigations(data) {
    $("irrigations-body").innerHTML = data.irrigations.map((e) => `
      <tr>
        <td><span class="dot" style="background:${ZONE_COLOR[e.zone]}"></span>${SIS.esc(e.zone)}</td>
        <td class="small">${SIS.fmtDateTime(e.start_time)}</td>
        <td class="small">${e.is_active ? '<span class="badge text-bg-success">en cours</span>' : SIS.fmtDateTime(e.end_time)}</td>
        <td class="text-end small">${SIS.fmtDuration(e.duration_s)}</td>
        <td class="text-end small">${SIS.fmtNum(e.flow_rate)} L/min</td>
        <td class="text-end fw-semibold">${SIS.fmtNum(e.volume_l, 2)} L</td>
        <td><span class="pill pill-${e.mode}">${e.mode}</span></td>
        <td class="small">${SIS.esc(e.stop_reason || "—")}</td>
        <td class="small">${SIS.esc(e.triggered_by || (e.mode === "AUTO" ? "automatique" : "—"))}</td>
      </tr>`).join("") || `<tr><td colspan="9" class="text-muted">Aucune irrigation sur la période.</td></tr>`;
  }

  // ------------------------------------------------------------ chargement
  async function load() {
    const [series, stats, irr] = await Promise.all([
      SIS.api("GET", "/api/readings/series?" + query()),
      SIS.api("GET", "/api/statistics?" + query()),
      SIS.api("GET", "/api/irrigations?" + query()),
    ]);
    period = {min: new Date(series.from).getTime(), max: new Date(series.to).getTime()};
    const spanH = (period.max - period.min) / 3.6e6;
    $("period-label").textContent = `${SIS.fmtDateTime(series.from)} → ${SIS.fmtDateTime(series.to)}`;
    renderSoil(series, spanH);
    renderClimate(series, spanH);
    renderWater(stats);
    renderStats(stats);
    renderIrrigations(irr);
  }

  const poller = SIS.poll(load, 30000, (e) => SIS.toast(e.message, "danger"));

  // ------------------------------------------------------------ filtres
  $("f-range").addEventListener("click", (ev) => {
    const btn = ev.target.closest("[data-hours]");
    if (!btn) return;
    $("f-range").querySelectorAll("button").forEach((b) => b.classList.toggle("active", b === btn));
    state.hours = Number(btn.dataset.hours);
    state.from = state.to = "";
    $("f-from").value = $("f-to").value = "";
    poller.refresh();
  });
  $("f-zone").addEventListener("change", () => { state.zone = $("f-zone").value; poller.refresh(); });
  $("filters").addEventListener("submit", (ev) => {
    ev.preventDefault();
    state.from = $("f-from").value;
    state.to = $("f-to").value;
    if (state.from || state.to) $("f-range").querySelectorAll("button").forEach((b) => b.classList.remove("active"));
    poller.refresh();
  });
})();
