"""Nova's demo hands on a real app (Hritik's SAM Audio Explorer), with lines from the 9 Dec rehearsal that failed:
she SAID "pausing" / "let me switch to the traffic clip" without handing off, and "go through the next three tabs"
went to the back office. Real model, headless Chrome on 9335, network needed.

    python tests/test_demo_audio.py
"""
import asyncio, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
from tests.test_demo_hands import chrome, PORT  # noqa: E402
from scripts.demo.director import Director  # noqa: E402

APP = "https://hrmiitm.github.io/audio-forensic/meta-cloud/#01_music"
NOTES = (Path.home() / ".config" / "nova" / "demos" / "audio-forensic.txt")


async def playing(d):
    return "Pause" in await d.hands.state()


async def run():
    d = await Director(PORT, APP, log=lambda *a: None, notes=NOTES.read_text() if NOTES.exists() else "").open()
    d.sharing = True
    for _ in range(20):
        await asyncio.sleep(1)
        if "Play Drums" in await d.hands.state():
            break
    fails = 0

    async def check(name, coro, ok):
        nonlocal fails
        t0 = time.time()
        out = await coro
        st = d.stats[-1] if d.stats else {}
        good = await ok(out, st)
        fails += not good
        print(f"{'PASS' if good else 'FAIL'} {name}  ({(time.time() - t0) * 1000:.0f} ms: {st.get('how')} {st.get('do')})")

    await d.hands.do("click 'Play Original'")
    await check("her words 'Sure, pausing.' -> pause",
                d.follow_through(["HEARD: can you pause it", "NOVA: Sure, pausing."]),
                lambda out, st: _not(playing(d)))
    await check("her words 'let me switch to the traffic clip' -> 02 Traffic",
                d.follow_through(["HEARD: go on", "NOVA: Let me switch to the traffic clip and show the extraction."]),
                lambda out, st: _has(d, "traffic"))
    await check("her words, only talk -> nothing",
                d.follow_through(["NOVA: What did you think of that one? Could you hear it?"]),
                lambda out, st: _true(not st.get("do")))
    await check("'go through the next three tabs' -> screen, opens one",
                d.handle(["NOVA: Here's the traffic one.",
                          "HEARD: Then are you going to go through the demo in next three tabs that I asked you to show me"]),
                lambda out, st: _true(out is not None and bool(st.get("do"))))
    await check("'give you read access through this call?' -> not a screen thing",
                d.handle(["HEARD: Is it possible to give you the read access just through this call, if I say go read it"]),
                lambda out, st: _true(out is None))
    await d.close()
    print("\nFAILED" if fails else "\nOK", fails)
    return fails


async def _not(c):
    return not await c


async def _true(v):
    return v


async def _has(d, word):
    return word in (await d.hands.js("location.href")).lower() or word in (await d.hands.state()).lower()[:200]


if __name__ == "__main__":
    import shutil
    p, prof = chrome()
    try:
        sys.exit(1 if asyncio.run(run()) else 0)
    finally:
        p.terminate()
        shutil.rmtree(prof, ignore_errors=True)
