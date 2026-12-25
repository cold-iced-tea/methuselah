// The client draws what the server sends and sends back commands. It holds no rules and no hidden facts.
// Every string reaches the page through textContent, never as markup.

const $app = document.getElementById("app");
const $toast = document.getElementById("toast");

// ---------- connection ----------

if (location.hash.length > 20) {
  sessionStorage.setItem("token", location.hash.slice(1));
  history.replaceState(null, "", location.pathname);
}
const token = sessionStorage.getItem("token") || "";

async function api(path, body) {
  const opt = { headers: { "X-Methuselah-Token": token } };
  if (body !== undefined) {
    opt.method = "POST";
    opt.headers["Content-Type"] = "application/json";
    opt.body = JSON.stringify(body);
  }
  let res;
  try { res = await fetch("/api/" + path, opt); } catch { throw new Error("The game server is not running. Start it again with python3 -m methuselah.play."); }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data.reason || "The server refused that."), { status: res.status });
  return data;
}

// ---------- small tools ----------

const SVG = "http://www.w3.org/2000/svg";
function put(node, props, kids) {
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k === "value") node.value = v;
    else node.setAttribute(k === "cls" ? "class" : k, v === true ? "" : v);
  }
  for (const kid of kids.flat(3)) if (kid != null && kid !== false && kid !== "") node.append(kid.nodeType ? kid : String(kid));
  return node;
}
const h = (tag, props, ...kids) => put(document.createElement(tag), props, kids);
const s = (tag, props, ...kids) => put(document.createElementNS(SVG, tag), props, kids);
const fill = (node, ...kids) => { node.replaceChildren(); return put(node, null, kids); };
const ms = (iso) => Date.parse(iso);
const hhmm = (t) => new Date(t).toISOString().slice(11, 16);
const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const longDay = (t) => { const d = new Date(t); return `${DAYS[d.getUTCDay()]} ${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`; };
function mins(n) {
  n = Math.round(n);
  if (n < 60) return n + (n === 1 ? " minute" : " minutes");
  if (n < 2880) return Math.floor(n / 60) + " h" + (n % 60 ? ` ${n % 60} min` : "");
  return n < 30240 ? Math.round(n / 1440) + " days" : Math.round(n / 10080) + " weeks";
}
const lower = (t) => (t.startsWith("The ") ? "the " + t.slice(4) : t);
const count = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
let toastTimer;
function toast(text) {
  $toast.replaceChildren(h("div", {}, text));
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $toast.replaceChildren(), 5000);
}

// ---------- state ----------

const G = { sid: null, st: null, log: [], page: "now", got: 0, busy: false, view: null, pick: null, more: new Set(), typed: [], typedAt: 0, abort: null };
const el = {};

function serverNow() {
  const st = G.st;
  let t = ms(st.time);
  if (st.clock.running) t += (performance.now() - G.got) * st.clock.speed;
  if (st.doing) t = Math.min(t, ms(st.doing.until));
  return t;
}

function take(data) {
  const fresh = (data.log || []).filter((r) => !G.log.length || r.id > (G.last || 0));
  if (data.state && (!G.st || data.state.rev >= G.st.rev)) {
    const old = G.st;
    G.st = data.state;
    G.got = performance.now();
    if (!old || old.rev !== G.st.rev) draw(old);
  }
  if (fresh.length) {
    G.log.push(...fresh);
    G.last = fresh[fresh.length - 1].id;
    addRows(fresh);
  }
}

async function send(cmd, opts = {}) {
  if (G.busy) return null;
  G.busy = true;
  clearSorry();
  G.low = true;
  if (!opts.stay && G.page !== "now") go("now");
  closeSheets();
  try {
    const out = await api(`sessions/${G.sid}/command`, cmd);
    take(out);
    if (!out.ok) sorry(out.reason, out.choices || []);
    if (out.open) show(out.open);
    return out;
  } catch (e) {
    if (e.status === 404) return start("That game was closed. Open it again to carry on.");
    toast(e.message);
    return null;
  } finally { G.busy = false; }
}

async function listen() {
  const mine = G.sid;
  G.abort?.abort();
  const ctl = (G.abort = new AbortController());
  while (G.sid === mine && !ctl.signal.aborted) {
    try {
      const res = await fetch(`/api/sessions/${mine}/events`, { headers: { "X-Methuselah-Token": token }, signal: ctl.signal });
      if (res.status === 404) return start("That game was closed. Open it again to carry on.");
      if (!res.ok) throw new Error();
      const rd = res.body.pipeThrough(new TextDecoderStream()).getReader();
      let buf = "";
      for (;;) {
        const { value, done } = await rd.read();
        if (done) break;
        buf += value;
        let i;
        while ((i = buf.indexOf("\n\n")) >= 0) {
          const block = buf.slice(0, i);
          buf = buf.slice(i + 2);
          const line = block.split("\n").find((x) => x.startsWith("data: "));
          if (line) take(JSON.parse(line.slice(6)));
        }
      }
    } catch { /* fall through and try again */ }
    if (ctl.signal.aborted || G.sid !== mine) return;
    toast("Lost touch with the game server. Trying again.");
    await new Promise((r) => setTimeout(r, 1500));
  }
}

// ---------- choosing a game ----------

async function start(message) {
  G.abort?.abort();
  Object.assign(G, { sid: null, st: null, log: [], last: 0, page: "now", view: null });
  sessionStorage.removeItem("game");
  let data;
  try { data = await api("games"); } catch (e) {
    $app.replaceChildren(h("div", { cls: "start" }, h("div", {}, h("h1", {}, "Methuselah"), h("p", { cls: "lead" }, e.message))));
    return;
  }
  const games = data.games;
  const name = h("input", { type: "text", maxlength: 40, placeholder: "Your name", "aria-label": "Your name", autocomplete: "off" });
  const open = async (id) => {
    try { await enter((await api(`games/${id}/open`, {})).session, id); } catch (e) { toast(e.message); }
  };
  const make = async (ev) => {
    ev.preventDefault();
    const b = ev.target.querySelector("button");
    b.disabled = true;
    try { await open((await api("games", { player: name.value, name: name.value ? `${name.value}\u2019s life` : "" })).id); } catch (e) { toast(e.message); b.disabled = false; }
  };
  const row = (g) => h("li", {},
    h("div", {}, h("div", { cls: "t" }, g.name),
      h("div", { cls: "soft" }, [g.time && `${longDay(ms(g.time))}, ${hhmm(ms(g.time))}`, g.place, g.money != null && `${g.money} scrip`].filter(Boolean).join(". "))),
    h("div", { cls: "acts" },
      h("button", { cls: "btn quiet", "aria-label": `Options for ${g.name}`, onclick: () => saveOptions(g) }, "Options"),
      h("button", { cls: "btn main", onclick: () => open(g.id) }, "Continue")));
  $app.replaceChildren(h("div", { cls: "start" }, h("div", {},
    h("h1", {}, "Methuselah"),
    h("p", { cls: "lead" }, "Ceres, August 2260. You have a bunk paid for six nights, a little money, and nobody who knows your name yet."),
    message && h("p", { cls: "soft" }, message),
    games.length ? [h("h2", {}, "Your games"), h("ul", { cls: "saves" }, games.map(row))] : null,
    h("h2", {}, games.length ? "Start another life" : "Start a life"),
    games.length ? h("p", { cls: "soft" }, "The games above stay as they are.") : null,
    h("form", { onsubmit: make }, name, h("button", { cls: games.length ? "btn" : "btn main" }, "Start")),
    h("div", { cls: "look" }, h("h2", {}, "Appearance"), looks()))));
  if (!games.length) name.focus();
}

