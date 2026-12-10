#!/usr/bin/env python3
"""Decision Replay: find real decisions that changed across Innovation Team meetings and build the evidence data.

    python scripts/demo/decision_replay/build.py            # -> ~/.cache/nova/decision_replay/data.json

Sources: Meet API transcripts (scripts/nova/meet_transcripts.py -> ~/nova_meetings/api/*tci-vmvz-rxt.txt, times UTC)
and Nova's own records (~/nova_meetings/<run>/who_said_what.txt, times IST) for days the API does not have.
The model only POINTS at lines (meeting + time); every quote on the page is copied from the transcript itself, so
nothing shown is invented. Internal meeting content: the output stays on the phone (never published).
"""
import datetime as dt, glob, json, os, re, subprocess, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import gateway  # noqa: E402

H = Path.home() / "nova_meetings"
OUT = Path.home() / ".cache" / "nova" / "decision_replay"
CODE = "tci-vmvz-rxt"
IST = dt.timedelta(hours=5, minutes=30)
MODEL = os.environ.get("REPLAY_MODEL", "gpt-5.4")


def load():
    """[{id, date, label, lines:[(hh:mm:ss IST, speaker, text)], rec_start(utc iso)|None, file}]"""
    ms, days = [], set()
    for f in sorted(glob.glob(str(H / "api" / f"*_{CODE}.txt"))):
        d = os.path.basename(f)[:10]
        lines = []
        for ln in open(f):
            m = re.match(r"(\d\d:\d\d:\d\d) ([^:]+): (.*)", ln)
            if m and m.group(3).strip():
                t = (dt.datetime.strptime(d + m.group(1), "%Y-%m-%d%H:%M:%S") + IST).strftime("%H:%M:%S")
                lines.append((t, m.group(2).strip(), m.group(3).strip()))
        ms.append({"date": d, "lines": lines, "file": f, "api": True})
        days.add(d)
    for f in sorted(glob.glob(str(H / "2026*" / "who_said_what.txt"))):
        run = f.split("/")[-2]
        meta = json.load(open(Path(f).parent / "meta.json")) if (Path(f).parent / "meta.json").exists() else {}
        d = f"{run[:4]}-{run[4:6]}-{run[6:8]}"
        if d in days or "innovation" not in str(meta.get("title", "")).lower():
            continue
        lines = []
        for ln in open(f):   # "11:13:00 [Heard] ..." / "[Captions] Anand Subramanian: ..."
            m = re.match(r"(\d\d:\d\d:\d\d) \[Captions\] ([^:]+): (.*)", ln)
            if m:
                lines.append((m.group(1), m.group(2).strip(), m.group(3).strip()))
        if len(lines) > 20:
            ms.append({"date": d, "lines": lines, "file": f, "api": False})
            days.add(d)
    ms.sort(key=lambda m: m["date"])
    for i, m in enumerate(ms, 1):
        m["id"] = f"M{i}"
        m["label"] = dt.date.fromisoformat(m["date"]).strftime("%a %-d %b")
    return ms


def recordings(ms):
    """Drive recording link + start (IST) per API meeting, for 'jump to this moment'."""
    def gws(*a):
        r = subprocess.run(["gws", "meet", *a], capture_output=True, text=True, timeout=60, cwd=str(OUT))
        try:
            return json.loads(r.stdout or "{}")
        except json.JSONDecodeError:
            return {}
    for m in ms:
        if not m["api"]:
            continue
        flt = f'space.meeting_code = "{CODE}" AND start_time >= "{m["date"]}T00:00:00Z" AND start_time <= "{m["date"]}T23:59:59Z"'
        for r in gws("conferenceRecords", "list", "--params", json.dumps({"filter": flt})).get("conferenceRecords", []):
            for rec in gws("conferenceRecords", "recordings", "list", "--params",
                           json.dumps({"parent": r["name"]})).get("recordings", []):
                uri = rec.get("driveDestination", {}).get("exportUri")
                if uri and rec.get("startTime"):
                    st = dt.datetime.fromisoformat(rec["startTime"].replace("Z", "+00:00")) + IST
                    m["recording"] = {"url": uri.split("?")[0], "start": st.strftime("%H:%M:%S")}


PROMPT = """You are building "Decision Replay" for Anand Subramanian (he leads Straive's Innovation Team). His brief, in his words:
meeting summaries tell you what we decided but lose WHY we changed our minds. Show the evidence behind a REAL decision
across SEVERAL meetings, where finding it yourself actually takes time. Concise: the whole story visible without clicking,
and step by step if you click.

Below are {n} Innovation Team meeting transcripts (auto captions: messy, misheard words). Each line: "<meeting id> <time> <speaker>: <text>".

Find the 5 most interesting decisions or directions that EVOLVED across at least 2 different meetings (a change of mind, a pivot,
a raised bar, a new requirement that reshaped something). Prefer ones a business visitor would find striking, and ones where
Anand himself steered. Skip trivia and logistics.

For each decision give 3-7 steps in time order. Each step = one moment: the meeting id, the EXACT time of the transcript line
that proves it (copy the time exactly as it appears; it must be a line spoken in that meeting), a one-line headline of what
changed (plain words, <= 14 words), and "why" (<= 22 words, the reason given or implied). Captions mishear names: write names
correctly where obvious (e.g. Nova, Anand, Hritik, Jivraj, Atharva, Ankit, Sujal).

JSON only:
{{"decisions":[{{"title":"<= 8 words","question":"the question this answers, <= 14 words","now":"where it stands at the latest meeting, <= 20 words",
"steps":[{{"m":"M3","t":"06:21:15","headline":"...","why":"..."}}]}}]}}

TRANSCRIPTS:
{body}"""


