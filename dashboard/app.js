/* NeuroSphere OS v4 — Dashboard App */
"use strict";

const WS_URL = `ws://${location.host}/ws`;
const API    = `http://${location.host}`;

// ── State ─────────────────────────────────────────────────────────────────────
let state = {
  robots:      [],
  missions:    [],
  alerts:      [],
  events:      [],
  warehouse:   null,
  dynamic_obs: [],
  fleet:       {},
  connected:   false,
  webots_live: false,
};

let mapMode   = "pickup";   // "pickup" | "drop"
let pickup    = null;
let dropoff   = null;
let selectedRobot = null;

// ── Clock ─────────────────────────────────────────────────────────────────────
setInterval(() => {
  document.getElementById("clock").textContent =
    new Date().toLocaleTimeString("en-GB");
}, 1000);

// ── WebSocket ─────────────────────────────────────────────────────────────────
let ws, wsRetry = 1000;

function connectWS() {
  ws = new WebSocket(WS_URL);
  ws.onopen    = () => { wsRetry = 1000; setConn(true); };
  ws.onclose   = () => { setConn(false); setTimeout(connectWS, wsRetry); wsRetry = Math.min(wsRetry*2, 8000); };
  ws.onerror   = () => ws.close();
  ws.onmessage = (e) => {
    try { handleFrame(JSON.parse(e.data)); }
    catch(err) { console.error("WS parse error:", err); }
  };
}

function setConn(live) {
  state.connected = live;
  const dot   = document.getElementById("connDot");
  const label = document.getElementById("connLabel");
  dot.className = "conn-dot " + (live ? "live" : "dead");
  label.textContent = live ? "Live" : "Disconnected";
}

// ── Frame handler ─────────────────────────────────────────────────────────────
function handleFrame(data) {
  state.robots      = data.robots      || [];
  state.missions    = data.missions    || [];
  state.alerts      = data.alerts      || [];
  state.events      = data.events      || [];
  state.warehouse   = data.warehouse   || state.warehouse;
  state.dynamic_obs = data.dynamic_obstacles || [];
  state.fleet       = data.fleet_summary || {};
  state.webots_live = data.webots_connected;

  renderTopBar();
  renderFleet();
  renderMissions();
  renderAlerts();
  renderAnalytics();
  renderLog();
  drawMap();
}

// ── TOP BAR KPIs ──────────────────────────────────────────────────────────────
function renderTopBar() {
  const f = state.fleet;
  setKpi("kpiActive",   f.moving ?? 0, "Active");
  setKpi("kpiIdle",     f.idle   ?? 0, "Idle");
  setKpi("kpiBat",      (f.avg_battery ?? 0) + "%", "Avg Battery");
  setKpi("kpiMissions", state.missions.length, "Missions");
}

function setKpi(id, val, lbl) {
  const el = document.getElementById(id);
  el.innerHTML = `<span class="kpi-val">${val}</span><span class="kpi-lbl">${lbl}</span>`;
}

// ── FLEET LIST ────────────────────────────────────────────────────────────────
function renderFleet() {
  const el = document.getElementById("fleetList");
  if (!state.robots.length) { el.innerHTML = '<div style="padding:10px;color:var(--muted)">No robots detected</div>'; return; }
  el.innerHTML = state.robots.map(r => {
    const batColor = r.battery > 50 ? "var(--green)" : r.battery > 20 ? "var(--yellow)" : "var(--red)";
    const stateClass = "state-" + r.state.toLowerCase();
    const selected   = selectedRobot === r.robot_id ? " selected" : "";
    return `
    <div class="robot-card${selected}" onclick="selectRobot('${r.robot_id}')">
      <div class="robot-top">
        <span class="robot-id">${r.robot_id}</span>
        <span class="robot-state ${stateClass}">${r.state}</span>
      </div>
      <div class="robot-task">${r.task || r.name}</div>
      <div class="bat-row">
        <div class="bat-bar"><div class="bat-fill" style="width:${r.battery}%;background:${batColor}"></div></div>
        <span class="bat-pct" style="color:${batColor}">${Math.round(r.battery)}%</span>
      </div>
      <div class="robot-pos">(${r.x.toFixed(2)}, ${r.y.toFixed(2)}) hdg=${(r.heading*57.3).toFixed(0)}°</div>
    </div>`;
  }).join("");
}

