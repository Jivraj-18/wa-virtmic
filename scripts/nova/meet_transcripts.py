#!/usr/bin/env python3
"""Download Google Meet transcripts (Meet REST API via gws) for a meeting code.

    python scripts/nova/meet_transcripts.py tci-vmvz-rxt --days 35
    python scripts/nova/meet_transcripts.py --all --days 35       # every meeting the account was in

Saves one file per meeting: ~/nova_meetings/api/<YYYY-MM-DD_HHMM>_<code>.txt  ("Speaker: text" lines).
Existing files are skipped. Only meetings the gws account attended (and that had transcription on) appear.
"""
import argparse, json, os, subprocess, sys, time

OUT = os.path.expanduser("~/nova_meetings/api")


def gws(*args):
    r = subprocess.run(["gws", *args], capture_output=True, text=True, timeout=120)
    try:
        return json.loads(r.stdout or "{}")
    except json.JSONDecodeError:
        return {}


def paged(resource, key, params):
    out, tok = [], None
    while True:
        p = dict(params, **({"pageToken": tok} if tok else {}))
        d = gws("meet", *resource, "list", "--params", json.dumps(p))
        out += d.get(key, [])
        tok = d.get("nextPageToken")
        if not tok:
            return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("code", nargs="?", help="meeting code, e.g. tci-vmvz-rxt")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--days", type=int, default=35)
    a = ap.parse_args()
    if not a.code and not a.all:
        ap.error("give a meeting code or --all")
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - a.days * 86400))
    flt = f'start_time >= "{since}"' + (f' AND space.meeting_code = "{a.code}"' if a.code else "")
    recs = paged(["conferenceRecords"], "conferenceRecords", {"filter": flt, "pageSize": 100})
    os.makedirs(OUT, exist_ok=True)
    for r in sorted(recs, key=lambda r: r.get("startTime", "")):
        code = a.code or gws("meet", "spaces", "get", "--params",
                             json.dumps({"name": r["space"]})).get("meetingCode", r["space"].split("/")[-1])
        st = r.get("startTime", "")[:16].replace("T", "_").replace(":", "")
        path = f"{OUT}/{st}_{code}.txt"
        if os.path.exists(path):
            print("have", path); continue
        names = {}
        for p in paged(["conferenceRecords", "participants"], "participants", {"parent": r["name"], "pageSize": 100}):
            who = p.get("signedinUser") or p.get("anonymousUser") or p.get("phoneUser") or {}
            names[p["name"]] = who.get("displayName", "?")
        lines = []
        for t in paged(["conferenceRecords", "transcripts"], "transcripts", {"parent": r["name"]}):
            for e in paged(["conferenceRecords", "transcripts", "entries"], "transcriptEntries",
                           {"parent": t["name"], "pageSize": 100}):
                lines.append(f"{e.get('startTime', '')[11:19]} {names.get(e.get('participant'), '?')}: {e.get('text', '')}")
        if not lines:
            print("no transcript", st, code); continue
        open(path, "w").write("\n".join(lines) + "\n")
        print("saved", path, len(lines), "lines")


if __name__ == "__main__":
    sys.exit(main())
