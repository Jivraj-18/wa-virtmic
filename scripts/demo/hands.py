"""Nova's HANDS for screen-share demos: drive one browser tab like a person, see it as TEXT (no screenshots, no video).

The tab is read through the DOM (screen.js): a compact screen map with stable numbers [n] for every control, the
region it sits in (NAV / MAIN / POPUP ...), where on screen ("top-right") and what is above / below the fold.
Actions are REAL input (CDP Input.*: mouse press/release, key events), so any web app reacts as to a person; the
visible cursor, its glide, the click ripple and highlights are an overlay for the people watching the shared tab.

Raw CDP over one websocket (no Playwright / Node): ~10 ms a call, and it can attach to the demo tab while Meet's
own Playwright connection stays on the Meet tab.

    python -m scripts.demo.hands state                  # the screen map
    python -m scripts.demo.hands click "Export"         # by label (fuzzy) or by number: click 5
    python -m scripts.demo.hands repl                   # one command per line on stdin (what a driver uses)
Commands: state [chars] | find <text> | point <t> | click <t> | type <t> <text> [--enter] | press <key>
          | scroll down|up|top|bottom|<t> | highlight <t> | spotlight <t> | unspotlight | select <t> <option> | read [<t>] | back | forward
          | goto <url> | tabs | tab <n|text> | follow <spoken words> | changes
"""
import argparse, asyncio, itertools, json, os, random, re, shlex, sys, time, urllib.request
from pathlib import Path

import websockets

PORT = int(os.environ.get("MAYA_CDP_PORT", "9333"))
JS = (Path(__file__).resolve().parent / "screen.js").read_text()
KEYS = {  # key -> (code, windowsVirtualKeyCode, text)
    "enter": ("Enter", 13, "\r"), "tab": ("Tab", 9, "\t"), "escape": ("Escape", 27, ""), "esc": ("Escape", 27, ""),
    "backspace": ("Backspace", 8, ""), "delete": ("Delete", 46, ""), "space": ("Space", 32, " "),
    "arrowdown": ("ArrowDown", 40, ""), "arrowup": ("ArrowUp", 38, ""), "arrowleft": ("ArrowLeft", 37, ""),
    "arrowright": ("ArrowRight", 39, ""), "down": ("ArrowDown", 40, ""), "up": ("ArrowUp", 38, ""),
    "pagedown": ("PageDown", 34, ""), "pageup": ("PageUp", 33, ""), "home": ("Home", 36, ""), "end": ("End", 35, ""),
}
MODS = {"alt": 1, "ctrl": 2, "control": 2, "meta": 4, "cmd": 4, "shift": 8}


class CDPError(Exception):
    pass


class CDP:
    """One websocket to one target. send() returns the result; events go to listeners."""

    def __init__(self, ws):
        self.ws, self._ids, self._wait, self._listeners = ws, itertools.count(1), {}, []
        self._reader = asyncio.get_running_loop().create_task(self._read())

    @classmethod
    async def connect(cls, url):
        return cls(await websockets.connect(url, max_size=None, ping_interval=None))

    async def _read(self):
        try:
            async for raw in self.ws:
                m = json.loads(raw)
                if "id" in m:
                    f = self._wait.pop(m["id"], None)
                    if f and not f.done():
                        f.set_exception(CDPError(m["error"].get("message", str(m["error"])))) if "error" in m \
                            else f.set_result(m.get("result", {}))
                else:
                    for fn in list(self._listeners):
                        fn(m.get("method"), m.get("params", {}))
        except Exception as e:
            for f in self._wait.values():
                if not f.done():
                    f.set_exception(CDPError(f"connection closed: {e}"))

    async def send(self, method, timeout=15, **params):
        i = next(self._ids)
        f = asyncio.get_running_loop().create_future()
        self._wait[i] = f
        await self.ws.send(json.dumps({"id": i, "method": method, "params": params}))
        return await asyncio.wait_for(f, timeout)

    async def close(self):
        self._reader.cancel()
        await self.ws.close()