function selectRobot(rid) {
  selectedRobot = selectedRobot === rid ? null : rid;
  document.getElementById("robotSelect").value = selectedRobot || "";
  renderFleet();
  if (selectedRobot) {
    updateHint(`🤖 ${selectedRobot} selected — click anywhere on the map to move it there`);
  } else {
    updateHint("No robot selected — click a robot card, or use mission mode below");
  }
}

// ── MISSIONS ──────────────────────────────────────────────────────────────────
function renderMissions() {
  const el = document.getElementById("missionList");
  document.getElementById("missionCount").textContent = state.missions.length;
  if (!state.missions.length) {
    el.innerHTML = '<div style="padding:10px;color:var(--muted);font-size:11px">No missions yet</div>';
    return;
  }
  el.innerHTML = state.missions.slice(-10).reverse().map(m => {
    const sc = "ms-" + (m.status || "pending").toLowerCase().replace(" ", "_");
    return `
    <div class="mission-item">
      <span class="mission-id">${(m.id || "").slice(0,8)}</span>
      <span class="mission-robot">${m.robot || "–"}</span>
      <span class="mission-status ${sc}">${m.status || "?"}</span>
    </div>`;
  }).join("");
}

// ── ALERTS ────────────────────────────────────────────────────────────────────
function renderAlerts() {
  const el = document.getElementById("alertList");
  if (!state.alerts.length) {
    el.innerHTML = '<div style="padding:8px 10px;color:var(--muted);font-size:11px">All clear ✓</div>';
    return;
  }
  el.innerHTML = state.alerts.slice(-8).reverse().map(a => {
    const cls = "alert-" + (a.level || "info").toLowerCase();
    return `<div class="alert-item ${cls}"><div class="alert-dot"></div><span>${a.message}</span></div>`;
  }).join("");
}

// ── ANALYTICS ─────────────────────────────────────────────────────────────────
function renderAnalytics() {
  const f = state.fleet;
  const el = document.getElementById("analyticsGrid");
  const cells = [
    [f.total    ?? 0,  "Total Robots"],
    [f.moving   ?? 0,  "Moving"],
    [f.charging ?? 0,  "Charging"],
    [(f.avg_battery ?? 0).toFixed(0)+"%", "Avg Battery"],
  ];
  el.innerHTML = cells.map(([v,l]) =>
    `<div class="ana-cell"><div class="ana-val">${v}</div><div class="ana-lbl">${l}</div></div>`
  ).join("");
}

// ── DECISION LOG ──────────────────────────────────────────────────────────────
function renderLog() {
  const el = document.getElementById("logList");
  if (!state.events.length) {
    el.innerHTML = '<div style="padding:8px;color:var(--muted);font-size:11px">No events yet</div>';
    return;
  }
  el.innerHTML = state.events.slice(-30).reverse().map(e => {
    const t = e.tick != null ? `T${e.tick}` : "";
    return `<div class="log-item">
      <span class="log-time">${t}</span>
      <span class="log-mod">${e.module||""}</span>
      <span class="log-txt">${e.event||""}${e.robot?" · "+e.robot:""}${e.details?" — "+e.details:""}</span>
    </div>`;
  }).join("");
}

// ── MAP ───────────────────────────────────────────────────────────────────────
const canvas = document.getElementById("map");
const ctx    = canvas.getContext("2d");

// Map coordinate system: Webots X = world left-right, Y = world up-down (flipped)
// We render: pixel_x = (world_x - minX) * scale, pixel_y = (maxY - world_y) * scale

let mapView = { minX: -8, maxX: 8, minY: -14, maxY: 14 };

function worldToCanvas(wx, wy) {
  const W = canvas.width, H = canvas.height;
  const rx = (wx - mapView.minX) / (mapView.maxX - mapView.minX);
  const ry = (mapView.maxY - wy) / (mapView.maxY - mapView.minY);
  return [rx * W, ry * H];
}

function canvasToWorld(cx, cy) {
  const W = canvas.width, H = canvas.height;
  return [
    mapView.minX + cx / W * (mapView.maxX - mapView.minX),
    mapView.maxY - cy / H * (mapView.maxY - mapView.minY),
  ];
}

function resizeCanvas() {
  const wrap = canvas.parentElement;
  canvas.width  = wrap.clientWidth;
  canvas.height = wrap.clientHeight;
}

