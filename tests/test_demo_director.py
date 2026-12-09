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
     lambda d, out, url: "#invoices" in url and d.stats[-1]["how"] == "fast"),
    (["HEARD: which one is overdue?"],
     lambda d, out, url: "Globex" in out and "#invoices" in url),
    (["HEARD: can you scroll down a bit?"], lambda d, out, url: d.stats[-1]["how"] == "fast"),
    (["HEARD: can you create one for Samsung, 1500, in Korean won?", "NOVA: Let's try it with Samsung."],
     lambda d, out, url: '="Samsung"' in d.hands.last_map and "1500" in d.hands.last_map and "KRW" in d.hands.last_map
     and d.stats[-1]["model_ms"] < 6000),
    (["HEARD: Nova, what time is it in Seoul right now?"], lambda d, out, url: out is None),
    (["HEARD: and where would I turn on payment reminders?", "NOVA: That's in Settings, let me show you."],
     lambda d, out, url: "#settings" in url),
    # 8 Dec innovation meeting: the stop came with feedback + "any questions?" -> the rest must reach the desk
    (["HEARD: No, you can stop sharing your screen. Oh, it's past time, I do have to run. A couple of quick "
      "feedbacks, Nova: the flow should be simpler and more self-explanatory, assume the person receiving the call "
      "has no context. And the power of the demo will come through when you're calling through a real telephone "
      "system. Any questions?"],
     lambda d, out, url: d.stats[-1].get("how") == "stop_presenting" and "phone" in d.also.lower()),
    (["HEARD: Thanks Nova, you can stop sharing now."],
     lambda d, out, url: d.stats[-1].get("how") == "stop_presenting" and not d.also),
]


async def run():
    d = await Director(PORT, APP, log=lambda *a: None, notes=(ROOT / "tests" / "demo_app_notes.txt").read_text()).open()
    fails = 0
    d.sharing = True
    notes = []
    for n, (convo, ok) in enumerate(CASES):
        t0 = time.time()
        out = await d.handle(convo, progress=notes.append)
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
    # interruption: someone starts talking while the hands fill a form -> they stop after the current step
    await d.hands.do("click Invoices")
    task = asyncio.create_task(d.handle(["HEARD: create an invoice for Hyundai, 900 euros please"]))
    for _ in range(100):   # interrupt as soon as the form is open (clicks take ~1 s now; a fixed wait missed it)
        await asyncio.sleep(0.1)
        if "Customer" in await d.hands.state():
            break
    d.on_client_words("wait wait, sorry, one question first", time.time())
    out = await task
    st = d.stats[-1]
    good = st.get("stopped") and "STOPPED" in out
    fails += not good
    print(f"\n{'PASS' if good else 'FAIL'} interrupted mid-action -> stopped after {st['do']}")
    print("   ", st, "|", (out or "")[:300])
    print("progress notes for her voice:", notes[:3])
    # guard: the hands never save / delete unless a person asked for exactly that
    await d.hands.do("click 'New invoice'")
    await d.hands.do("type Customer Kia")
    why = await d._guard("click 'Save invoice'", ["HEARD: create one for Kia", "NOVA: I'll save it now"])
    ok_asked = await d._guard("click 'Save invoice'", ["HEARD: create one for Kia and save it"])
    empty = await d._guard('type Amount ""', ["HEARD: x"])
    good = bool(why) and ok_asked is None and bool(empty)
    fails += not good
    print(f"\n{'PASS' if good else 'FAIL'} guard: unasked save -> {why!r}; asked -> {ok_asked!r}; empty -> {empty!r}")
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
