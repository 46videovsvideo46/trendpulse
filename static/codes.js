// Copy buttons, and the game search on the Roblox codes page.
(function () {
  document.querySelectorAll("button.copyb").forEach(function (b) {
    b.addEventListener("click", function () {
      navigator.clipboard.writeText(b.getAttribute("data-copy")).then(function () { b.textContent = "Copied"; }, function () { b.textContent = "Select it"; });
      setTimeout(function () { b.textContent = "Copy"; }, 1500);
    });
  });
  var box = document.getElementById("cf"), msg = document.getElementById("cfmsg"), tab = document.getElementById("cftab"), all = null;
  if (!box) return;
  var me = document.querySelector("script[src*='codes.js']"), src = new URL("../find.json", me.src).href;
  var rows = [].slice.call(tab.tBodies[0].rows);
  // "blox fruit" finds "Blox Fruits", "dont" finds "Don't"
  function norm(s) { return s.toLowerCase().replace(/[^a-z0-9]+/g, ""); }
  function run() {
    var q = norm(box.value), n = 0;
    rows.forEach(function (r) { var ok = !q || window.nlwNear(box.value, r.cells[0].querySelector("a, b, strong") ? r.cells[0].querySelector("a, b, strong").textContent : r.cells[0].textContent) > 0; r.hidden = !ok; if (ok) n++; });
    tab.hidden = !n; msg.hidden = !q; msg.textContent = "";
    if (!q) return;
    if (n) { msg.textContent = n === 1 ? "Found 1 game." : "Found " + n + " games."; return; }
    var hit = (all || []).filter(function (x) { return x[2] === "Roblox game" || x[2] === "Codes"; })
      .map(function (x) { return [window.nlwNear(box.value, x[0]) + (x[2] === "Codes" ? 0.5 : 0), x]; }).filter(function (x) { return x[0] >= 1; })
      .sort(function (a, b) { return b[0] - a[0]; }).map(function (x) { return x[1]; })[0];
    if (!hit) { msg.textContent = all ? "We do not follow this game yet. Check the spelling, or look at the developer's page on Roblox." : "Searching..."; return; }
    var a = document.createElement("a"); a.href = hit[1]; a.textContent = hit[0];
    msg.appendChild(a);
    msg.appendChild(document.createTextNode(hit[2] === "Codes" ? ": open this page." : " has no code on its official Roblox page right now. We check it again every day."));
  }
  box.addEventListener("focus", function () {
    if (!all) fetch(src).then(function (r) { return r.json(); }).then(function (d) { all = d; run(); }).catch(function () {});
  });
  box.addEventListener("input", run);
})();