window.addEventListener("resize", () => { resizeCanvas(); drawMap(); });
resizeCanvas();

function drawMap() {
  resizeCanvas();
  const W = canvas.width, H = canvas.height;
  ctx.clearRect(0, 0, W, H);

  // Background
  ctx.fillStyle = "#0d1117";
  ctx.fillRect(0, 0, W, H);

  // Grid
  ctx.strokeStyle = "#1a2030";
  ctx.lineWidth = 0.5;
  for (let x = Math.floor(mapView.minX); x <= mapView.maxX; x++) {
    const [px] = worldToCanvas(x, 0);
    ctx.beginPath(); ctx.moveTo(px, 0); ctx.lineTo(px, H); ctx.stroke();
  }
  for (let y = Math.floor(mapView.minY); y <= mapView.maxY; y++) {
    const [, py] = worldToCanvas(0, y);
    ctx.beginPath(); ctx.moveTo(0, py); ctx.lineTo(W, py); ctx.stroke();
  }

  const wh = state.warehouse;

  // Shelves
  if (wh && wh.shelves) {
    wh.shelves.forEach(s => {
      const [px, py] = worldToCanvas(s.x, s.y);
      const sz = cellSz();
      ctx.fillStyle = "#1e3a5f";
      ctx.beginPath();
      ctx.roundRect(px - sz/2, py - sz/2, sz, sz, 3);
      ctx.fill();
      ctx.strokeStyle = "#2a5080";
      ctx.lineWidth = 0.5;
      ctx.stroke();
    });
  }

  // Docks (pickup stations)
  if (wh && wh.docks) {
    wh.docks.forEach(d => {
      const [px, py] = worldToCanvas(d.x, d.y);
      const sz = cellSz() * 1.4;
      ctx.fillStyle = "#ffd70020";
      ctx.strokeStyle = "#ffd700";
      ctx.lineWidth = 1;
      ctx.beginPath(); ctx.roundRect(px-sz/2, py-sz/2, sz, sz, 4); ctx.fill(); ctx.stroke();
    });
  }

  // Charging stations
  if (wh && wh.charging) {
    wh.charging.forEach(c => {
      const [px, py] = worldToCanvas(c.x, c.y);
      const sz = cellSz() * 1.4;
      ctx.fillStyle = "#00ff8820";
      ctx.strokeStyle = "#00ff88";
      ctx.lineWidth = 1;
      ctx.beginPath(); ctx.roundRect(px-sz/2, py-sz/2, sz, sz, 4); ctx.fill(); ctx.stroke();
      ctx.fillStyle = "#00ff88";
      ctx.font = "10px Inter"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText("⚡", px, py);
    });
  }

  // Dynamic obstacles
  state.dynamic_obs.forEach(o => {
    const [px, py] = worldToCanvas(o.x, o.y);
    const sz = cellSz();
    ctx.fillStyle = "#ff333540";
    ctx.strokeStyle = "#ff3335";
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.rect(px-sz/2, py-sz/2, sz, sz); ctx.fill(); ctx.stroke();
  });

  // Robot paths
  state.robots.forEach(r => {
    if (!r.path || r.path.length < 2) return;
    const isSelected = selectedRobot === r.robot_id;
    ctx.beginPath();
    r.path.forEach((p, i) => {
      const [px, py] = worldToCanvas(p.x, p.y);
      i === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py);
    });
    ctx.strokeStyle = isSelected ? "#ff6b35" : "#ff6b3580";
    ctx.lineWidth   = isSelected ? 2 : 1.5;
    ctx.setLineDash([4, 4]);
    ctx.stroke();
    ctx.setLineDash([]);

    // Waypoint dots
    r.path.forEach((p, i) => {
      if (i === 0) return;
      const [px, py] = worldToCanvas(p.x, p.y);
      ctx.beginPath();
      ctx.arc(px, py, 2, 0, Math.PI*2);
      ctx.fillStyle = "#ff6b35";
      ctx.fill();
    });
  });

  // Robots
  state.robots.forEach(r => {
    const [px, py] = worldToCanvas(r.x, r.y);
    const isSelected = selectedRobot === r.robot_id;
    const sz  = isSelected ? 14 : 11;
    const col = r.state === "MOVING" || r.state === "WORKING" ? "#00ff88" :
                r.state === "CHARGING" ? "#ffd700" :
                r.state === "EMERGENCY" ? "#ff3355" : "#00d4ff";

    // Heading indicator
    if (r.heading !== undefined) {
      const hx = px + Math.sin(r.heading) * 18;
      const hy = py - Math.cos(r.heading) * 18;
      ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(hx, hy);
      ctx.strokeStyle = col + "99"; ctx.lineWidth = 1.5; ctx.stroke();
    }

    // Glow
    if (isSelected) {
      const g = ctx.createRadialGradient(px, py, 0, px, py, sz*2);
      g.addColorStop(0, col+"55"); g.addColorStop(1, "transparent");
      ctx.beginPath(); ctx.arc(px, py, sz*2, 0, Math.PI*2);
      ctx.fillStyle = g; ctx.fill();
    }

    // Robot circle
    ctx.beginPath(); ctx.arc(px, py, sz, 0, Math.PI*2);
    ctx.fillStyle = col; ctx.fill();
    ctx.strokeStyle = "#0d1117"; ctx.lineWidth = 2; ctx.stroke();

    // Robot label
    ctx.fillStyle = "#0d1117";
    ctx.font = `bold ${isSelected?9:8}px Inter`;
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText(r.robot_id, px, py);

    // Battery arc
    const batAngle = (r.battery / 100) * Math.PI * 2;
    const batColor = r.battery > 50 ? "#00ff88" : r.battery > 20 ? "#ffd700" : "#ff3355";
    ctx.beginPath();
    ctx.arc(px, py, sz+3, -Math.PI/2, -Math.PI/2 + batAngle);
    ctx.strokeStyle = batColor; ctx.lineWidth = 2; ctx.stroke();

    // Stuck indicator
    if (r.stuck) {
      ctx.fillStyle = "#ff3355";
      ctx.font = "14px Inter"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText("!", px, py - sz - 8);
    }
  });

  // Pickup marker
  if (pickup) {
    drawMarker(pickup[0], pickup[1], "#ffd700", "P");
  }
  // Drop-off marker
  if (dropoff) {
    drawMarker(dropoff[0], dropoff[1], "#ff4488", "D");
  }

  // Destination marker for selected robot (shows exact target)
  if (selectedRobot) {
    const sr = state.robots.find(r => r.robot_id === selectedRobot);
    if (sr && sr.state === "MOVING") {
      // Draw a pulsing target cross at the robot's final goal
      // We show the last waypoint in path as the destination
      if (sr.path && sr.path.length > 0) {
        const last = sr.path[sr.path.length - 1];
        const [px, py] = worldToCanvas(last.x, last.y);
        const t = (Date.now() % 1200) / 1200;
        const pulse = 8 + Math.sin(t * Math.PI * 2) * 3;
        ctx.beginPath();
        ctx.moveTo(px - pulse, py); ctx.lineTo(px + pulse, py);
        ctx.moveTo(px, py - pulse); ctx.lineTo(px, py + pulse);
        ctx.strokeStyle = "#ff6b35"; ctx.lineWidth = 2; ctx.stroke();
        ctx.beginPath(); ctx.arc(px, py, pulse * 0.6, 0, Math.PI * 2);
        ctx.strokeStyle = "#ff6b3580"; ctx.lineWidth = 1; ctx.stroke();
      }
    }
  }
}

