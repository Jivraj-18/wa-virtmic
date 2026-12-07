"""Nova's demo hands (scripts/demo/hands.py) against tests/demo_app.html in a throwaway headless Chrome.

    python tests/test_demo_hands.py          # asserts + prints each screen map and the time per action
Uses its own CDP port (9335) and a temp profile: never touches Nova's Chrome (9333) or WhatsApp's (9222).
"""
import asyncio, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.demo.hands import Hands  # noqa: E402

PORT = 9335
APP = (ROOT / "tests" / "demo_app.html").as_uri()
VERBOSE = "-q" not in sys.argv


def chrome():
    prof = tempfile.mkdtemp(prefix="demo-hands-")
    exe = shutil.which("chromium-browser") or shutil.which("chromium") or shutil.which("google-chrome")
    p = subprocess.Popen([exe, "--headless=new", f"--remote-debugging-port={PORT}", f"--user-data-dir={prof}",
                          "--no-first-run", "--window-size=1280,720", "--log-level=3", "about:blank"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    import urllib.request
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=1)
            return p, prof
        except Exception:
            time.sleep(0.5)
    p.terminate()
    raise SystemExit("headless Chrome did not start")


async def run():
    h = await Hands(PORT).attach(None, APP)
    times = {}

    async def do(cmd):
        t0 = time.time()
        out = await h.do(cmd)
        times[cmd] = (time.time() - t0) * 1000
        if VERBOSE:
            print(f"\n$ {cmd}   ({times[cmd]:.0f} ms)\n{out}")
        return out

    m = await do("state")
    assert "# Dashboard" in m and "$5,190" in m, m
    assert "] Invoices" in m and "] Dashboard*" in m, m   # nav as one compact line, * = current page
    assert "btn Account menu" in m, m                   # icon-only button named by aria-label
    assert "BELOW" in m and "Monthly trend" in m, m      # below-the-fold summary
    assert len(m) < 2500, len(m)

    out = await do("scroll down")
    out = await do("click Invoices")
    assert "NEW PAGE" in out or "Invoices" in out, out
    m = await do("state")
    assert "table" in m and "Acme Corp" in m and 'button "Edit"' in m, m

    out = await do("type 'Search invoices' glob")
    assert '="glob"' in out or "glob" in await h.state(), out
    assert "Acme Corp" not in await h.read(), "search did not filter"

    out = await do("click 'New invoice'")
    assert "POPUP" in out or "popup" in out, out
    await do("type Customer 'Samsung SDS'")
    await do("type Amount 1500")
    out = await do("select Currency KRW")
    assert "KRW" in out, out
    out = await do("click 'Save invoice'")
    assert "Invoice saved" in out or "Samsung SDS" in out, out

    out = await do("follow so here at the top you can see the Settings page link")
    assert "Settings" in out, out
    out = await do("click that")
    assert "Settings" in out, out
    out = await do("click 'Send payment reminders'")
    assert "checked" in out, out
    out = await do("back")
    assert "Invoices" in out, out
    out = await do("click 'Edit Globex'")
    assert out.startswith("clicked") , out
    m = await h.state()
    assert "USD\nEUR" not in m and '(row "Globex")' in m, m
    await h.close()
    print("\nslowest:", ", ".join(f"{k} {v:.0f}ms" for k, v in sorted(times.items(), key=lambda kv: -kv[1])[:4]))
    print("OK")


if __name__ == "__main__":
    p, prof = chrome()
    try:
        asyncio.run(run())
    finally:
        p.terminate()
        try:
            p.wait(5)
        except Exception:
            p.kill()
        shutil.rmtree(prof, ignore_errors=True)