function saveOptions(g) {
  const name = h("input", { type: "text", value: g.name, maxlength: 60, "aria-label": "Name of this game" });
  const d = dialog("Options", [
    h("h3", {}, "Name"), name,
    h("div", { cls: "acts" }, h("button", { cls: "btn", onclick: async () => { await api(`games/${g.id}/rename`, { name: name.value }).catch((e) => toast(e.message)); d.close(); start(); } }, "Rename")),
    h("h3", {}, "Put this game away"),
    h("p", { cls: "soft" }, "It leaves this list. The files move to the put-away folder next to your games, and nothing is deleted."),
    h("div", { cls: "acts" }, h("button", { cls: "btn", onclick: async () => { await api(`games/${g.id}/away`, {}).catch((e) => toast(e.message)); d.close(); start(); } }, "Put away")),
  ]);
}

async function enter(sid, id) {
  G.sid = sid;
  sessionStorage.setItem("game", JSON.stringify({ sid, id }));
  frame();
  take(await api(`sessions/${sid}`));
  listen();
  if (!phone.matches) el.input.focus();
}

// ---------- the frame ----------

const PAGES = [["now", "Now"], ["map", "Map"], ["people", "People"], ["work", "Work"], ["money", "Money"], ["boards", "Boards"], ["promises", "Promises"], ["history", "Journal"]];
const phone = matchMedia("(max-width: 820px)");

function frame() {
  el.name = h("h1", {}); el.sub = h("p", {});
  el.cash = h("button", { cls: "btn quiet cash", title: "Open money", onclick: () => go("money") });
  el.clock = h("b", {}); el.rate = h("span", { cls: "rate" });
  el.time = h("button", { cls: "btn timebtn", "aria-label": "Time controls", onclick: timeSheet }, el.clock, el.rate);
  el.strip = h("div", { cls: "strip" });
  el.nav = h("nav", { cls: "nav", "aria-label": "Pages" });
  el.story = h("div", { cls: "story", role: "log", "aria-live": "polite", "aria-label": "Story" });
  el.page = h("div", { cls: "page" });
  el.scroll = h("div", { cls: "scroll" }, el.story, el.page);
  el.panels = h("div", {});
  el.tray = h("div", { cls: "tray" });
  el.input = h("input", { type: "text", id: "say", maxlength: 400, autocomplete: "off", autocapitalize: "sentences", enterkeyhint: "send", "aria-label": "Type what you do", onkeydown: recall });
  el.side = h("aside", { cls: "side", "aria-label": "Here" });
  el.page.hidden = true;
  $app.replaceChildren(h("div", { cls: "game" },
    h("header", { cls: "top" },
      h("button", { cls: "btn quiet home", onclick: leave }, "Games"),
      h("div", { cls: "where" }, el.name, el.sub),
      h("div", { cls: "meters" }, el.cash, el.time, h("button", { cls: "btn quiet notebtn", title: "Leave a note about the game (F2)", onclick: feedback }, "Note")),
      el.strip),
    el.nav,
    h("main", { cls: "mid" }, el.scroll,
      h("div", { cls: "dock" }, el.panels, el.tray,
        h("form", { cls: "composer", onsubmit: (ev) => { ev.preventDefault(); type(); } }, el.input, h("button", { cls: "btn main" }, "Send")))),
    el.side));
  // keep the last line in view when the dock grows or the window changes
  el.scroll.addEventListener("scroll", () => { G.low = el.scroll.scrollHeight - el.scroll.scrollTop - el.scroll.clientHeight < 60; }, { passive: true });
  G.low = true;
  new ResizeObserver(() => { if (G.page === "now" && G.low) bottom(); }).observe(el.scroll);
}

async function leave() {
  const sid = G.sid;
  G.sid = null;
  await api(`sessions/${sid}/close`, {}).catch(() => {});
  start();
}

function type() {
  const text = el.input.value.trim();
  if (!text) return;
  el.input.value = "";
  G.typed.push(text);
  G.typedAt = G.typed.length;
  send({ do: "say", text }).then((out) => { if (out && !out.ok && !el.input.value) { el.input.value = text; el.input.select(); } });
}
function recall(ev) {
  if (ev.key !== "ArrowUp" && ev.key !== "ArrowDown") return;
  const to = G.typedAt + (ev.key === "ArrowUp" ? -1 : 1);
  if (to < 0 || to > G.typed.length) return;
  ev.preventDefault();
  G.typedAt = to;
  el.input.value = G.typed[to] || "";
}

function go(page) {
  G.page = page;
  G.pick = null;
  const now = page === "now";
  el.story.hidden = !now;
  el.page.hidden = now;
  drawNav();
  drawDock();
  if (now) { G.low = true; el.page.replaceChildren(); bottom(); } else { el.page.replaceChildren(); el.scroll.scrollTop = 0; loadPage(); }
}

function drawNav() {
  const st = G.st;
  const list = phone.matches ? [["now", "Now"], ["map", "Map"], ["people", "People"], ["work", "Work"], ["more", "More"]] : PAGES;
  const inMore = phone.matches && ["money", "boards", "promises", "history"].includes(G.page);
  el.nav.replaceChildren(...list.map(([id, name]) => h("button", {
    "aria-current": (G.page === id || (id === "more" && inMore)) ? "page" : null,
    onclick: () => (id === "more" ? moreSheet() : go(id)),
  }, name, id === "now" && st?.pending && G.page !== "now" ? h("span", { cls: "n" }, "1") : null)), ...(phone.matches ? [] : [h("button", { cls: "set", onclick: settings }, "Settings")]));
}
phone.addEventListener("change", () => { if (!G.st) return; drawNav(); drawDock(); G.view = ""; if (G.page !== "now") loadPage(); });

// ---------- drawing ----------