function drawMarker(wx, wy, color, label) {
  const [px, py] = worldToCanvas(wx, wy);
  ctx.beginPath(); ctx.arc(px, py, 10, 0, Math.PI*2);
  ctx.fillStyle = color + "33"; ctx.fill();
  ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.stroke();
  ctx.fillStyle = color;
  ctx.font = "bold 10px Inter"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
  ctx.fillText(label, px, py);
}

function cellSz() {
  const W = canvas.width;
  return Math.max(4, W / (mapView.maxX - mapView.minX) * 0.85);
}

// ── MAP CLICK ─────────────────────────────────────────────────────────────────
canvas.addEventListener("click", async (e) => {
  const rect = canvas.getBoundingClientRect();
  const cx   = e.clientX - rect.left;
  const cy   = e.clientY - rect.top;
  const [wx, wy] = canvasToWorld(cx, cy);

  // ── DIRECT MOVE: if a robot is selected, send it straight to the clicked spot
  if (selectedRobot) {
    try {
      const res = await fetch(
        `${API}/robot/${selectedRobot}/move?x=${wx.toFixed(3)}&y=${wy.toFixed(3)}&label=Direct+Move`,
        { method: "POST" }
      );
      const data = await res.json();
      if (data.success) {
        updateHint(`🤖 ${selectedRobot} moving to (${wx.toFixed(2)}, ${wy.toFixed(2)})`);
      } else {
        updateHint(`❌ ${data.message || "Move failed"}`);
      }
    } catch (err) {
      updateHint(`❌ Connection error: ${err.message}`);
    }
    drawMap();
    return;
  }

  // ── MISSION MODE: no robot selected — set pickup / dropoff as before
  if (mapMode === "pickup") {
    pickup = [wx, wy];
    updateHint("Drop-off mode — click to place Drop-off");
    document.getElementById("btnPickup").classList.remove("active");
    document.getElementById("btnDrop").classList.add("active");
    mapMode = "drop";
  } else if (mapMode === "drop") {
    dropoff = [wx, wy];
    updateHint("Pickup and Drop-off set — click 🚀 Send Mission");
    document.getElementById("btnDrop").classList.remove("active");
    document.getElementById("btnSend").disabled = false;
    mapMode = "pickup";
  }
  drawMap();
});

