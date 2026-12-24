(() => {
  "use strict";

  const reducedMotionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
  let reducedMotion = reducedMotionQuery.matches;
  reducedMotionQuery.addEventListener("change", (ev) => {
    reducedMotion = ev.matches;
    needsStaticRedraw = true;
    renderFrame(performance.now());
  });

  // Activity colors (quiet basalt & sand palette)
  const DOING_COLORS = {
    work: "#d8be90",
    travel: "#f3ede0",
    leisure: "#c98f61",
    train: "#8da693",
    sick: "#bf644d",
    sleep: "#5a5751",
    away: "rgba(210,182,136,0.35)",
  };

  const RING_ORDER = [
    "outer-rings",
    "middle-rings",
    "inner-rings",
    "company-decks",
    "docks",
    "occator",
  ];

  const RING_LABELS = {
    "outer-rings": "OUTER RINGS",
    "middle-rings": "MIDDLE RINGS",
    "inner-rings": "INNER RINGS",
    "company-decks": "COMPANY DECKS",
    docks: "DOCKS",
    occator: "OCCATOR",
  };

  // Normalized radii (fraction of min viewport dimension * 0.42)
  const RING_RADII = {
    "outer-rings": 0.90,
    "middle-rings": 0.67,
    "inner-rings": 0.46,
    "company-decks": 0.30,
    docks: 0.14,
    occator: 1.00, // placed as south spur
  };

  const SPEED_PRESETS = {
    pause: 0,
    realtime: 1 / 60,
    hour: 60,
    day: 1440,
  };

  // DOM refs
  const canvas = document.getElementById("scene");
  const ctx = canvas.getContext("2d", { alpha: false });
  const bgCanvas = document.createElement("canvas");
  const bgCtx = bgCanvas.getContext("2d", { alpha: false });

  const elClock = document.getElementById("clock");
  const elPop = document.getElementById("pop-pill");
  const elSource = document.getElementById("source-badge");
  const elTooltip = document.getElementById("tooltip");
  const elFeedPanel = document.getElementById("feed-panel");
  const elEventList = document.getElementById("event-list");
  const elLedgerPanel = document.getElementById("ledger-panel");
  const elLedgerBody = document.getElementById("ledger-body");
  const elInspector = document.getElementById("inspector");
  const elInspectorKind = document.getElementById("inspector-kind");
  const elInspectorBody = document.getElementById("inspector-body");
  const elInspectorBack = document.getElementById("btn-inspector-back");
  const elBtnFeed = document.getElementById("btn-feed-toggle");
  const elBtnLedger = document.getElementById("btn-ledger-toggle");
  const elBtnLedgerClose = document.getElementById("btn-ledger-close");
  const elBtnInspectorClose = document.getElementById("btn-inspector-close");
  const elBtnJumpMonth = document.getElementById("btn-jump-month");
  const elSrStatus = document.getElementById("sr-status");
  const timeButtons = Array.from(document.querySelectorAll(".time-btn[data-speed]"));

  // State
  let rev = 0;
  let lastEventSeq = 0;
  let simTimeStr = "";
  let simTimeMs = 0;
  let simDisplayMs = 0;
  let lastPollRealMs = performance.now();
  let currentSpeed = 60;
  let lastActiveSpeed = 60;
  let sourceName = "";

  let doingCodes = [];
  let placeIds = [];
  let employerIds = [];
  let places = [];
  let placeById = new Map();
  let placeIndexById = new Map();
  let employers = [];
  let employerById = new Map();
  let ships = [];
  let shipById = new Map();
  let goods = [];
  let totals = {};
  let cost = {};
  let events = [];

  let personIds = [];
  let personNames = [];
  let personCount = 0;
  let pPlace = new Int16Array(0);
  let pTo = new Int16Array(0);
  let pDoing = new Uint8Array(0);
  let pEmp = new Int16Array(0);
  let pArrivesMs = new Float64Array(0);

  // Interpolation coordinates (screen CSS px)
  let pCurrX = new Float32Array(0);
  let pCurrY = new Float32Array(0);
  let pFromX = new Float32Array(0);
  let pFromY = new Float32Array(0);
  let pTargetX = new Float32Array(0);
  let pTargetY = new Float32Array(0);
  let pEaseStart = new Float64Array(0);
  let pJitterX = new Float32Array(0);
  let pJitterY = new Float32Array(0);
  let EASE_MS = 420;

  // Layout geometry
  let width = 1280;
  let height = 720;
  let dpr = 1;
  let cx = 640;
  let cy = 360;
  let baseR = 260;
  let placePos = []; // [{x, y, radius}]
  let shipPos = [];  // [{x, y, angle}]
  let needsStaticRedraw = true;
  let needsSnapPositions = true;

  // Interaction
  let selection = null; // {kind: "place"|"employer"|"ship"|"person", id: string}
  let selectionHistory = [];
  let hovered = null;
  let focusIndex = -1; // keyboard cycling over places + ships
  let placeFilterText = "";
  let cachedPersonDetail = null;
  let cachedPersonId = null;

  // Perf & network metrics
  const stats = {
    fps: 0,
    frameCount: 0,
    peopleCount: 0,
    snapshotBytes: 0,
    lastDeltaBytes: 0,
    totalDeltaBytes: 0,
    deltaCount: 0,
    deltaBytesPerSec: 0,
    rev: 0,
    source: "",
  };
  const byteWindow = []; // [{t, b}]
  let fpsAccumFrames = 0;
  let fpsLastCheck = performance.now();
  let ledgerLastRender = 0;
  let pollTimer = null;
  let pollInFlight = false;

  window.__watchStats = stats;

  // Utility helpers
  function hashInt(n) {
    let x = (n + 0x9e3779b9) | 0;
    x = Math.imul(x ^ (x >>> 16), 0x85ebca6b);
    x = Math.imul(x ^ (x >>> 13), 0xc2b2ae35);
    return (x ^ (x >>> 16)) >>> 0;
  }

  function formatIsoShort(iso) {
    if (!iso) return "—";
    // "2260-08-14T06:50:00Z" -> "2260-08-14  06:50"
    const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(iso);
    return m ? `${m[1]}  ${m[2]}` : iso;
  }

  function formatTimeOnly(iso) {
    if (!iso) return "";
    const m = /T(\d{2}:\d{2})/.exec(iso);
    return m ? m[1] : iso.slice(0, 10);
  }

  function formatDateShort(ms) {
    if (!Number.isFinite(ms)) return "—";
    const d = new Date(ms);
    const y = d.getUTCFullYear();
    const mo = String(d.getUTCMonth() + 1).padStart(2, "0");
    const da = String(d.getUTCDate()).padStart(2, "0");
    const hh = String(d.getUTCHours()).padStart(2, "0");
    const mm = String(d.getUTCMinutes()).padStart(2, "0");
    return `${y}-${mo}-${da}  ${hh}:${mm}`;
  }

  function formatNum(n) {
    if (n === null || n === undefined || Number.isNaN(Number(n))) return "—";
    return Math.round(Number(n)).toLocaleString("en-US");
  }

  function formatBytes(b) {
    if (b < 1024) return `${b} B`;
    if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} KB`;
    return `${(b / (1024 * 1024)).toFixed(2)} MB`;
  }

  function escapeHtml(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  // Deterministic geometric layout of Ceres places by ring
  function computeLayout() {
    const rect = canvas.getBoundingClientRect();
    width = Math.max(320, Math.round(rect.width || window.innerWidth));
    height = Math.max(320, Math.round(rect.height || window.innerHeight));
    dpr = Math.min(2, window.devicePixelRatio || 1);

    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    bgCanvas.width = canvas.width;
    bgCanvas.height = canvas.height;

    const isNarrow = width <= 720;
    const inspectorOpen = !elInspector.hidden && !isNarrow;
    const usableW = inspectorOpen ? width - 220 : width;
    cx = usableW * 0.5;
    cy = isNarrow ? height * 0.44 : height * 0.49;
    const vMargin = isNarrow ? 150 : 128;
    baseR = Math.max(115, Math.min(usableW * 0.42, (height - vMargin) * 0.48));

    // Group places by ring
    const byRing = new Map();
    for (const r of RING_ORDER) byRing.set(r, []);
    for (let i = 0; i < places.length; i++) {
      const p = places[i];
      const key = byRing.has(p.ring) ? p.ring : "docks";
      byRing.get(key).push(i);
    }

    placePos = new Array(places.length);
    const placePlace = (idx, angle, rad) => {
      placePos[idx] = {
        x: cx + Math.cos(angle) * rad,
        y: cy + Math.sin(angle) * rad,
        r: Math.max(18, baseR * 0.085),
        angle,
        ringR: rad,
      };
    };

    // Outer rings: upper/side majestic arc
    const outerList = byRing.get("outer-rings");
    outerList.forEach((idx, k) => {
      const a = outerList.length === 1 ? -Math.PI * 0.5 : -Math.PI * 0.8 + (k / Math.max(1, outerList.length - 1)) * Math.PI * 0.6;
      placePlace(idx, a, baseR * RING_RADII["outer-rings"]);
    });

    // Middle rings: balanced ring around the station
    const midList = byRing.get("middle-rings");
    midList.forEach((idx, k) => {
      const a = midList.length === 1 ? -Math.PI * 0.25 : -Math.PI * 0.72 + (k / midList.length) * Math.PI * 2;
      placePlace(idx, a, baseR * RING_RADII["middle-rings"]);
    });

    // Inner rings: inner balanced ring
    const innerList = byRing.get("inner-rings");
    innerList.forEach((idx, k) => {
      const a = innerList.length === 1 ? Math.PI * 0.75 : Math.PI * 0.22 + (k / innerList.length) * Math.PI * 2;
      placePlace(idx, a, baseR * RING_RADII["inner-rings"]);
    });

    // Old Company Decks: lower-left & lower-right on company ring
    const compList = byRing.get("company-decks");
    compList.forEach((idx, k) => {
      const span = Math.PI * 0.58;
      const a = compList.length === 1 ? Math.PI * 0.5 : Math.PI * 0.5 - span * 0.5 + (k / Math.max(1, compList.length - 1)) * span;
      placePlace(idx, a, baseR * RING_RADII["company-decks"]);
    });

    // Docks: central hub + radial spokes for berths/services
    const dockList = byRing.get("docks");
    const hub = dockList.find((i) => places[i].id === "docks-concourse" || places[i].kind === "hub");
    const dockOthers = dockList.filter((i) => i !== hub);
    if (hub !== undefined) {
      placePos[hub] = { x: cx, y: cy, r: Math.max(20, baseR * 0.095), angle: 0, ringR: 0 };
    }
    dockOthers.forEach((idx, k) => {
      const p = places[idx];
      let a = -Math.PI * 0.5 + (k / Math.max(1, dockOthers.length)) * Math.PI * 2;
      let rad = baseR * 0.21;
      if (p.kind === "berth") {
        // Put berths near the upper docking arc so ships visually approach them
        rad = baseR * 0.34;
        a = p.id === "berth-14" ? -Math.PI * 0.14 : -Math.PI * 0.36;
      } else if (p.id === "wanjiru-counter") {
        a = Math.PI * 0.85;
        rad = baseR * 0.17;
      } else if (p.id === "repair-yard") {
        a = Math.PI * 0.06;
        rad = baseR * 0.21;
      } else if (p.id === "hiring-hall") {
        a = Math.PI * 0.5;
        rad = baseR * 0.16;
      } else if (p.id === "port-office") {
        a = -Math.PI * 0.62;
        rad = baseR * 0.18;
      } else if (p.id === "claims-exchange") {
        a = Math.PI * 0.28;
        rad = baseR * 0.19;
      }
      placePlace(idx, a, rad);
    });

    // Occator tram gate: distinct south industrial spur
    const occList = byRing.get("occator");
    occList.forEach((idx, k) => {
      const spread = (k - (occList.length - 1) * 0.5) * 0.28;
      placePlace(idx, Math.PI * 0.5 + spread, baseR * 0.86);
    });

    needsStaticRedraw = true;
    needsSnapPositions = true;
  }

  function renderStaticBackground() {
    const g = bgCtx;
    g.save();
    g.scale(dpr, dpr);

    // Matte basalt radial wash
    const grad = g.createRadialGradient(cx, cy, baseR * 0.08, cx, cy, Math.max(width, height) * 0.78);
    grad.addColorStop(0, "#1c1914");
    grad.addColorStop(0.45, "#13110e");
    grad.addColorStop(1, "#0b0a08");
    g.fillStyle = grad;
    g.fillRect(0, 0, width, height);

    // Subtle concentric ring tracks
    const rings = [
      { key: "outer-rings", r: RING_RADII["outer-rings"], alpha: 0.19, dash: [] },
      { key: "middle-rings", r: RING_RADII["middle-rings"], alpha: 0.15, dash: [] },
      { key: "inner-rings", r: RING_RADII["inner-rings"], alpha: 0.14, dash: [] },
      { key: "company-decks", r: RING_RADII["company-decks"], alpha: 0.11, dash: [3, 5] },
    ];
    for (const rg of rings) {
      g.beginPath();
      g.setLineDash(rg.dash);
      g.arc(cx, cy, baseR * rg.r, 0, Math.PI * 2);
      g.strokeStyle = `rgba(214, 194, 158, ${rg.alpha})`;
      g.lineWidth = 1;
      g.stroke();
    }

    // Outer orbital approach ring for ships
    g.beginPath();
    g.setLineDash([2, 8]);
    g.arc(cx, cy, baseR * 1.12, 0, Math.PI * 2);
    g.strokeStyle = "rgba(214, 194, 158, 0.09)";
    g.lineWidth = 1;
    g.stroke();
    g.setLineDash([]);

    // Quiet radial spokes connecting Docks hub outward
    const hubIdx = places.findIndex((p) => p.id === "docks-concourse" || p.kind === "hub");
    if (hubIdx >= 0 && placePos[hubIdx]) {
      const h = placePos[hubIdx];
      g.strokeStyle = "rgba(214, 194, 158, 0.075)";
      g.lineWidth = 1;
      for (let i = 0; i < places.length; i++) {
        if (i === hubIdx || !placePos[i]) continue;
        const p = placePos[i];
        g.beginPath();
        g.moveTo(h.x, h.y);
        g.lineTo(p.x, p.y);
        g.stroke();
      }
    }

    // Faint compass tick marks on outer ring
    g.strokeStyle = "rgba(214, 194, 158, 0.16)";
    g.lineWidth = 1;
    for (let i = 0; i < 24; i++) {
      const a = (i / 24) * Math.PI * 2;
      const inner = baseR * (i % 6 === 0 ? 0.875 : 0.89);
      const outer = baseR * (i % 6 === 0 ? 0.925 : 0.91);
      g.beginPath();
      g.moveTo(cx + Math.cos(a) * inner, cy + Math.sin(a) * inner);
      g.lineTo(cx + Math.cos(a) * outer, cy + Math.sin(a) * outer);
      g.stroke();
    }

    // Subtle ring names placed quietly on the upper-left axis
    if (baseR >= 145) {
      g.font = '500 9.5px -apple-system, BlinkMacSystemFont, "SF Pro Text", system-ui, sans-serif';
      g.fillStyle = "rgba(214, 194, 158, 0.24)";
      g.textAlign = "center";
      g.textBaseline = "bottom";
      for (const rk of ["outer-rings", "middle-rings", "inner-rings"]) {
        const label = RING_LABELS[rk];
        const a = -Math.PI * 0.5;
        const rr = baseR * RING_RADII[rk];
        const yOff = rk === "outer-rings" ? 13 : -4;
        g.fillText(label, cx + Math.cos(a) * rr, cy + Math.sin(a) * rr + yOff);
      }
    }

    g.restore();
    needsStaticRedraw = false;
  }

  // Compute target screen position for person i
  function computePersonTarget(i, nowMs, simMs) {
    const pIdx = pPlace[i];
    if (pIdx < 0 || !placePos[pIdx]) {
      return { x: cx, y: cy };
    }
    const doing = doingCodes[pDoing[i]] || "sleep";
    if (doing === "away") {
      return { x: -100, y: -100 };
    }
    const src = placePos[pIdx];
    const toIdx = pTo[i];
    if (toIdx >= 0 && placePos[toIdx]) {
      const dst = placePos[toIdx];
      // Estimate travel fraction from arrives timestamp, assuming ~22 min trip.
      const arr = pArrivesMs[i];
      let t = 0.5;
      if (Number.isFinite(arr) && arr > 0) {
        const remMin = (arr - simMs) / 60000;
        t = Math.max(0.05, Math.min(0.95, 1 - remMin / 22));
      }
      // Subtle curved offset so bidirectional traffic separates cleanly
      const mx = (src.x + dst.x) * 0.5;
      const my = (src.y + dst.y) * 0.5;
      const dx = dst.x - src.x;
      const dy = dst.y - src.y;
      const dist = Math.hypot(dx, dy) || 1;
      const bend = ((i % 2 === 0 ? 1 : -1) * Math.min(18, dist * 0.09));
      const cpx = mx - (dy / dist) * bend;
      const cpy = my + (dx / dist) * bend;
      const inv = 1 - t;
      return {
        x: inv * inv * src.x + 2 * inv * t * cpx + t * t * dst.x + pJitterX[i] * 0.28,
        y: inv * inv * src.y + 2 * inv * t * cpy + t * t * dst.y + pJitterY[i] * 0.28,
      };
    }
    const spread = Math.min(1.0, Math.sqrt(Math.max(1, places[pIdx].people || 1) / 35));
    return {
      x: src.x + pJitterX[i] * (0.45 + 0.65 * spread),
      y: src.y + pJitterY[i] * (0.45 + 0.65 * spread),
    };
  }

  function ensurePersonArrays(n) {
    if (n === pPlace.length) return;
    pPlace = new Int16Array(n);
    pTo = new Int16Array(n);
    pDoing = new Uint8Array(n);
    pEmp = new Int16Array(n);
    pArrivesMs = new Float64Array(n);
    pCurrX = new Float32Array(n);
    pCurrY = new Float32Array(n);
    pFromX = new Float32Array(n);
    pFromY = new Float32Array(n);
    pTargetX = new Float32Array(n);
    pTargetY = new Float32Array(n);
    pEaseStart = new Float64Array(n);
    pJitterX = new Float32Array(n);
    pJitterY = new Float32Array(n);

    // Deterministic spiral-gaussian jitter per person index
    for (let i = 0; i < n; i++) {
      const h1 = hashInt(i * 2 + 1) / 0xffffffff;
      const h2 = hashInt(i * 2 + 2) / 0xffffffff;
      const angle = h1 * Math.PI * 2;
      const radius = Math.sqrt(h2) * (n > 2000 ? 28 : 22);
      pJitterX[i] = Math.cos(angle) * radius;
      pJitterY[i] = Math.sin(angle) * radius;
    }
  }

  function snapAllTargets(nowMs, hardSnap) {
    for (let i = 0; i < personCount; i++) {
      const tgt = computePersonTarget(i, nowMs, simDisplayMs);
      if (hardSnap || reducedMotion) {
        pCurrX[i] = pFromX[i] = pTargetX[i] = tgt.x;
        pCurrY[i] = pFromY[i] = pTargetY[i] = tgt.y;
        pEaseStart[i] = nowMs - EASE_MS;
      } else {
        pFromX[i] = pCurrX[i];
        pFromY[i] = pCurrY[i];
        pTargetX[i] = tgt.x;
        pTargetY[i] = tgt.y;
        pEaseStart[i] = nowMs;
      }
    }
    needsSnapPositions = false;
  }

  function applySnapshot(data, rawBytes) {
    rev = data.rev;
    stats.rev = rev;
    stats.snapshotBytes = rawBytes;
    sourceName = data.source || "";
    stats.source = sourceName;
    if (sourceName === "fake") {
      elSource.hidden = false;
      elSource.textContent = "stand-in";
    } else {
      elSource.hidden = true;
    }

    if (typeof data.speed === "number") {
      setActiveSpeedUI(data.speed);
    }

    simTimeStr = data.time || "";
    simTimeMs = Date.parse(simTimeStr) || 0;
    simDisplayMs = simTimeMs;
    lastPollRealMs = performance.now();

    doingCodes = data.doing_codes || [];
    placeIds = data.place_ids || [];
    employerIds = data.employer_ids || [];
    places = data.places || [];
    placeById = new Map();
    placeIndexById = new Map();
    places.forEach((p, idx) => {
      placeById.set(p.id, p);
      placeIndexById.set(p.id, idx);
    });

    employers = data.employers || [];
    employerById = new Map(employers.map((e) => [e.id, e]));

    ships = data.ships || [];
    shipById = new Map(ships.map((s) => [s.id, s]));

    goods = data.goods || [];
    totals = data.totals || {};
    cost = data.cost || {};

    personIds = data.person_ids || [];
    personNames = data.person_names || [];
    personCount = personIds.length;
    stats.peopleCount = personCount;
    ensurePersonArrays(personCount);

    const pstate = data.people_state || [];
    for (let i = 0; i < personCount; i++) {
      const row = pstate[i];
      pPlace[i] = row[0];
      pTo[i] = row[1];
      pArrivesMs[i] = row[2] ? (Date.parse(row[2]) || 0) : 0;
      pDoing[i] = row[3];
      pEmp[i] = row[4];
    }

    events = (data.events || []).slice().reverse();
    lastEventSeq = data.last_event_seq || 0;

    computeLayout();
    snapAllTargets(performance.now(), true);
    updateHeader();
    renderEvents();
    if (!elLedgerPanel.hidden) renderLedger(true);
    if (selection) refreshInspector();
  }

  function applyDelta(data, rawBytes) {
    const now = performance.now();
    stats.lastDeltaBytes = rawBytes;
    stats.totalDeltaBytes += rawBytes;
    stats.deltaCount += 1;
    byteWindow.push({ t: now, b: rawBytes });
    while (byteWindow.length && now - byteWindow[0].t > 5000) byteWindow.shift();
    const sumB = byteWindow.reduce((acc, item) => acc + item.b, 0);
    const span = byteWindow.length > 1 ? Math.max(1, (now - byteWindow[0].t) / 1000) : 1;
    stats.deltaBytesPerSec = Math.round(sumB / span);

    if (data.reset) {
      applySnapshot(data, rawBytes);
      return;
    }

    rev = data.rev;
    stats.rev = rev;
    if (typeof data.speed === "number") {
      setActiveSpeedUI(data.speed);
    }

    if (data.time && data.time !== simTimeStr) {
      simTimeStr = data.time;
      simTimeMs = Date.parse(simTimeStr) || simTimeMs;
      simDisplayMs = simTimeMs;
      lastPollRealMs = now;
    }

    let eventsChanged = false;
    if (data.events && data.events.length) {
      for (const ev of data.events) {
        if (ev.seq > lastEventSeq) {
          events.unshift(ev);
          lastEventSeq = ev.seq;
          eventsChanged = true;
        }
      }
      if (events.length > 60) events.length = 60;
    }
    if (typeof data.last_event_seq === "number" && data.last_event_seq > lastEventSeq) {
      lastEventSeq = data.last_event_seq;
    }

    if (data.unchanged) {
      if (eventsChanged) renderEvents();
      return;
    }

    if (data.places_delta) {
      for (const [idx, count, open] of data.places_delta) {
        if (places[idx]) {
          places[idx].people = count;
          places[idx].open = open;
        }
      }
    }

    if (data.employers_delta) {
      for (const emp of data.employers_delta) {
        const idx = employers.findIndex((e) => e.id === emp.id);
        if (idx >= 0) employers[idx] = emp;
        else employers.push(emp);
        employerById.set(emp.id, emp);
      }
    }

    if (data.ships_delta) {
      for (const sh of data.ships_delta) {
        const idx = ships.findIndex((s) => s.id === sh.id);
        if (idx >= 0) ships[idx] = sh;
        else ships.push(sh);
        shipById.set(sh.id, sh);
      }
    }

    if (data.goods_delta) {
      for (const g of data.goods_delta) {
        const idx = goods.findIndex((x) => x.id === g.id);
        if (idx >= 0) goods[idx] = g;
        else goods.push(g);
      }
    }

    if (data.totals) totals = data.totals;
    if (data.cost) cost = data.cost;

    if (data.people_delta) {
      for (const [idx, plIdx, toIdx, arr, dIdx, empIdx] of data.people_delta) {
        if (idx < 0 || idx >= personCount) continue;
        pPlace[idx] = plIdx;
        pTo[idx] = toIdx;
        pArrivesMs[idx] = arr ? (Date.parse(arr) || 0) : 0;
        pDoing[idx] = dIdx;
        pEmp[idx] = empIdx;
        const tgt = computePersonTarget(idx, now, simDisplayMs);
        if (reducedMotion) {
          pCurrX[idx] = pFromX[idx] = pTargetX[idx] = tgt.x;
          pCurrY[idx] = pFromY[idx] = pTargetY[idx] = tgt.y;
          pEaseStart[idx] = now - EASE_MS;
        } else {
          pFromX[idx] = pCurrX[idx];
          pFromY[idx] = pCurrY[idx];
          pTargetX[idx] = tgt.x;
          pTargetY[idx] = tgt.y;
          pEaseStart[idx] = now;
        }
      }
    }

    updateHeader();
    if (eventsChanged) renderEvents();
    if (!elLedgerPanel.hidden) renderLedger(false);
    if (selection && selection.kind !== "person") refreshInspector();
    else if (selection && selection.kind === "person" && cachedPersonDetail) {
      // Refresh person detail quietly when time advances significantly
      fetchPersonDetail(selection.id);
    }
  }

  function updateHeader() {
    elClock.textContent = formatIsoShort(simTimeStr);
    elClock.setAttribute("datetime", simTimeStr);
    const pop = totals.population ?? personCount;
    elPop.textContent = `${formatNum(pop)} residents`;
  }

  function setActiveSpeedUI(speed) {
    currentSpeed = speed;
    if (speed > 0) lastActiveSpeed = speed;
    let activeKey = null;
    if (speed === 0) activeKey = "pause";
    else if (Math.abs(speed - 1 / 60) < 0.01) activeKey = "realtime";
    else if (Math.abs(speed - 60) < 1) activeKey = "hour";
    else if (Math.abs(speed - 1440) < 10) activeKey = "day";

    for (const btn of timeButtons) {
      const k = btn.dataset.speed;
      btn.classList.toggle("is-active", (k === "0" && activeKey === "pause") || k === activeKey);
    }
  }

  // Event feed rendering
  function renderEvents() {
    const limit = width <= 720 ? 3 : 5;
    const slice = events.slice(0, limit);
    elEventList.innerHTML = slice.map((ev) => {
      const place = ev.place ? escapeHtml(ev.place) : "";
      const person = ev.people && ev.people.length ? escapeHtml(ev.people[0]) : "";
      const emp = ev.employers && ev.employers.length ? escapeHtml(ev.employers[0]) : "";
      return `<li><button type="button" class="event-item" data-place="${place}" data-person="${person}" data-employer="${emp}"><span class="event-time">${escapeHtml(formatTimeOnly(ev.time))}</span><span class="event-text">${escapeHtml(ev.text)}</span></button></li>`;
    }).join("");
  }

  elEventList.addEventListener("click", (ev) => {
    const btn = ev.target.closest(".event-item");
    if (!btn) return;
    if (btn.dataset.person && personIds.includes(btn.dataset.person)) {
      selectEntity("person", btn.dataset.person, true);
    } else if (btn.dataset.employer && employerById.has(btn.dataset.employer)) {
      selectEntity("employer", btn.dataset.employer, true);
    } else if (btn.dataset.place && placeById.has(btn.dataset.place)) {
      selectEntity("place", btn.dataset.place, true);
    }
  });

  // Ledger panel (single hideable panel for money, prices, employment, cost)
  function renderLedger(force) {
    const now = performance.now();
    if (!force && now - ledgerLastRender < 350) return;
    ledgerLastRender = now;

    const employed = totals.employed ?? 0;
    const pop = totals.population ?? personCount;
    const pctEmp = pop > 0 ? Math.round((employed / pop) * 100) : 0;
    const air = totals.air_health ?? 1;
    const airPct = Math.round(air * 100);
    const airCls = air < 0.7 ? "warn" : air > 0.88 ? "good" : "";
    const top10 = totals.top_tenth_share !== undefined ? `${Math.round(totals.top_tenth_share * 100)}%` : "—";

    const goodsRows = goods.map((g) => `
      <div class="goods-row">
        <span class="goods-name">${escapeHtml(g.name)}</span>
        <span class="goods-price">${formatNum(g.price)} sc</span>
        <span class="goods-stock">${formatNum(g.stock)} ${escapeHtml(g.unit)}</span>
      </div>
    `).join("");

    const simDays = ((cost.sim_minutes || 0) / 1440).toFixed(1);
    const cpuSec = cost.cpu_seconds !== undefined ? `${Number(cost.cpu_seconds).toFixed(2)} s` : "—";

    elLedgerBody.innerHTML = `
      <section class="section">
        <h3 class="section-label">Money (whole scrip)</h3>
        <div class="kv-grid">
          <span class="kv-key">On station</span><span class="kv-val">${formatNum(totals.money_on_station)}</span>
          <span class="kv-key">Entered (exports)</span><span class="kv-val">${formatNum(totals.money_in)}</span>
          <span class="kv-key">Left (imports)</span><span class="kv-val">${formatNum(totals.money_out)}</span>
          <span class="kv-key">Median savings</span><span class="kv-val">${formatNum(totals.median_savings)}</span>
          <span class="kv-key">Top 10% share</span><span class="kv-val">${top10}</span>
          <span class="kv-key">Loans / defaults</span><span class="kv-val">${formatNum(totals.loans)} / ${formatNum(totals.defaults)}</span>
        </div>
      </section>
      <section class="section">
        <h3 class="section-label">People &amp; Air</h3>
        <div class="kv-grid">
          <span class="kv-key">Employed</span><span class="kv-val">${formatNum(employed)} (${pctEmp}%)</span>
          <span class="kv-key">Seeking work</span><span class="kv-val">${formatNum(totals.seeking)}</span>
          <span class="kv-key">Air health</span><span class="kv-val ${airCls}">${airPct}%</span>
        </div>
      </section>
      <section class="section">
        <h3 class="section-label">Prices &amp; Stock</h3>
        ${goodsRows || '<p class="empty-note">No goods reported.</p>'}
      </section>
      <section class="section">
        <h3 class="section-label">Running Cost</h3>
        <div class="kv-grid">
          <span class="kv-key">Sim time</span><span class="kv-val">${simDays} d</span>
          <span class="kv-key">CPU time</span><span class="kv-val">${cpuSec}</span>
          <span class="kv-key">Events</span><span class="kv-val">${formatNum(cost.events)}</span>
          <span class="kv-key">State</span><span class="kv-val">${formatBytes(cost.state_bytes || 0)}</span>
          <span class="kv-key">Model calls</span><span class="kv-val">${formatNum(cost.model_calls ?? 0)}</span>
          <span class="kv-key">View / wire</span><span class="kv-val">${stats.fps} fps · ${formatBytes(stats.deltaBytesPerSec)}/s</span>
        </div>
      </section>
    `;
  }

  // Inspector rendering
  function selectEntity(kind, id, pushHistory = true) {
    if (pushHistory && selection && (selection.kind !== kind || selection.id !== id)) {
      selectionHistory.push({ ...selection });
      if (selectionHistory.length > 20) selectionHistory.shift();
    }
    selection = { kind, id };
    placeFilterText = "";
    elInspector.hidden = false;
    document.body.classList.add("has-inspector");
    elInspectorBack.hidden = selectionHistory.length === 0;
    computeLayout();
    snapAllTargets(performance.now(), true);
    refreshInspector();
    if (kind === "person") {
      cachedPersonDetail = null;
      cachedPersonId = id;
      fetchPersonDetail(id);
    }
  }

  function closeInspector() {
    selection = null;
    selectionHistory = [];
    cachedPersonDetail = null;
    cachedPersonId = null;
    elInspector.hidden = true;
    document.body.classList.remove("has-inspector");
    computeLayout();
    snapAllTargets(performance.now(), true);
  }

  async function fetchPersonDetail(personId) {
    try {
      const resp = await fetch(`/api/person?id=${encodeURIComponent(personId)}`);
      if (!resp.ok) return;
      const detail = await resp.json();
      if (selection && selection.kind === "person" && selection.id === personId) {
        cachedPersonDetail = detail;
        cachedPersonId = personId;
        renderPersonInspector(detail);
      }
    } catch (_err) {
      // Quietly keep basic view if offline/transient.
    }
  }

  function refreshInspector() {
    if (!selection) return;
    if (selection.kind === "place") renderPlaceInspector(selection.id);
    else if (selection.kind === "employer") renderEmployerInspector(selection.id);
    else if (selection.kind === "ship") renderShipInspector(selection.id);
    else if (selection.kind === "person") {
      if (cachedPersonDetail && cachedPersonId === selection.id) {
        renderPersonInspector(cachedPersonDetail);
      } else {
        const idx = personIds.indexOf(selection.id);
        elInspectorKind.textContent = "Person";
        elInspectorBody.innerHTML = `<h2 class="inspector-title">${escapeHtml(idx >= 0 ? personNames[idx] : selection.id)}</h2><p class="inspector-sub">Loading…</p>`;
      }
    }
  }

  function renderPlaceInspector(placeId) {
    const pl = placeById.get(placeId);
    if (!pl) return;
    elInspectorKind.textContent = RING_LABELS[pl.ring] || pl.ring || "Place";
    const plIdx = placeIndexById.get(placeId);
    const localEmps = employers.filter((e) => e.place === placeId);
    const localShips = ships.filter((s) => s.place === placeId);
    const herePeople = [];
    for (let i = 0; i < personCount; i++) {
      const doing = doingCodes[pDoing[i]];
      if (pPlace[i] === plIdx && doing !== "away") {
        herePeople.push({ id: personIds[i], name: personNames[i], doing });
      }
    }
    const q = placeFilterText.trim().toLowerCase();
    const filtered = q ? herePeople.filter((p) => p.name.toLowerCase().includes(q) || p.doing.includes(q)) : herePeople;

    elInspectorBody.innerHTML = `
      <h2 class="inspector-title">${escapeHtml(pl.name)}</h2>
      <p class="inspector-sub">${escapeHtml(pl.kind)} · ${pl.open ? "Open" : "Closed"} · ${formatNum(herePeople.length)} here</p>
      ${localEmps.length ? `
        <section class="section">
          <h3 class="section-label">Employers</h3>
          ${localEmps.map((e) => `
            <button type="button" class="link-row" data-select="employer:${escapeHtml(e.id)}">
              <span class="lr-name">${escapeHtml(e.name)}</span>
              <span class="lr-meta">${formatNum(e.staff)} staff · ${formatNum(e.wage)} sc</span>
            </button>
          `).join("")}
        </section>` : ""}
      ${localShips.length ? `
        <section class="section">
          <h3 class="section-label">Ships</h3>
          ${localShips.map((s) => `
            <button type="button" class="link-row" data-select="ship:${escapeHtml(s.id)}">
              <span class="lr-name">${escapeHtml(s.name)}</span>
              <span class="lr-meta">${escapeHtml(s.state)}</span>
            </button>
          `).join("")}
        </section>` : ""}
      <section class="section">
        <h3 class="section-label">People here (${formatNum(filtered.length)})</h3>
        ${herePeople.length > 16 ? `<input type="search" class="filter-input" id="place-people-filter" placeholder="Filter residents…" value="${escapeHtml(placeFilterText)}">` : ""}
        ${filtered.slice(0, 36).map((p) => `
          <button type="button" class="link-row" data-select="person:${escapeHtml(p.id)}">
            <span class="lr-name">${escapeHtml(p.name)}</span>
            <span class="lr-meta">${escapeHtml(p.doing)}</span>
          </button>
        `).join("")}
        ${filtered.length > 36 ? `<p class="empty-note">Showing 36 of ${formatNum(filtered.length)} residents.</p>` : ""}
        ${!filtered.length ? `<p class="empty-note">No one here right now.</p>` : ""}
      </section>
    `;

    const filterEl = document.getElementById("place-people-filter");
    if (filterEl) {
      filterEl.addEventListener("input", (ev) => {
        placeFilterText = ev.target.value;
        const pos = ev.target.selectionStart;
        renderPlaceInspector(placeId);
        const again = document.getElementById("place-people-filter");
        if (again) {
          again.focus();
          again.setSelectionRange(pos, pos);
        }
      });
    }
  }

  function renderEmployerInspector(empId) {
    const emp = employerById.get(empId);
    if (!emp) return;
    elInspectorKind.textContent = "Employer";
    const pl = placeById.get(emp.place);
    const empIdx = employerIds.indexOf(empId);
    const workers = [];
    if (empIdx >= 0) {
      for (let i = 0; i < personCount; i++) {
        if (pEmp[i] === empIdx) {
          workers.push({ id: personIds[i], name: personNames[i], doing: doingCodes[pDoing[i]] || "" });
        }
      }
    }

    elInspectorBody.innerHTML = `
      <h2 class="inspector-title">${escapeHtml(emp.name)}</h2>
      <p class="inspector-sub">Status: ${escapeHtml(emp.status || "open")}</p>
      <section class="section">
        <div class="kv-grid">
          <span class="kv-key">Cash on hand</span><span class="kv-val">${formatNum(emp.cash)} sc</span>
          <span class="kv-key">Wage</span><span class="kv-val">${formatNum(emp.wage)} sc / day</span>
          <span class="kv-key">Staff / openings</span><span class="kv-val">${formatNum(emp.staff)} / ${formatNum(emp.openings)}</span>
        </div>
      </section>
      ${pl ? `
        <section class="section">
          <h3 class="section-label">Location</h3>
          <button type="button" class="link-row" data-select="place:${escapeHtml(pl.id)}">
            <span class="lr-name">${escapeHtml(pl.name)}</span>
            <span class="lr-meta">${escapeHtml(RING_LABELS[pl.ring] || pl.ring)}</span>
          </button>
        </section>` : ""}
      <section class="section">
        <h3 class="section-label">Crew (${formatNum(workers.length)})</h3>
        ${workers.slice(0, 32).map((w) => `
          <button type="button" class="link-row" data-select="person:${escapeHtml(w.id)}">
            <span class="lr-name">${escapeHtml(w.name)}</span>
            <span class="lr-meta">${escapeHtml(w.doing)}</span>
          </button>
        `).join("")}
        ${workers.length > 32 ? `<p class="empty-note">Showing 32 of ${formatNum(workers.length)} workers.</p>` : ""}
      </section>
    `;
  }

  function renderShipInspector(shipId) {
    const sh = shipById.get(shipId);
    if (!sh) return;
    elInspectorKind.textContent = "Vessel";
    const pl = sh.place ? placeById.get(sh.place) : null;
    const crew = (sh.crew || []).map((cid) => {
      const idx = personIds.indexOf(cid);
      return { id: cid, name: idx >= 0 ? personNames[idx] : cid };
    });

    elInspectorBody.innerHTML = `
      <h2 class="inspector-title">${escapeHtml(sh.name)}</h2>
      <p class="inspector-sub">State: ${escapeHtml(sh.state)}</p>
      <section class="section">
        <div class="kv-grid">
          <span class="kv-key">Departs</span><span class="kv-val">${escapeHtml(formatIsoShort(sh.departs))}</span>
          <span class="kv-key">Arrives</span><span class="kv-val">${escapeHtml(formatIsoShort(sh.arrives))}</span>
        </div>
      </section>
      ${pl ? `
        <section class="section">
          <h3 class="section-label">Berth</h3>
          <button type="button" class="link-row" data-select="place:${escapeHtml(pl.id)}">
            <span class="lr-name">${escapeHtml(pl.name)}</span>
            <span class="lr-meta">${escapeHtml(pl.kind)}</span>
          </button>
        </section>` : ""}
      <section class="section">
        <h3 class="section-label">Crew (${formatNum(crew.length)})</h3>
        ${crew.length ? crew.map((c) => `
          <button type="button" class="link-row" data-select="person:${escapeHtml(c.id)}">
            <span class="lr-name">${escapeHtml(c.name)}</span>
            <span class="lr-meta">crew</span>
          </button>
        `).join("") : `<p class="empty-note">No crew listed.</p>`}
      </section>
    `;
  }

  function renderDayStrip(schedule) {
    if (!schedule || typeof schedule.shift_start_hour !== "number") return "";
    const start = schedule.shift_start_hour;
    const len = schedule.shift_hours || 8;
    const segs = [];
    const addSeg = (h0, hLen, color) => {
      const a = ((h0 % 24) + 24) % 24;
      if (a + hLen <= 24) {
        segs.push({ left: (a / 24) * 100, width: (hLen / 24) * 100, color });
      } else {
        const first = 24 - a;
        segs.push({ left: (a / 24) * 100, width: (first / 24) * 100, color });
        segs.push({ left: 0, width: ((hLen - first) / 24) * 100, color });
      }
    };
    addSeg(start, len, DOING_COLORS.work);
    addSeg(start + len + 0.9, 2.5, DOING_COLORS.leisure);
    const nowHour = simDisplayMs ? ((new Date(simDisplayMs).getUTCHours()) + (new Date(simDisplayMs).getUTCMinutes()) / 60) : 0;
    return `
      <div class="day-strip" title="24-hour shift rhythm (sand: work, amber: leisure)">
        ${segs.map((s) => `<span class="day-seg" style="left:${s.left}%;width:${s.width}%;background:${s.color}"></span>`).join("")}
        <span class="day-now" style="left:${(nowHour / 24) * 100}%"></span>
      </div>
      <div class="day-axis"><span>00</span><span>06</span><span>12</span><span>18</span><span>24</span></div>
    `;
  }

  function renderPersonInspector(p) {
    elInspectorKind.textContent = "Resident";
    const pl = placeById.get(p.place);
    const toPl = p.to ? placeById.get(p.to) : null;
    const homePl = p.home ? placeById.get(p.home) : null;
    const emp = p.employer ? employerById.get(p.employer) : null;

    // Accept either recent_choices or reasons from real or fake Station
    const rawReasons = p.recent_choices || p.reasons || [];
    const ties = p.ties || [];
    const skills = p.skills && typeof p.skills === "object"
      ? Object.entries(p.skills).map(([k, v]) => `${k} ${v}`)
      : [];

    elInspectorBody.innerHTML = `
      <h2 class="inspector-title">${escapeHtml(p.name || p.id)}</h2>
      <p class="inspector-sub">${escapeHtml(p.job_title || (emp ? emp.name : "Seeking work"))} · ${escapeHtml(p.doing || "—")}</p>
      ${p.ambition ? `<p class="inspector-sub" style="color:var(--sand);margin-top:-6px">“${escapeHtml(p.ambition)}”</p>` : ""}

      <section class="section">
        <h3 class="section-label">Day</h3>
        ${renderDayStrip(p.schedule)}
        <div class="kv-grid" style="margin-top:8px">
          <span class="kv-key">Now</span>
          <span class="kv-val">${pl ? escapeHtml(pl.name) : escapeHtml(p.place || "—")}</span>
          ${toPl ? `<span class="kv-key">Heading to</span><span class="kv-val">${escapeHtml(toPl.name)} (${escapeHtml(formatTimeOnly(p.arrives))})</span>` : ""}
          ${homePl ? `<span class="kv-key">Home</span><span class="kv-val">${escapeHtml(homePl.name)}</span>` : ""}
          ${p.health !== undefined ? `<span class="kv-key">Health</span><span class="kv-val">${Math.round(Number(p.health) * 100)}%</span>` : ""}
        </div>
        <div style="margin-top:6px">
          ${pl ? `<button type="button" class="link-row" data-select="place:${escapeHtml(pl.id)}"><span class="lr-name">Open ${escapeHtml(pl.name)}</span><span class="lr-meta">place ›</span></button>` : ""}
          ${emp ? `<button type="button" class="link-row" data-select="employer:${escapeHtml(emp.id)}"><span class="lr-name">${escapeHtml(emp.name)}</span><span class="lr-meta">employer ›</span></button>` : ""}
        </div>
      </section>

      <section class="section">
        <h3 class="section-label">Money</h3>
        <div class="kv-grid">
          <span class="kv-key">Savings</span><span class="kv-val">${formatNum(p.savings)} sc</span>
          ${p.wage !== undefined ? `<span class="kv-key">Daily wage</span><span class="kv-val">${formatNum(p.wage)} sc</span>` : ""}
          ${p.rent !== undefined ? `<span class="kv-key">Daily rent</span><span class="kv-val">${formatNum(p.rent)} sc</span>` : ""}
          ${p.loan ? `<span class="kv-key">Loan balance</span><span class="kv-val warn">${formatNum(p.loan)} sc</span>` : ""}
        </div>
      </section>

      ${skills.length ? `
        <section class="section">
          <h3 class="section-label">Skills</h3>
          <div class="chip-list">${skills.map((s) => `<span class="chip">${escapeHtml(s)}</span>`).join("")}</div>
        </section>` : ""}

      ${ties.length ? `
        <section class="section">
          <h3 class="section-label">Ties</h3>
          <div class="chip-list">
            ${ties.map((t) => {
              const tid = typeof t === "string" ? t : t.id;
              const tname = typeof t === "string" ? t : (t.name || t.id);
              return `<button type="button" class="chip" data-select="person:${escapeHtml(tid)}">${escapeHtml(tname)}</button>`;
            }).join("")}
          </div>
        </section>` : ""}

      <section class="section">
        <h3 class="section-label">Recent choices</h3>
        ${rawReasons.length ? `
          <div class="reason-list">
            ${rawReasons.map((r) => {
              const choice = typeof r === "string" ? r : (r.choice || r.action || "Decision");
              const why = typeof r === "string" ? "" : (r.reason || r.why || "");
              const tm = typeof r === "object" && r.time ? formatIsoShort(r.time) : "";
              return `<div class="reason-item">
                <div class="reason-choice">${escapeHtml(choice)}</div>
                ${why ? `<div class="reason-why">${escapeHtml(why)}</div>` : ""}
                ${tm ? `<div class="reason-time">${escapeHtml(tm)}</div>` : ""}
              </div>`;
            }).join("")}
          </div>` : `<p class="empty-note">No recorded choices yet.</p>`}
      </section>
    `;
  }

  elInspectorBody.addEventListener("click", (ev) => {
    const target = ev.target.closest("[data-select]");
    if (!target) return;
    const [kind, ...rest] = target.dataset.select.split(":");
    const id = rest.join(":");
    if (kind && id) selectEntity(kind, id, true);
  });

  // Ship orbital coordinates
  function updateShipPositions(nowMs) {
    shipPos = new Array(ships.length);
    for (let i = 0; i < ships.length; i++) {
      const sh = ships[i];
      const bIdx = sh.place ? placeIndexById.get(sh.place) : -1;
      const berth = bIdx >= 0 && placePos[bIdx] ? placePos[bIdx] : { x: cx, y: cy - baseR * 0.28, angle: -Math.PI * 0.3 };
      const baseAngle = berth.angle !== undefined ? berth.angle : -Math.PI * 0.3;
      const offsetA = ((i % 3) - 1) * 0.14;
      const approachA = baseAngle + offsetA;

      if (sh.state === "docked") {
        const ring = 26 + (i % 2) * 11;
        shipPos[i] = {
          x: berth.x + Math.cos(approachA) * ring,
          y: berth.y + Math.sin(approachA) * ring,
          angle: approachA + Math.PI * 0.5,
          visible: true,
        };
      } else if (sh.state === "outbound") {
        const pulse = reducedMotion ? 0.55 : (0.35 + ((nowMs / 4000 + i * 0.3) % 0.55));
        const rad = baseR * (0.42 + pulse * 0.7);
        shipPos[i] = {
          x: cx + Math.cos(approachA) * rad,
          y: cy + Math.sin(approachA) * rad,
          angle: approachA,
          visible: true,
        };
      } else if (sh.state === "inbound") {
        const pulse = reducedMotion ? 0.5 : (0.85 - ((nowMs / 4000 + i * 0.25) % 0.55));
        const rad = baseR * (0.42 + pulse * 0.7);
        shipPos[i] = {
          x: cx + Math.cos(approachA) * rad,
          y: cy + Math.sin(approachA) * rad,
          angle: approachA + Math.PI,
          visible: true,
        };
      } else {
        // away on outer orbit
        const orbitA = -Math.PI * 0.8 + (i / Math.max(1, ships.length)) * Math.PI * 1.6 + (reducedMotion ? 0 : nowMs * 0.000018);
        shipPos[i] = {
          x: cx + Math.cos(orbitA) * baseR * 1.12,
          y: cy + Math.sin(orbitA) * baseR * 1.12,
          angle: orbitA + Math.PI * 0.5,
          visible: true,
        };
      }
    }
  }

  // Hit-testing for hover & click
  function hitTest(x, y) {
    // Ships first (small triangles)
    for (let i = 0; i < ships.length; i++) {
      const sp = shipPos[i];
      if (!sp || !sp.visible) continue;
      if (Math.hypot(x - sp.x, y - sp.y) <= 13) {
        return { kind: "ship", id: ships[i].id, label: ships[i].name, sub: ships[i].state };
      }
    }
    // Places (when close to node center)
    for (let i = 0; i < places.length; i++) {
      const pp = placePos[i];
      if (!pp) continue;
      if (Math.hypot(x - pp.x, y - pp.y) <= 18) {
        return { kind: "place", id: places[i].id, label: places[i].name, sub: `${formatNum(places[i].people)} here` };
      }
    }
    // Nearest visible person within 9px
    let bestIdx = -1;
    let bestD = 9;
    for (let i = 0; i < personCount; i++) {
      if (doingCodes[pDoing[i]] === "away") continue;
      const d = Math.hypot(x - pCurrX[i], y - pCurrY[i]);
      if (d < bestD) {
        bestD = d;
        bestIdx = i;
      }
    }
    if (bestIdx >= 0) {
      return {
        kind: "person",
        id: personIds[bestIdx],
        label: personNames[bestIdx],
        sub: doingCodes[pDoing[bestIdx]] || "",
      };
    }
    // Wider place fallback radius
    for (let i = 0; i < places.length; i++) {
      const pp = placePos[i];
      if (!pp) continue;
      if (Math.hypot(x - pp.x, y - pp.y) <= 28) {
        return { kind: "place", id: places[i].id, label: places[i].name, sub: `${formatNum(places[i].people)} here` };
      }
    }
    return null;
  }

  // Main render frame
  function renderFrame(nowMs) {
    stats.frameCount += 1;
    fpsAccumFrames += 1;
    if (nowMs - fpsLastCheck >= 1000) {
      stats.fps = Math.round((fpsAccumFrames * 1000) / (nowMs - fpsLastCheck));
      fpsAccumFrames = 0;
      fpsLastCheck = nowMs;
      if (!elLedgerPanel.hidden) renderLedger(false);
    }

    if (needsStaticRedraw) renderStaticBackground();
    if (needsSnapPositions) snapAllTargets(nowMs, true);

    // Smooth displayed sim clock between polls when running
    if (currentSpeed > 0 && simTimeMs > 0) {
      const elapsedSec = Math.max(0, (nowMs - lastPollRealMs) / 1000);
      simDisplayMs = simTimeMs + elapsedSec * currentSpeed * 60000;
      if (currentSpeed < 5 && Math.floor(elapsedSec) !== Math.floor(Math.max(0, elapsedSec - 0.05))) {
        elClock.textContent = formatDateShort(simDisplayMs);
      }
    } else {
      simDisplayMs = simTimeMs;
    }

    // Advance person interpolation positions
    if (!reducedMotion) {
      for (let i = 0; i < personCount; i++) {
        const dt = nowMs - pEaseStart[i];
        if (dt < EASE_MS) {
          const u = Math.max(0, dt / EASE_MS);
          const e = 1 - (1 - u) * (1 - u) * (1 - u);
          pCurrX[i] = pFromX[i] + (pTargetX[i] - pFromX[i]) * e;
          pCurrY[i] = pFromY[i] + (pTargetY[i] - pFromY[i]) * e;
        } else {
          pCurrX[i] = pTargetX[i];
          pCurrY[i] = pTargetY[i];
        }
      }
    }

    updateShipPositions(nowMs);

    // Draw cached background
    ctx.drawImage(bgCanvas, 0, 0);
    ctx.save();
    ctx.scale(dpr, dpr);

    // Active transit faint paths (only sample if huge so lines stay calm)
    const stepArc = personCount > 1500 ? 12 : personCount > 600 ? 5 : 2;
    ctx.strokeStyle = "rgba(243, 237, 224, 0.06)";
    ctx.lineWidth = 0.8;
    ctx.beginPath();
    for (let i = 0; i < personCount; i += stepArc) {
      const toIdx = pTo[i];
      if (toIdx < 0) continue;
      const src = placePos[pPlace[i]];
      const dst = placePos[toIdx];
      if (!src || !dst) continue;
      ctx.moveTo(src.x, src.y);
      ctx.lineTo(dst.x, dst.y);
    }
    ctx.stroke();

    // Soft place halo rings (size subtly tracks resident count)
    for (let i = 0; i < places.length; i++) {
      const pl = places[i];
      const pp = placePos[i];
      if (!pp) continue;
      const isSel = selection && selection.kind === "place" && selection.id === pl.id;
      const isHov = hovered && hovered.kind === "place" && hovered.id === pl.id;
      const isFocus = focusIndex === i;
      const popR = Math.min(34, 8 + Math.sqrt(Math.max(0, pl.people || 0)) * (personCount > 2000 ? 0.85 : 1.45));

      ctx.beginPath();
      ctx.arc(pp.x, pp.y, popR, 0, Math.PI * 2);
      ctx.fillStyle = isSel ? "rgba(210, 182, 136, 0.14)" : isHov ? "rgba(210, 182, 136, 0.09)" : "rgba(210, 182, 136, 0.032)";
      ctx.fill();

      // Core node marker
      ctx.beginPath();
      ctx.arc(pp.x, pp.y, isSel ? 5.5 : 3.5, 0, Math.PI * 2);
      ctx.fillStyle = isSel ? "#f3ede0" : isHov ? "#e5cf9f" : "rgba(214, 194, 158, 0.68)";
      ctx.fill();

      if (isSel || isFocus) {
        ctx.beginPath();
        ctx.arc(pp.x, pp.y, popR + 5, 0, Math.PI * 2);
        ctx.strokeStyle = isFocus ? "rgba(243, 237, 224, 0.72)" : "rgba(210, 182, 136, 0.65)";
        ctx.lineWidth = 1;
        ctx.stroke();
      }
    }

    // Batch-draw people by activity code (6 fill calls total even at 5,000 people!)
    const dotSize = personCount > 3000 ? 2.1 : personCount > 1000 ? 2.5 : 3.0;
    const halfDot = dotSize * 0.5;
    for (let codeIdx = 0; codeIdx < doingCodes.length; codeIdx++) {
      const code = doingCodes[codeIdx];
      if (code === "away") continue;
      ctx.fillStyle = DOING_COLORS[code] || "#8f8a80";
      ctx.beginPath();
      for (let i = 0; i < personCount; i++) {
        if (pDoing[i] !== codeIdx) continue;
        ctx.rect(pCurrX[i] - halfDot, pCurrY[i] - halfDot, dotSize, dotSize);
      }
      ctx.fill();
    }

    // Highlight selected person if any
    if (selection && selection.kind === "person") {
      const idx = personIds.indexOf(selection.id);
      if (idx >= 0 && doingCodes[pDoing[idx]] !== "away") {
        ctx.beginPath();
        ctx.arc(pCurrX[idx], pCurrY[idx], 7, 0, Math.PI * 2);
        ctx.strokeStyle = "#f3ede0";
        ctx.lineWidth = 1.5;
        ctx.stroke();
      }
    }

    // Draw ships (minimal geometric chevrons)
    for (let i = 0; i < ships.length; i++) {
      const sh = ships[i];
      const sp = shipPos[i];
      if (!sp || !sp.visible) continue;
      const isSel = selection && selection.kind === "ship" && selection.id === sh.id;
      const isFocus = focusIndex === places.length + i;

      // Guide vector when outbound or inbound
      if ((sh.state === "outbound" || sh.state === "inbound") && sh.place) {
        const bIdx = placeIndexById.get(sh.place);
        if (bIdx >= 0 && placePos[bIdx]) {
          ctx.beginPath();
          ctx.setLineDash([2, 4]);
          ctx.moveTo(placePos[bIdx].x, placePos[bIdx].y);
          ctx.lineTo(sp.x, sp.y);
          ctx.strokeStyle = "rgba(210, 182, 136, 0.25)";
          ctx.lineWidth = 0.8;
          ctx.stroke();
          ctx.setLineDash([]);
        }
      }

      ctx.save();
      ctx.translate(sp.x, sp.y);
      ctx.rotate(sp.angle);
      ctx.beginPath();
      ctx.moveTo(7, 0);
      ctx.lineTo(-4.5, -3.8);
      ctx.lineTo(-2.5, 0);
      ctx.lineTo(-4.5, 3.8);
      ctx.closePath();
      ctx.fillStyle = sh.state === "docked" ? "#d8be90" : sh.state === "away" ? "rgba(214,194,158,0.45)" : "#f3ede0";
      ctx.fill();
      if (isSel || isFocus) {
        ctx.beginPath();
        ctx.arc(0, 0, 10, 0, Math.PI * 2);
        ctx.strokeStyle = "#f3ede0";
        ctx.lineWidth = 1;
        ctx.stroke();
      }
      ctx.restore();
    }

    // Place labels (clean, restrained)
    const showAllLabels = width > 720;
    ctx.font = showAllLabels
      ? '400 10.5px -apple-system, BlinkMacSystemFont, "SF Pro Text", system-ui, sans-serif'
      : '400 9px -apple-system, BlinkMacSystemFont, "SF Pro Text", system-ui, sans-serif';
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    for (let i = 0; i < places.length; i++) {
      const pl = places[i];
      const pp = placePos[i];
      if (!pp) continue;
      const isSel = selection && selection.kind === "place" && selection.id === pl.id;
      const isHov = hovered && hovered.kind === "place" && hovered.id === pl.id;
      // On phone width show key landmarks + hovered/selected to avoid clutter
      if (!showAllLabels && !isSel && !isHov && !["outer-rings-terrace", "middle-rings-plaza", "inner-rings-commons", "old-company-decks-3", "docks-concourse", "berths-north", "tram-gate-occator", "wanjiru-counter"].includes(pl.id)) {
        continue;
      }
      const shortName = pl.name
        .replace("Old Company Decks, Deck ", "Co. Deck ")
        .replace("Outer Rings Terrace", "Outer Terrace")
        .replace("Middle Rings Plaza", "Middle Plaza")
        .replace("Inner Rings Commons", "Inner Commons")
        .replace("Spinning Ward Clinic", "Spinning Clinic")
        .replace("Occator Tram Gate", "Occator Gate")
        .replace("Wanjiru's Counter", "Wanjiru's");
      ctx.fillStyle = isSel || isHov ? "#f3ede0" : "rgba(235, 229, 216, 0.56)";
      ctx.fillText(shortName, pp.x, pp.y + (isSel ? 10 : 8));
    }

    ctx.restore();
  }

  let rafId = null;
  function loop(nowMs) {
    renderFrame(nowMs);
    if (!reducedMotion) {
      rafId = requestAnimationFrame(loop);
    } else {
      rafId = null;
    }
  }

  function kickRender() {
    if (reducedMotion) {
      renderFrame(performance.now());
    } else if (rafId === null) {
      rafId = requestAnimationFrame(loop);
    }
  }

  // Polling & server controls
  async function loadInitialSnapshot() {
    const resp = await fetch("/api/snapshot");
    if (!resp.ok) throw new Error(`snapshot failed: ${resp.status}`);
    const text = await resp.text();
    const bytes = new Blob([text]).size;
    const data = JSON.parse(text);
    applySnapshot(data, bytes);
    kickRender();
    schedulePoll(220);
  }

  async function pollDelta() {
    if (pollInFlight) return;
    pollInFlight = true;
    try {
      const resp = await fetch(`/api/delta?since=${rev}&event_seq=${lastEventSeq}`);
      if (resp.ok) {
        const text = await resp.text();
        // Use encoded length when available, else UTF-8 payload byte size
        const encLen = Number(resp.headers.get("Content-Length")) || 0;
        const rawBytes = encLen > 0 ? encLen : new Blob([text]).size;
        const data = JSON.parse(text);
        applyDelta(data, rawBytes);
        if (reducedMotion) kickRender();
      }
    } catch (_err) {
      // Transient retry
    } finally {
      pollInFlight = false;
      const delay = currentSpeed === 0 ? 1000 : currentSpeed >= 1000 ? 220 : 280;
      schedulePoll(delay);
    }
  }

  function schedulePoll(ms) {
    if (pollTimer) clearTimeout(pollTimer);
    pollTimer = setTimeout(pollDelta, ms);
  }

  async function setSpeed(speedKeyOrNum) {
    const speedVal = typeof speedKeyOrNum === "number" ? speedKeyOrNum : (SPEED_PRESETS[speedKeyOrNum] ?? 0);
    setActiveSpeedUI(speedVal);
    try {
      const resp = await fetch("/api/speed", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ speed: speedVal }),
      });
      if (resp.ok) {
        const data = await resp.json();
        setActiveSpeedUI(data.speed);
        elSrStatus.textContent = data.speed === 0 ? "Paused" : `Speed set to ${data.speed} minutes per second`;
      }
    } catch (_err) {
      // Ignore transient error
    }
    schedulePoll(120);
  }

  async function jumpMonth() {
    elBtnJumpMonth.disabled = true;
    const prevLabel = elBtnJumpMonth.textContent;
    elBtnJumpMonth.textContent = "Jumping…";
    try {
      const resp = await fetch("/api/advance", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ minutes: 43200 }),
      });
      if (resp.ok) {
        elSrStatus.textContent = "Advanced station thirty days.";
        await pollDelta();
      }
    } finally {
      elBtnJumpMonth.disabled = false;
      elBtnJumpMonth.textContent = prevLabel;
    }
  }

  function toggleLedger() {
    const opening = elLedgerPanel.hidden;
    elLedgerPanel.hidden = !opening;
    elBtnLedger.setAttribute("aria-expanded", String(opening));
    if (opening) renderLedger(true);
  }

  function toggleFeed() {
    const opening = elFeedPanel.hidden;
    elFeedPanel.hidden = !opening;
    elBtnFeed.setAttribute("aria-expanded", String(opening));
  }

  // Event listeners
  timeButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const k = btn.dataset.speed;
      setSpeed(k === "0" ? 0 : k);
    });
  });
  elBtnJumpMonth.addEventListener("click", jumpMonth);
  elBtnLedger.addEventListener("click", toggleLedger);
  elBtnLedgerClose.addEventListener("click", () => {
    elLedgerPanel.hidden = true;
    elBtnLedger.setAttribute("aria-expanded", "false");
  });
  elBtnFeed.addEventListener("click", toggleFeed);
  elBtnInspectorClose.addEventListener("click", closeInspector);
  elBtnInspectorBack.addEventListener("click", () => {
    const prev = selectionHistory.pop();
    if (prev) selectEntity(prev.kind, prev.id, false);
    else closeInspector();
  });

  canvas.addEventListener("mousemove", (ev) => {
    const rect = canvas.getBoundingClientRect();
    const x = ev.clientX - rect.left;
    const y = ev.clientY - rect.top;
    const hit = hitTest(x, y);
    hovered = hit;
    if (hit) {
      canvas.style.cursor = "pointer";
      elTooltip.hidden = false;
      elTooltip.innerHTML = `${escapeHtml(hit.label)}<span class="tt-sub">${escapeHtml(hit.sub)}</span>`;
      elTooltip.style.left = `${Math.min(window.innerWidth - 180, ev.clientX)}px`;
      elTooltip.style.top = `${ev.clientY}px`;
    } else {
      canvas.style.cursor = "default";
      elTooltip.hidden = true;
    }
    if (reducedMotion) renderFrame(performance.now());
  });

  canvas.addEventListener("mouseleave", () => {
    hovered = null;
    elTooltip.hidden = true;
  });

  canvas.addEventListener("click", (ev) => {
    const rect = canvas.getBoundingClientRect();
    const hit = hitTest(ev.clientX - rect.left, ev.clientY - rect.top);
    if (hit) {
      selectEntity(hit.kind, hit.id, true);
    } else if (selection) {
      closeInspector();
    }
  });

  // Keyboard shortcuts
  window.addEventListener("keydown", (ev) => {
    if (ev.target && (ev.target.tagName === "INPUT" || ev.target.tagName === "TEXTAREA")) return;
    if (ev.metaKey || ev.ctrlKey || ev.altKey) return;

    const totalFocusable = places.length + ships.length;
    if (ev.code === "Space") {
      ev.preventDefault();
      setSpeed(currentSpeed > 0 ? 0 : (lastActiveSpeed || 60));
    } else if (ev.key === "1") {
      setSpeed("realtime");
    } else if (ev.key === "2") {
      setSpeed("hour");
    } else if (ev.key === "3") {
      setSpeed("day");
    } else if (ev.key === "m" || ev.key === "M") {
      jumpMonth();
    } else if (ev.key === "l" || ev.key === "L" || ev.key === "e" || ev.key === "E") {
      toggleLedger();
    } else if (ev.key === "f" || ev.key === "F") {
      toggleFeed();
    } else if (ev.key === "Escape") {
      if (!elInspector.hidden) closeInspector();
      else if (!elLedgerPanel.hidden) {
        elLedgerPanel.hidden = true;
        elBtnLedger.setAttribute("aria-expanded", "false");
      }
      focusIndex = -1;
      if (reducedMotion) renderFrame(performance.now());
    } else if ((ev.key === "ArrowRight" || ev.key === "ArrowDown") && totalFocusable > 0) {
      ev.preventDefault();
      focusIndex = (focusIndex + 1) % totalFocusable;
      announceFocus();
    } else if ((ev.key === "ArrowLeft" || ev.key === "ArrowUp") && totalFocusable > 0) {
      ev.preventDefault();
      focusIndex = (focusIndex - 1 + totalFocusable) % totalFocusable;
      announceFocus();
    } else if (ev.key === "Enter" && focusIndex >= 0 && totalFocusable > 0) {
      ev.preventDefault();
      if (focusIndex < places.length) selectEntity("place", places[focusIndex].id, true);
      else selectEntity("ship", ships[focusIndex - places.length].id, true);
    }
  });

  function announceFocus() {
    if (focusIndex < places.length) {
      elSrStatus.textContent = `Focused ${places[focusIndex].name}`;
    } else if (focusIndex - places.length < ships.length) {
      elSrStatus.textContent = `Focused ship ${ships[focusIndex - places.length].name}`;
    }
    if (reducedMotion) renderFrame(performance.now());
  }

  window.addEventListener("resize", () => {
    computeLayout();
    snapAllTargets(performance.now(), true);
    renderEvents();
    if (reducedMotion) renderFrame(performance.now());
  });

  // On phone widths, default the event feed to compact & ledger closed
  if (window.innerWidth <= 720) {
    elFeedPanel.hidden = false;
  }

  loadInitialSnapshot().catch((err) => {
    elClock.textContent = "Disconnected";
    console.error(err);
  });
})();
