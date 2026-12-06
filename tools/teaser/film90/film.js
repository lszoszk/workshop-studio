"use strict";
// The closing film, 90 s at 1920x1080. Reads window.FILM (data.js, written by make_film.py render). A pure function of
// time, as the teaser: window.seek(t) paints frame t; nothing carries over between frames.
// Parts: 0-8 1991 · 8-24 the studio's seven steps · 24-37 one tool · 37-56 the room and the three principles ·
// 56-74 the day in numbers · 74-84 who built what · 84-90 the end card. Subtitles follow the narration throughout.
const D = window.FILM, DUR = D.duration, apps = D.apps, hero = apps[0], N = apps.length, Q = D.query;
const film = document.getElementById("film");
const WIN = { x: 240, y: 28, w: 1440, h: 810 }, FULL = { x: 0, y: 0, w: 1920, h: 1080 };   // room below for a band and the subtitles
const PRINCIPLES = ["No answer is generated", "The paragraph is the unit", "One click from the source"];
const pad2 = n => String(n).padStart(2, "0");
const place = (e, r) => { e.style.left = r.x + "px"; e.style.top = r.y + "px"; e.style.width = r.w + "px"; e.style.height = r.h + "px"; };
const mix = (a, b, p) => ({ x: lerp(a.x, b.x, p), y: lerp(a.y, b.y, p), w: lerp(a.w, b.w, p), h: lerp(a.h, b.h, p) });
const mid = b => b ? [b[0] + b[2] / 2, b[1] + b[3] / 2] : null;
const by = a => (a.name ? `by <b>${esc(a.name)}</b> · ` : "") + esc(a.model_label);
const where = [D.label ? `Garage Research · ${esc(D.label)}` : "Garage Research", D.dateText ? esc(D.dateText) : ""].filter(Boolean).join(" · ");
const rx = s => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const CURSOR = '<svg viewBox="0 0 24 24" width="44" height="44"><path d="M3 2 L3 19 L7.5 14.8 L10.6 21.6 L13.4 20.4 L10.4 13.8 L16.5 13.8 Z" fill="#fff" stroke="#111" stroke-width="1.4" stroke-linejoin="round"/></svg>';

// A camera move list: each move eases the state from where the last one left it to `to`, between a and b.
function follow(moves, u, init) {
  let st = Object.assign({}, init);
  for (const m of moves) {
    if (u <= m.a) break;
    const p = E.inOut(seg(u, m.a, m.b)), nx = {};
    for (const k in m.to) nx[k] = lerp(st[k], m.to[k], p);
    st = Object.assign(st, nx);
    if (u < m.b) break;
  }
  return st;
}
// The camera inside a window: scale s, the point (fx, fy) of the shot in the middle, never past the shot's edges.
function aim(inner, r, s, fx, fy) {
  const tx = clamp(r.w / 2 - fx * r.w * s, r.w - r.w * s, 0), ty = clamp(r.h / 2 - fy * r.h * s, r.h - r.h * s, 0);
  inner.style.transform = `translate(${tx}px,${ty}px) scale(${s})`;
  return { tx, ty, s };
}
function win(parent, r) {
  const w = el("div", "win", parent); place(w, r);
  const inner = el("div", "inner", w); inner.style.width = r.w + "px"; inner.style.height = r.h + "px";
  return { w, inner, img(src) { const im = el("img", "", inner); im.src = src; im.style.width = r.w + "px"; im.style.height = r.h + "px"; return im; } };
}
function band(parent, label, title, right, chip) {
  const b = el("div", "band", parent);
  el("span", "label", b, label);
  el("span", "t", b, title);
  if (chip) el("span", "chip", b, chip);
  el("span", "by", b, right);
  return b;
}
function show(e, on) { e.style.display = on ? "block" : "none"; }
function rise(e, u, a, dist = 18) { const p = E.outCubic(seg(u, a, a + 0.5)); e.style.opacity = p; e.style.transform = `translateY(${(1 - p) * dist}px)`; }