function updateHint(msg) {
  document.getElementById("mapHint").textContent = msg;
}

// ── MAP BUTTONS ───────────────────────────────────────────────────────────────
document.getElementById("btnPickup").addEventListener("click", () => {
  mapMode = "pickup";
  document.getElementById("btnPickup").classList.add("active");
  document.getElementById("btnDrop").classList.remove("active");
  updateHint("Click map to place Pickup point");
});

document.getElementById("btnDrop").addEventListener("click", () => {
  mapMode = "drop";
  document.getElementById("btnDrop").classList.add("active");
  document.getElementById("btnPickup").classList.remove("active");
  updateHint("Click map to place Drop-off point");
});

document.getElementById("btnSend").addEventListener("click", async () => {
  if (!pickup || !dropoff) { alert("Set both Pickup and Drop-off first."); return; }
  const res = await fetch(`${API}/missions`, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({
      pickup_x: pickup[0],  pickup_y: pickup[1],
      drop_x:   dropoff[0], drop_y:   dropoff[1],
      priority: "MEDIUM",
    }),
  });
  const data = await res.json();
  if (data.success) {
    updateHint(`✅ Mission assigned to ${data.robot}`);
    pickup = null; dropoff = null;
    document.getElementById("btnSend").disabled = true;
    document.getElementById("btnPickup").classList.add("active");
  } else {
    updateHint(`❌ ${data.message}`);
  }
  drawMap();
});

document.getElementById("btnStopAll").addEventListener("click", async () => {
  await fetch(`${API}/stop_all`, { method: "POST" });
  updateHint("⛔ Emergency stop sent to all robots");
});

// ── QUICK ACTIONS ─────────────────────────────────────────────────────────────
document.getElementById("robotSelect").addEventListener("change", (e) => {
  selectedRobot = e.target.value || null;
  renderFleet();
  if (selectedRobot) {
    updateHint(`🤖 ${selectedRobot} selected — click anywhere on the map to move it there`);
  } else {
    updateHint("No robot selected — click a robot card, or use mission mode below");
  }
});

async function cmdRobot(action) {
  const rid = document.getElementById("robotSelect").value;
  if (!rid) { alert("Select a robot first."); return; }
  await fetch(`${API}/robot/${rid}/${action}`, { method: "POST" });
}

// ── Tooltip on hover ──────────────────────────────────────────────────────────
canvas.addEventListener("mousemove", (e) => {
  const rect = canvas.getBoundingClientRect();
  const cx   = e.clientX - rect.left;
  const cy   = e.clientY - rect.top;
  const [wx, wy] = canvasToWorld(cx, cy);

  for (const r of state.robots) {
    const [rx, ry] = worldToCanvas(r.x, r.y);
    const d = Math.hypot(cx - rx, cy - ry);
    if (d < 16) {
      canvas.title = `${r.robot_id} | ${r.state} | Battery: ${Math.round(r.battery)}% | ${r.task||""}`;
      return;
    }
  }
  canvas.title = `(${wx.toFixed(2)}, ${wy.toFixed(2)})`;
});

// ── Init ─────────────────────────────────────────────────────────────────────
connectWS();
