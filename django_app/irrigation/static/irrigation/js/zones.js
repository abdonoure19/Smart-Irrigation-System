/* Gestion des zones : modes AUTO/MANUAL, pompes ON/OFF avec suivi de confirmation. */
"use strict";

(() => {
  const cfg = window.SIS_CONFIG;
  const grid = document.getElementById("zones-grid");
  const sent = {};          // zone -> {action, cmd_id} : commandes envoyées depuis cette page

  function followConfirmations(zones) {
    for (const z of zones) {
      const s = sent[z.code];
      if (!s) continue;
      if (z.pending && z.pending.cmd_id === s.cmd_id) continue;     // toujours en attente
      if (z.pump_state === s.action) {
        SIS.toast(`${z.code} : pompe ${s.action} confirmée par l'ESP32`, "success");
      } else {
        SIS.toast(`${z.code} : commande ${s.action} NON confirmée (voir alertes)`, "warning");
      }
      delete sent[z.code];
    }
  }

  function render(data) {
    const online = data.device.status === "ONLINE";
    document.getElementById("device-strip").innerHTML = SIS.deviceStrip(data.device);
    followConfirmations(data.zones);
    grid.innerHTML = data.zones.map((z) =>
      `<div class="col">${SIS.zoneCard(z, {deviceOnline: online, controls: cfg.canControl})}</div>`).join("");
  }

  const poller = SIS.poll(async () => render(await SIS.api("GET", "/api/dashboard")), cfg.pollMs);

  grid.addEventListener("click", async (ev) => {
    const btn = ev.target.closest("button[data-action]");
    if (!btn || btn.disabled) return;
    const {action, zone, value} = btn.dataset;
    btn.disabled = true;
    try {
      if (action === "mode") {
        await SIS.api("PUT", `/api/zones/${zone}/mode`, {mode: value});
        SIS.toast(`${zone} : mode ${value}`, "primary");
      } else if (action === "pump") {
        const r = await SIS.api("POST", `/api/zones/${zone}/irrigation`, {action: value});
        sent[zone] = {action: value, cmd_id: r.cmd_id};
        SIS.toast(`${zone} : commande ${value} envoyée, attente de confirmation…`, "info");
      }
    } catch (e) {
      SIS.toast(`${zone} : ${e.message}`, "danger");
    }
    poller.refresh();
  });

  SIS.bindEmergency(poller.refresh);
})();