function draw(old) {
  const st = G.st, p = st.place;
  el.name.textContent = p.name;
  document.title = `${p.name}, Methuselah`;
  const facts = [p.area];
  if (!p.moving) {
    if (p.closes) facts.push(`open until ${p.closes}`);
    else if (p.open === false) facts.push("closed");
    const me = [st.me.food.state !== "fed" && st.me.food.state, st.me.body, st.me.drunk].filter(Boolean);
    if (me.length) facts.push(`you are ${me.join(" and ")}`);
  }
  el.sub.textContent = facts.filter(Boolean).join(", ");
  el.cash.textContent = `${st.me.money} scrip`;
  drawClock(true);
  drawNav();
  drawDock();
  if (JSON.stringify([old?.people, old?.offers, old?.place, old?.due, old?.owed, old?.talk?.ref, old?.me, old?.ships, old?.jobs, old?.posted]) !==
      JSON.stringify([st.people, st.offers, st.place, st.due, st.owed, st.talk?.ref, st.me, st.ships, st.jobs, st.posted])) fill(el.side, here());
  if (G.page !== "now") loadPage();
}

let lastMinute = "";
function drawClock(force) {
  const st = G.st;
  if (!st || !el.clock) return;
  const t = serverNow(), now = hhmm(t);
  if (st.doing && el.bar) {
    const a = ms(st.doing.from), b = ms(st.doing.until);
    el.bar.style.transform = `scaleX(${Math.min(1, (t - a) / Math.max(1, b - a))})`;
  }
  if (!force && now === lastMinute) return;
  lastMinute = now;
  el.clock.textContent = now;
  const c = st.clock;
  el.rate.textContent = st.gate ? "waiting for you" : c.paused ? "paused" : c.speed > 1 ? `${c.speed}\u00d7` : "Skip";
  el.time.classList.toggle("fast", c.speed > 1 || c.paused);
  if (st.shift?.ends_at && el.shiftLeft) el.shiftLeft.textContent = `${mins(Math.max(0, (ms(st.shift.ends_at) - t) / 60000))} left`;
  dayStrip(t);
}
setInterval(() => G.st && drawClock(false), 250);

