/* Smart Irrigation System - PWA : enregistrement du service worker et bouton « Installer ». */
"use strict";

(() => {
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js", {scope: "/"}).catch((e) => console.warn("Service worker :", e));
    });
  }

  let deferred = null;
  const buttons = () => document.querySelectorAll("[data-install]");
  const standalone = () => window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;

  window.addEventListener("beforeinstallprompt", (ev) => {
    ev.preventDefault();                       // on garde l'invite pour notre propre bouton
    deferred = ev;
    if (!standalone()) buttons().forEach((b) => { b.hidden = false; });
  });

  document.addEventListener("click", async (ev) => {
    const btn = ev.target.closest("[data-install]");
    if (!btn || !deferred) return;
    deferred.prompt();
    await deferred.userChoice;
    deferred = null;
    buttons().forEach((b) => { b.hidden = true; });
  });

  window.addEventListener("appinstalled", () => buttons().forEach((b) => { b.hidden = true; }));
})();
