// Site search: loads the list of pages only when somebody starts typing.
(function () {
  var box = document.getElementById("find"), out = document.getElementById("found"), list = null;
  var me = document.querySelector("script[src$='find.js']");
  if (!box || !me) return;
  // the sub-path of the site comes from this script's own address
  var src = new URL("../find.json", me.src).href;
  function show() {
    var q = box.value.trim().toLowerCase();
    out.textContent = "";
    if (!list || q.length < 2) { out.hidden = true; return; }
    var hits = list.filter(function (x) { return x[0].toLowerCase().indexOf(q) >= 0; })
      .sort(function (a, b) { return (b[0].toLowerCase().indexOf(q) === 0) - (a[0].toLowerCase().indexOf(q) === 0); }).slice(0, 8);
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
