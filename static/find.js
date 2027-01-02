// "brookhewen" finds "Brookhaven": a few wrong letters are allowed in words of 4 letters and more
window.nlwNear = function (q, name) {
  function n(s) { return s.toLowerCase().replace(/[^a-z0-9]+/g, ""); }
  function dist(a, b) {
    var p = [], i, j, d, t;
    for (j = 0; j <= b.length; j++) p[j] = j;
    for (i = 1; i <= a.length; i++) { d = p[0]; p[0] = i; for (j = 1; j <= b.length; j++) { t = p[j]; p[j] = Math.min(p[j] + 1, p[j - 1] + 1, d + (a[i - 1] === b[j - 1] ? 0 : 1)); d = t; } }
    return p[b.length];
  }
  var a = n(q), full = n(name);
  if (!a) return 0;
  if (full.indexOf(a) === 0) return 4;
  if (full.indexOf(a) > 0) return 3;
  if (a.length < 4) return 0;
  var w = name.toLowerCase().split(/[^a-z0-9']+/).map(n).filter(Boolean), lim = Math.max(1, Math.floor(a.length / 4)), best = 99;
  w.forEach(function (x, i) { var s = ""; for (var k = i; k < Math.min(w.length, i + 3); k++) { s += w[k]; if (Math.abs(s.length - a.length) <= lim) best = Math.min(best, dist(a, s)); } });
  return best <= lim ? 2 - best / 10 : 0;
};
// Site search: loads the list of pages only when somebody starts typing.
(function () {
  var box = document.getElementById("find"), out = document.getElementById("found"), list = null;
  var me = document.querySelector("script[src*='find.js']");
  if (!box || !me) return;
  // the sub-path of the site comes from this script's own address
  var src = new URL("../find.json", me.src).href;
  function show() {
    var q = box.value.trim().toLowerCase();
    out.textContent = "";
    if (!list || q.length < 2) { out.hidden = true; return; }
    var hits = list.map(function (x) { return [window.nlwNear(q, x[0]), x]; }).filter(function (x) { return x[0]; })
      .sort(function (a, b) { return b[0] - a[0]; }).slice(0, 8).map(function (x) { return x[1]; });
    hits.forEach(function (x) {
      var a = document.createElement("a"), s = document.createElement("small");
      a.href = x[1]; a.textContent = x[0]; s.textContent = x[2]; a.appendChild(s); out.appendChild(a);
    });
    if (!hits.length) out.textContent = "Nothing found";
    out.hidden = false;
  }
  box.addEventListener("focus", function () {
    if (!list) fetch(src).then(function (r) { return r.json(); }).then(function (d) { list = d; show(); }).catch(function () {});
  });
  box.addEventListener("input", show);
  box.addEventListener("keydown", function (e) {
    var a = out.querySelector("a");
    if (e.key === "Enter" && a) location.href = a.href;
    if (e.key === "Escape") out.hidden = true;
  });
  document.addEventListener("click", function (e) { if (!e.target.closest(".find")) out.hidden = true; });
})();
