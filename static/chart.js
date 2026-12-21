// Hover layer for server-rendered SVG charts: crosshair, dot and tooltip on the nearest point.
document.querySelectorAll("figure.chart").forEach(function (fig) {
  var svg = fig.querySelector("svg"), tip = fig.querySelector(".tip");
  var pts; try { pts = JSON.parse(svg.getAttribute("data-pts")); } catch (e) { return; }
  var cross = svg.querySelector(".cross"), dot = svg.querySelector(".dot");
  var vb = svg.viewBox.baseVal;
  function show(clientX) {
    var r = svg.getBoundingClientRect();
    var x = (clientX - r.left) * vb.width / r.width, best = pts[0];
    for (var i = 1; i < pts.length; i++) if (Math.abs(pts[i][0] - x) < Math.abs(best[0] - x)) best = pts[i];
    cross.setAttribute("x1", best[0]); cross.setAttribute("x2", best[0]);
    dot.setAttribute("cx", best[0]); dot.setAttribute("cy", best[1]);
    cross.setAttribute("visibility", "visible"); dot.setAttribute("visibility", "visible");
    tip.innerHTML = "<b>" + best[3] + "</b><br>" + best[2];
    tip.hidden = false;
    var px = best[0] / vb.width * r.width, py = best[1] / vb.height * r.height;
    tip.style.left = Math.min(Math.max(px, 70), r.width - 70) + "px";
    tip.style.top = Math.max(py - 12, 0) + "px";
  }
  function hide() { cross.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); tip.hidden = true; }
  svg.addEventListener("pointermove", function (e) { show(e.clientX); });
  svg.addEventListener("pointerdown", function (e) { show(e.clientX); });
  svg.addEventListener("pointerleave", hide);
});
