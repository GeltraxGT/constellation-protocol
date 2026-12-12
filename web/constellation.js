"use strict";
/*
 * Constellation Protocol — in-browser simulation mirroring the core rules
 * (not byte-identical to the Python core in constellation/core.py).
 *
 * Mirrored rules:
 *  - encode_name: nearest k=4 alive landmarks (excluding the target itself)
 *    become anchors (landmark id, distance, bearing), sorted by distance.
 *  - locate: multilateration (linearised circle intersection, least squares)
 *    from surviving anchors' CURRENT positions + recorded distances.
 *    Success iff >= 3 anchors survive AND the estimate is within
 *    tolerance 5.0 of the target's true current position.
 *    Reasons in words: ok / too-few-anchors / drifted.
 *  - Directory baseline: a position snapshot at encode (registration) time;
 *    it goes stale as the service drifts. Modelled messages: anchors used
 *    for constellation, 1 for the directory. Modelled, not measured.
 */

var WORLD = { width: 100, height: 100 };
var K = 4;
var TOLERANCE = 5.0;

/* Deterministic seeded RNG (mulberry32) so the chart is reproducible. */
function makeRng(seed) {
  var a = seed >>> 0;
  return function () {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    var t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

var state = null;

function makeWorld(seed) {
  var rng = makeRng(seed);
  var landmarks = [];
  var services = [];
  var i;
  for (i = 0; i < 12; i++) {
    landmarks.push({
      id: "L" + (i + 1),
      x: 6 + rng() * 88,
      y: 6 + rng() * 88,
      landmark: true,
      alive: true
    });
  }
  for (i = 0; i < 24; i++) {
    services.push({
      id: "svc-" + (i + 1),
      x: 4 + rng() * 92,
      y: 4 + rng() * 92,
      landmark: false,
      alive: true
    });
  }
  return {
    rng: rng,
    landmarks: landmarks,
    services: services,
    selectedId: services[0].id,
    name: null,          /* {targetId, anchors:[{id,distance,bearing}]} */
    directory: null,     /* {targetId, x, y} snapshot at encode time */
    estimate: null,      /* {x, y} last locate estimate, or null */
    tick: 0
  };
}

function byId(list, id) {
  for (var i = 0; i < list.length; i++) if (list[i].id === id) return list[i];
  return null;
}
function selectedService() { return byId(state.services, state.selectedId); }
function dist(ax, ay, bx, by) { return Math.hypot(ax - bx, ay - by); }
function fmt(n) { return n.toFixed(2); }
function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

/* Gaussian-ish step: sum of uniforms, scaled. */
function step(rng, scale) {
  return (rng() + rng() + rng() - 1.5) * scale;
}

/* ---- core rules, mirrored ---- */

function encodeName(target) {
  var anchors = state.landmarks
    .filter(function (lm) { return lm.alive && lm.id !== target.id; })
    .map(function (lm) {
      return {
        id: lm.id,
        distance: dist(target.x, target.y, lm.x, lm.y),
        bearing: Math.atan2(lm.y - target.y, lm.x - target.x)
      };
    })
    .sort(function (a, b) { return a.distance - b.distance; })
    .slice(0, K);
  return { targetId: target.id, anchors: anchors };
}

/* Linearised multilateration: subtract the first circle equation from the
 * rest, then solve the 2x2 least-squares normal equations. */
function multilaterate(points) {
  /* points: [{x, y, d}] current anchor positions + recorded distances */
  var p0 = points[0];
  var ata00 = 0, ata01 = 0, ata11 = 0, atb0 = 0, atb1 = 0;
  for (var i = 1; i < points.length; i++) {
    var p = points[i];
    var a0 = 2 * (p.x - p0.x);
    var a1 = 2 * (p.y - p0.y);
    var b = p0.d * p0.d - p.d * p.d
      + p.x * p.x + p.y * p.y - p0.x * p0.x - p0.y * p0.y;
    ata00 += a0 * a0; ata01 += a0 * a1; ata11 += a1 * a1;
    atb0 += a0 * b; atb1 += a1 * b;
  }
  var det = ata00 * ata11 - ata01 * ata01;
  if (Math.abs(det) < 1e-9) return null; /* degenerate geometry */
  return {
    x: (atb0 * ata11 - atb1 * ata01) / det,
    y: (ata00 * atb1 - ata01 * atb0) / det
  };
}

function locateConstellation() {
  var target = byId(state.services, state.name.targetId);
  var surviving = [];
  state.name.anchors.forEach(function (anchor) {
    var lm = byId(state.landmarks, anchor.id);
    if (lm && lm.alive) surviving.push({ x: lm.x, y: lm.y, d: anchor.distance });
  });
  var result = {
    anchorsUsed: surviving.length,
    anchorsTotal: state.name.anchors.length,
    estimate: null, error: null, success: false, reason: ""
  };
  if (surviving.length < 3) {
    result.reason = "too-few-anchors";
    return result;
  }
  var est = multilaterate(surviving);
  if (!est) {
    result.reason = "drifted";
    return result;
  }
  result.estimate = est;
  result.error = dist(est.x, est.y, target.x, target.y);
  result.success = result.error <= TOLERANCE;
  result.reason = result.success ? "ok" : "drifted";
  return result;
}

function locateDirectory() {
  var target = byId(state.services, state.directory.targetId);
  var error = dist(state.directory.x, state.directory.y, target.x, target.y);
  return {
    estimate: { x: state.directory.x, y: state.directory.y },
    error: error,
    success: error <= TOLERANCE,
    reason: error <= TOLERANCE ? "ok" : "stale snapshot"
  };
}

/* ---- actions ---- */

function setStatus(headline, detail) {
  var el = document.getElementById("status");
  el.innerHTML = "";
  var strong = document.createElement("strong");
  strong.textContent = headline;
  var span = document.createElement("span");
  span.textContent = detail;
  el.appendChild(strong);
  el.appendChild(span);
}

function doEncode() {
  var target = selectedService();
  state.name = encodeName(target);
  state.directory = { targetId: target.id, x: target.x, y: target.y };
  state.estimate = null;
  renderName();
  renderResult(null);
  draw(0);
  setStatus(
    "Name encoded for " + target.id + ".",
    "Its constellation is the nearest " + state.name.anchors.length +
    " alive landmarks: " +
    state.name.anchors.map(function (a) { return a.id; }).join(", ") +
    ". A directory snapshot of its current position was also recorded."
  );
}

function doMove() {
  state.tick += 1;
  var moved = 0;
  state.landmarks.forEach(function (lm) {
    if (!lm.alive) return;
    lm.x = clamp(lm.x + step(state.rng, 7), 2, WORLD.width - 2);
    lm.y = clamp(lm.y + step(state.rng, 7), 2, WORLD.height - 2);
    moved += 1;
  });
  /* Services drift slightly, which is what makes a directory snapshot stale. */
  state.services.forEach(function (svc) {
    svc.x = clamp(svc.x + step(state.rng, 2.2), 2, WORLD.width - 2);
    svc.y = clamp(svc.y + step(state.rng, 2.2), 2, WORLD.height - 2);
  });
  draw(0);
  setStatus(
    "Landmarks moved (tick " + state.tick + ").",
    moved + " alive landmarks drifted to new positions and services drifted " +
    "slightly. Any encoded name still holds the old distances — press Locate " +
    "to see whether triangulation still lands within tolerance " + TOLERANCE + "."
  );
}

function doKill() {
  var alive = state.landmarks.filter(function (lm) { return lm.alive; });
  if (!alive.length) {
    setStatus("No landmarks left alive.", "Reset the world to restore the chart.");
    return;
  }
  /* Prefer killing an anchor of the encoded name, so the degradation shows. */
  var victim = null;
  if (state.name) {
    var anchorIds = state.name.anchors.map(function (a) { return a.id; });
    var anchorAlive = alive.filter(function (lm) {
      return anchorIds.indexOf(lm.id) !== -1;
    });
    if (anchorAlive.length) {
      victim = anchorAlive[Math.floor(state.rng() * anchorAlive.length)];
    }
  }
  if (!victim) victim = alive[Math.floor(state.rng() * alive.length)];
  victim.alive = false;
  draw(0);
  var remaining = state.landmarks.filter(function (lm) { return lm.alive; }).length;
  setStatus(
    "Landmark " + victim.id + " died.",
    remaining + " of " + state.landmarks.length + " landmarks are still alive. " +
    (state.name
      ? "If " + victim.id + " was an anchor, the encoded name now triangulates " +
        "from fewer stars — press Locate."
      : "Encode a name to see how anchor loss affects locating.")
  );
}

function doLocate() {
  if (!state.name) {
    setStatus("Nothing to locate yet.",
      "Encode a name first, then Locate triangulates from its surviving anchors.");
    return;
  }
  var target = byId(state.services, state.name.targetId);
  var result = locateConstellation();
  state.estimate = result.estimate;
  var showDirectory = document.getElementById("directory-toggle").checked;
  var directory = showDirectory && state.directory ? locateDirectory() : null;
  renderResult({ target: target, result: result, directory: directory });
  draw(0);
  if (result.success) {
    setStatus(
      "Locate succeeded for " + target.id + ".",
      "Estimate (" + fmt(result.estimate.x) + ", " + fmt(result.estimate.y) +
      ") vs true (" + fmt(target.x) + ", " + fmt(target.y) + ") — error " +
      fmt(result.error) + ", within tolerance " + TOLERANCE + ", using " +
      result.anchorsUsed + " of " + result.anchorsTotal + " anchors."
    );
  } else if (result.reason === "too-few-anchors") {
    setStatus(
      "Locate failed for " + target.id + ": too few anchors.",
      "Only " + result.anchorsUsed + " of " + result.anchorsTotal +
      " anchors survive; at least 3 are needed to triangulate. " +
      "Re-encode the name against living landmarks."
    );
  } else {
    setStatus(
      "Locate failed for " + target.id + ": drifted.",
      "Estimate (" + fmt(result.estimate.x) + ", " + fmt(result.estimate.y) +
      ") vs true (" + fmt(target.x) + ", " + fmt(target.y) + ") — error " +
      fmt(result.error) + ", beyond tolerance " + TOLERANCE + ". The anchors " +
      "moved since the name was encoded; re-encoding refreshes it."
    );
  }
}

function doReset() {
  state = makeWorld(20261212);
  syncSelect();
  renderName();
  renderResult(null);
  draw(0);
  setStatus("World reset.",
    "All 12 landmarks are alive again and no name is encoded. " +
    "Encode a name to start.");
}

/* ---- rendering ---- */

function renderName() {
  var panel = document.getElementById("name-panel");
  if (!state.name) {
    panel.innerHTML = "<p class=\"muted\">No name encoded yet. Press " +
      "<strong>Encode name</strong>: the nearest " + K +
      " alive landmarks become the anchors.</p>";
    return;
  }
  var rows = state.name.anchors.map(function (a) {
    var lm = byId(state.landmarks, a.id);
    var aliveWord = lm && lm.alive ? "alive" : "dead";
    return "<tr><td>" + a.id + "</td><td>" + fmt(a.distance) + "</td><td>" +
      fmt(a.bearing * 180 / Math.PI) + "&deg;</td><td>" + aliveWord + "</td></tr>";
  }).join("");
  panel.innerHTML =
    "<p class=\"small\">Name of <strong>" + state.name.targetId +
    "</strong> — anchors sorted by distance (bearing is advisory):</p>" +
    "<table><thead><tr><th>Anchor</th><th>Distance</th><th>Bearing</th>" +
    "<th>Now</th></tr></thead><tbody>" + rows + "</tbody></table>";
}

function resultRows(label, r, messages) {
  var verdict = r.success ? "Success" : "Failure (" + r.reason + ")";
  var est = r.estimate
    ? "(" + fmt(r.estimate.x) + ", " + fmt(r.estimate.y) + ")"
    : "no estimate";
  var err = r.error === null ? "—" : fmt(r.error);
  return "<tr><td>" + label + "</td><td>" + verdict + "</td><td>" + est +
    "</td><td>" + err + "</td><td>" + messages + "</td></tr>";
}

function renderResult(data) {
  var panel = document.getElementById("result-panel");
  if (!data) {
    panel.innerHTML = "<p class=\"muted\">Nothing located yet. Encode a name, " +
      "optionally move or kill landmarks, then press <strong>Locate</strong>. " +
      "Success needs at least 3 surviving anchors and an estimate within " +
      "tolerance " + TOLERANCE + " of the true position.</p>";
    return;
  }
  var rows = resultRows("Constellation", data.result,
    data.result.anchorsUsed + " modelled messages (" +
    data.result.anchorsUsed + " of " + data.result.anchorsTotal + " anchors)");
  if (data.directory) {
    rows += resultRows("Directory snapshot", data.directory, "1 modelled message");
  }
  panel.innerHTML =
    "<p class=\"small\">True position of <strong>" + data.target.id +
    "</strong>: (" + fmt(data.target.x) + ", " + fmt(data.target.y) +
    "). Tolerance " + TOLERANCE + ".</p>" +
    "<table><thead><tr><th>System</th><th>Verdict</th><th>Estimate</th>" +
    "<th>Error</th><th>Cost</th></tr></thead><tbody>" + rows +
    "</tbody></table>" +
    (data.directory
      ? "<p class=\"muted small\">The directory is cheaper (1 message) but its " +
        "snapshot never moves; the constellation costs one message per anchor " +
        "and follows the surviving landmarks.</p>"
      : "<p class=\"muted small\">Turn on the directory comparison to see the " +
        "snapshot baseline side by side.</p>");
}

var canvas, ctx;
var PAD = 28;

function toPx(x, y) {
  var w = canvas.width, h = canvas.height;
  return {
    px: PAD + (x / WORLD.width) * (w - 2 * PAD),
    py: h - PAD - (y / WORLD.height) * (h - 2 * PAD)
  };
}

function drawStar(px, py, r, fill) {
  ctx.beginPath();
  for (var i = 0; i < 10; i++) {
    var angle = -Math.PI / 2 + i * Math.PI / 5;
    var radius = i % 2 === 0 ? r : r * 0.45;
    var x = px + radius * Math.cos(angle);
    var y = py + radius * Math.sin(angle);
    if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
  }
  ctx.closePath();
  ctx.fillStyle = fill;
  ctx.fill();
}

function draw(phase) {
  if (!ctx) return;
  var w = canvas.width, h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  /* faint coordinate grid */
  ctx.strokeStyle = "rgba(120,135,180,0.16)";
  ctx.lineWidth = 1;
  for (var g = 0; g <= 100; g += 20) {
    var a = toPx(g, 0), b = toPx(g, 100), c = toPx(0, g), d = toPx(100, g);
    ctx.beginPath(); ctx.moveTo(a.px, a.py); ctx.lineTo(b.px, b.py); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(c.px, c.py); ctx.lineTo(d.px, d.py); ctx.stroke();
  }

  var target = state.name
    ? byId(state.services, state.name.targetId)
    : selectedService();

  /* constellation lines from the named service to its anchors */
  if (state.name && target) {
    var tp = toPx(target.x, target.y);
    state.name.anchors.forEach(function (anchor) {
      var lm = byId(state.landmarks, anchor.id);
      if (!lm) return;
      var lp = toPx(lm.x, lm.y);
      ctx.beginPath();
      ctx.setLineDash([5, 5]);
      ctx.strokeStyle = lm.alive
        ? "rgba(242,193,78,0.75)" : "rgba(239,125,140,0.45)";
      ctx.lineWidth = 1.5;
      ctx.moveTo(tp.px, tp.py);
      ctx.lineTo(lp.px, lp.py);
      ctx.stroke();
      ctx.setLineDash([]);
    });
  }

  /* services as dots */
  state.services.forEach(function (svc) {
    var p = toPx(svc.x, svc.y);
    var isSelected = svc.id === state.selectedId;
    ctx.beginPath();
    ctx.arc(p.px, p.py, isSelected ? 6 : 3.5, 0, Math.PI * 2);
    ctx.fillStyle = isSelected ? "#57c7b8" : "rgba(140,200,230,0.8)";
    ctx.fill();
    if (isSelected) {
      ctx.beginPath();
      ctx.arc(p.px, p.py, 11, 0, Math.PI * 2);
      ctx.strokeStyle = "#57c7b8";
      ctx.lineWidth = 1.5;
      ctx.stroke();
      ctx.fillStyle = "#eef1f8";
      ctx.font = "600 13px system-ui, sans-serif";
      ctx.fillText(svc.id + " (selected)", p.px + 14, p.py - 8);
    }
  });

  /* landmarks as stars; dead ones as a hollow cross, labelled in words */
  state.landmarks.forEach(function (lm, idx) {
    var p = toPx(lm.x, lm.y);
    if (lm.alive) {
      var twinkle = phase ? 1 + 0.12 * Math.sin(phase / 600 + idx * 1.7) : 1;
      drawStar(p.px, p.py, 10 * twinkle, "#f2c14e");
    } else {
      ctx.strokeStyle = "#ef7d8c";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(p.px - 7, p.py - 7); ctx.lineTo(p.px + 7, p.py + 7);
      ctx.moveTo(p.px + 7, p.py - 7); ctx.lineTo(p.px - 7, p.py + 7);
      ctx.stroke();
    }
    ctx.fillStyle = lm.alive ? "#f5d78a" : "#ef7d8c";
    ctx.font = "12px system-ui, sans-serif";
    ctx.fillText(lm.alive ? lm.id : lm.id + " dead", p.px + 11, p.py + 4);
  });

  /* true position ring + estimate cross for the named service */
  if (state.name && target) {
    var t = toPx(target.x, target.y);
    ctx.beginPath();
    ctx.arc(t.px, t.py, 14, 0, Math.PI * 2);
    ctx.strokeStyle = "#eef1f8";
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.fillStyle = "#eef1f8";
    ctx.font = "12px system-ui, sans-serif";
    ctx.fillText("true", t.px + 16, t.py + 14);
  }
  if (state.estimate) {
    var e = toPx(state.estimate.x, state.estimate.y);
    ctx.strokeStyle = "#57c7b8";
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.moveTo(e.px - 8, e.py - 8); ctx.lineTo(e.px + 8, e.py + 8);
    ctx.moveTo(e.px + 8, e.py - 8); ctx.lineTo(e.px - 8, e.py + 8);
    ctx.stroke();
    ctx.fillStyle = "#57c7b8";
    ctx.font = "12px system-ui, sans-serif";
    ctx.fillText("estimate", e.px + 11, e.py - 8);
    if (target) {
      var t2 = toPx(target.x, target.y);
      ctx.beginPath();
      ctx.setLineDash([2, 4]);
      ctx.strokeStyle = "rgba(238,241,248,0.6)";
      ctx.lineWidth = 1;
      ctx.moveTo(e.px, e.py);
      ctx.lineTo(t2.px, t2.py);
      ctx.stroke();
      ctx.setLineDash([]);
    }
  }
}

/* ---- wiring ---- */

function syncSelect() {
  var select = document.getElementById("service-select");
  select.innerHTML = "";
  state.services.forEach(function (svc) {
    var opt = document.createElement("option");
    opt.value = svc.id;
    opt.textContent = svc.id + " at (" + fmt(svc.x) + ", " + fmt(svc.y) + ")";
    select.appendChild(opt);
  });
  select.value = state.selectedId;
}

function selectService(id, announce) {
  state.selectedId = id;
  document.getElementById("service-select").value = id;
  draw(0);
  if (announce) {
    var svc = selectedService();
    setStatus("Selected " + svc.id + ".",
      "True position (" + fmt(svc.x) + ", " + fmt(svc.y) +
      "). Encode name records its constellation.");
  }
}

function init() {
  canvas = document.getElementById("chart");
  ctx = canvas.getContext("2d");
  state = makeWorld(20261212);
  syncSelect();
  renderName();
  renderResult(null);

  document.getElementById("btn-encode").addEventListener("click", doEncode);
  document.getElementById("btn-locate").addEventListener("click", doLocate);
  document.getElementById("btn-move").addEventListener("click", doMove);
  document.getElementById("btn-kill").addEventListener("click", doKill);
  document.getElementById("btn-reset").addEventListener("click", doReset);
  document.getElementById("directory-toggle").addEventListener("change", function (ev) {
    setStatus(
      ev.target.checked ? "Directory comparison on." : "Directory comparison off.",
      ev.target.checked
        ? "Locate will also report the directory snapshot taken at encode time."
        : "Locate will report only the constellation result."
    );
    if (state.name && state.estimate !== null) doLocate();
  });
  document.getElementById("service-select").addEventListener("change", function (ev) {
    selectService(ev.target.value, true);
  });

  canvas.addEventListener("click", function (ev) {
    var rect = canvas.getBoundingClientRect();
    var mx = (ev.clientX - rect.left) * (canvas.width / rect.width);
    var my = (ev.clientY - rect.top) * (canvas.height / rect.height);
    var best = null, bestD = Infinity;
    state.services.forEach(function (svc) {
      var p = toPx(svc.x, svc.y);
      var d = Math.hypot(p.px - mx, p.py - my);
      if (d < bestD) { bestD = d; best = svc; }
    });
    if (best && bestD < 40) selectService(best.id, true);
  });

  canvas.addEventListener("keydown", function (ev) {
    var idx = state.services.findIndex(function (s) {
      return s.id === state.selectedId;
    });
    if (ev.key === "ArrowRight" || ev.key === "ArrowDown") {
      ev.preventDefault();
      selectService(state.services[(idx + 1) % state.services.length].id, true);
    } else if (ev.key === "ArrowLeft" || ev.key === "ArrowUp") {
      ev.preventDefault();
      selectService(
        state.services[(idx - 1 + state.services.length) % state.services.length].id,
        true);
    } else if (ev.key === "e" || ev.key === "E") { doEncode(); }
    else if (ev.key === "m" || ev.key === "M") { doMove(); }
    else if (ev.key === "k" || ev.key === "K") { doKill(); }
    else if (ev.key === "l" || ev.key === "L") { doLocate(); }
  });

  draw(0);
  document.getElementById("loading").hidden = true;

  /* Gentle star twinkle only when the user has not asked for reduced motion. */
  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
  if (!reduced.matches && typeof window.requestAnimationFrame === "function") {
    var frame = function (t) {
      draw(t);
      window.requestAnimationFrame(frame);
    };
    window.requestAnimationFrame(frame);
  }
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init);
} else {
  init();
}
