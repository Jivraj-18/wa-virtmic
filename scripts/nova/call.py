"""Nova places a real phone call: a WhatsApp voice call from this phone with the live AI voice (scripts/wa_call.py).

    python scripts/nova/call.py --to "Sujal Pradhan" --to "Hritik Roshan Maurya" \
        --message "Hi Sujal, Nova here ..." --brief-file brief.txt [--max 300] [--wait 60]

For each person in order: send the WhatsApp message first (heads-up), wait --wait seconds, call. If they don't
pick up (no speech from them), go to the next person. Prints a JSON result: who answered and the transcript.

Only people on the allow-list may be messaged or called: ~/.config/nova/calls.json
{"allowed_callees": ["Sujal Pradhan", ...]} (the owner decides; names must match one WhatsApp contact). Her task
worker may run this script (scripts/nova/task.py), so the allow-list is the guard against calling the wrong person.
"""
import argparse, json, os, re, subprocess, sys, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CONF = Path.home() / ".config" / "nova" / "calls.json"


def allowed() -> list:
    try:
        return [x.lower() for x in json.loads(CONF.read_text()).get("allowed_callees", [])]
    except Exception:
        return []


def run(cmd, timeout):
    return subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, timeout=timeout)


def call_one(who, brief, max_s):
    # a briefed call is self-contained: no back-office hand-offs (they add seconds of silence, e.g. at "hello")
    env = dict(os.environ, LIVE_CLAUDE_TOOL=os.environ.get("NOVA_CALL_DESK", "0"))
    p = subprocess.run([sys.executable, "-u", "scripts/wa_call.py", who, "--brief", brief, "--max", str(max_s)],
                       cwd=REPO, capture_output=True, text=True, timeout=max_s + 240, env=env)
    out = p.stdout + p.stderr
    lines = [re.sub(r"^\S+ \[[\d:.]+\] ", "", l).strip() for l in out.splitlines()
             if re.search(r"\] (AI|CALLER)\b", l)]
    answered = any(l.startswith("CALLER") for l in lines)
    m = re.search(r"(\S*/scripts/calls/\d{8}_\d{6})", out)
    if m and Path(m.group(1)).is_dir():      # the full log next to the recording (call_diag.py reads it)
        (Path(m.group(1)) / "call.log").write_text(out[-400000:])
    return {"who": who, "answered": answered, "lines": lines[-80:], "call_dir": m.group(1) if m else "",
            "error": "" if p.returncode == 0 else out.strip().splitlines()[-1:][0][:300] if out.strip() else "failed"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--to", action="append", required=True, help="contact name; repeat for fallbacks, in order")
    ap.add_argument("--message", default="", help="WhatsApp message sent before calling ({first} = first name)")
    ap.add_argument("--brief", default="")
    ap.add_argument("--brief-file")
    ap.add_argument("--max", type=int, default=300)
    ap.add_argument("--wait", type=int, default=60, help="seconds between the message and the call")
    a = ap.parse_args()
    brief = Path(a.brief_file).read_text() if a.brief_file else a.brief
    if not brief.strip():
        sys.exit("a --brief or --brief-file is required (what the call is about)")
    ok = allowed()
    bad = [w for w in a.to if w.lower() not in ok]
    if bad:
        sys.exit(f"not on the call allow-list ({CONF}): {', '.join(bad)} - ask the owner")
    tries = []
    for who in a.to:
        if a.message:
            r = run([sys.executable, "scripts/wa_msg.py", who, a.message.replace("{first}", who.split()[0])], 120)
            tries.append({"who": who, "messaged": r.returncode == 0})
            time.sleep(a.wait)
        res = call_one(who, brief.replace("{first}", who.split()[0]), a.max)
        tries.append(res)
        if res["answered"]:
            break
    print(json.dumps({"answered_by": next((t["who"] for t in tries if t.get("answered")), ""), "tries": tries},
                     indent=1))


if __name__ == "__main__":
    main()
