/* Qissa service worker: shows Web Push pop-ups and opens the right page on tap. */
self.addEventListener("push", function (event) {
  var data = {};
  try { data = event.data ? event.data.json() : {}; } catch (e) { data = {}; }
  event.waitUntil(
    self.registration.showNotification(data.title || "Qissa", {
      body: data.body || "",
      icon: "/static/branding/android-chrome-192x192.png",
      badge: "/static/branding/favicon-32x32.png",
      data: { url: data.url || "/arifa/" }
    })
  );
});

self.addEventListener("notificationclick", function (event) {
  event.notification.close();
  var url = new URL(event.notification.data && event.notification.data.url || "/arifa/", self.location.origin);
  if (url.origin !== self.location.origin) url = new URL("/arifa/", self.location.origin);
  event.waitUntil(
    clients.matchAll({ type: "window", includeUncontrolled: true }).then(function (list) {
      for (var i = 0; i < list.length; i++) {
        if ("focus" in list[i] && "navigate" in list[i]) {
          return list[i].navigate(url.href).then(function (c) { return c && c.focus(); });
        }
      }
      return clients.openWindow(url.href);
    })
  );
});
