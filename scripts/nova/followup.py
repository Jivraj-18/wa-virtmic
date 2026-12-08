"""After a meeting: catch work people asked Nova for that never became a task, and queue it.

    python scripts/nova/followup.py <meeting_dir> [--dry-run]

Why: in the meeting itself a request can be lost (8 Dec 2026: Anand's "make the flow simpler, call through a real
telephone system ... any questions?" arrived in the same breath as "stop sharing" and only the stop was done).
This pass reads the whole meeting (who_said_what.txt: names from Meet's captions) and the tasks already queued
for it, asks a model which requests to Nova are still open, and queues those as normal tasks (task.py enqueue):
her worker does them and she reports at the next meeting on the same link (raised hand, then presents it).

Only people allowed to give her work (tasks.json allowed_requesters) count. Runs detached after every meeting
(meet/browser.py spawn_followup); simulations skip it unless NOVA_FOLLOWUP=1.
"""
import argparse, difflib, json, os, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
NAME = os.environ.get("MAYA_NAME", "Nova")
MODEL = os.environ.get("NOVA_FOLLOWUP_MODEL", "gpt-5.4-mini")

PROMPT = """You review a meeting that {name} (an AI teammate: a developer who builds demos, apps, code, research in
the background) attended. Find requests made TO {name} - work to do, changes or improvements to something she
built, feedback on her work that implies redoing it, things to look up or prepare - that are NOT already covered by
a task she queued (list below) and that she did not fully handle in the meeting itself.

Rules:
- Only requests aimed at {name} (named, or clearly addressed to her, e.g. feedback right after her demo).
- Feedback on her work ("the flow should be simpler", "it should call through a real phone system") IS a request:
  she improves the work. Write it as one concrete task.
- A task marked (done) only covers what was asked BEFORE it was done: feedback given after she presented the
  result (asking for changes) is NEW work and is open.
- Not: requests to other people, ideas merely discussed, things she already did live (answered, shared, stopped),
  things already in the queued tasks below (same intent = covered), small talk.
- One task per distinct piece of work: ALL feedback on the same work (content, flow, how it should run, e.g.
  "simpler" + "use a real phone") is ONE task, so it is rebuilt and presented once.
- "requester": the person's name as the captions show it. "task": self-contained, what to build/change and how
  (include repo/URL if it is about her earlier work), so a developer with no meeting context can do it.
- "quote": the person's own words (short) that show the request.
- If nothing is open, return an empty list. Be strict: a wrong task wastes hours.

TASKS ALREADY QUEUED FROM THIS MEETING:
{tasks}

HER EARLIER PROJECTS (repos):
{projects}

MEETING "{title}" (who said what; [Nova...] lines are her):
{transcript}

Reply with JSON only: {{"open": [{{"requester": "...", "task": "...", "quote": "..."}}]}}"""


def chat(prompt: str) -> dict:
    import gateway
    body = {"model": MODEL, "max_tokens": 1500, "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": prompt}]}
    body = gateway.adapt_chat(body)
    if str(body.get("model", "")).startswith("gpt-5"):
        body["reasoning_effort"] = os.environ.get("NOVA_FOLLOWUP_EFFORT", "low")
    req = urllib.request.Request(gateway.base() + "/openai/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={**gateway.auth_header(), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(json.load(r)["choices"][0]["message"]["content"])


def allowed(requester: str, names: list) -> bool:
    r = requester.lower()
    return bool(names) and any(n in r for n in names)


def run(d: Path, dry=False) -> list:
    import task as T
    from meet.maya import task_requesters
    meta = json.loads((d / "meta.json").read_text())
    url, started = meta.get("url", ""), float(meta.get("started") or 0)
    src = d / "who_said_what.txt" if (d / "who_said_what.txt").exists() else d / "transcript.txt"
    text = src.read_text(errors="replace")
    if len(text.strip()) < 200:
        print("followup: almost no transcript")
        return []
    q = [x for x in T.load_queue() if x.get("meeting_url") == url and x.get("created", 0) >= started - 600]
    tasks = "\n".join(f"- ({x['state']}) for {x.get('requester')}: {x['task'][:400]}" for x in q) or "(none)"
    res = chat(PROMPT.format(name=NAME, tasks=tasks, projects=T.projects_text()[:3000], title=meta.get("title") or "",
                             transcript=text[-60000:]))
    names, out = task_requesters(), []
    for it in res.get("open") or []:
        who, what = str(it.get("requester") or "").strip(), str(it.get("task") or "").strip()
        if not who or not what:
            continue
        if not allowed(who, names):
            print(f"followup: skipped (not allowed to give work): {who}: {what[:120]}")
            continue
        if any(difflib.SequenceMatcher(None, what.lower(), x["task"].lower()).ratio() > 0.6 for x in q):
            continue
        ctx = (f"Missed in the meeting and caught afterwards from the transcript. {who} said: \"{it.get('quote', '')}\" "
               "If this involves phoning or messaging real people, test only with Jivraj (the owner), nobody else.")
        print(f"followup: {'WOULD QUEUE' if dry else 'queued'} for {who}: {what}")
        if not dry:
            x = T.enqueue(f"Asked by {who} in the {meta.get('title') or 'meeting'} on "
                          f"{time.strftime('%d %b %Y', time.localtime(started))}: {what}",
                          who, url, meta.get("title") or "", ctx)
            out.append(x)
            q.append(x)
        else:
            out.append(it)
    if not out:
        print("followup: nothing open")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("meeting_dir")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    run(Path(a.meeting_dir), a.dry_run)


if __name__ == "__main__":
    main()
