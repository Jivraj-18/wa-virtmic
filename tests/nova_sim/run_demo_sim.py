"""Screen-share DEMO simulation: Nova presents tests/demo_app.html in the fake Meet (tests/nova_sim/sim_meet.html),
with her real Chrome, audio path and GPT-Live voice. People ask her to share, show, explain, fill a form, interrupt
her mid-sentence, and stop sharing. Nothing is scripted on her side: she hears them and her hands act.

    python tests/nova_sim/run_demo_sim.py

Checked per step from the fake Meet's log (share started/stopped, when she spoke) and the demo tab itself (where it
is, what is filled in), plus her hands' timings (maya_events.jsonl: demo_hands). Uses Nova's Chrome (CDP 9333):
run it only when she is not in a real meeting. Nobody in the sim may give her work (a failed demo once made her
worker build and publish a real GitHub repo).
"""
import asyncio, hashlib, json, os, subprocess, sys, tempfile, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(REPO / "scripts")); sys.path.insert(0, str(REPO))
import run_sim as S  # noqa: E402

NOTES = ("Ledgerly: a small invoicing web app you built. Dashboard (revenue this month, overdue invoices, customers), "
         "Invoices (list with search, Edit per row), New invoice form (customer, amount, currency), Settings "
         "(payment reminders, time zone).")

# speaker, voice, text, wait after (s), extras ; check(state) -> bool, what it checks
LINES = [
    ("Asha", "nova", "Hi Nova, we're all here. Can you share your screen and show us the invoicing app you built?", 28,
     {}, lambda st: st["sharing"], "presenting"),
    ("Asha", "nova", "Nice. Can you show us the invoices?", 24, {},
     lambda st: "#invoices" in st["url"], "on Invoices"),
    ("Ravi", "onyx", "Which of these is overdue?", 20, {},
     lambda st: "globex" in st["said"].lower(), "she names Globex"),
    ("Asha", "nova", "Can you create a new one for Samsung, fifteen hundred, in Korean won?", 34, {},
     lambda st: '="Samsung' in st["map"] and "1500" in st["map"] and "KRW" in st["map"], "form filled"),
    ("Asha", "nova", "Okay. Can you walk us through everything on this form?", 0.5, {},
     lambda st: True, "starts explaining"),
    ("Ravi", "onyx", "Sorry, quick question. Where would I turn on payment reminders?", 26, {"barge": True},
     lambda st: "#settings" in st["url"], "interrupted -> Settings"),
    ("Asha", "nova", "Great, thanks Nova. You can stop sharing now.", 14, {},
     lambda st: not st["sharing"], "stopped presenting"),
]


def make_script(audio_dir: Path) -> dict:
    import speak
    lines = []
    for sp, voice, text, wait, extra, _, _ in LINES:
        wav = audio_dir / f"{hashlib.sha1((voice + text).encode()).hexdigest()[:12]}.wav"
        if not wav.exists():
            speak.synth_wav(text, str(wav), engine="gateway", voice=voice)
        lines.append({"speaker": sp, "text": text, "audio": f"/audio/{wav.name}", "addressed": True, "wait": wait,
                      **({"barge": True} if extra.get("barge") else {})})
    lines[-1]["people"] = 1
    return {"start_after": 12, "lines": lines}


async def demo_state():
    """Where the demo tab is and what it shows (its own CDP connection, read-only)."""
    from scripts.demo.hands import Hands, list_tabs
    tabs = [t for t in list_tabs(9333) if "demo_app" in t.get("url", "")]
    if not tabs:
        return {"url": "", "map": ""}
    h = await Hands(9333).attach(tabs[0]["id"])
    try:
        return {"url": await h.js("location.href"), "map": await h.state(4000)}
    finally:
        await h.close()


REPORT_MODE = "--report" in sys.argv     # her hand is up for finished work; when called on she presents it
REPORT_LINES = [
    ("Anand", "onyx", "Okay team, let's continue. Kiran, how are the slides going?", 10, {},
     lambda st: True, "(hand goes up)"),
    ("Kiran", "echo", "Almost done, two more screenshots.", 8, {}, lambda st: True, "(waiting)"),
    ("Anand", "onyx", "Nova, your hand is raised.", 1.5, {}, lambda st: True, "called on"),
    # a second nudge right after (real meeting 2026-12-08): two hand-offs race to share; she must not say it failed
    ("Kiran", "echo", "You can go on, please.", 30, {},
     lambda st: st["sharing"] and "demo_app" in st["url"] and "couldn't" not in st["said"].lower(),
     "presents work (no false 'failed')"),
    ("Anand", "onyx", "Nice. Which invoice is overdue there?", 20, {},
     lambda st: "globex" in st["said"].lower(), "question on screen"),
    ("Anand", "onyx", "Great work Nova. You can stop sharing.", 14, {},
     lambda st: not st["sharing"], "stopped presenting"),
]
if REPORT_MODE:
    LINES = REPORT_LINES