def chat(prompt):
    body = gateway.adapt_chat({"model": MODEL, "max_tokens": 12000, "response_format": {"type": "json_object"},
                               "messages": [{"role": "user", "content": prompt}]})
    body["reasoning_effort"] = os.environ.get("REPLAY_EFFORT", "medium")
    req = urllib.request.Request(gateway.base() + "/openai/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={**gateway.auth_header(), "Content-Type": "application/json"})
    import time, urllib.error as _ue
    for i in range(6):   # the gateway answers 429 when busy
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.loads(json.load(r)["choices"][0]["message"]["content"])
        except _ue.HTTPError as e:
            if e.code != 429 or i == 5:
                raise
            print(f"  429, retrying in {10 * (i + 1)}s", file=sys.stderr)
            time.sleep(10 * (i + 1))


def ground(decisions, ms):
    """Attach the real transcript line (and 1 line of context each side) to every step; drop steps that point nowhere."""
    by = {m["id"]: m for m in ms}
    out = []
    for d in decisions:
        steps = []
        for s in d.get("steps", []):
            m = by.get(s.get("m"))
            if not m:
                continue
            idx = next((i for i, l in enumerate(m["lines"]) if l[0] == s.get("t")), None)
            if idx is None:   # tolerate a few seconds of drift
                want = s.get("t", "")
                near = [i for i, l in enumerate(m["lines"]) if l[0][:7] == want[:7]]
                idx = near[0] if near else None
            if idx is None:
                print("  dropped (no such line):", s, file=sys.stderr)
                continue
            t, who, text = m["lines"][idx]
            if len(text.split()) < 6:   # "Okay." proves nothing
                print("  dropped (too short):", s, file=sys.stderr)
                continue
            ctx = [{"t": a, "who": b, "text": c} for a, b, c in m["lines"][max(0, idx - 2): idx + 3]]
            rec = None
            if m.get("recording"):
                sec = (dt.datetime.strptime(t, "%H:%M:%S") - dt.datetime.strptime(m["recording"]["start"], "%H:%M:%S")).seconds
                if sec < 6 * 3600:
                    rec = {"url": m["recording"]["url"], "at": sec}
            steps.append({**s, "date": m["date"], "label": m["label"], "t": t, "who": who, "quote": text,
                          "context": ctx, "recording": rec})
        if len({s["m"] for s in steps}) >= 2:
            out.append({**d, "steps": steps})
    return out


BG_PROMPT = """For each decision below (from Straive's Innovation Team meetings, led by Anand Subramanian), write "background":
2 short plain sentences for an outsider with NO context - what the thing is and why it came up. Use only what the steps and
quotes say; don't invent. Also fix "who" per step if captions misspelled a name (Nova, Anand, Hritik, Jivraj, Atharva...).
JSON only: {"decisions":[{"title":"<same title>","background":"..."}]}
DECISIONS:
"""


def backgrounds(decisions):
    slim = [{"title": d["title"], "question": d["question"], "now": d["now"],
             "steps": [{"date": s["label"], "who": s["who"], "headline": s["headline"], "quote": s["quote"][:300]}
                       for s in d["steps"]]} for d in decisions]
    got = {x.get("title"): x.get("background", "") for x in chat(BG_PROMPT + json.dumps(slim)).get("decisions", [])}
    for d in decisions:
        d["background"] = got.get(d["title"], "")


def render(data):
    page = (Path(__file__).parent / "page.html").read_text()
    (OUT / "index.html").write_text(page.replace("/*DATA*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/")))
    print("page ->", OUT / "index.html")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    if "--background" in sys.argv:   # add the outsider background to the existing data.json
        data = json.loads((OUT / "data.json").read_text())
        backgrounds(data["decisions"])
        (OUT / "data.json").write_text(json.dumps(data, indent=1, ensure_ascii=False))
        return render(data)
    if "--render" in sys.argv:   # page only, from the existing data.json
        return render(json.loads((OUT / "data.json").read_text()))
    ms = load()
    print("meetings:", ", ".join(f"{m['id']}={m['date']}({len(m['lines'])})" for m in ms))
    recordings(ms)
    body = "\n".join(f"{m['id']} {t} {who}: {text}" for m in ms for t, who, text in m["lines"])
    res = chat(PROMPT.format(n=len(ms), body=body))
    decisions = ground(res.get("decisions", []), ms)
    backgrounds(decisions)
    data = {"built": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "meetings": [{"id": m["id"], "date": m["date"], "label": m["label"], "lines": len(m["lines"]),
                          "recording": m.get("recording")} for m in ms],
            "decisions": decisions}
    (OUT / "data.json").write_text(json.dumps(data, indent=1, ensure_ascii=False))
    print(f"{len(decisions)} decisions -> {OUT/'data.json'}")
    render(data)
    for d in decisions:
        print(" -", d["title"], "|", " > ".join(f"{s['label']}" for s in d["steps"]))


if __name__ == "__main__":
    main()
