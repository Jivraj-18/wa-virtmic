"""Presenting end to end, no real Meet: a WINDOWED Chrome (own Xvfb :96, temp profile, CDP 9336) launched like
Nova's (browser.launch_chrome: the tab-capture flag), tests/meet_mock.html as the meeting, tests/demo_app.html as
the demo. Checks: the director opens the demo in its own window, Meet's share button gets exactly that tab (no
picker), the shared picture changes when the hands click, stop works.

    python tests/test_demo_present.py
"""
import asyncio, functools, http.server, os, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from meet import browser as B  # noqa: E402
from demo.director import Director  # noqa: E402

PORT, DISPLAY = 9336, ":96"


def serve():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    h = functools.partial(Quiet, directory=str(ROOT / "tests"))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


async def run(base):
    pw, browser, ctx = await B.connect(PORT)
    page = ctx.pages[0] if ctx.pages else await ctx.new_page()
    await page.goto(base + "/meet_mock.html")
    await page.click("text=Ask to join")
    await page.wait_for_selector("[aria-label='Share screen']", state="visible", timeout=5000)

    d = await Director(PORT, base + "/demo_app.html", log=print).open()
    t0 = time.time()
    ok = await d.share(page)
    print(f"share -> {ok} in {time.time() - t0:.1f}s; mock log: {await page.evaluate('log')}")
    assert ok and d.sharing, "not presenting"
    assert "share:browser" in await page.evaluate("log"), "Meet did not get a tab"
    assert await d.hands.js("document.title") != "NOVA-DEMO-SHARE", "demo title not restored"
    await asyncio.sleep(1.5)
    a = await page.evaluate("sampleShare()")
    await d.hands.do("click 'New invoice'")           # a modal with a dark backdrop: the picture must change
    await asyncio.sleep(1.5)
    b = await page.evaluate("sampleShare()")
    print("shared picture (mean rgb, w, h): before", a, "after", b)
    assert a and b and a[3] > 600, "no video in the share"
    assert sum(abs(x - y) for x, y in zip(a[:3], b[:3])) > 15, "the shared picture did not change with the demo"
    assert await B.stop_sharing(page), "stop presenting failed"
    await d.unshare(page)
    print("stopped:", "share_stopped" in await page.evaluate("log"))
    await d.close(close_tab=True)
    await pw.stop()
    print("OK")


if __name__ == "__main__":
    xvfb = None
    if not Path(f"{os.environ.get('PREFIX', '/usr')}/tmp/.X11-unix/X96").exists():
        xvfb = subprocess.Popen(["Xvfb", DISPLAY, "-screen", "0", "1280x860x24"], stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        time.sleep(1.5)
    prof = tempfile.mkdtemp(prefix="demo-present-")
    os.environ.pop("PULSE_SERVER", None)
    proc = B.launch_chrome("about:blank", port=PORT, profile=prof, display=DISPLAY, prefix="maya")
    srv, base = serve()
    try:
        asyncio.run(run(base))
    finally:
        srv.shutdown()
        if proc:
            proc.terminate()
            proc.wait(10)
        shutil.rmtree(prof, ignore_errors=True)
        if xvfb:
            xvfb.terminate()