def main():
    scratch = Path(os.environ.get("NOVA_SIM_DIR", tempfile.gettempdir())) / "nova_demo_sim"
    audio_dir = scratch / "audio"; audio_dir.mkdir(parents=True, exist_ok=True)
    run = scratch / time.strftime("%Y%m%d_%H%M%S"); run.mkdir(parents=True)
    log_path = run / "sim_log.jsonl"
    script = make_script(audio_dir)
    srv = S.serve(script, audio_dir, log_path)
    (run / "notes.txt").write_text(NOTES)
    env = dict(os.environ, NOVA_SIM="1", NOVA_MEETINGS=str(run / "meetings"), NOVA_ATTACH_WAIT_MIN="0", MAYA_NAME="Nova",
               NOVA_ANNOUNCE=str(run / "announce.json"), NOVA_WORK=str(run / "work"), NOVA_PROJECTS=str(run / "projects.json"), NOVA_TASK_REQUESTERS="nobody-in-this-sim",
               NOVA_ENGINE="live")
    (run / "announce.json").write_text("[]")
    if REPORT_MODE:   # finished work waiting for Anand: hand up, then presented when he gives her the floor
        (run / "announce.json").write_text(json.dumps([{
            "id": "sim-work", "title": "SIM", "wait_for": "anand", "after_s": 0, "min_others": 1, "quiet_s": 3,
            "raise_hand": True, "chat": False, "show_url": f"http://127.0.0.1:{S.PORT}/demo_app.html",
            "text": "Anand, the invoicing demo you asked for is ready: a dashboard, an invoice list with overdue "
                    "flags, a new-invoice form and settings for payment reminders."}]))
    nova = [sys.executable, str(REPO / "scripts/nova/nova.py")]
    t0 = time.time()
    r = subprocess.run(nova + ["join", f"http://127.0.0.1:{S.PORT}/abc-defg-hij", "--title", "SIM demo",
                               "--alone-leave", "15"] + ([] if REPORT_MODE else [
                               "--demo", f"http://127.0.0.1:{S.PORT}/demo_app.html",
                               "--demo-notes", str(run / "notes.txt")]), env=env, cwd=REPO, capture_output=True, text=True)
    print(r.stdout.strip()[-300:])
    snaps, sharing, seen_end = {}, False, set()
    while time.time() - t0 < 600:
        evs = [json.loads(l) for l in log_path.read_text().splitlines()] if log_path.exists() else []
        for e in evs:
            if e["ev"] in ("share_started", "share_stopped"):
                sharing = e["ev"] == "share_started"
        starts = {e["i"]: e["t"] for e in evs if e["ev"] == "line_start"}
        # the state for line i = just before line i+1 starts (or at the end)
        for i in starts:
            nxt = i + 1
            if i not in snaps and (nxt in starts or "script_done" in [e["ev"] for e in evs]):
                st = asyncio.run(demo_state())
                st["sharing"] = sharing
                snaps[i] = st
        if "nova_left" in [e["ev"] for e in evs]:
            break
        if "script_done" in [e["ev"] for e in evs] and len(snaps) >= len(LINES):
            time.sleep(5); break
        time.sleep(1)
        # snapshot each step right before the next line starts: poll the log quickly when a line is about to end
    subprocess.run(nova + ["leave"], env=env, cwd=REPO, capture_output=True)
    srv.shutdown()
    evs = [json.loads(l) for l in log_path.read_text().splitlines()]
    starts = {e["i"]: e["t"] for e in evs if e["ev"] == "line_start"}
    ends = {e["i"]: e["t"] for e in evs if e["ev"] == "line_end"}
    voice = [e["t"] for e in evs if e["ev"] == "nova_voice_start"]
    md = sorted((run / "meetings").glob("2*"))
    said_lines = [l for l in (md[-1] / "transcript.txt").read_text().splitlines()] if md else []
    hands = []
    if md and (md[-1] / "maya_events.jsonl").exists():
        hands = [json.loads(l) for l in (md[-1] / "maya_events.jsonl").read_text().splitlines()
                 if '"demo_hands"' in l or '"control"' in l]
    ok_n, out = 0, []
    order = sorted(starts)
    for k, i in enumerate(order):
        nxt = starts[order[k + 1]] if k + 1 < len(order) else 1e9
        spoke = [v for v in voice if starts[i] + 0.5 <= v < nxt]
        st = dict(snaps.get(i, {"url": "", "map": "", "sharing": None}))
        st["said"] = "\n".join(said_lines)
        sp, _, text, _, _, check, what = LINES[i]
        if what == "called on":           # the next line follows within 2 s: judged there
            good = True
        elif what.startswith("("):          # a line not meant for her: she must stay quiet
            good = not spoke
        else:
            good = (bool(spoke) or what == "starts explaining" and bool(barge)) and check(st)
        ok_n += good
        lat = f"first word {spoke[0] - ends.get(i, spoke[0]):+.1f}s" if spoke else "SILENT"
        out.append(f"{'PASS' if good else 'FAIL'}  {what:24} {lat:18} {sp}: {text[:60]}")
    barge = [e for e in evs if e["ev"] == "barge"]
    yielded = ""
    if barge:   # how fast she stopped talking once interrupted
        ve = [e["t"] for e in evs if e["ev"] == "nova_voice_end" and e["t"] >= barge[0]["t"]]
        yielded = f"; she stopped talking {ve[0] - barge[0]['t']:.1f}s after" if ve else "; she kept talking"
    print(f"\n=== demo sim: {ok_n}/{len(order)} steps right; interruption landed while she spoke: "
          f"{bool(barge and barge[0].get('while_speaking'))}{yielded}")
    print("\n".join(out))
    print("--- her hands ---")
    for h in hands:
        print(f"  {h.get('kind')}: {h.get('act') or h.get('how')} {h.get('do') or ''} {h.get('s', '')}s "
              f"(model {h.get('model_ms', '-')} ms)")
    print("--- transcript ---\n" + "\n".join(said_lines[-40:]))
    print(f"run folder: {run}")


if __name__ == "__main__":
    main()
