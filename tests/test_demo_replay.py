"""Nova's demo hands on Decision Replay (scripts/demo/decision_replay): pick a decision, step, open evidence, answer in words.
Real model, headless Chrome on 9335. Needs the built page (python scripts/demo/decision_replay/build.py).

    python tests/test_demo_replay.py
"""
import asyncio, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
from tests.test_demo_hands import chrome, PORT  # noqa: E402
from scripts.demo.director import Director  # noqa: E402

APP = "file://" + str(Path.home() / ".cache" / "nova" / "decision_replay" / "index.html")
NOTES = Path.home() / ".config" / "nova" / "demos" / "decision-replay.txt"


async def run():
    d = await Director(PORT, APP, log=lambda *a: None, notes=NOTES.read_text()).open()
    d.sharing = True   # live: fullscreen 1280x860 window; headless tabs open at 800x600
    await d.hands.cdp.send("Emulation.setDeviceMetricsOverride", width=1280, height=800, deviceScaleFactor=1, mobile=False)
    await asyncio.sleep(1)
    fails = 0

    async def check(name, coro, ok):
        nonlocal fails
        t0 = time.time()
        out = await coro
        st = d.stats[-1] if d.stats else {}
        txt = await d.hands.state() + "\n" + str(await d.hands.js("document.getElementById('ev').innerText"))
        good = ok(out, st, txt)
        if not good:
            print(txt[:1500])
        fails += not good
        print(f"{'PASS' if good else 'FAIL'} {name}  ({(time.time() - t0) * 1000:.0f} ms: {st.get('how')} {st.get('do')})")

    await check("'show us the Meet overlay one' -> that decision",
                d.handle(["HEARD: Nova, show us the one about the Meet overlay"]),
                lambda out, st, txt: "bookmark" in txt.lower() or "overlay tool" in txt.lower())
    await check("'what's the evidence for the agenda step' -> evidence panel",
                d.handle(["HEARD: what's the proof for the agenda one? where did Anand say that"]),
                lambda out, st, txt: "evidence · step" in txt.lower() and "agenda of the meeting" in txt.lower())
    await check("her words 'let me replay it from the start' -> replay",
                d.follow_through(["HEARD: go on", "NOVA: Let me replay this one from the start."]),
                lambda out, st, txt: bool(st.get("do")))
    await check("'who built this' -> not a screen thing",
                d.handle(["HEARD: Nova, who built this page and how long did it take?"]),
                lambda out, st, txt: out is None or not st.get("do"))
    await d.close()
    print("\nFAILED" if fails else "\nOK", fails)
    return fails


if __name__ == "__main__":
    import shutil
    p, prof = chrome()
    try:
        sys.exit(1 if asyncio.run(run()) else 0)
    finally:
        p.terminate()
        shutil.rmtree(prof, ignore_errors=True)