// ── 1991 (0-8): the page types itself (the first line of the narration), then the tool as a page of 1991 ──
const s91 = el("div", "scene", film);
const page91 = el("div", "page91", s91);
el("h1", "", page91, "Garage Research");
const p1 = el("p", "", page91), p2 = el("p", "", page91);
const L91 = D.line91 || "In 1991, near Geneva, the first web pages had no styles at all: only headings, text and links.";
const P1 = L91.includes("links") ? [[L91.slice(0, L91.indexOf("links")), ""], ["links", "a"], [L91.slice(L91.indexOf("links") + 5), ""]] : [[L91, ""]];
const P1LEN = L91.length;
p2.innerHTML = `Today, this room built <b>${N} ${N === 1 ? "tool" : "tools"}</b>.`;
const plain = el("img", "full", s91); plain.src = hero.shots.plain || hero.shots.open;
const tag91 = el("div", "tag91", s91, "Tool 01, as a web page looked in 1991");
const styledBox = el("div", "abs", s91); styledBox.style.overflow = "hidden";
const styled = el("img", "", styledBox); styled.src = hero.shots.open; styled.style.cssText = "width:100%;height:100%;display:block";
const flash = el("div", "flash", s91);
function typed(c) {
  let out = "", left = c;
  for (const [s, tag] of P1) { const part = esc(s.slice(0, Math.max(0, left))); left -= s.length; out += tag ? `<${tag}>${part}</${tag}>` : part; if (left <= 0) break; }
  return out;
}

// ── the studio's seven steps (8-24): the bar fills as each step's screen passes, faster towards the end ──
const S0 = 8, H0 = 24, sStudio = el("div", "scene", film);
const STEP_AT = [8.0, 12.5, 15.5, 18.0, 20.0, 22.0, 23.0, 24.0];
const steps = D.studio.map(x => {
  const s = el("div", "scene", sStudio);
  const w = el("div", "win", s); place(w, WIN);
  const im = el("img", "cover", w); im.src = x.img;
  return { s, w, im };
});
const bar = el("div", "steps", sStudio);
const segs = D.studio.map((x, i) => el("div", "st", bar, `<i></i><span>${i + 1} ${esc(x.k)}</span>`));

