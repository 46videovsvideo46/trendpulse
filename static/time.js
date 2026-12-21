// Show airing times in the visitor's own timezone and keep countdowns ticking.
(function () {
  function fmt(ts, opts) { return new Date(ts * 1000).toLocaleString("en-US", opts); }
  function left(ts) {
    var s = Math.round(ts - Date.now() / 1000);
    if (s <= 0) return "out now";
    var d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
    return "in " + (d ? d + "d " : "") + (d || h ? h + "h " : "") + m + "m";
  }
  document.querySelectorAll("[data-ts]").forEach(function (el) {
    var ts = +el.getAttribute("data-ts"), style = el.getAttribute("data-fmt");
    var opts = style === "time" ? { hour: "2-digit", minute: "2-digit", hourCycle: "h23" }
      : { weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" };
    el.textContent = fmt(ts, opts);
  });
  function tick() {
    document.querySelectorAll("[data-cd]").forEach(function (el) { el.textContent = left(+el.getAttribute("data-cd")); });
  }
  tick(); setInterval(tick, 30000);
  var tz = document.querySelectorAll(".tzname");
  if (tz.length) {
    var name = Intl.DateTimeFormat().resolvedOptions().timeZone || "your local time";
    tz.forEach(function (el) { el.textContent = name; });
  }
})();
