/* Dashboard principal : actualisation AJAX de /api/dashboard sans rechargement. */
"use strict";

(() => {
  const cfg = window.SIS_CONFIG;
  const $ = (id) => document.getElementById(id);

  function render(data) {
    const k = data.kpis;
    const online = data.device.status === "ONLINE";
    $("device-strip").innerHTML = SIS.deviceStrip(data.device);
    $("kpi-pumps").textContent = `${k.pumps_on} / ${k.zones_total}`;
    $("kpi-critical").textContent = k.zones_critical;
    $("kpi-moisture").textContent = k.avg_moisture === null ? "—" : `${SIS.fmtNum(k.avg_moisture)} %`;
    $("kpi-water").textContent = `${SIS.fmtNum(k.water_today_l, 1)} L`;
    $("kpi-auto").textContent = `${k.zones_auto} / ${k.zones_total}`;
    $("kpi-alerts").innerHTML = k.critical_alerts
      ? `${k.open_alerts} <small class="fs-6 text-danger">(${k.critical_alerts} critiques)</small>` : k.open_alerts;

    $("zones-grid").innerHTML = data.zones
      .map((z) => `<div class="col">${SIS.zoneCard(z, {deviceOnline: online})}</div>`).join("");

    $("alerts-list").innerHTML = data.latest_alerts.length
      ? data.latest_alerts.map((a) => SIS.alertItem(a, cfg.canResolve)).join("")
      : `<li class="empty-state"><i class="bi bi-check-circle"></i>Aucune alerte ouverte</li>`;
  }

  const poller = SIS.poll(async () => render(await SIS.api("GET", "/api/dashboard")), cfg.pollMs);
  SIS.bindEmergency(poller.refresh);
  SIS.bindAlertResolve($("alerts-list"), poller.refresh);
})();
