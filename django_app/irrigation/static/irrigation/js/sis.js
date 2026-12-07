/* Smart Irrigation System - utilitaires front (API JSON, polling, rendu des zones). */
"use strict";

const SIS = (() => {
  const csrfToken = () => (document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/) || [])[1] || "";

  const esc = (v) => String(v ?? "").replace(/[&<>"']/g,
    (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));

  /** Appel de l'API : lève une Error avec le message JSON du serveur. */
  async function api(method, url, body) {
    const opts = {method, headers: {"Accept": "application/json"}, credentials: "same-origin"};
    if (body !== undefined || method !== "GET") {
      opts.headers["Content-Type"] = "application/json";
      opts.headers["X-CSRFToken"] = csrfToken();
      opts.body = JSON.stringify(body || {});
    }
    const resp = await fetch(url, opts);
    if (resp.status === 401) {                       // session expirée
      window.location.href = "/login/?next=" + encodeURIComponent(location.pathname);
      throw new Error("Session expirée");
    }
    let data = null;
    try { data = await resp.json(); } catch (e) { /* réponse non JSON */ }
    if (!resp.ok) {
      const err = new Error((data && data.error) || ("Erreur HTTP " + resp.status));
      err.status = resp.status;
      err.details = data && data.details;
      throw err;
    }
    return data;
  }

  /** Polling AJAX : pause quand l'onglet est caché, bandeau en cas d'échec. */
  function poll(fn, intervalMs, onError) {
    let timer = null, running = false, again = false;
    async function tick() {
      if (running) { again = true; return; }        // relancé dès la fin du chargement en cours
      running = true;
      try { await fn(); setConnection(true); }
      catch (e) { setConnection(false, e.message); if (onError) onError(e); }
      finally {
        running = false;
        if (again) { again = false; tick(); }
      }
    }
    function start() { if (!timer) { tick(); timer = setInterval(tick, intervalMs); } }
    function stop() { clearInterval(timer); timer = null; }
    document.addEventListener("visibilitychange", () => (document.hidden ? stop() : start()));
    start();
    return {refresh: tick};
  }

  function setConnection(ok, message) {
    const banner = document.getElementById("conn-banner");
    if (banner) {
      banner.classList.toggle("d-none", ok);
      if (!ok) banner.textContent = "Serveur injoignable : " + (message || "") + " — nouvel essai automatique…";
    }
    const stamp = document.getElementById("last-update");
    if (ok && stamp) stamp.textContent = new Date().toLocaleTimeString("fr-FR");
  }

  function toast(message, type = "success") {
    const box = document.getElementById("toasts");
    if (!box) return alert(message);
    const el = document.createElement("div");
    el.className = `toast align-items-center text-bg-${type} border-0`;
    el.setAttribute("role", "status");
    el.innerHTML = `<div class="d-flex"><div class="toast-body">${esc(message)}</div>
      <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button></div>`;
    box.appendChild(el);
    const t = new bootstrap.Toast(el, {delay: 4000});
    el.addEventListener("hidden.bs.toast", () => el.remove());
    t.show();
  }

  const fmtTime = (iso) => iso ? new Date(iso).toLocaleTimeString("fr-FR") : "—";
  const fmtDateTime = (iso) => iso ? new Date(iso).toLocaleString("fr-FR",
    {day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit"}) : "—";
  const fmtNum = (v, d = 1) => (v === null || v === undefined) ? "—" : Number(v).toFixed(d);
  const fmtDuration = (s) => {
    if (s === null || s === undefined) return "—";
    if (s >= 3600) {
      const h = Math.floor(s / 3600), mm = Math.floor((s % 3600) / 60);
      return `${h} h ${String(mm).padStart(2, "0")} min`;
    }
    const m = Math.floor(s / 60), r = s % 60;
    return m ? `${m} min ${String(r).padStart(2, "0")} s` : `${r} s`;
  };

  const STATE_LABEL = {CRITICAL: "Critique", MONITORING: "Surveillance", NORMAL: "Normal"};
  const STATE_ICON = {CRITICAL: "bi-exclamation-octagon-fill", MONITORING: "bi-eye-fill", NORMAL: "bi-check-circle-fill"};

  /** Carte d'une zone. opts.controls = boutons AUTO/MANUAL et ON/OFF. */
  function zoneCard(z, opts = {}) {
    const online = opts.deviceOnline;
    const m = z.last_moisture;
    const state = z.moisture_state || "UNKNOWN";
    const pumpOn = z.pump_state === "ON";
    const pending = z.pending;
    const irr = z.irrigation;
    const code = esc(z.code);

    const stateBadge = z.moisture_state
      ? `<span class="state-chip ${state}"><i class="bi ${STATE_ICON[state]}"></i>${STATE_LABEL[state]}</span>`
      : `<span class="state-chip UNKNOWN">Aucune mesure</span>`;
    const modeBadge = `<span class="pill pill-${esc(z.mode)}">${esc(z.mode)}</span>`;
    const pendingHtml = pending
      ? `<div class="zone-info pending"><span class="spinner-border spinner-border-sm me-1"></span>
           Commande ${esc(pending.command)} en attente de confirmation ESP32…</div>` : "";
    const irrHtml = irr
      ? `<div class="zone-info"><i class="bi bi-droplet-fill text-primary me-1"></i>Arrosage depuis ${fmtDuration(irr.elapsed_s)}
           · ≈ ${fmtNum(irr.volume_l, 2)} L · reste max ${fmtDuration(irr.remaining_s)}</div>` : "";
    const alertsHtml = z.open_alerts
      ? `<span class="pill pill-alert" title="Alertes ouvertes"><i class="bi bi-bell-fill"></i>${z.open_alerts}</span>` : "";

    let controls = "";
    if (opts.controls) {
      const busy = !!pending;
      const manual = z.mode === "MANUAL";
      const offTitle = manual ? "" : "Passez en MANUAL pour piloter la pompe";
      controls = `
        <div class="zone-controls">
          <div class="d-flex flex-wrap gap-2 align-items-center justify-content-between">
            <div class="seg" role="group" aria-label="Mode ${code}">
              <button class="btn auto ${!manual ? "is-active" : ""}" data-action="mode" data-zone="${code}"
                      data-value="AUTO" ${!manual ? "disabled" : ""}><i class="bi bi-cpu me-1"></i>AUTO</button>
              <button class="btn manual ${manual ? "is-active" : ""}" data-action="mode" data-zone="${code}"
                      data-value="MANUAL" ${manual ? "disabled" : ""}><i class="bi bi-hand-index me-1"></i>MANUAL</button>
            </div>
            <div class="seg" role="group" aria-label="Pompe ${code}" title="${offTitle}">
              <button class="btn on ${pumpOn ? "is-active" : ""}" data-action="pump" data-zone="${code}" data-value="ON"
                      ${!manual || busy || pumpOn || !online ? "disabled" : ""}>ON</button>
              <button class="btn off ${!pumpOn ? "is-active" : ""}" data-action="pump" data-zone="${code}" data-value="OFF"
                      ${!manual || busy || !pumpOn ? "disabled" : ""}>OFF</button>
            </div>
          </div>
          ${!manual ? `<div class="small-muted mt-2">Mode AUTO : la pompe suit l'hystérésis.</div>` : ""}
          ${manual && !online ? `<div class="small text-danger mt-2"><i class="bi bi-wifi-off me-1"></i>ESP32 hors ligne : démarrage impossible.</div>` : ""}
        </div>`;
    }

    const width = m === null ? 0 : Math.max(0, Math.min(100, m));
    return `
      <div class="card zone-card state-${state} h-100 ${online ? "" : "offline"}" data-zone-card="${code}">
        <div class="card-body">
          <div class="d-flex align-items-center gap-2">
            <span class="zone-code">${code}</span>
            <div class="flex-grow-1 min-w-0">
              <h2 class="zone-crop mb-0 text-truncate">${esc(z.crop_name)}</h2>
              <div class="small-muted">Seuils ${fmtNum(z.min_threshold, 0)} / ${fmtNum(z.target_threshold, 0)} %
                · ${fmtNum(z.flow_rate)} L/min</div>
            </div>
            <div class="d-flex gap-1 align-self-start">${alertsHtml}${modeBadge}</div>
          </div>
          <div class="d-flex align-items-end justify-content-between mt-3">
            <div>
              <div class="moisture-label">Humidité du sol</div>
              <div class="moisture">${m === null ? "—" : fmtNum(m)}<small> %</small></div>
            </div>
            <div class="text-end d-flex flex-column align-items-end gap-1">
              ${stateBadge}
              <span class="pump ${pumpOn ? "pump-on" : ""}">
                <i class="bi ${pumpOn ? "bi-droplet-fill" : "bi-droplet"} pump-icon"></i> Pompe ${esc(z.pump_state)}
              </span>
            </div>
          </div>
          <div class="gauge mt-3" role="img" aria-label="Humidité ${fmtNum(m)} %">
            <div class="fill" style="width:${width}%"></div>
            <div class="mark mark-min" style="left:${z.min_threshold}%" title="Seuil min"></div>
            <div class="mark mark-target" style="left:${z.target_threshold}%" title="Seuil cible"></div>
          </div>
          <div class="d-flex justify-content-between gauge-legend mt-1"><span>0 %</span>
            <span><span class="legend-min">▌min</span> &nbsp;<span class="legend-target">▌cible</span></span><span>100 %</span></div>
          ${pendingHtml}${irrHtml}${controls}
        </div>
      </div>`;
  }

  function deviceStrip(dev) {
    const online = dev.status === "ONLINE";
    const since = dev.seconds_since_last_seen;
    return `
      <span class="chip ${online ? "chip-online" : "chip-offline"}"><span class="dot ${online ? "dot-online" : "dot-offline"}"></span>
        ${esc(dev.device_id)} · ${esc(dev.status)}</span>
      <span class="chip" title="Dernier signe de vie"><i class="bi bi-clock-history"></i>${since === null ? "jamais" : (since < 120 ? since + " s" : fmtDateTime(dev.last_seen))}</span>
      <span class="chip" title="Température de l'air"><i class="bi bi-thermometer-half"></i>${fmtNum(dev.temperature)} °C</span>
      <span class="chip" title="Humidité de l'air"><i class="bi bi-cloud-drizzle"></i>${fmtNum(dev.air_humidity)} %</span>
      ${dev.rssi !== null ? `<span class="chip d-none d-sm-inline-flex" title="Signal Wi-Fi"><i class="bi bi-wifi"></i>${dev.rssi} dBm</span>` : ""}`;
  }

  const SEV_ICON = {CRITICAL: "bi-exclamation-octagon", WARNING: "bi-exclamation-triangle", INFO: "bi-info-circle"};

  function alertItem(a, canResolve) {
    return `
      <li class="alert-item sev-${esc(a.severity)}">
        <span class="alert-ico"><i class="bi ${SEV_ICON[a.severity] || "bi-bell"}"></i></span>
        <div class="flex-grow-1 min-w-0">
          <div class="alert-title">${esc(a.type_label)}${a.zone ? ` · ${esc(a.zone)}` : ""}</div>
          <div class="alert-msg">${esc(a.message)}</div>
          <div class="small-muted"><span class="sev-badge ${esc(a.severity)} me-1">${esc(a.severity)}</span>${fmtDateTime(a.created_at)}</div>
        </div>
        ${canResolve && !a.is_resolved ? `<button class="btn btn-sm btn-outline-success flex-shrink-0"
            data-action="resolve" data-alert="${a.id}" title="Résoudre"><i class="bi bi-check2"></i><span class="d-none d-sm-inline ms-1">Résoudre</span></button>` : ""}
      </li>`;
  }

  /** Bouton d'arrêt d'urgence (confirmation obligatoire). */
  function bindEmergency(onDone) {
    const btn = document.getElementById("btn-emergency");
    if (!btn) return;
    btn.addEventListener("click", async () => {
      if (!confirm("ARRÊT D'URGENCE : toutes les zones passent en MANUAL et toutes les pompes sont coupées. Confirmer ?")) return;
      btn.disabled = true;
      try {
        const r = await api("POST", "/api/emergency-stop");
        toast("Arrêt d'urgence envoyé (" + (r.stopped_zones.join(", ") || "aucune pompe active") + ")", "danger");
      } catch (e) { toast(e.message, "danger"); }
      finally { btn.disabled = false; if (onDone) onDone(); }
    });
  }

  /** Clic délégué sur les boutons « Résoudre ». */
  function bindAlertResolve(container, onDone) {
    container.addEventListener("click", async (ev) => {
      const btn = ev.target.closest("[data-action=resolve]");
      if (!btn) return;
      btn.disabled = true;
      try { await api("PUT", `/api/alerts/${btn.dataset.alert}/resolve`); toast("Alerte résolue"); }
      catch (e) { toast(e.message, "danger"); btn.disabled = false; }
      if (onDone) onDone();
    });
  }

  return {api, poll, toast, esc, zoneCard, deviceStrip, alertItem, bindEmergency, bindAlertResolve,
          fmtTime, fmtDateTime, fmtNum, fmtDuration};
})();
