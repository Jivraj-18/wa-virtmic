"""Nova's demo director (scripts/demo/director.py) with the REAL fast model against tests/demo_app.html.

    python tests/test_demo_director.py       # each request, what the hands did, timings
Headless Chrome on port 9335 (temp profile); costs a few small model calls through the gateway.
"""
import asyncio, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from tests.test_demo_hands import chrome, PORT, APP  # noqa: E402
from scripts.demo.director import Director  # noqa: E402

CASES = [  # (conversation so far, check on the result / page)
    (["HEARD: Nova, can you show us the invoices?", "NOVA: Sure, let me open them."],
     lambda d, out, url: "#invoices" in url),
    (["HEARD: which one is overdue?"],
     lambda d, out, url: "Globex" in out and "#invoices" in url and "pre-planned" in d.stats[-1]["how"]),
    (["HEARD: can you scroll down a bit?"], lambda d, out, url: d.stats[-1]["how"] == "fast"),
    (["HEARD: can you create one for Samsung, 1500, in Korean won?", "NOVA: Let's try it with Samsung."],
     lambda d, out, url: '="Samsung"' in d.hands.last_map and "1500" in d.hands.last_map and "KRW" in d.hands.last_map),
    (["HEARD: Nova, what time is it in Seoul right now?"], lambda d, out, url: out is None),
    (["HEARD: and where would I turn on payment reminders?", "NOVA: That's in Settings, let me show you."],
     lambda d, out, url: "#settings" in url),
]


async def run():
    d = await Director(PORT, APP, log=lambda *a: None).open()
    fails = 0
    d.sharing = True          # as if presenting: the client's finished sentence starts planning at once
    for n, (convo, ok) in enumerate(CASES):
        t0 = time.time()
        if n == 1:            # pre-planned: the hand-off comes ~1 s after the client stopped talking
            d.on_heard(convo)
            await asyncio.sleep(1.0)
            t0 = time.time()
        out = await d.handle(convo)
        url = await d.hands.js("location.href")
        st = d.stats[-1]
        good = ok(d, out, url)
        fails += not good
        print(f"\n{'PASS' if good else 'FAIL'} {convo[0]}  ({(time.time() - t0) * 1000:.0f} ms: {st})")
        print("   ", (out or "-> back office").splitlines()[0][:200])
    # speech following: her words point the cursor, no model
    t0 = time.time()
    d.on_words("so this is the time zone you can")
    await asyncio.sleep(1.2)
    info = await d.hands.js(f"__nova.info({d.hands.pointed})") if d.hands.pointed else None
    good = bool(info) and "Time zone" in info["text"]
    fails += not good
    print(f"\n{'PASS' if good else 'FAIL'} follow 'the time zone' -> {info}")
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
