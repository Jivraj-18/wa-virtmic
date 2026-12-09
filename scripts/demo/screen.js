// Nova's "eyes and hand" inside the demo tab (no screenshots, no video): a compact text map of what is on screen,
// built from the DOM + geometry, plus a visible cursor / highlight overlay for the people watching the shared tab.
// Injected on every document (Page.addScriptToEvaluateOnNewDocument) and re-injected on demand; idempotent.
(() => {
  if (window.__nova && window.__nova.v === 2) return;   // bump on every change: a tab keeps the old copy otherwise
  const ids = new WeakMap(), byId = new Map();
  let next = 1;
  const OVERLAY = "nova-overlay";
  const INTERACTIVE_ROLES = /^(button|link|tab|menuitem|menuitemcheckbox|menuitemradio|checkbox|radio|switch|option|combobox|textbox|searchbox|slider|spinbutton|treeitem)$/;
  const LANDMARKS = { HEADER: "HEADER", NAV: "NAV", MAIN: "MAIN", ASIDE: "SIDE", FOOTER: "FOOTER", DIALOG: "DIALOG" };
  const ROLE_LANDMARK = { banner: "HEADER", navigation: "NAV", main: "MAIN", complementary: "SIDE",
                          contentinfo: "FOOTER", dialog: "DIALOG", alertdialog: "DIALOG", menu: "MENU", listbox: "MENU" };

  const clean = (s, n = 80) => { s = (s || "").replace(/\s+/g, " ").trim(); return s.length > n ? s.slice(0, n - 1) + "…" : s; };
  const norm = s => (s || "").toLowerCase().normalize("NFKD").replace(/[^\p{L}\p{N}]+/gu, " ").trim();

  function idOf(el) {
    let i = ids.get(el);
    if (!i) { i = next++; ids.set(el, i); byId.set(i, new WeakRef(el)); }
    return i;
  }
  function el(i) { const r = byId.get(+i); const e = r && r.deref(); return e && e.isConnected ? e : null; }

  function hidden(e) {
    if (e.id === OVERLAY || e.closest("#" + OVERLAY)) return true;
    if (e.closest("[aria-hidden=true],[inert]")) return true;
    const s = getComputedStyle(e);
    if (s.display === "none" || s.visibility === "hidden" || +s.opacity === 0) return true;
    const r = e.getBoundingClientRect();
    return r.width < 2 && r.height < 2 && s.overflow !== "visible";
  }

  function role(e) {
    const r = e.getAttribute("role");
    if (r) return r;
    const t = e.tagName;
    if (t === "A" && e.hasAttribute("href")) return "link";
    if (t === "BUTTON" || t === "SUMMARY") return "button";
    if (t === "SELECT") return "combobox";
    if (t === "TEXTAREA") return "textbox";
    if (t === "INPUT") {
      const ty = (e.type || "text").toLowerCase();
      if (ty === "hidden") return null;
      if (["button", "submit", "reset", "image"].includes(ty)) return "button";
      if (ty === "checkbox" || ty === "radio") return ty;
      if (ty === "range") return "slider";
      if (ty === "search") return "searchbox";
      return "textbox";
    }
    if (/^H[1-6]$/.test(t)) return "heading";
    if (e.isContentEditable && !e.parentElement?.isContentEditable) return "textbox";
    if (e.hasAttribute("onclick") || (e.tabIndex >= 0 && getComputedStyle(e).cursor === "pointer")) return "button";
    return null;
  }

  function name(e) {
    const al = e.getAttribute("aria-label");
    if (al) return clean(al);
    const lb = e.getAttribute("aria-labelledby");
    if (lb) { const t = lb.split(/\s+/).map(x => document.getElementById(x)?.innerText || "").join(" "); if (t.trim()) return clean(t); }
    if (e.labels && e.labels.length) return clean(e.labels[0].innerText);
    const t = e.tagName;
    if (t === "INPUT" && ["button", "submit", "reset"].includes(e.type)) return clean(e.value);
    if (t === "IMG") return clean(e.alt);
    const txt = clean(e.innerText || e.textContent, 80);
    if (txt) return txt;
    const img = e.querySelector("img[alt],svg[aria-label],[title]");
    const n = clean(e.title || e.placeholder || img?.alt || img?.getAttribute("aria-label") || img?.title || "");
    if (n || t !== "A") return n;
    try { const u = new URL(e.href); return clean(u.pathname === "/" ? u.hostname : u.pathname.split("/").filter(Boolean).pop(), 30); } catch (x) { return ""; }
  }

  function state(e, r) {
    const s = [];
    if (e.disabled || e.getAttribute("aria-disabled") === "true") s.push("disabled");
    if (e.checked || e.getAttribute("aria-checked") === "true") s.push("checked");
    const ex = e.getAttribute("aria-expanded"); if (ex) s.push(ex === "true" ? "open" : "closed");
    if (e.getAttribute("aria-selected") === "true") s.push("selected");
    const cur = e.getAttribute("aria-current"); if (cur && cur !== "false") s.push("current");
    if (document.activeElement === e) s.push("focused");
    if (r === "textbox" || r === "searchbox" || r === "combobox" || r === "slider") {
      let v = e.tagName === "SELECT" ? (e.selectedOptions[0]?.text || "") : (e.value ?? e.innerText ?? "");
      if (e.type === "password") v = v ? "•••" : "";
      s.push(`="${clean(v, 40)}"`);
      if (!v && e.placeholder) s.push(`placeholder "${clean(e.placeholder, 30)}"`);
      if (e.tagName === "SELECT") s.push("options " + clean([...e.options].map(o => o.text).join("/"), 60));
    }
    return s;
  }

  // 3x3 grid word of a point in the viewport ("top-right"), what a presenter would say
  function where(r) {
    const W = innerWidth, H = innerHeight, x = r.left + r.width / 2, y = r.top + r.height / 2;
    const v = y < H / 3 ? "top" : y > 2 * H / 3 ? "bottom" : "";
    const h = x < W / 3 ? "left" : x > 2 * W / 3 ? "right" : "";
    return v && h ? `${v}-${h}` : v || h || "center";
  }

  function visibleIn(r) { return r.bottom > 0 && r.right > 0 && r.top < innerHeight && r.left < innerWidth; }

  const c0 = (t, x) => clean(t) === name(x);   // the cell that only holds the control itself
  function table(e) {
    const rows = [...e.rows || e.querySelectorAll("[role=row]")];
    if (!rows.length) return null;
    const cells = row => { const a = [...(row.cells || row.querySelectorAll("[role=cell],[role=gridcell],[role=columnheader]"))].map(c => clean(c.innerText, 24));
      while (a.length && !a[a.length - 1]) a.pop(); return a; };
    const cap = e.caption ? clean(e.caption.innerText, 40) : name(e).slice(0, 40);
    const out = [`table${cap ? ` "${cap}"` : ""} ${rows.length} rows: ${cells(rows[0]).join(" | ")}`];
    for (const row of rows.slice(1, 4)) out.push("  " + cells(row).join(" | "));
    if (rows.length > 4) out.push(`  … ${rows.length - 4} more`);
    return out;
  }

  const INLINE = /^(A|SPAN|B|I|EM|STRONG|CODE|SUP|SUB|SMALL|ABBR|BR|KBD|MARK|TIME|Q|S|U|BDI|BDO|CITE|DFN|VAR|WBR)$/;
  const BLOCKY = "div,p,ul,ol,table,section,article,h1,h2,h3,h4,h5,h6,button,input,select,textarea,img,svg,[role=button],[role=link]:not(a)";
  // a paragraph-like element: running text with only inline tags inside (a <p>, a note <div>, a list item)
  function prose(c) {
    if (/^(P|LI|DD|DT|BLOCKQUOTE|FIGCAPTION)$/.test(c.tagName)) return !c.querySelector(BLOCKY);
    let own = false;
    for (const n of c.childNodes) if (n.nodeType === 3 && n.textContent.trim().length > 1) { own = true; break; }
    return own && c.children.length > 0 && [...c.children].every(x => INLINE.test(x.tagName) && !x.querySelector(BLOCKY));
  }

  // Walk the DOM once. Every item: {id?, kind, text, region, vis: -1 above / 0 on screen / 1 below, r}.
  // Far off-screen subtrees (> FAR screens away) are not walked: only their headings are noted (big pages, ~ms).
  // visibleOnly: on-screen things only (speech following, many times a second).
  function collect(opts = {}) {
    const items = [], seenText = new Set();
    const H = innerHeight, far = opts.visibleOnly ? 0 : H * 2;
    function walk(e, region) {
      for (const c of e.children) {
        if (c.id === OVERLAY || /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|OPTION|OPTGROUP|DATALIST|svg)$/.test(c.tagName)) continue;
        const r = c.getBoundingClientRect();
        if (r.height > 0 && (r.top > H + far || r.bottom < -far)) {
          if (!opts.visibleOnly) {
            const dir = r.top > H ? 1 : -1;
            for (const h of c.querySelectorAll("h1,h2,h3,[role=heading]")) {
              if (h.closest("[aria-hidden=true]")) continue;
              const t = clean(h.innerText || h.textContent, 60);
              if (t) items.push({ id: idOf(h), kind: "heading", lvl: +h.tagName.slice(1) || 2, text: t, region, vis: dir, r: h.getBoundingClientRect() });
            }
          }
          continue;
        }
        if (hidden(c)) continue;
        const ro = role(c);
        let reg = region;
        const lm = ROLE_LANDMARK[c.getAttribute("role")] || LANDMARKS[c.tagName] || (c.tagName === "DIALOG" && c.open ? "DIALOG" : null);
        if (lm) reg = lm;
        let vis = r.bottom <= 0 ? -1 : r.top >= H ? 1 : 0;
        if (vis === 0 && (r.right <= 0 || r.left >= innerWidth)) vis = 2;   // scrolled sideways (carousels)
        if (opts.visibleOnly && vis !== 0 && r.height > 0 && getComputedStyle(c).overflow !== "visible") continue;
        if (c.tagName === "TABLE" || c.getAttribute("role") === "table" || c.getAttribute("role") === "grid") {
          const t = table(c);
          if (t) { items.push({ kind: "table", text: t, region: reg, vis, r }); }
          // still look for buttons/links inside rows (e.g. "Edit"), but not their text
          c.querySelectorAll("a[href],button,input,select,[role=button],[role=link]").forEach(x => {
            if (hidden(x)) return;
            const xr = x.getBoundingClientRect();
            const tr = x.closest("tr,[role=row]");
            const cell0 = tr ? clean([...(tr.cells || tr.children)].map(c => c.innerText).find(t => t && t.trim() && !c0(t, x)) || "", 30) : "";
            items.push({ id: idOf(x), kind: role(x) || "button", text: name(x), st: state(x, role(x)), region: reg,
                         vis: xr.bottom <= 0 ? -1 : xr.top >= H ? 1 : 0, r: xr, inTable: true, row: cell0 });
          });
          continue;
        }
        if (ro && (INTERACTIVE_ROLES.test(ro) || ro === "heading")) {
          const nm = name(c);
          if (ro === "heading") {
            const lvl = +(c.getAttribute("aria-level") || c.tagName.slice(1)) || 2;
            if (nm) items.push({ id: idOf(c), kind: "heading", lvl, text: nm, region: reg, vis, r });
            continue;
          }
          items.push({ id: idOf(c), kind: ro, text: nm, st: state(c, ro), region: reg, vis, r });
          if (!["combobox", "textbox"].includes(ro)) continue;   // don't repeat a button's inner text
        }
        // prose (a paragraph / list item with only inline content): one line of its full text, its links after it;
        // the links are still items (find / click / speech following) but not printed again
        if (prose(c)) {
          const t = clean(c.innerText, 180), key = t.toLowerCase();
          if (t.length > 1 && !seenText.has(key)) {
            seenText.add(key);
            const links = [...c.querySelectorAll("a[href]")].map(a => ({ id: idOf(a), kind: "link", text: name(a), region: reg, vis,
                                                                       r: a.getBoundingClientRect(), inline: true }));
            items.push({ kind: "text", text: t, region: reg, vis, r, links });
            items.push(...links);
          }
          continue;
        }
        // own text (direct text nodes): labels, numbers on cards, short spans
        let own = "";
        for (const n of c.childNodes) if (n.nodeType === 3) own += n.textContent;
        own = clean(own, 140);
        const labelsControl = c.tagName === "LABEL" && (c.control || c.querySelector("input,select,textarea"));
        if (own.length > 1 && !labelsControl && !/^[\p{P}\s]+$/u.test(own)) {
          const key = own.toLowerCase();
          if (!seenText.has(key)) { seenText.add(key); items.push({ kind: "text", text: own, region: reg, vis, r }); }
        } else if (c.tagName === "IMG" && c.alt) {
          items.push({ kind: "img", text: clean(c.alt, 60), region: reg, vis, r });
        }
        if (c.shadowRoot) walk(c.shadowRoot, reg);
        walk(c, reg);
      }
    }
    walk(document.body || document.documentElement, "PAGE");
    return items;
  }

  function line(it, pos) {
    if (it.kind === "heading") return `${"#".repeat(Math.min(it.lvl, 3))} ${it.text}`;
    if (it.kind === "text") return it.text + (it.links && it.links.length ?
      "  → " + it.links.slice(0, 4).map(l => `[${l.id}] ${clean(l.text, 28)}`).join(" · ") + (it.links.length > 4 ? ` +${it.links.length - 4}` : "") : "");
    if (it.kind === "img") return `image "${it.text}"`;
    if (it.kind === "table") return it.text.join("\n");
    const st = it.st && it.st.length ? " " + it.st.join(" ") : "";
    return `[${it.id}] ${it.kind} "${it.text}"${it.row ? ` (row "${it.row}")` : ""}${st}${pos ? " @" + where(it.r) : ""}`;
  }
  // one short token for a nav / header / sidebar item: "[13] Code*", "[2] btn Products▸", "[7] input Search=''"
  const SHORT = { link: "", button: "btn ", tab: "tab ", menuitem: "item ", textbox: "input ", searchbox: "search ", combobox: "pick ", checkbox: "check ", radio: "radio ", switch: "switch " };
  function compact(it) {
    if (it.kind === "heading") return "# " + clean(it.text, 40);
    if (it.kind === "text" && it.links && it.links.length && it.text.length <= 60)    // a menu item: its links
      return it.links.map(l => `[${l.id}] ${clean(l.text, 32)}`).join(" · ");
    if (it.kind === "text") return it.text.length <= 40 ? it.text : null;
    if (it.kind === "img" || it.kind === "table") return null;
    const st = it.st || [];
    const f = (st.includes("current") || st.includes("selected") ? "*" : "") + (st.includes("checked") ? "✓" : "") +
              (st.includes("closed") ? "▸" : st.includes("open") ? "▾" : "") + (st.includes("disabled") ? " (off)" : "");
    const v = st.find(x => x.startsWith("="));
    return `[${it.id}] ${SHORT[it.kind] ?? it.kind + " "}${clean(it.text, 32)}${f}${v ? v : ""}`;
  }

  // The screen map, what a presenter sees: popup first, the MAIN content in full lines, menus / nav / sidebars as
  // one compact line each, then what's above / below the fold. maxChars bounds it: main lines are cut last-first.
  function snapshot(opts = {}) {
    const max = opts.maxChars || 2500;
    const items = collect();
    const sh = document.documentElement.scrollHeight, y = scrollY;
    const screens = Math.max(1, Math.round(sh / innerHeight * 10) / 10);
    const pct = sh > innerHeight ? Math.round(y / (sh - innerHeight) * 100) : 0;
    const ae = document.activeElement;
    const head = `"${clean(document.title, 60)}" ${location.href.slice(0, 100)}  view ${innerWidth}x${innerHeight}  ` +
                 `scroll ${pct}% (page = ${screens} screens)` + (ae && ae !== document.body && ae !== document.documentElement ? `  focus [${idOf(ae)}]` : "");
    const entries = [{ s: head, p: 0 }];        // p: priority, higher is dropped first
    const pop = items.filter(i => (i.region === "DIALOG" || i.region === "MENU") && i.vis === 0);
    if (pop.length) {
      entries.push({ s: "POPUP (on top, deal with it first):", p: 1 });
      for (const it of pop) entries.push({ s: "  " + line(it, true), p: 1 });
    }
    const on = items.filter(i => i.vis === 0 && !i.inline && !pop.includes(i));
    const groups = [];
    for (const it of on) {
      const g = groups[groups.length - 1];
      g && g.region === it.region ? g.items.push(it) : groups.push({ region: it.region, items: [it] });
    }
    const hasMain = on.some(i => i.region === "MAIN");
    for (const g of groups) {
      const main = g.region === "MAIN" || (!hasMain && g.region === "PAGE") || g.items.some(i => i.kind === "table");
      if (main) {
        entries.push({ s: g.region, p: 2 });
        for (const it of g.items) entries.push({ s: "  " + line(it, !["heading", "text", "table", "img"].includes(it.kind) && !it.inTable), p: 4 });
      } else {
        const toks = g.items.map(compact).filter(Boolean);
        if (!toks.length) continue;
        let s = g.region + ": ", n = 0;
        for (const t of toks) { if (s.length + t.length > 260) break; s += (n++ ? " · " : "") + t; }
        if (n < toks.length) s += ` · +${toks.length - n} more`;
        entries.push({ s, p: 2 });
      }
    }
    for (const [dir, label] of [[1, "BELOW ↓"], [-1, "ABOVE ↑"]]) {
      const off = items.filter(i => i.vis === dir && (i.kind === "heading" || (i.id && !i.inTable && !i.inline && i.region === "MAIN")));
      if (!off.length) continue;
      const bits = off.slice(0, 12).map(i => i.kind === "heading" ? "# " + clean(i.text, 40) : compact(i));
      entries.push({ s: `${label} ${bits.join(" · ")}${off.length > 12 ? ` · +${off.length - 12} more` : ""}`, p: 3 });
    }
    // fit: drop the lowest-priority lines from the end until it fits
    let total = entries.reduce((a, e) => a + e.s.length + 1, 0), cut = false;
    for (let p = 4; p >= 1 && total > max; p--)
      for (let i = entries.length - 1; i >= 0 && total > max; i--)
        if (entries[i].p === p) { total -= entries[i].s.length + 1; entries[i].gone = true; cut = true; }
    const out = entries.filter(e => !e.gone).map(e => e.s);
    if (cut) out.push("… (more on screen than fits; use read / find)");
    return out.join("\n");
  }

  // Best elements for a query (a label the presenter or client said). Visible + interactive preferred.
  function find(q, opts = {}) {
    const nq = norm(q), qw = nq.split(" ").filter(Boolean);
    if (!qw.length) return [];
    const res = [];
    for (const it of collect()) {
      if (!it.id) continue;
      const nt = norm(it.text + (it.row ? " " + it.row : ""));
      if (!nt) continue;
      let s = 0;
      if (nt === nq) s = 100;
      else if (nt.startsWith(nq) || nq.startsWith(nt) && nt.length > 2) s = 80;
      else if (nt.includes(nq)) s = 70;
      else {
        const tw = new Set(nt.split(" "));
        const hit = qw.filter(w => tw.has(w) || [...tw].some(t => t.length > 3 && (t.startsWith(w) || w.startsWith(t)))).length;
        s = hit ? 60 * hit / Math.max(qw.length, tw.size) : 0;
      }
      if (!s) continue;
      if (it.vis === 0) s += 10;
      if (it.kind !== "heading") s += 5;
      if (it.st && it.st.includes("disabled")) s -= 5;
      if (it.region === "DIALOG") s += 8;
      res.push({ id: it.id, kind: it.kind, text: clean(it.text, 50), score: Math.round(s), visible: it.vis === 0, where: it.vis === 0 ? where(it.r) : it.vis > 0 ? "below" : "above" });
    }
    res.sort((a, b) => b.score - a.score);
    return res.slice(0, opts.limit || 5);
  }

  // Speech following: which visible thing (control or heading) does this spoken phrase name? Longest label that
  // appears as a whole phrase in the words, latest in the sentence wins. No model, ~ms.
  function mentioned(spoken) {
    const ns = " " + norm(spoken) + " ";
    let best = null;
    for (const it of collect({ visibleOnly: true })) {
      if (!it.id || it.vis !== 0) continue;
      const nt = norm(it.text);
      if (nt.length < 3 || nt.split(" ").length > 6) continue;
      const at = ns.lastIndexOf(" " + nt + " ");
      if (at < 0) continue;
      const sc = nt.length * 2 + at / 4 + (it.kind === "heading" ? 0 : 3);
      if (!best || sc > best.sc) best = { id: it.id, kind: it.kind, text: it.text, sc };
    }
    return best;
  }

  // ---- overlay: cursor + highlight + click ripple (visible in the shared tab) --------------------------------
  function overlay() {
    let o = document.getElementById(OVERLAY);
    if (o) return o;
    o = document.createElement("div");
    o.id = OVERLAY;
    o.style.cssText = "position:fixed;inset:0;pointer-events:none;z-index:2147483647;";
    o.innerHTML = `<svg id="nova-cursor" width="22" height="30" viewBox="0 0 22 30" style="position:absolute;left:0;top:0;filter:drop-shadow(0 1px 2px rgba(0,0,0,.4));will-change:transform">
      <path d="M2 2 L2 24 L8 18.5 L12 28 L16 26.3 L12 17 L20 17 Z" fill="#fff" stroke="#111" stroke-width="1.6" stroke-linejoin="round"/></svg>`;
    (document.body || document.documentElement).appendChild(o);
    const p = JSON.parse(sessionStorage.getItem("novaCursor") || "null") || { x: innerWidth / 2, y: innerHeight / 2 };
    cur.x = p.x; cur.y = p.y; place();
    return o;
  }
  const cur = { x: 0, y: 0, anim: 0 };
  // a background tab gets no animation frames: fall back to timers so the cursor still moves (tab capture)
  const frame = f => document.hidden ? setTimeout(() => f(performance.now()), 16) : requestAnimationFrame(f);
  function place() {
    const c = document.getElementById("nova-cursor");
    if (c) c.style.transform = `translate(${cur.x - 2}px,${cur.y - 2}px)`;
    try { sessionStorage.setItem("novaCursor", JSON.stringify({ x: cur.x, y: cur.y })); } catch (e) {}
  }
  // Human-ish motion: eased, slightly curved, duration grows with distance
  function moveTo(x, y, ms) {
    overlay();
    const x0 = cur.x, y0 = cur.y, d = Math.hypot(x - x0, y - y0);
    ms = ms ?? Math.min(900, 220 + d * 0.55);
    const bend = (Math.random() - 0.5) * Math.min(80, d * 0.15);
    const id = ++cur.anim;
    return new Promise(res => {
      if (d < 2) { cur.x = x; cur.y = y; place(); return res(); }
      const t0 = performance.now();
      const step = now => {
        if (id !== cur.anim) return res();          // a newer move took over
        let t = Math.min(1, (now - t0) / ms);
        const e = t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
        const off = Math.sin(Math.PI * e) * bend;
        cur.x = x0 + (x - x0) * e - (y - y0) / (d || 1) * off;
        cur.y = y0 + (y - y0) * e + (x - x0) / (d || 1) * off;
        place();
        t < 1 ? frame(step) : res();
      };
      frame(step);
    });
  }
  function ripple(x, y) {
    const o = overlay(), r = document.createElement("div");
    r.style.cssText = `position:absolute;left:${x - 14}px;top:${y - 14}px;width:28px;height:28px;border-radius:50%;
      border:3px solid rgba(66,133,244,.9);transform:scale(.3);opacity:1;transition:transform .35s ease-out,opacity .45s ease-out`;
    o.appendChild(r);
    requestAnimationFrame(() => { r.style.transform = "scale(1.4)"; r.style.opacity = "0"; });
    setTimeout(() => r.remove(), 600);
  }
  function highlight(i, ms = 1800) {
    let e = el(i); if (!e) return false;
    const tr = e.closest("tr,[role=row]");
    if (tr && role(e) !== "heading") e = tr;             // a control in a table row: show the whole row
    const o = overlay(), r = e.getBoundingClientRect(), b = document.createElement("div");
    b.className = "nova-hl";
    b.style.cssText = `position:absolute;left:${r.left - 6}px;top:${r.top - 6}px;width:${r.width + 12}px;height:${r.height + 12}px;
      border:3px solid #fbbc04;border-radius:8px;box-shadow:0 0 0 4000px rgba(0,0,0,.18),0 0 14px #fbbc04;opacity:0;transition:opacity .25s`;
    o.querySelectorAll(".nova-hl").forEach(x => x.remove());
    o.appendChild(b);
    requestAnimationFrame(() => b.style.opacity = "1");
    setTimeout(() => { b.style.opacity = "0"; setTimeout(() => b.remove(), 300); }, ms);
    return true;
  }

  // Spotlight: show ONLY one element in the shared tab (everything else hidden, the element centred and enlarged
  // to fit) - a tab share can't crop to an element, so the page does it. unspotlight() restores the page.
  const SPOT_ATTR = "data-nova-spot";
  function unspotlight() {
    document.querySelectorAll("[" + SPOT_ATTR + "]").forEach(x => { x.style.removeProperty("transform"); x.style.removeProperty("transform-origin"); x.removeAttribute(SPOT_ATTR); });
    document.getElementById("nova-spot-css")?.remove();
    return true;
  }
  async function spotlight(i) {
    const e = el(i); if (!e) return null;
    unspotlight();
    const st = document.createElement("style"); st.id = "nova-spot-css";
    st.textContent = `html{background:#111!important}[${SPOT_ATTR}=hide]{visibility:hidden!important}[${SPOT_ATTR}=keep]{visibility:visible!important}`;
    document.head.appendChild(st);
    // hide siblings along the path to the element, so only it (and its content) stays visible
    for (let n = e; n && n !== document.body; n = n.parentElement)
      for (const sib of n.parentElement ? n.parentElement.children : [])
        if (sib !== n && sib.id !== OVERLAY && !/^(SCRIPT|STYLE|LINK)$/.test(sib.tagName)) sib.setAttribute(SPOT_ATTR, "hide");
    e.setAttribute(SPOT_ATTR, "keep");
    e.scrollIntoView({ block: "center", inline: "center" });
    await new Promise(r => frame(() => r()));
    const r = e.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) {
      const k = Math.min(innerWidth * 0.92 / r.width, innerHeight * 0.92 / r.height, 2.5);
      const dx = innerWidth / 2 - (r.left + r.width / 2), dy = innerHeight / 2 - (r.top + r.height / 2);
      e.style.transformOrigin = "center center";
      e.style.transform = `translate(${dx}px,${dy}px) scale(${k})`;
    }
    return { w: Math.round(r.width), h: Math.round(r.height) };
  }

  // Where to aim on an element (its centre, clipped to the viewport), after making sure it's on screen
  async function aim(i, scroll = true) {
    const e = el(i); if (!e) return null;
    let r = e.getBoundingClientRect();
    if (scroll && (r.top < 60 || r.bottom > innerHeight - 40 || r.left < 0 || r.right > innerWidth)) {
      e.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });
      await settleScroll(() => { const q = e.getBoundingClientRect(); return q.top * 7919 + q.left; });
      r = e.getBoundingClientRect();
    }
    const x = Math.max(2, Math.min(innerWidth - 2, r.left + Math.min(r.width / 2, 60 + r.width / 4)));
    const y = Math.max(2, Math.min(innerHeight - 2, r.top + r.height / 2));
    return { x: Math.round(x), y: Math.round(y), w: Math.round(r.width), h: Math.round(r.height) };
  }
  // resolves once pos() stops changing for 4 frames (smooth scrolling finished), at most ~1.5 s
  function settleScroll(pos) {
    return new Promise(res => {
      let last = NaN, same = 0, n = 0;
      const tick = () => {
        const p = pos();
        same = p === last ? same + 1 : 0; last = p;
        if (same >= 4 || ++n > 90) return res();
        frame(tick);
      };
      frame(tick);
    });
  }
  async function scroll(dir, amount) {
    const frac = amount || 0.8;
    const dy = dir === "up" ? -innerHeight * frac : dir === "top" ? -scrollY : dir === "bottom" ? document.documentElement.scrollHeight : innerHeight * frac;
    // scroll the main scrolling element; if the page itself doesn't scroll, the biggest scrollable box
    let box = document.scrollingElement;
    if (box.scrollHeight <= innerHeight + 2) {
      box = [...document.querySelectorAll("*")].filter(e => e.scrollHeight > e.clientHeight + 20 && /(auto|scroll)/.test(getComputedStyle(e).overflowY))
        .sort((a, b) => b.clientHeight * b.clientWidth - a.clientHeight * a.clientWidth)[0] || box;
    }
    box.scrollBy({ top: dy, behavior: "smooth" });
    await settleScroll(() => box.scrollTop);
    return true;
  }
  // Resolves when the DOM has been quiet for quietMs (or after maxMs): "the page finished reacting"
  // waits for REAL changes to stop (elements added/removed, things shown/hidden/enabled). Ticking text and style
  // updates (a playhead, a timer, a progress bar) don't count: on a playing audio page they never stop (9 Dec).
  function settle(quietMs = 250, maxMs = 1500) {
    return new Promise(res => {
      let t = setTimeout(done, quietMs);
      const hard = setTimeout(done, maxMs);
      const real = m => m.type === "childList" ? [...m.addedNodes, ...m.removedNodes].some(n => n.nodeType === 1)
                                            : m.type === "attributes" && m.attributeName !== "style";
      // an element that keeps changing (a clock re-rendered 60x a second) is ticking, not settling: ignore it
      // (changes INSIDE nodes that were just added belong to their parent's change, so they count there)
      const hits = new Map(), added = new WeakSet();
      const fresh = n => { for (let i = 0; n && i < 4; i++, n = n.parentNode) if (added.has(n)) return true; return false; };
      const ticking = m => { const c = (hits.get(m.target) || 0) + 1; hits.set(m.target, c); return c > 3; };
      const mo = new MutationObserver(ms => {
        let moved = false;
        for (const m of ms) {
          if (fresh(m.target)) continue;
          if (m.type === "childList") m.addedNodes.forEach(x => added.add(x));
          if (real(m) && !ticking(m)) moved = true;
        }
        if (moved) { clearTimeout(t); t = setTimeout(done, quietMs); }
      });
      mo.observe(document.documentElement, { subtree: true, childList: true, attributes: true,
                                             attributeFilter: ["hidden", "open", "disabled", "aria-hidden", "aria-expanded", "aria-modal"] });
      function done() { mo.disconnect(); clearTimeout(t); clearTimeout(hard); res(true); }
    });
  }
  function setValue(i, v) {   // <select> and sliders: native pickers don't show in a shared tab
    const e = el(i); if (!e) return false;
    if (e.tagName === "SELECT") {
      const o = [...e.options].find(o => norm(o.text) === norm(v)) || [...e.options].find(o => norm(o.text).includes(norm(v)));
      if (!o) return "no option " + v + "; options: " + [...e.options].map(o => o.text).join(", ").slice(0, 200);
      e.value = o.value;
    } else e.value = v;
    e.dispatchEvent(new Event("input", { bubbles: true }));
    e.dispatchEvent(new Event("change", { bubbles: true }));
    return true;
  }
  // What would really get a click at (x, y): null if the element itself, else what covers it (a modal, a banner)
  function covered(i, x, y) {
    const e = el(i); if (!e) return "gone";
    const t = document.elementFromPoint(x, y);
    if (!t || e === t || e.contains(t) || t.contains(e) || (t.control && t.control === e) || (e.labels && [...e.labels].includes(t))) return null;
    const box = t.closest("dialog,[role=dialog],[role=alertdialog],[aria-modal=true]");
    if (box) return `the popup "${clean(name(box) || box.innerText, 40)}"`;
    if (document.querySelector("dialog[open]") && !e.closest("dialog[open]")) return `the open popup "${clean(name(document.querySelector("dialog[open]")), 40)}"`;
    return `${t.tagName.toLowerCase()} "${clean(t.innerText || name(t), 40)}"`;
  }

  function info(i) {
    const e = el(i); if (!e) return null; const ro = role(e), tr = e.closest("tr,[role=row]");
    const row = tr && ro !== "heading" ? clean([...(tr.cells || tr.children)].map(c => c.innerText).find(t => t && t.trim() && !c0(t, e)) || "", 30) : "";
    return { kind: ro, text: name(e), st: state(e, ro), row };
  }
  function read(i, n = 1500) { const e = i ? el(i) : document.querySelector("main") || document.body; return e ? clean(e.innerText, n) : null; }

  window.__nova = { v: 2, snapshot, find, mentioned, moveTo, ripple, highlight, aim, scroll, settle, setValue, spotlight, unspotlight, info, read, covered,
                    cursor: () => ({ x: cur.x, y: cur.y }), overlay };
  if (document.body) overlay(); else addEventListener("DOMContentLoaded", overlay);
})();