// ── one tool (24-37), with the camera: types the query, the count, the paragraphs tab, the citation, Copy citation ──
const R0 = 37, HERO_LEN = R0 - H0, sHero = el("div", "scene", film);
const hw = win(sHero, WIN);
const B = hero.boxes || {};
const typing = (hero.shots.typing || []).filter(Boolean);
const dtT = Math.min(0.22, 1.2 / Math.max(1, typing.length));
const T_TYPE = 1.5, T_ENTER = B.input && typing.length ? T_TYPE + typing.length * dtT + 0.15 : 0.8;
const ci = mid(B.input), cc = mid(B.count), cb = mid(B.tab), ct = mid(B.cite), cp = mid(B.copy);
const camMoves = [], curMoves = [], clicks = [];
if (ci && typing.length) {
  curMoves.push({ a: 0.3, b: 1.0, to: { x: B.input[0] + Math.min(0.05, B.input[2] * 0.25), y: ci[1] } });
  clicks.push(1.1);
  camMoves.push({ a: 0.8, b: 1.4, to: { s: 1.8, x: ci[0], y: ci[1] } });
  curMoves.push({ a: T_ENTER + 0.1, b: T_ENTER + 0.7, to: { x: 0.93, y: 0.2 } });
}
camMoves.push({ a: T_ENTER, b: T_ENTER + 0.6, to: { s: 1, x: 0.5, y: 0.5 } });
let tq = T_ENTER + 0.7, T_LIST = null;
if (cc) { camMoves.push({ a: tq, b: tq + 0.6, to: { s: 2.0, x: cc[0], y: cc[1] } }); tq += 1.5; }
if (cb && hero.shots.list) {   // the paragraphs are on another tab: the cursor opens it
  camMoves.push({ a: tq, b: tq + 0.6, to: { s: 1.3, x: cb[0], y: cb[1] } });
  curMoves.push({ a: tq, b: tq + 0.6, to: { x: cb[0], y: cb[1] } });
  clicks.push(tq + 0.7); T_LIST = tq + 0.8; tq += 1.1;
} else if (hero.shots.list) T_LIST = tq;
const T_CITE = tq, T_CLICK = T_CITE + 1.6;
if (ct) camMoves.push({ a: T_CITE, b: T_CITE + 0.6, to: { s: 1.7, x: ct[0], y: ct[1] } });
if (ct && cp) {
  camMoves.push({ a: T_CITE + 0.8, b: T_CITE + 1.4, to: { s: 1.45, x: (ct[0] + cp[0]) / 2, y: (ct[1] + cp[1]) / 2 } });
  curMoves.push({ a: T_CITE + 0.8, b: T_CITE + 1.4, to: { x: cp[0], y: cp[1] } });
  clicks.push(T_CLICK);
}
const ACT_END = (cp ? T_CLICK : T_CITE) + 0.7;
const U_SRC = D.source ? Math.max(7.6, ACT_END) : 99, U_BACK = D.source ? Math.min(U_SRC + 4.2, HERO_LEN - 0.6) : 99;
const heroFrames = [[0, hw.img(hero.shots.open)]];
if (B.input) typing.forEach((src, i) => heroFrames.push([T_TYPE + i * dtT, hw.img(src)]));
if (hero.shots.results) heroFrames.push([T_ENTER + 0.1, hw.img(hero.shots.results)]);
if (hero.shots.list && T_LIST != null) heroFrames.push([T_LIST, hw.img(hero.shots.list)]);
if (hero.shots.copied && cp) heroFrames.push([T_CLICK + 0.1, hw.img(hero.shots.copied)]);
if (D.source) camMoves.push({ a: U_BACK, b: U_BACK + 0.5, to: { s: 1, x: 0.5, y: 0.5 } });
else camMoves.push({ a: ACT_END, b: HERO_LEN, to: { s: 1.06, x: 0.5, y: 0.4 } });
camMoves.sort((m1, m2) => m1.a - m2.a);
const cur = el("div", "cursor", sHero, CURSOR);
const rip = el("div", "ripple", sHero);
const heroBand = band(sHero, `Tool 01 / ${pad2(N)}`, esc(hero.title), by(hero));
const veil = el("div", "veil", sHero), src = el("div", "source", sHero);
if (D.source) {
  const S = D.source, url = S.url.replace(/^https?:\/\//, "");
  const mark = t => esc(t).replace(new RegExp(rx(esc(Q)), "gi"), m => `<mark>${m}</mark>`);
  src.innerHTML = `<div class="label">The paragraph in the file, word for word</div>` +
    `<div class="q">${esc(S.before)}${S.matched ? mark(S.text) : esc(S.text)}${esc(S.after)}</div>` +
    `<div class="c">${esc(S.symbol)}, para. ${esc(String(S.paragraph))}<span> · ${esc(url)}</span></div>` +
    `<div class="s">${esc(S.short_title)}</div>`;
}
const srcParts = [...src.children];

// ── the room (37-56): 1 -> 4 -> all; every other tool with the same query, under the three principles; all again ──
const sRoom = el("div", "scene", film);
function grid(n, area, gap = 20) {
  const cols = Math.ceil(Math.sqrt(n)), rows = Math.ceil(n / cols);
  const w = Math.min((area.w - (cols - 1) * gap) / cols, ((area.h - (rows - 1) * gap) / rows) * 16 / 9), h = w * 9 / 16;
  const x0 = area.x + (area.w - (cols * w + (cols - 1) * gap)) / 2, y0 = area.y + (area.h - (rows * h + (rows - 1) * gap)) / 2;
  return Array.from({ length: n }, (_, i) => ({ x: x0 + (i % cols) * (w + gap), y: y0 + Math.floor(i / cols) * (h + gap), w, h }));
}
const G = grid(N + 1, { x: 120, y: 160, w: 1680, h: 760 });
const L4 = N >= 4 ? grid(4, { x: 240, y: 90, w: 1440, h: 840 }, 28) : null;
const tiles = apps.map(a => {
  const t = el("div", "tile", sRoom);
  el("img", "", t).src = a.shots.list || a.shots.results || a.shots.open;
  el("div", "nm", t, esc(a.title));
  return t;
});
const textTile = el("div", "tile text", sRoom, `<div class="n">${N} ${N === 1 ? "tool" : "tools"}</div><div class="d">${where}</div>`);
tiles.push(textTile);
const kicker = el("div", "kicker", sRoom);
const recap = el("div", "recap", sRoom, PRINCIPLES.map((p, i) => `<span><b>${i + 1}</b> ${p}</span>`).join(""));
const others = apps.slice(1);
const SC0 = 41.0, SC_MAX = 12.5;   // the cuts end by 53.5: the grid holds the last two and a half seconds
const slot = others.length ? ([3, 2.5, 2, 1.5, 1, 0.75, 0.5].find(x => others.length * x <= SC_MAX) || SC_MAX / others.length) : 0;
const SCE = SC0 + others.length * slot;
const PT = D.principles || [44, 47, 50];
const chapter = t => PT.filter(x => t >= x).length;   // 0 before the first principle is said, then 1, 2, 3
const cuts = others.map((a, j) => {
  const s = el("div", "scene", sRoom);
  const w = win(s, WIN);
  w.img(a.shots.list || a.shots.results || a.shots.open).style.display = "block";
  const bx = a.boxes || {}, a0 = SC0 + j * slot, ch = chapter(a0 + slot / 2);
  // the camera shows what the principle of the moment is about: the count, the paragraph, the symbol that links to it
  const f = (ch <= 1 ? (a.shots.list ? null : mid(bx.count)) : ch === 2 ? mid(bx.mark) || mid(bx.cite) : mid(bx.cite)) || mid(bx.cite) || mid(bx.count) || [0.5, 0.35];
  const chip = a.count != null ? `“${esc(Q)}” → ${a.count} ${a.count === 1 ? "paragraph" : "paragraphs"}` : "";
  band(s, `Tool ${pad2(j + 2)} / ${pad2(N)}`, esc(a.title), by(a), chip);
  return { s, w, f, a0 };
});
const banner = el("div", "principle", sRoom);
const finale = D.sameCount != null ? `“${esc(Q)}”: ${D.sameCount} paragraphs, in every tool` : `“${esc(Q)}”, in every tool`;

// ── the numbers (56-74) ──
const C0 = 56, C1 = 74, sNum = el("div", "scene", film);
const LOOK = ["paper", "dark", "red", "dark", "paper", "red"];
const fmt = (v, dec) => dec ? v.toFixed(dec) : Math.round(v).toLocaleString("en-US");
const per = (C1 - C0) / Math.max(1, D.cards.length);
const cards = D.cards.map((c, i) => {
  const s = el("div", `card ${LOOK[i % LOOK.length]}`, sNum);
  const head = el("div", "head", s, `Today in numbers · ${i + 1}/${D.cards.length}`);
  const parts = { s, c, head, a: C0 + Math.round(i * per * 2) / 2, nums: [] };
  if (c.split) {
    el("div", "lab", s, esc(c.label)).style.marginTop = "30px";
    const g = el("div", "split", s);
    c.split.forEach(x => {
      const col = el("div", "", g);
      el("div", "m", col, esc(x.label));
      el("div", "o", col, [x.origin, x.weights ? x.weights + " weights" : "", x.host].filter(Boolean).map(esc).join(" · "));
      parts.nums.push([el("div", "big", col, "0"), x.n, 0]);
      if (x.secs) el("div", "s", col, `a new tool in ${Math.round(x.secs)} s (median)`);
    });
    parts.rest = [...s.children].slice(1);
  } else {
    parts.nums.push([el("div", "big", s, "0"), c.n, c.dec || 0]);
    parts.rest = [el("div", "lab", s, esc(c.label)), el("div", "note", s, esc(c.note || ""))];
  }
  return parts;
});
cards.forEach((c, i) => { c.b = i + 1 < cards.length ? cards[i + 1].a : C1; });

// ── who built what (74-84), the end card (84-90) ──
const E0 = 84, sCast = el("div", "scene", film), sEnd = el("div", "scene", film);
el("div", "kicker", sCast, "Built in this room").style.cssText = "left:120px;top:60px";
const cols = N <= 6 ? 2 : N <= 12 ? 3 : 4;
const cast = el("div", "cast", sCast); cast.style.gridTemplateColumns = `repeat(${cols}, 1fr)`;
if (N > 12) cast.style.rowGap = "22px";
const castCells = apps.map(a => el("div", "c", cast, `<div class="t">${esc(a.title)}</div><div class="b">${by(a)}</div>`));
el("div", "label abs", sEnd, where).style.cssText = "left:120px;top:120px";
const endBig = el("div", "abs serif", sEnd, "Find it. Cite it. Check it.");
endBig.style.cssText = "left:120px;top:180px;font-size:124px;line-height:1.05;font-weight:500;white-space:nowrap";
const endRule = el("div", "abs", sEnd); endRule.style.cssText = "left:124px;top:360px;width:560px;height:4px;background:var(--accent);transform-origin:0 50%";
const endList = el("div", "abs endlist", sEnd, PRINCIPLES.map((p, i) => `<div><b>${i + 1}</b>${p}</div>`).join(""));
endList.style.cssText = "left:124px;top:400px";
const endThanks = el("div", "abs serif", sEnd, esc(D.thanks || "")); endThanks.style.cssText = "left:124px;top:690px;font-size:36px;color:var(--ink)";
const endSmall = el("div", "abs mono", sEnd, [D.voiced, "film made in code with AI assistance (Claude)", "music made in code"].filter(Boolean).map(esc).join(" · "));
endSmall.style.cssText = `left:124px;top:${D.thanks ? 750 : 700}px;font-size:22px;color:var(--quiet);letter-spacing:.02em`;

// ── subtitles, over everything ──
const subs = el("div", "subs", film), subCap = el("span", "cap", subs);
const black = el("div", "black", film);

function seek(t) {
  t = clamp(t, 0, DUR - 1 / 30);
  show(s91, t < S0); show(sStudio, t >= S0 && t < H0); show(sHero, t >= H0 && t < R0);
  show(sRoom, t >= R0 && t < C0); show(sNum, t >= C0 && t < C1); show(sCast, t >= C1 && t < E0); show(sEnd, t >= E0);

  if (t < S0) {   // 1991: the page types itself, the tool without styles, then its look comes back and it moves into a window
    show(page91, t < 4.0);
    p1.innerHTML = typed(Math.floor(P1LEN * seg(t, 0.4, 3.0)));
    p2.style.visibility = t >= 3.2 ? "visible" : "hidden";
    show(plain, t >= 4.0 && t < 6.0); show(tag91, t >= 4.0 && t < 6.0);
    show(styledBox, t >= 6.0);
    const p = E.inOut(seg(t, 6.6, 7.8));
    place(styledBox, mix(FULL, WIN, p));
    styledBox.style.borderRadius = 14 * p + "px";
    styledBox.style.boxShadow = p > 0 ? `0 40px 110px rgba(0,0,0,${0.65 * p})` : "none";
    flash.style.opacity = t >= 6.0 ? 0.75 * (1 - seg(t, 6.0, 6.35)) : 0;
  }

  if (t >= S0 && t < H0) {   // the seven steps
    const i = clamp(STEP_AT.findIndex((a, k) => t >= a && t < STEP_AT[k + 1]), 0, steps.length - 1), u = t - STEP_AT[i], d = STEP_AT[i + 1] - STEP_AT[i];
    steps.forEach((x, k) => show(x.s, k === i));
    const st = steps[i];
    st.im.style.transform = `scale(${lerp(1, 1.05, E.inOutSine(seg(u, 0, d)))})`; st.im.style.transformOrigin = "50% 18%";
    st.w.style.transform = `translateY(${(1 - E.outCubic(seg(u, 0, 0.3))) * 20}px)`;
    segs.forEach((g, k) => {
      const fill = k < i ? 1 : k === i ? E.outCubic(seg(u, 0, Math.min(0.8, d))) : 0;
      g.firstChild.style.transform = `scaleX(${fill})`;
      g.className = "st" + (k < i ? " done" : k === i ? " now" : "");
    });
  }

  if (t >= H0 && t < R0) {   // one tool, with the camera
    const u = t - H0;
    let on = heroFrames[0][1];
    for (const [a, im] of heroFrames) if (u >= a) on = im;
    heroFrames.forEach(([, im]) => { im.style.display = im === on ? "block" : "none"; });
    const c = follow(camMoves, u, { s: 1, x: 0.5, y: 0.5 });
    const v = aim(hw.inner, WIN, c.s, c.x, c.y);
    const k = follow(curMoves, u, { x: 0.6, y: 1.1 });
    const cx = WIN.x + v.tx + k.x * WIN.w * v.s, cy = WIN.y + v.ty + k.y * WIN.h * v.s;
    cur.style.transform = `translate(${cx - 5.5}px,${cy - 3.7}px)`;
    cur.style.opacity = curMoves.length && u >= 0.25 && u < Math.min(U_SRC, ACT_END + 0.3) && cy < WIN.y + WIN.h ? 1 : 0;
    const last = clicks.filter(a => u >= a).pop();
    if (last != null && u < last + 0.5) {
      const p = seg(u, last, last + 0.5);
      rip.style.display = "block"; rip.style.left = cx + "px"; rip.style.top = cy + "px";
      rip.style.transform = `scale(${lerp(0.3, 1.4, E.outCubic(p))})`; rip.style.opacity = 0.9 * (1 - p);
    } else rip.style.display = "none";
    rise(heroBand, u, 0.2, 12);
    const vs = D.source ? Math.min(seg(u, U_SRC, U_SRC + 0.4), 1 - seg(u, U_BACK - 0.3, U_BACK)) : 0;
    veil.style.opacity = vs; show(veil, vs > 0); show(src, vs > 0);
    srcParts.forEach((e, i) => rise(e, u, U_SRC + 0.2 + i * 0.3, 22));
    src.style.opacity = vs;
  }

  if (t >= R0 && t < C0) {   // the room
    const inCut = others.length && t >= SC0 && t < SCE;
    tiles.forEach((tl, i) => {
      let r = G[i], op = 1, sc = 1;
      if (t < SC0) {
        if (i === 0) r = L4 ? (t < 39.0 ? mix(WIN, L4[0], E.inOut(seg(t, R0, 38.2))) : mix(L4[0], G[0], E.inOut(seg(t, 39.0, 40.2)))) : mix(WIN, G[0], E.inOut(seg(t, R0, 38.2)));
        else if (L4 && i < 4) {
          const a = 37.6 + 0.12 * i; op = E.outCubic(seg(t, a, a + 0.5)); sc = lerp(0.94, 1, op);
          r = mix(L4[i], G[i], E.inOut(seg(t, 39.0, 40.2)));
        } else {
          const a = (L4 ? 39.4 : 37.6) + 0.04 * (i - (L4 ? 4 : 1)); op = E.outCubic(seg(t, a, a + 0.4)); sc = lerp(0.92, 1, op);
        }
      } else {
        const a = SCE + 0.02 * i; op = E.outCubic(seg(t, a, a + 0.3)); sc = lerp(0.96, 1, op);
      }
      place(tl, r); tl.style.opacity = op; tl.style.transform = `scale(${sc})`;
      tl.style.display = inCut ? "none" : "block";
    });
    textTile.style.display = inCut ? "none" : "flex";
    kicker.style.display = inCut ? "none" : "block";
    kicker.innerHTML = t < SC0 ? "Every tool on the wall" : finale;
    rise(kicker, t, t < SC0 ? 37.8 : SCE + 0.2, 14);
    recap.style.display = !inCut && t >= SCE ? "flex" : "none";
    rise(recap, t, SCE + 0.5, 10);
    cuts.forEach(c => {
      const on = inCut && t >= c.a0 && t < c.a0 + slot;
      show(c.s, on);
      if (on) aim(c.w.inner, WIN, lerp(1.12, 1.22, seg(t, c.a0, c.a0 + slot)), c.f[0], c.f[1]);
    });
    const ch = chapter(t);   // the principle being said, as a big numbered caption over the cuts
    banner.style.display = inCut && ch > 0 ? "flex" : "none";
    if (inCut && ch > 0) {
      banner.innerHTML = `<b>${ch}</b><span>${PRINCIPLES[ch - 1]}</span>`;
      const p = E.outCubic(seg(t, PT[ch - 1], PT[ch - 1] + 0.35));
      banner.style.opacity = p; banner.style.transform = `translateX(${(1 - p) * -30}px)`;
    }
  }

  if (t >= C0 && t < C1) {   // the day in numbers, one card at a time, each on the beat
    cards.forEach(c => {
      const on = t >= c.a && t < c.b; show(c.s, on);
      if (!on) return;
      const u = t - c.a;
      c.nums.forEach(([e, n, dec]) => { e.textContent = fmt(n * E.outCubic(seg(u, 0.1, 1.0)), dec); });
      c.head.style.opacity = E.outCubic(seg(u, 0, 0.4));
      c.rest.forEach((e, i) => rise(e, u, 0.25 + i * 0.25, 20));
    });
  }

  if (t >= C1 && t < E0) castCells.forEach((e, i) => rise(e, t, C1 + 0.2 + i * 0.07, 20));

  if (t >= E0) {
    const u = t - E0;
    endBig.style.opacity = E.outCubic(seg(u, 0, 0.5));
    endBig.style.transform = `translateY(${(1 - E.outCubic(seg(u, 0, 0.7))) * 24}px)`;
    endRule.style.transform = `scaleX(${E.outCubic(seg(u, 0.4, 1.0))})`;
    [...endList.children].forEach((e, i) => rise(e, u, 0.7 + i * 0.25, 14));
    endThanks.style.opacity = E.outCubic(seg(u, 1.6, 2.1));
    endSmall.style.opacity = E.outCubic(seg(u, 1.9, 2.4));
  }

  const S = (D.subs || []).find(x => t >= x.start && t < x.end);
  show(subs, !!S);
  if (S) { subCap.textContent = S.text; subs.style.opacity = Math.min(seg(t, S.start, S.start + 0.12), 1 - seg(t, S.end - 0.08, S.end)); }
  black.style.opacity = seg(t, DUR - 1.2, DUR - 0.1);
}
window.seek = seek;
window.READY = (async () => {
  await document.fonts.ready;
  await Promise.all([...document.images].map(i => i.decode().catch(() => {})));
  const q = new URLSearchParams(location.search);
  seek(q.has("t") ? parseFloat(q.get("t")) : 0);
  return true;
})();