// The day at a glance: opening hours here, shifts worked and under way, things due, and now.
function dayStrip(t) {
  const d = G.st.day, W = Math.max(300, el.strip.clientWidth - parseFloat(getComputedStyle(el.strip).paddingLeft) - parseFloat(getComputedStyle(el.strip).paddingRight)), x = (m) => (m / 1440) * W;
  const cur = new Date(t).getUTCHours() * 60 + new Date(t).getUTCMinutes();
  const block = (b, cls) => s("rect", { x: x(b.from), y: 7, width: Math.max(2, x(b.to) - x(b.from)), height: 9, rx: 2, class: cls }, b.text && s("title", {}, `${b.text}, ${two(b.from)} to ${two(b.to)}`));
  const two = (m) => `${String(Math.floor(m / 60) % 24).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
  const step = W < 520 ? 6 : 3;
  const ticks = [];
  for (let i = 0; i <= 24; i += step) ticks.push(s("text", { x: x(i * 60), y: 30, "text-anchor": i === 0 ? "start" : i === 24 ? "end" : "middle" }, two(i * 60).replace("00:00", i ? "24:00" : "00:00")));
  const label = [`${longDay(t)}, ${two(cur)}.`, ...d.blocks.map((b) => `${b.text}, ${two(b.from)} to ${two(b.to)}.`), ...d.marks.map((m) => `${m.text}, ${two(m.at)}.`)].join(" ");
  el.strip.replaceChildren(s("svg", { viewBox: `0 0 ${W} 34`, role: "img", "aria-label": label },
    s("rect", { x: 0, y: 7, width: W, height: 9, rx: 2, class: "rail" }),
    d.open && block({ ...d.open, text: "Open here" }, "open"),
    s("rect", { x: 0, y: 7, width: x(cur), height: 9, rx: 2, class: "past" }),
    d.blocks.map((b) => block(b, b.kind)),
    d.marks.map((m) => s("path", { class: "mark", d: `M${x(m.at)} 6l5-6h-10z` }, s("title", {}, `${m.text}, ${two(m.at)}`))),
    s("rect", { x: Math.max(0, x(cur) - 1.5), y: 2, width: 3, height: 19, rx: 1.5, class: "now" }),
    ticks));
}
addEventListener("resize", () => G.st && drawClock(true));

function addRows(rows) {
  const first = !el.story.childElementCount;
  const near = el.scroll.scrollHeight - el.scroll.scrollTop - el.scroll.clientHeight < 160;
  let firstNew = null;
  for (const r of rows) {
    const node = line(r);
    if (!first) node.classList.add("fresh");
    firstNew ||= node;
    el.story.append(node);
  }
  while (el.story.childElementCount > 500) el.story.firstElementChild.remove();
  if (G.page !== "now") return;
  if (first || near || G.busy) {
    bottom();
    // a long arrival starts at its first line, not its last
    if (!first && firstNew.offsetTop < el.scroll.scrollTop) el.scroll.scrollTop = firstNew.offsetTop - 12;
  }
}
const bottom = () => { el.scroll.scrollTop = el.scroll.scrollHeight; };

let shownTime = "";
function line(r) {
  const t = hhmm(ms(r.at));
  const stamp = h("time", { datetime: r.at }, r.t !== "place" && r.t !== "skip" && t === shownTime ? "" : t);
  shownTime = t;
  const body = h("div", { cls: "body" });
  if (r.t === "place") body.append(h("h2", {}, r.name));
  else if (r.t === "say") body.append(h("b", {}, r.who), `\u201c${r.text}\u201d`);
  else if (r.t === "you") body.append(r.act ? r.text : `\u201c${r.text}\u201d`);
  else if (r.t === "learned") body.append(h("i", {}, "Noted. "), r.text);
  else if (r.t === "news") body.append(h("i", {}, "News. "), r.text);
  else body.append(r.text);
  if (r.t === "hint" && r.place) body.append(" ", h("button", { cls: "chip", onclick: () => send({ do: "move", place: r.place }) }, "Go there"));
  return h("div", { cls: `row ${r.t}` }, stamp, body);
}

function sorry(reason, choices) {
  if (G.page !== "now") go("now");
  const node = h("div", { cls: "row sorry" }, h("span", {}), h("div", { cls: "body" }, reason,
    choices.length ? h("div", { cls: "chips" }, choices.map((c) => h("button", { cls: "chip", onclick: () => (c.open ? show(c.open) : send(c.cmd)) }, c.text))) : null));
  if (phone.matches) node.firstElementChild.remove();
  el.sorry = node;
  el.story.append(node);
  bottom();
}
function clearSorry() { el.sorry?.remove(); el.sorry = null; }

// ---------- the dock ----------

function drawDock() {
  const st = G.st, out = [];
  el.bar = el.shiftLeft = null;
  const moving = st.doing && !st.doing.stop;
  if (!st.me.alive) out.push(h("div", { cls: "panel gate" }, h("h2", {}, "This life is over."), h("p", {}, "Its journal stays here to read. Start another life from Games.")));
  if (st.gate) out.push(h("div", { cls: "panel gate" }, h("h2", {}, "The clock is waiting for you"), h("p", {}, st.gate),
    h("div", { cls: "acts" }, h("button", { cls: "btn", onclick: () => send({ do: "let_pass" }) }, "Let it pass"))));
  if (st.doing) {
    el.bar = h("div", {});
    const until = hhmm(ms(st.doing.until));
    out.push(h("div", { cls: "panel" }, h("header", {},
      h("div", {}, h("h2", {}, st.doing.label), h("p", { cls: "soft" }, (st.doing.kind === "walk" ? `You arrive at ${until}` : `Until ${until}`) + (st.doing.next ? `. Then: ${st.doing.next}` : ""))),
      h("div", { cls: "acts" }, st.doing.stop && h("button", { cls: "btn", onclick: () => send({ do: "stop" }) }, st.doing.kind === "sleep" ? "Get up" : "Stop"),
        h("button", { cls: "btn main", onclick: () => send({ do: "skip", to: "end" }) }, st.doing.kind === "walk" ? "Skip to arrival" : "Skip to the end"))),
      h("div", { cls: "track" }, el.bar)));
  } else if (st.shift) {
    el.shiftLeft = h("span", {}, mins(st.shift.left) + " left");
    out.push(h("div", { cls: "panel" }, h("header", {},
      h("div", {}, h("h2", {}, st.shift.title), h("p", { cls: "soft" }, el.shiftLeft, `, ends ${st.shift.ends}, pays ${st.shift.pay}`)),
      h("div", { cls: "acts" }, h("button", { cls: "btn", onclick: () => send({ do: "quit", job: st.shift.id }) }, "Leave"),
        h("button", { cls: "btn main", onclick: () => send({ do: "skip", to: "end" }) }, "Work on")))));
  }
  if (st.pending) {
    const p = st.pending;
    out.push(h("div", { cls: "panel ask", role: "group", "aria-label": p.title }, h("h2", {}, p.title),
      p.lines.length ? h("dl", {}, p.lines.map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])) : null,
      p.warn.map((w) => h("p", { cls: "warn" }, w)),
      h("div", { cls: "acts" }, h("button", { cls: "btn main yes", onclick: () => send({ do: "confirm" }) }, p.yes),
        h("button", { cls: "btn", onclick: () => send({ do: "cancel" }) }, "Not now"))));
  } else if (st.talk && !moving && G.page === "now") {
    out.push(h("div", { cls: "panel talk" }, h("header", {}, h("h2", {}, `Talking with ${lower(st.talk.name)}`),
      h("button", { cls: "btn quiet", onclick: () => send({ do: "face" }) }, "Done")),
      st.talk.question ? h("p", { cls: "soft" }, "They asked you something. Type your answer, or talk about something else.") : null,
      st.offers.filter((o) => o.kind === "request" && o.with === st.talk.ref).map((o) => h("div", { cls: "acts asked" },
        h("button", { cls: "btn main", disabled: !o.ok, onclick: () => send({ do: "offer", key: o.key }) }, `${o.title}${o.pay ? `, pays ${o.pay}` : ""}`),
        h("button", { cls: "btn", onclick: () => send({ do: "refuse", id: o.key.split("|")[2] }) }, "Say no"))),
      h("div", { cls: "chips" }, st.talk.asks.map((a, i) => h("button", { cls: i < st.talk.leads ? "chip lead" : "chip", onclick: () => send({ do: "talk", ref: st.talk.ref, topic: a.topic, chip: true }) }, a.label)))));
  } else if (st.hints.length && !moving && G.page === "now") {
    out.push(h("div", { cls: "chips", style: null }, st.hints.map((x) => h("button", { cls: "chip lead", onclick: () => send(x.cmd) }, x.text))), h("div", { cls: "panelgap" }));
  }
  fill(el.panels, out);
  el.input.placeholder = st.talk && !moving ? `Say something to ${lower(st.talk.name)}` : phone.matches ? "Type what you do" : "Type what you do, such as: go to the hiring hall";
  const todo = st.offers.filter((o) => o.ok).length;
  el.tray.replaceChildren(...(moving || G.page !== "now" ? [] : [
    h("button", { cls: "btn", onclick: () => sheet("People here", peopleHere()) }, `People ${st.people.length}`),
    h("button", { cls: "btn", onclick: () => sheet("What you can do here", offersHere()) }, `Actions ${todo}`),
    h("button", { cls: "btn", onclick: () => sheet("Ways out", exits()) }, "Go"),
    h("button", { cls: "btn", onclick: () => sheet("Owed and due", dues()) }, st.due.length ? `Due ${st.due.length}` : "Due"),
  ]));
}

// ---------- what is here ----------

const item = (t, v, d, props = {}) => h(props.onclick ? "button" : "div", { ...props, cls: "item " + (props.cls || "") }, h("span", { cls: "t" }, t), v ? h("span", { cls: "v" }, v) : h("span", {}), d ? h("span", { cls: "d" }, d) : null);
const group = (title, ...kids) => h("section", { cls: "group" }, title && h("h2", {}, title), kids);

function peopleHere() {
  const st = G.st;
  if (!st.people.length) return [h("p", { cls: "soft" }, st.place.moving ? "You are on your way." : "Nobody you could talk to.")];
  return st.people.map((p) => item(p.label, null, [p.met && (p.job || p.doing), !p.met && p.about.replace(/\.$/, p.sign ? "" : "."), p.sign].filter(Boolean).join(". "),
    { cls: st.talk?.ref === p.ref ? "on" : "", onclick: () => send(p.met ? { do: "face", ref: p.ref } : { do: "talk", ref: p.ref, topic: "hello" }) }));
}
const KINDS = { request: "They asked you", action: "Here", repair: "Here", work: "Work", food: "Food and lodging", lodging: "Food and lodging", salvage: "Salvage", board_item: "Buy or hire", rental: "Buy or hire", course: "Learn", teacher: "Learn", ship: "Ships" };
function offersHere() {
  const by = new Map();
  for (const o of G.st.offers) { const k = KINDS[o.kind] || "Here"; by.set(k, [...(by.get(k) || []), o]); }
  if (!by.size) return [h("p", { cls: "soft" }, G.st.place.moving ? "Nothing until you get there." : "Nothing for sale or hire here. People and the map are the way on.")];
  return [...by].map(([k, list]) => {
    const open = G.more.has(k) || list.length <= 5;
    return h("div", { cls: "sub" }, by.size > 1 ? h("h3", { cls: "kind" }, k) : null,
      (open ? list : list.slice(0, 4)).map((o) => item(o.title, o.pay ? `pays ${o.pay}` : o.cost ? `${o.cost} scrip` : "",
        o.ok ? [o.mins && !o.due && mins(o.mins), o.due && `due ${o.due}`, o.meal && "hot meal", o.kind !== "work" && o.note].filter(Boolean).join(", ") : o.why,
        { disabled: !o.ok, onclick: () => send({ do: "offer", key: o.key }) })),
      open ? null : h("button", { cls: "more", onclick: () => { G.more.add(k); redrawHere(); } }, `Show ${list.length - 4} more`));
  });
}
function redrawHere() {
  fill(el.side, here());
  const d = document.querySelector("dialog.sheet[open] .fill");
  if (d) fill(d, offersHere());
}
function exits() {
  const p = G.st.place;
  if (!p.exits.length) return [h("p", { cls: "soft" }, p.aboard ? "You are aboard until the ship docks." : "You are on your way.")];
  return [...p.exits.map((e) => item(e.name, mins(e.walk), e.barred ? `They will not have you back before ${e.barred}` : e.open ? "" : `Closed${e.opens ? `, opens ${e.opens}` : ""}`, { disabled: !e.open, onclick: () => send({ do: "move", place: e.id }) })),
    h("button", { cls: "more", onclick: () => { closeSheets(); go("map"); } }, "Open the map")];
}
function dues() {
  const st = G.st, b = st.me.bunk, out = [];
  for (const d of st.due) out.push(item(d.text, d.when, d.leave_by ? `${mins(d.walk)} away, leave by ${d.leave_by}` : "", d.place_id && d.place_id !== st.place.id ? { cls: "need", onclick: () => send({ do: "move", place: d.place_id }) } : { cls: "need" }));
  for (const o of st.owed) out.push(item(o.text, o.dir === "out" ? `you owe ${o.amount}` : `owed ${o.amount}`, o.when ? upper(o.when) : ""));
  if (st.me.flag) out.push(item("Conduct flag on your dock pass", `until ${st.me.flag.until}`, `You ${st.me.flag.why}. Nobody hires past a flag; parcels are still open to you.`, { cls: "need" }));
  for (const x of st.me.barred || []) out.push(item(`Not welcome at ${x.place}`, `until ${x.until}`));
  if (st.me.carrying?.length) out.push(item("Carrying", "", upper(st.me.carrying.join(", "))));
  if (b.place && !st.due.some((d) => d.kind === "bunk")) out.push(item(`Bunk, ${b.unit}`, count(b.nights, "night"), `${b.rate} a night at ${b.place}`));
  if (st.me.food.daily) out.push(item("Food, water and power", `${st.me.food.daily} a day`, "Taken at 23:55"));
  return out;
}
const upper = (t) => t[0].toUpperCase() + t.slice(1);
function here() {
  const st = G.st, out = [group("People here", peopleHere())];
  if (st.due.length) out.push(group("Owed and due", dues()));
  if (st.posted.length) out.push(group("To see", st.posted.map((n) => h("p", { cls: "soft seen" }, n.text))));
  out.push(group("What you can do", offersHere()));
  if (st.ships.length) out.push(group("In port", st.ships.map((x) => item(x.name, x.run, x.kind))));
  out.push(group("Ways out", exits()));
  if (!st.due.length) out.push(group("Owed and due", dues()));
  return out;
}

// ---------- pages ----------

async function loadPage() {
  const page = G.page, sid = G.sid;
  let data;
  try { data = await api(`sessions/${sid}/view/${page}`); } catch (e) { return toast(e.message); }
  if (page !== G.page || sid !== G.sid) return;
  const key = JSON.stringify(data);
  if (G.view === page + key && el.page.childElementCount) return;
  G.view = page + key;
  const open = new Set([...el.page.querySelectorAll("details[open]")].map((d) => d.dataset.k));
  const top = el.scroll.scrollTop;
  fill(el.page, VIEWS[page](data));
  for (const d of el.page.querySelectorAll("details")) if (open.has(d.dataset.k)) d.open = true;
  el.scroll.scrollTop = top;
}
const title = (t, sub) => h("header", {}, h("h1", {}, t), sub && h("p", { cls: "soft" }, sub));
const sect = (t, ...kids) => h("section", {}, t && h("h2", {}, t), kids);
const goBtn = (id, label = "Go there") => id && id !== G.st.place.id ? h("button", { cls: "btn", onclick: () => send({ do: "move", place: id }) }, label) : null;

const VIEWS = {
  map(d) {
    const tall = phone.matches, places = d.places;
    const pos = (p) => (tall ? [p.tx, p.ty] : [p.x * 1.5, p.y * 1.12]);
    const at = Object.fromEntries(places.map((p) => [p.id, pos(p)]));
    const fs = tall ? 3.7 : 2.35;
    const pick = places.find((p) => p.id === G.pick) || places.find((p) => p.here) || places[0];
    const show = (id) => { G.pick = id; fill(el.page, VIEWS.map(d)); };
    const svg = s("svg", { viewBox: tall ? "0 0 100 128" : "0 0 150 72", role: "group", "aria-label": "Station map" },
      d.links.map((l) => {
        const [x1, y1] = at[l.a], [x2, y2] = at[l.b], f = Math.hypot(x2 - x1, y2 - y1) > 40 ? .62 : .5; // a long line crosses others at its middle
        return [s("line", { x1, y1, x2, y2, class: l.via ? "link via" : "link" }), s("text", { x: x1 + (x2 - x1) * f, y: y1 + (y2 - y1) * f + .8, "font-size": fs * .82, "text-anchor": "middle", class: "mins" }, l.walk)];
      }),
      places.map((p) => {
        const [x, y] = at[p.id], end = tall ? x > 65 : x > 128, words = p.name.replace("Old Company Decks, Deck", "Old Company Deck");
        return s("g", { class: ["spot", p.here && "here", p.visited && "seen", !p.open && "shut", p.id === pick.id && "sel"].filter(Boolean).join(" "), tabindex: 0, role: "button",
          "aria-label": `${p.name}${p.here ? ", you are here" : `, ${mins(p.walk)} away`}`, onclick: () => show(p.id), onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); show(p.id); } } },
          s("circle", { cx: x, cy: y, r: tall ? 7 : 5, fill: "transparent" }), s("circle", { cx: x, cy: y, r: p.here ? 2.1 : 1.6, class: "stop" }),
          tall ? s("text", { x: end ? x - 3.4 : x + 3.4, y: y + 1.3, "font-size": fs, "text-anchor": end ? "end" : "start" }, words) : s("text", { x: end ? x + 2 : x, y: p.id === "inner-rings-commons" ? y + 5 : y - 3, "font-size": fs, "text-anchor": end ? "end" : x < 16 ? "start" : "middle", dx: x < 16 && !end ? -2 : 0 }, words));
      }));
    return [title("Map", "Walking times in minutes"), h("div", { cls: "map" }, svg),
      h("section", { cls: "card" }, h("h3", {}, pick.name),
        h("p", { cls: "soft" }, [pick.area, pick.here ? "you are here" : `${mins(pick.walk)} on foot`, pick.gravity != null && `${pick.gravity} g`].filter(Boolean).join(", ")),
        h("p", {}, pick.hours + (pick.open ? "" : `. Closed when you would arrive${pick.opens ? `, opens ${pick.opens}` : ""}`)),
        h("p", { cls: "prose" }, pick.about || "You have not been here yet."),
        pick.here || !pick.open ? null : goBtn(pick.id, `Walk there, ${mins(pick.walk)}`)),
      sect("All places you know of", h("br"), h("table", {}, h("tbody", {}, [...places].sort((a, b) => a.walk - b.walk).map((p) => h("tr", {},
        h("td", {}, h("span", { cls: "t" }, p.name), h("div", { cls: "d" }, p.open ? p.hours : `Closed${p.opens ? `, opens ${p.opens}` : ""}`)),
        h("td", { cls: "num" }, p.here ? "here" : mins(p.walk)), h("td", { cls: "num" }, p.open ? goBtn(p.id, "Go") : null))))))];
  },

  people(d) {
    if (!d.people.length) return [title("People"), h("p", { cls: "lead" }, "You have not met anybody yet. Talk to someone and they will be listed here, with what you learn about them.")];
    const list = (t, xs, f = (x) => x) => (xs.length ? [h("h4", {}, t), h("ul", { cls: "prose" }, xs.map((x) => h("li", {}, f(x))))] : null);
    return [title("People", count(d.people.length, "person you know", "people you know")), d.people.map((p) => h("details", { cls: "card", "data-k": p.ref },
      h("summary", {}, h("div", {}, h("h3", {}, p.name), h("p", { cls: "soft" }, [p.dead && "Dead", p.here ? "Here now" : p.last_where && `Last seen at ${p.last_where}, ${p.last_when}`, p.ship && `Sails on ${p.ship}`].filter(Boolean).join(". "))),
        p.bond && h("span", { cls: "soft" }, upper(p.bond))),
      h("p", { cls: "prose" }, p.about),
      p.met_when && h("p", { cls: "soft" }, `You met${p.met_where ? ` at ${p.met_where}` : ""}, ${p.met_when}.`),
      list("What they told you", [...p.told_you, ...p.details]), list("What you told them", p.you_told),
      list("Between you", p.promises, (x) => `${x.mine ? "You promised" : "They promised"}: ${x.text}${x.due ? `, by ${x.due}` : ""} (${x.status})`),
      list("Last words", p.said, (x) => [x.you && `You: \u201c${x.you}\u201d `, h("br"), x.they]),
      h("div", { cls: "acts" }, p.here && h("button", { cls: "btn main", onclick: () => send({ do: "face", ref: p.ref }) }, "Talk"),
        !p.dead && h("button", { cls: "btn", onclick: () => send({ do: "heir", ref: p.ref }) }, "Name as heir"))))];
  },

  work(d) {
    const by = { pay: (j) => -j.pay, hourly: (j) => -(j.hourly ?? -1), mins: (j) => j.mins, place: (j) => j.walk ?? 999 }, key = G.sort || "place";
    const row = (j) => h("tr", { cls: j.ok ? "" : "off" },
      h("td", {}, h("span", { cls: "t" }, j.title), h("div", { cls: "d" }, j.ok ? [j.kind === "berth" && `${mins(j.mins)} aboard, paid on return`, j.meal && "Hot meal", j.due && `due ${j.due}`, j.leaves && `leaves ${j.leaves}`, !j.partial && j.kind === "shift" && "no pay if you leave early", j.why].filter(Boolean).join(", ") : j.why)),
      h("td", { cls: "num" }, `${j.pay} scrip`), h("td", { cls: "num" }, j.hourly == null ? "" : j.hourly), h("td", { cls: "num" }, mins(j.mins)),
      h("td", {}, j.place, h("div", { cls: "d" }, [j.here ? "you are here" : mins(j.walk) + " away", !j.open && `closed${j.opens ? `, opens ${j.opens}` : ""}`].filter(Boolean).join(", "))),
      h("td", { cls: "num" }, j.here ? null : j.ok && j.open ? goBtn(j.place_id, "Go") : null));
    const head = (k, name, num) => h("th", { cls: num ? "num" : "", "aria-sort": key === k ? "ascending" : null }, h("button", { cls: "sort", title: "Sort by this", onclick: () => { G.sort = k; fill(el.page, VIEWS.work(d)); } }, name));
    const table = (xs) => h("table", { cls: "jobs" }, h("thead", {}, h("tr", {}, h("th", {}, "Job"), head("pay", "Pays", 1), head("hourly", "An hour", 1), head("mins", "Takes", 1), head("place", "Where"), h("th", {}))),
      h("tbody", {}, [...xs].sort((a, b) => by[key](a) - by[key](b)).map(row)));
    const can = d.jobs.filter((j) => j.ok), not = d.jobs.filter((j) => !j.ok);
    return [title("Work"),
      sect("Open to you", can.length ? table(can) : h("p", {}, "Nothing right now. New work is posted through the day.")),
      d.skills.length || d.certificates.length || d.references.length ? sect("What you can prove", h("div", { cls: "two" },
        d.skills.map((k) => h("div", {}, h("div", { cls: "t" }, k.name), h("div", { cls: "steps", role: "img", "aria-hidden": "true" }, d.ranks.map((_, i) => h("i", { cls: i <= k.step ? "on" : "" }))), h("div", {}, `${upper(k.rank)}, ${k.step + 1} of ${d.ranks.length}` + (k.rusty ? ", out of practice" : "")), k.note && h("div", { cls: "soft" }, k.note))),
        d.certificates.map((c) => h("div", {}, h("div", { cls: "t" }, c.name), h("div", { cls: "soft" }, `Certificate, issued ${c.issued}`))),
        d.references.map((r) => h("div", {}, h("div", { cls: "t" }, `Reference from ${r.from}`), h("div", { cls: "soft" }, r.text))))) :
        sect("What you can prove", h("p", { cls: "soft" }, "Nothing on paper yet. Skill comes from doing the work, and certificates from the courses below.")),
      not.length ? sect("Closed to you for now", table(not)) : null,
      sect("Courses", h("table", {}, h("tbody", {}, d.courses.map((c) => h("tr", {}, h("td", {}, h("span", { cls: "t" }, c.name), h("div", { cls: "d" }, c.about),
        h("div", { cls: "d" }, `${count(c.drills, "drill day")} of ${c.drill_hours} hours, then a ${mins(c.exam)} exam, at ${c.place}`)),
        h("td", { cls: "num" }, c.held ? "Passed" : c.enrolled ? `${c.done} of ${c.drills} drills done` : `${c.price} scrip`), h("td", { cls: "num" }, c.held ? null : goBtn(c.place_id, "Go"))))))),
      d.teachers.length ? sect("People who teach", h("table", {}, h("tbody", {}, d.teachers.map((t) => h("tr", {}, h("td", {}, h("span", { cls: "t" }, t.skill), h("div", { cls: "d" }, `${t.who}. ${t.about}`), h("div", { cls: "d" }, `${t.place}, ${t.hours}`)),
        h("td", { cls: "num" }, `about ${t.fee} scrip`), h("td", { cls: "num" }, goBtn(t.place_id, "Go"))))))) : null];
  },

  money(d) {
    const day = d.daily, total = day.food + day.utilities + day.bunk;
    const rows = [];
    let last = "";
    for (const e of [...d.entries].reverse()) {
      if (e.day !== last) rows.push(h("tr", { cls: "day" }, h("td", { colspan: 4 }, (last = e.day))));
      rows.push(h("tr", {}, h("td", {}, e.when), h("td", {}, e.text), h("td", { cls: "num" }, (e.delta > 0 ? "+" : "\u2212") + Math.abs(e.delta)), h("td", { cls: "num" }, e.balance)));
    }
    return [title("Money", `${d.balance} scrip in hand`),
      h("p", { cls: "lead" }, `A day here costs you ${total} scrip: ${day.bunk} for the bunk, ${day.food} for food, ${day.utilities} for water and power. ${d.nights ? `Your bunk is paid for ${count(d.nights, "more night")}. ` : "Your bunk is not paid. "}With no work, what you have lasts about ${count(Math.floor((d.balance + d.nights * day.bunk) / Math.max(1, total)), "day")}.`),
      h("br"), d.entries.length > 2 ? sect("Balance", balance(d.entries)) : null,
      d.owed.length ? sect("Owed", d.owed.map((o) => item(o.text, o.dir === "out" ? `you owe ${o.amount}` : `owed ${o.amount}`, o.when ? upper(o.when) : ""))) : null,
      sect("Ledger", h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Time"), h("th", {}, "For"), h("th", { cls: "num" }, "Change"), h("th", { cls: "num" }, "Left"))), h("tbody", {}, rows)))];
  },

  boards(d) {
    return [title("Boards", d.place ? `At ${d.place}` : ""),
      d.posts.length ? d.posts.map((p) => h("article", { cls: "card" }, h("h3", {}, p.title), h("p", { cls: "prose" }, p.text),
        h("p", { cls: "soft" }, [p.signed, p.price && `${p.price} scrip`, p.place].filter(Boolean).join(", ")),
        h("div", { cls: "acts" }, p.claim ? h("button", { cls: "btn main", onclick: () => send({ do: "say", text: p.title }) }, "Take it") : p.claimable && p.place_id ? goBtn(p.place_id) : null))) :
        h("p", { cls: "lead" }, "No board where you are. The Docks Concourse, the Hiring Hall and most public places have one.")];
  },

  promises(d) {
    const live = d.promises.filter((p) => p.status === "open" || p.status === "active"), past = d.promises.filter((p) => !live.includes(p));
    const card = (p, acts) => h("div", { cls: "card" }, h("h3", {}, p.mine ? `You promised ${lower(p.who)}` : `${p.who} promised you`), h("p", { cls: "prose" }, p.text),
      h("p", { cls: "soft" }, [p.due && `Due ${p.due}`, `made ${p.made}`, !acts && p.status].filter(Boolean).join(", ")),
      acts && p.mine ? h("div", { cls: "acts" }, h("button", { cls: "btn", onclick: () => send({ do: "promise_end", id: p.id, as: "kept" }) }, "I kept it"), h("button", { cls: "btn quiet", onclick: () => send({ do: "promise_end", id: p.id, as: "broken" }) }, "Break it")) : null);
    if (!d.promises.length && !d.contracts.length && !d.requests.length) return [title("Promises and contracts"), h("p", { cls: "lead" }, "Nobody holds your word yet. To give it, talk to someone and type: promise to bring your cup back by 18:00.")];
    return [title("Promises and contracts"), live.map((p) => card(p, true)),
      d.contracts.length ? sect("Contracts", d.contracts.map((c) => h("div", { cls: "card" }, h("h3", {}, c.title), h("p", { cls: "prose" }, c.terms), h("p", { cls: "soft" }, [c.with.join(", "), `${c.amount} scrip`, c.due && `until ${c.due}`, c.status].filter(Boolean).join(", ")),
        c.can_sign ? h("div", { cls: "acts" }, h("button", { cls: "btn main", onclick: () => send({ do: "sign", id: c.id }) }, "Sign")) : null))) : null,
      d.requests.length ? sect("Favours asked of you", [...d.requests].sort((a, b) => (b.status === "raised") - (a.status === "raised")).map((r) => h("div", { cls: "card" }, h("h3", {}, r.title || r.who), h("p", { cls: "prose" }, r.text), h("p", { cls: "soft" }, `${r.who}, ${r.status === "raised" ? "not done yet" : r.status.replace("_", " ")}`)))) : null,
      past.length ? sect("Settled", past.map((p) => card(p, false))) : null];
  },

  history(d) {
    const notes = G.st.notes;
    return [title("Journal"), sect("What you know", notes.length ? h("ul", { cls: "prose" }, [...notes].reverse().map((n) => h("li", { cls: "knows" }, n.text, h("div", { cls: "soft" }, [n.from, n.when].filter(Boolean).join(", "))))) : h("p", { cls: "soft" }, "Nothing worth writing down yet.")),
      d.days.map((x) => sect(x.day, h("ul", { cls: "life" }, x.lines.map((l) => h("li", {}, h("time", {}, l.at), h("span", {}, l.text)))))) ];
  },
};

// One line: what you had in hand after each payment. The ledger below is the same data as a table.
function balance(entries) {
  const W = 760, H = 150, L = 44, B = 22, pts = entries.map((e) => ({ x: ms(e.at), y: e.balance, e }));
  const x0 = pts[0].x, x1 = Math.max(pts[pts.length - 1].x, serverNow()), top = Math.max(...pts.map((p) => p.y)) * 1.1 || 1;
  const X = (v) => L + ((v - x0) / Math.max(1, x1 - x0)) * (W - L - 40), Y = (v) => 8 + (1 - Math.max(0, v) / top) * (H - B - 8);
  let path = `M${X(x0)} ${Y(pts[0].y)}`;
  for (const p of pts.slice(1)) path += `H${X(p.x)}V${Y(p.y)}`;
  path += `H${X(x1)}`;
  const nice = [50, 100, 200, 250, 500, 1000, 2000, 5000].find((n) => top / n <= 4) || 10000, grid = [];
  for (let v = 0; v <= top; v += nice) grid.push(s("line", { x1: L, x2: W - 40, y1: Y(v), y2: Y(v), class: "grid" }), s("text", { x: L - 8, y: Y(v) + 4, "text-anchor": "end" }, v));
  const dayMs = 864e5, days = [], n = Math.ceil((x1 - x0) / dayMs / 7) || 1;
  for (let t = Math.ceil(x0 / dayMs) * dayMs; t < x1; t += dayMs * n) days.push(s("text", { x: X(t), y: H - 3, "text-anchor": "middle" }, `${new Date(t).getUTCDate()} ${MONTHS[new Date(t).getUTCMonth()].slice(0, 3)}`));
  const dot = s("circle", { r: 4.5, class: "dot", cx: X(x1), cy: Y(pts[pts.length - 1].y) }), tip = h("div", { cls: "tip", hidden: true });
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", role: "img", "aria-label": `Balance from ${pts[0].y} to ${pts[pts.length - 1].y} scrip` }, grid, days, s("path", { d: path, class: "line" }), dot);
  const box = h("div", { cls: "chart" }, svg, tip);
  svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
  box.addEventListener("pointermove", (ev) => {
    const r = svg.getBoundingClientRect(), k = Math.min(r.width / W, r.height / H), px = (ev.clientX - r.left - (r.width - W * k) / 2) / k;
    const p = pts.reduce((a, b) => (Math.abs(X(b.x) - px) < Math.abs(X(a.x) - px) ? b : a));
    dot.setAttribute("cx", X(p.x)); dot.setAttribute("cy", Y(p.y));
    tip.textContent = `${p.e.balance} scrip. ${p.e.text}, ${p.e.when}`;
    tip.hidden = false;
    tip.style.left = `${Math.min(Math.max(0, ev.clientX - r.left - 60), r.width - tip.offsetWidth)}px`;
  });
  box.addEventListener("pointerleave", () => { tip.hidden = true; dot.setAttribute("cx", X(x1)); dot.setAttribute("cy", Y(pts[pts.length - 1].y)); });
  return box;
}

// ---------- sheets ----------

function looks() {
  const box = h("div", { cls: "seg", role: "group", "aria-label": "Appearance" });
  const draw = () => box.replaceChildren(...[["system", "System"], ["light", "Light"], ["dark", "Dark"]].map(([id, name]) => h("button", {
    type: "button", cls: "btn", "aria-pressed": String(window.look.get() === id), autofocus: window.look.get() === id && !!G.sid,
    onclick: () => { window.look.set(id); draw(); [...box.children].find((b) => b.getAttribute("aria-pressed") === "true").focus(); },
  }, name)));
  draw();
  return box;
}

function settings() {
  dialog("Settings", [h("h3", {}, "Appearance"), looks(), h("p", { cls: "soft under" }, "System follows your computer.")], "sheet");
}

function dialog(name, kids, cls = "") {
  const d = h("dialog", { cls, "aria-label": name, onclose: () => d.remove(), onclick: (e) => { if (e.target === d) d.close(); } }, h("h2", {}, name), kids);
  document.body.append(d);
  d.showModal();
  return d;
}
const closeSheets = () => document.querySelectorAll("dialog[open]").forEach((d) => d.close());
const sheet = (name, kids) => dialog(name, h("div", { cls: "fill" }, kids), "sheet");

function moreSheet() {
  const b = (name, fn) => h("button", { cls: "btn", onclick: () => { closeSheets(); fn(); } }, name);
  sheet("More", h("div", { cls: "stack" }, b("Money", () => go("money")), b("Boards", () => go("boards")), b("Promises and contracts", () => go("promises")), b("Journal", () => go("history")),
    b("Leave a note about the game", feedback), b("Settings", settings), b("Your games", leave)));
}

function timeSheet() {
  const c = G.st.clock, set = (cmd) => async () => { closeSheets(); await send(cmd, { stay: true }); };
  const speed = (n) => h("button", { cls: "btn", "aria-pressed": String(!c.paused && c.speed === n), onclick: set({ do: "clock", speed: n }) }, `${n}\u00d7`);
  dialog("Time", [
    h("p", { cls: "soft" }, `${longDay(serverNow())}, ${hhmm(serverNow())}. The station runs in real time while the game is open, and stands still when you close it.`),
    h("h3", {}, "Skip ahead"),
    h("div", { cls: "stack" },
      h("button", { cls: "btn", onclick: set({ do: "skip", to: "need" }) }, "Until something needs me"),
      h("button", { cls: "btn", onclick: set({ do: "skip", to: "next" }) }, "To my next appointment"),
      h("button", { cls: "btn", onclick: set({ do: "skip", to: "hour" }) }, "An hour")),
    h("label", { cls: "check" }, h("input", { type: "checkbox", checked: c.skip_ahead || null, onchange: (e) => send({ do: "prefs", skip_ahead: e.target.checked }, { stay: true }) }), h("span", {}, "Always skip walks, shifts and waits")),
    h("h3", {}, "Clock speed"),
    h("div", { cls: "seg" }, h("button", { cls: "btn", "aria-pressed": String(c.paused), onclick: set({ do: "clock", paused: !c.paused }) }, "Pause"), speed(1), speed(10), speed(60)),
  ], "sheet");
}

function feedback() {
  if (!G.sid || document.querySelector("dialog.note")) return;
  const box = h("textarea", { placeholder: "This is boring because\u2026", "aria-label": "Your note" });
  const d = dialog("Leave a note about the game", [
    h("p", { cls: "soft" }, "What was boring, confusing or good. The time, the place and your last few actions are kept with it."), h("br"), box,
    h("div", { cls: "acts" }, h("button", { cls: "btn main", onclick: () => save() }, "Save note"), h("button", { cls: "btn", onclick: () => d.close() }, "Cancel")),
  ], "sheet note");
  const save = async () => {
    if (!box.value.trim()) return box.focus();
    try { await api(`sessions/${G.sid}/feedback`, { text: box.value }); d.close(); toast("Note saved"); } catch (e) { toast(e.message); }
  };
  box.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) save(); });
  box.focus();
}

const show = (page) => page === "feedback" ? feedback() : page === "help" ? help() : go(page === "journal" ? "history" : page);

function help() {
  const eg = ["ask her about work", "go to the repair yard and strip a lot", "wait until 18:00", "pay for 2 nights", "promise to be back by 14:00", "look around", "sleep"];
  dialog("Things you can type", [h("p", { cls: "soft" }, "Ordinary words work. Everything here can also be clicked."), h("br"),
    h("div", { cls: "stack" }, eg.map((t) => h("button", { cls: "btn", onclick: () => { closeSheets(); el.input.value = t; el.input.focus(); } }, t))),
    h("h3", {}, "Keys"), h("p", {}, "F2 leaves a note about the game. Slash jumps to the typing line. Escape says not now.")], "sheet");
}

addEventListener("keydown", (ev) => {
  if (!G.sid || !G.st) return;
  if (ev.key === "F2") { ev.preventDefault(); return feedback(); }
  if (document.querySelector("dialog[open]")) return;
  const typing = /^(INPUT|TEXTAREA)$/.test(document.activeElement?.tagName || "");
  if (ev.key === "Escape") {
    if (G.st.pending) send({ do: "cancel" });
    else if (G.page !== "now") go("now");
    else el.input.focus();
  } else if (ev.key === "Enter" && G.st.pending && (!typing || (document.activeElement === el.input && !el.input.value))) {
    if (document.activeElement?.tagName === "BUTTON") return;
    ev.preventDefault();
    send({ do: "confirm" });
  } else if (!typing && ev.key === "/") { ev.preventDefault(); el.input.focus(); }
});

// ---------- begin ----------

(async () => {
  const was = JSON.parse(sessionStorage.getItem("game") || "null");
  if (was) { try { return await enter((await api(`games/${was.id}/open`, {})).session, was.id); } catch { /* choose again */ } }
  start();
})();
