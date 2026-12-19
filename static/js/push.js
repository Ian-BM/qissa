/* "Washa arifa" button on /arifa/: asks permission only when pressed. */
(function () {
  var box = document.querySelector("[data-push-box]");
  if (!box) return;
  var button = box.querySelector("[data-push-enable]");
  var status = box.querySelector("[data-push-status]");
  function say(text) { status.textContent = text; }

  if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
    button.hidden = true;
    say("Kivinjari hiki hakiwezi kupokea arifa za simu. Arifa zako zitaendelea kuonekana hapa.");
    return;
  }
  if (Notification.permission === "granted") say("Arifa za simu zimewashwa kwenye kifaa hiki.");
  if (Notification.permission === "denied") say("Umezuia arifa. Ziruhusu kwenye mipangilio ya kivinjari.");

  function keyBytes(base64) {
    var pad = "=".repeat((4 - base64.length % 4) % 4);
    var raw = atob((base64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
    var out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }

  button.addEventListener("click", function () {
    button.disabled = true;
    Notification.requestPermission().then(function (permission) {
      if (permission !== "granted") { say("Hukuruhusu arifa. Unaweza kujaribu tena baadaye."); return; }
      return navigator.serviceWorker.register("/sw.js").then(function () {
        return navigator.serviceWorker.ready;
      }).then(function (reg) {
        return reg.pushManager.getSubscription().then(function (sub) {
          return sub || reg.pushManager.subscribe({
            userVisibleOnly: true,
            applicationServerKey: keyBytes(box.dataset.vapidKey)
          });
        });
      }).then(function (sub) {
        return fetch(box.dataset.subscribeUrl, {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json", "X-CSRFToken": box.dataset.csrf },
          body: JSON.stringify(sub)
        });
      }).then(function (res) {
        say(res.ok ? "Arifa za simu zimewashwa kwenye kifaa hiki." : "Imeshindikana. Jaribu tena.");
      });
    }).catch(function () {
      say("Imeshindikana kuwasha arifa. Jaribu tena.");
    }).finally(function () { button.disabled = false; });
  });
})();