def _http(port, path, method="GET"):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method)
    return json.loads(urllib.request.urlopen(req, timeout=5).read())


def list_tabs(port=PORT):
    return [t for t in _http(port, "/json/list") if t.get("type") == "page"]


def _is_meet(t):
    return "meet.google.com" in t.get("url", "")


class Hands:
    def __init__(self, port=PORT, log=None):
        self.port, self.cdp, self.tab, self.last_map = port, None, None, ""
        self.pointed = None           # id the cursor rests on (for "click that")
        self.log = log or (lambda *_: None)

    # ---- connection ------------------------------------------------------------------------------------------
    async def attach(self, which=None, url=None):
        """Attach to a tab: `which` = index or text in its title/url; default the first non-Meet tab (a new one
        if there is none). `url` = navigate there."""
        tabs = list_tabs(self.port)
        t = None
        if which is not None and str(which).strip():
            w = str(which).strip()
            t = next((x for x in tabs if x["id"] == w), None)   # a target id (the director's demo window)
            if t:
                pass
            elif w.isdigit() and int(w) < len(tabs):
                t = tabs[int(w)]
            else:
                t = next((x for x in tabs if w.lower() in (x.get("title", "") + " " + x.get("url", "")).lower()), None)
                if not t:
                    raise CDPError(f"no tab matching {w!r}")
        if not t:
            t = next((x for x in tabs if not _is_meet(x)), None)
        if not t:
            t = _http(self.port, "/json/new?about:blank", "PUT")
        if self.cdp:
            await self.cdp.close()
        self.tab = t
        self.cdp = await CDP.connect(t["webSocketDebuggerUrl"])
        await self.cdp.send("Page.enable")
        await self.cdp.send("Runtime.enable")
        await self.cdp.send("Page.addScriptToEvaluateOnNewDocument", source=JS)
        self.last_map = ""
        if url:
            await self.goto(url)
        else:
            await self._inject()
        return self

    async def close(self):
        if self.cdp:
            await self.cdp.close()
            self.cdp = None

    async def _inject(self):
        await self.cdp.send("Runtime.evaluate", expression=JS)

    async def js(self, expr, timeout=15):
        """Evaluate in the page (promises awaited). Re-injects screen.js after a navigation."""
        for attempt in range(3):
            try:
                r = await self.cdp.send("Runtime.evaluate", timeout=timeout, expression=expr, awaitPromise=True,
                                        returnByValue=True)
            except CDPError as e:
                if attempt < 2 and re.search(r"context|destroyed|navigat", str(e), re.I):
                    await self._loaded()
                    continue
                raise
            if "exceptionDetails" in r:
                d = r["exceptionDetails"]
                msg = (d.get("exception") or {}).get("description") or d.get("text")
                if attempt < 2 and "__nova" in str(msg):     # page has no helper yet (fresh document)
                    await self._inject()
                    continue
                raise CDPError(msg)
            return r.get("result", {}).get("value")

    async def _loaded(self, timeout=10):
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                r = await self.cdp.send("Runtime.evaluate", expression="document.readyState", returnByValue=True)
                if r.get("result", {}).get("value") in ("interactive", "complete"):
                    await self._inject()
                    return True
            except CDPError:
                pass
            await asyncio.sleep(0.15)
        return False

    # ---- seeing ----------------------------------------------------------------------------------------------
    async def state(self, max_chars=2500):
        m = await self.js(f"__nova.snapshot({{maxChars: {int(max_chars)}}})")
        self.last_map = m
        return m

    async def changes(self, before=None):
        """What changed on screen since the last map: new page, a popup, new lines. Short, for the voice."""
        before = self.last_map if before is None else before
        now = await self.state()
        if not before:
            return now
        b, n = before.splitlines(), now.splitlines()
        if b[0].split("  view")[0] != n[0].split("  view")[0]:
            return "NEW PAGE " + now
        bs = set(b[1:])
        added = [l for l in n[1:] if l not in bs]
        gone = [l for l in b[1:] if l not in set(n[1:])]
        if not added and not gone:
            return "no visible change"
        out = [n[0]]
        if any(l.startswith("POPUP") for l in added):
            out.append("a popup opened")
        elif any(l.startswith("POPUP") for l in gone):
            out.append("a popup closed")
        out += ["+ " + l.strip() for l in added[:15]]
        if len(added) > 15:
            out.append(f"+ … {len(added) - 15} more lines")
        if gone:
            out.append(f"({len(gone)} lines gone)")
        return "\n".join(out)

    async def find(self, q, limit=5):
        return await self.js(f"__nova.find({json.dumps(q)}, {{limit: {int(limit)}}})")

    async def read(self, target=None, n=1500):
        i = await self.resolve(target) if target else None
        return await self.js(f"__nova.read({json.dumps(i)}, {int(n)})")

    async def resolve(self, target):
        """[5] / #5 / 5 -> 5 ; 'that' / 'it' -> what the cursor is on ; text -> best fuzzy match."""
        t = str(target).strip()
        m = re.fullmatch(r"[\[#]?(\d+)\]?", t)
        if m:
            return int(m.group(1))
        if t.lower() in ("that", "this", "it", "there", "here") and self.pointed:
            return self.pointed
        hits = await self.find(t, 3)
        if not hits:
            raise CDPError(f"nothing on the page called {t!r}")
        return hits[0]["id"]

    # ---- pointing --------------------------------------------------------------------------------------------
    async def point(self, target, hover=True):
        i = await self.resolve(target)
        a = await self.js(f"__nova.aim({i})")
        if not a:
            raise CDPError(f"[{i}] is gone from the page")
        await self.js(f"__nova.moveTo({a['x']}, {a['y']})")
        if hover:
            await self.cdp.send("Input.dispatchMouseEvent", type="mouseMoved", x=a["x"], y=a["y"])
        self.pointed = i
        return i, a

    async def highlight(self, target, ms=1800):
        i, _ = await self.point(target)
        await self.js(f"__nova.highlight({i}, {int(ms)})")
        info = await self.js(f"__nova.info({i})") or {}
        return f"highlighted [{i}] \"{info.get('text', '')}\"" + (f" (row \"{info['row']}\")" if info.get("row") else "")

    async def spotlight(self, target):
        """Show only this element in the shared tab (a tab share can't crop to an element)."""
        i = await self.resolve(target)
        r = await self.js(f"__nova.spotlight({i})")
        if not r:
            raise CDPError(f"[{i}] is gone from the page")
        info = await self.js(f"__nova.info({i})") or {}
        return f"spotlight on [{i}] \"{info.get('text', '')}\" ({r['w']}x{r['h']}); 'unspotlight' shows the whole page again"

    async def unspotlight(self):
        await self.js("__nova.unspotlight()")
        return "whole page visible again"

    async def follow(self, spoken):
        """Speech following: point at the visible thing the words name (no click, no model). None if nothing."""
        m = await self.js(f"__nova.mentioned({json.dumps(spoken)})")
        if not m or m["id"] == self.pointed:
            return None
        await self.point(m["id"])
        return m

    # ---- acting ----------------------------------------------------------------------------------------------
    async def click(self, target, settle=True):
        before = self.last_map or await self.state()
        i, a = await self.point(target)
        info = await self.js(f"__nova.info({i})") or {}
        if "disabled" in (info.get("st") or []):
            return f"[{i}] \"{info.get('text')}\" is disabled"
        cov = await self.js(f"__nova.covered({i}, {a['x']}, {a['y']})")
        if cov and "popup" in cov:   # like a person: close the popup in the way (Escape), then click
            await self.key("escape")
            await self.settle(200, 1500)
            a = await self.js(f"__nova.aim({i})") or a
            cov = await self.js(f"__nova.covered({i}, {a['x']}, {a['y']})")
            if not cov:
                await self.js(f"__nova.moveTo({a['x']}, {a['y']})")
        if cov:   # a person would see it's blocked: say what's in the way instead of clicking it
            raise CDPError(f"[{i}] \"{info.get('text', '')}\" is covered by {cov}; close or finish that first")
        await asyncio.sleep(0.08)
        await self.js(f"__nova.ripple({a['x']}, {a['y']})")
        for ty in ("mousePressed", "mouseReleased"):
            await self.cdp.send("Input.dispatchMouseEvent", type=ty, x=a["x"], y=a["y"], button="left", clickCount=1)
        if not settle:
            return f"clicked [{i}]"
        await self.settle()
        return f"clicked [{i}] \"{info.get('text', '')}\"\n" + await self.changes(before)

    async def settle(self, quiet_ms=300, max_ms=3000):
        try:
            await self.js(f"__nova.settle({quiet_ms}, {max_ms})", timeout=max_ms / 1000 + 5)
        except CDPError:
            await self._loaded()
            await asyncio.sleep(0.3)

    async def type(self, target, text, enter=False, clear=True):
        """Click into the field and type like a person (one character at a time)."""
        before = self.last_map or await self.state()
        if target:
            await self.click(target, settle=False)
        if clear:
            await self.key("ctrl+a")
            await self.key("backspace")
        fast = len(text) > 40
        for ch in text:
            await self.cdp.send("Input.insertText", text=ch)
            d = random.uniform(0.012, 0.03) if fast else random.uniform(0.035, 0.09)
            await asyncio.sleep(d * (2.5 if ch in " .,@" else 1))
        if enter:
            await asyncio.sleep(0.15)
            await self.key("enter")
        await self.settle()
        return f"typed {text!r}" + (" + Enter" if enter else "") + "\n" + await self.changes(before)

    async def key(self, combo):
        parts = combo.lower().replace(" ", "").split("+")
        mods = sum(MODS.get(p, 0) for p in parts[:-1])
        k = parts[-1]
        if k in KEYS:
            code, vk, text = KEYS[k]
            key = code if code != "Space" else " "
        elif len(k) == 1:
            key, code, vk, text = k, f"Key{k.upper()}" if k.isalpha() else f"Digit{k}", ord(k.upper()), k
        else:
            raise CDPError(f"unknown key {combo!r}")
        if mods & (2 | 4 | 1):
            text = ""
        down = dict(type="keyDown" if text else "rawKeyDown", key=key, code=code, windowsVirtualKeyCode=vk,
                    nativeVirtualKeyCode=vk, modifiers=mods)
        if text:
            down["text"] = text
        await self.cdp.send("Input.dispatchKeyEvent", **down)
        await self.cdp.send("Input.dispatchKeyEvent", type="keyUp", key=key, code=code, windowsVirtualKeyCode=vk,
                            nativeVirtualKeyCode=vk, modifiers=mods)

    async def press(self, combo):
        before = self.last_map or await self.state()
        await self.key(combo)
        await self.settle()
        return f"pressed {combo}\n" + await self.changes(before)

    async def scroll(self, where="down"):
        before = self.last_map or await self.state()
        w = str(where).strip().lower()
        if w in ("down", "up", "top", "bottom"):
            await self.js(f"__nova.scroll({json.dumps(w)})")
        else:
            await self.point(where)
        return await self.changes(before)

    async def select(self, target, option):
        before = self.last_map or await self.state()
        i, _ = await self.point(target)
        r = await self.js(f"__nova.setValue({i}, {json.dumps(option)})")
        if r is not True:
            return str(r)
        await self.settle()
        info = await self.js(f"__nova.info({i})") or {}
        return f"selected {option!r} in [{i}] \"{info.get('text', '')}\"\n" + await self.changes(before)

    async def goto(self, url):
        if not re.match(r"^[a-z]+:", url):
            url = "https://" + url
        await self.cdp.send("Page.navigate", url=url)
        await asyncio.sleep(0.2)
        await self._loaded()
        await self.settle(400, 5000)
        self.last_map = ""
        return await self.changes("")

    async def history(self, step):
        h = await self.cdp.send("Page.getNavigationHistory")
        j = h["currentIndex"] + step
        if not 0 <= j < len(h["entries"]):
            return "no page to go " + ("back" if step < 0 else "forward") + " to"
        await self.cdp.send("Page.navigateToHistoryEntry", entryId=h["entries"][j]["id"])
        await asyncio.sleep(0.2)
        await self._loaded()
        await self.settle()
        self.last_map = ""
        return await self.changes("")

    async def tabs(self):
        return "\n".join(f"{n}: {'*' if t['id'] == (self.tab or {}).get('id') else ' '} {t.get('title', '')[:50]} "
                         f"{t.get('url', '')[:80]}" + ("  (the meeting)" if _is_meet(t) else "")
                         for n, t in enumerate(list_tabs(self.port)))

    async def switch(self, which):
        await self.attach(which)
        _http(self.port, f"/json/activate/{self.tab['id']}")
        return await self.changes("")

    # ---- one text command (CLI, repl, and the driver's tool calls) -----------------------------------------
    async def do(self, line):
        args = shlex.split(line)
        if not args:
            return ""
        c, rest = args[0].lower(), args[1:]
        arg = " ".join(rest)
        if c == "state":
            return await self.state(int(rest[0]) if rest else 2500)
        if c == "changes":
            return await self.changes()
        if c == "find":
            return "\n".join(f"[{h['id']}] {h['kind']} \"{h['text']}\" {h['where']} ({h['score']})"
                             for h in await self.find(arg)) or "nothing found"
        if c == "point":
            i, _ = await self.point(arg)
            return f"pointing at [{i}]"
        if c == "highlight":
            return await self.highlight(arg)
        if c == "spotlight":
            return await self.spotlight(arg)
        if c == "unspotlight":
            return await self.unspotlight()
        if c == "click":
            return await self.click(arg)
        if c == "type":
            enter = "--enter" in rest
            rest = [r for r in rest if r != "--enter"]
            if len(rest) == 1:
                return await self.type(None, rest[0], enter, clear=False)
            return await self.type(rest[0], " ".join(rest[1:]), enter)
        if c == "press":
            return await self.press(arg)
        if c == "scroll":
            return await self.scroll(arg or "down")
        if c == "select":
            return await self.select(rest[0], " ".join(rest[1:]))
        if c == "read":
            return await self.read(arg or None)
        if c == "back":
            return await self.history(-1)
        if c == "forward":
            return await self.history(1)
        if c == "goto":
            return await self.goto(arg)
        if c == "tabs":
            return await self.tabs()
        if c == "tab":
            return await self.switch(arg)
        if c == "follow":
            m = await self.follow(arg)
            return f"pointing at [{m['id']}] {m['kind']} \"{m['text']}\"" if m else "nothing named"
        raise CDPError(f"unknown command {c!r}")


async def _main(a):
    h = await Hands(a.port).attach(a.tab, a.url)
    try:
        if a.cmd == ["repl"]:
            loop = asyncio.get_running_loop()
            while True:
                line = await loop.run_in_executor(None, sys.stdin.readline)
                if not line:
                    break
                t0 = time.time()
                try:
                    out = await h.do(line)
                except Exception as e:
                    out = f"ERROR: {e}"
                print(json.dumps({"out": out, "ms": round((time.time() - t0) * 1000)}), flush=True)
        elif a.cmd:
            t0 = time.time()
            print(await h.do(shlex.join(a.cmd)))
            print(f"({(time.time() - t0) * 1000:.0f} ms)", file=sys.stderr)
    finally:
        await h.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--tab", help="tab index or text in its title/url (default: first non-Meet tab)")
    ap.add_argument("--url", help="navigate the tab here first")
    ap.add_argument("cmd", nargs="*")
    a = ap.parse_args()
    try:
        asyncio.run(_main(a))
    except CDPError as e:
        sys.exit(f"ERROR: {e}")


if __name__ == "__main__":
    main()
