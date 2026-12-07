# WhatsApp Web call with a TTS virtual microphone (proof of concept)

Goal: a TTS voice acts as the **microphone** for a WhatsApp Web voice call, entirely inside this Codespace.

## Audio routing

```
speak.py ──edge-tts──ffmpeg──paplay──▶ virtmic_sink ──monitor──▶ virtmic (DEFAULT SOURCE) ──▶ Chrome mic ──▶ caller
caller ──▶ Chrome speaker ──▶ callout_sink (DEFAULT SINK) ──monitor──▶ callout_sink.monitor (record caller here)
```

## Files

| File | Purpose |
|---|---|
| `install.sh` | apt: Google Chrome stable (.deb), pulseaudio, pulseaudio-utils, ffmpeg. pip: edge-tts, numpy, playwright, websockets, pyyaml. Claude Code. Idempotent (devcontainer `postCreateCommand`) |
| `demo.sh` | `make demo` / `make stop`: one-command start (audio, Chrome, auto_answer), noVNC URL, QR walk-through. `--dry-run` |
| `doctor.py` | `make doctor`: read-only health check with a fix per failure. `--offline`, `--redact`, `--url`, `--wait-login SECS` |
| `win_agent.py` | Windows path (untested): the same realtime agent with `sounddevice` I/O for WhatsApp Desktop + VB-Cable. See `WINDOWS.md` |
| `audio_setup.sh` | Starts the PulseAudio user daemon and creates `virtmic_sink`, `virtmic`, `callout_sink`. Can be re-run safely |
| `test_virtmic.sh` | Plays a 440 Hz tone into `virtmic_sink`, records 3 s from `virtmic`, prints RMS. `DUR=12 ./test_virtmic.sh -- CMD` records while CMD plays |
| `rms.py` | Prints the RMS/dBFS of a WAV file |
| `speak.py` | `python scripts/speak.py "text"`: synthesizes speech with edge-tts (en-IN-NeerjaNeural) and plays it into `virtmic_sink` |
| `launch_chrome.sh` | Headed Chrome on DISPLAY :1 with PULSE_SERVER, a persistent profile (`~/.config/wa-chrome-profile`) and CDP on :9222. Opens web.whatsapp.com |
| `cdp_eval.py` | Inspects the WhatsApp tab over CDP: `status`, `console SECS`, `js EXPR` |
| `auto_answer.py` | Watches WhatsApp Web over CDP, pre-grants mic permission, clicks **Accept** on incoming calls, moves Chrome's streams to virtmic/callout_sink, speaks the greeting, and **records every call end to end** into `calls/<ts>/`: `ai.wav` (what we sent), `caller.wav` (what we received), `call_stereo.wav` (L=AI, R=caller), `call_mix.mp3`, and `transcript.txt` (timestamped). Recording stops 3 s after hang-up. Log: `auto_answer.log` |
| `realtime_agent.py` | **Live two-way voice agent** (default mode of `auto_answer.py`). Streams caller audio (callout_sink.monitor) to OpenAI `gpt-realtime` and plays its replies into virtmic_sink. The caller can interrupt, and a live transcript goes to `calls/<ts>/transcript_live.txt`. The LLM gateway can't proxy WebSockets, so it fetches a short-lived key from `/openai/v1/realtime/client_secrets` (plain HTTP, with a unique nonce to avoid the gateway cache) and connects directly to `wss://api.openai.com`. Measured with the E0 harness: median **1.2–1.4 s** from the end of the caller's voice to the AI's first audio (the earlier "0.3–0.6 s" figure counted only from the reply request). Standalone test: `python3 scripts/realtime_agent.py --seconds 30` |
| `sim_call.py` | **E0 test harness**: a scripted TTS caller with private sinks (`virtmic_<tag>`/`callout_<tag>`) that runs any agent, records both sides and writes latency metrics. See `experiments/E0/` |
| `publish_run.py` | Copies a simulated run (≤60 s clip, transcript, metrics) into `docs/media/<ID>/` for the results site |
| `transcribe.py` | Speech-to-text via the LLM gateway. `call_segments()` = the post-call transcript in ONE request, always in English (translated): both recordings to Gemini (`TRANSCRIBE_MODEL`, default gemini-3.8-flash), fallback whisper-1 `/audio/translations` on the mixed call with speakers labelled by loudness. Runs in the background after a call. `segments()` (per-utterance gpt-4o-transcribe) is the old, slow path kept as a last resort and for sim_call.py. |
| `.env` (gitignored, see `.env.example`) | `LLM_GATEWAY_BASE`, `LLM_GATEWAY_TOKEN` for an OpenAI-compatible LLM gateway (TTS `/openai/v1/audio/speech` gpt-4o-mini-tts, STT, Realtime client secrets). `speak.py` uses it by default, `--engine edge` uses edge-tts |
| `gateway.py` | Reads the gateway settings and builds the auth header |
| `callcenter.py` | **E1 call-center mode**: `start --context DIR` (runs `auto_answer.py --context DIR` in the background), `stop`, `status`, `start --check/--dry-run` (no Chrome), `agent` (context-built agent for `sim_call.py`), `summarize`. See `experiments/E1/RESULTS.md` |
| `context.py` | E1: loads a context folder (`instructions.md`, `config.yaml`, `knowledge/*.md/.txt/.pdf`) and builds the agent's instructions/kwargs. Re-read on every call |
| `call_summary.py` | E1: writes `summary.md` (caller, request, promises, follow-ups) for a call or sim-run folder via a chat completion on the LLM gateway |
| `dashboard.py` + `dashboard.html` + `dashboard.sh` | **Live observability page, reachable from anywhere.** `bash scripts/dashboard.sh start` runs the server (127.0.0.1:8790, stdlib only, ~30 MB) and a Cloudflare quick tunnel (`pkg install cloudflared`, no account) under a supervisor that restarts either, and prints the private link (`dashboard.sh link`; it changes when the tunnel restarts). The page polls every 2 s (a long-lived stream stalls behind the quick tunnel; big data only when changed): phone RAM / swap / disk / battery, RAM and CPU of our processes grouped by component (WhatsApp Chrome, Nova Chrome, Xvfb, PulseAudio, Claude Code, python agents…) every 2 s with 1 h charts; service health; Nova's queue; every agent Claude Code session (meeting desk, Nova tasks, memory updates, WhatsApp helper) with live ones streaming their steps; memory.md + projects; log tails. Access token in the link's #fragment (`~/.config/nova/dashboard_token`; delete + restart to revoke), all text redacted, private steps' output withheld. Android hides `/proc/stat`, so CPU is our processes only |
| `rtc_stats.py` | **Network quality of a live call.** A page-start hook (installed with `mic_apm.install` for WhatsApp and in `meet/browser.py` for Meet) only records each `RTCPeerConnection` and adds `window.__rtcStats()`: round trip, direct/relay route, loss / jitter / concealed audio (= audible glitches) / kbps both ways. `python scripts/rtc_stats.py` prints the live calls; the dashboard reads it every 2 s. Pages loaded before the hook get it on first read (catches later connections only). Phone-wide byte counters are blocked by Android (`/proc/net`, `/sys/class/net`) |
| `handoff.py` + `handoff.html` | **Escalation to a person on this phone.** When the AI says "let me connect you to a person" (or the caller needs a human), the phone rings: a ringtone plus a spoken "<caller> needs a person: <reason>" on the phone speaker (`OpenSL_ES_sink`), and Chrome opens `http://localhost:8787`. Tap **Answer** and the AI is stopped. The caller then hears your voice through the phone's mic, and you hear them on the phone speaker (page ↔ 16 kHz PCM over a localhost WebSocket on :8788 ↔ `callout_sink.monitor`/`virtmic_sink`). The page also has **Take over** during any live call, plus **Mute** and **Hang up**. No answer within 45 s (`HANDOFF_RING_SECS`) means the AI takes a message instead. The server is kept up by `answer_daemon.sh` (log: `scripts/handoff.log`, opt out with `HANDOFF=0`). Test: `python3 scripts/handoff.py ring`, then `python3 scripts/handoff.py end`. It uses a browser page because Termux itself has no mic permission (`module-sles-source` fails to load) |
| `call_check.sh` | During a call: checks/fixes Chrome's stream routing, speaks the test line, records the caller |

## Run order

One-command flow (E6). Every step is idempotent.

1. **(automatic)** Creating/rebuilding the container runs `bash scripts/install.sh` (`postCreateCommand`: Chrome .deb, pulseaudio,
   ffmpeg, Python modules, Claude Code; skips what is already installed). Every start runs `bash scripts/audio_setup.sh`
   (`postStartCommand`). Both can be run by hand any time (`make install`, `make audio`).
2. **(manual, once)** `cp scripts/.env.example scripts/.env` and fill in `LLM_GATEWAY_BASE` / `LLM_GATEWAY_TOKEN`.
3. `make demo` (or `bash scripts/demo.sh`): runs `audio_setup.sh`, `launch_chrome.sh` (if Chrome isn't up yet) and
   `auto_answer.py` in the background (log: `scripts/auto_answer.log`; not started twice), prints the noVNC URL, then watches the
   WhatsApp login. `make demo-dry` / `--dry-run` only checks and prints what it would do.
4. **(manual, first time only)** Open the printed noVNC URL (`https://<codespace>-6080.app.github.dev/vnc.html?autoconnect=true&resize=scale`,
   also in the **Ports** tab, port 6080; password `vscode`). Scan the WhatsApp QR with your phone (WhatsApp > Linked devices >
   Link a device). `make demo` prints "WhatsApp Web is logged in." when done.
5. `make doctor` (`python3 scripts/doctor.py`): read-only PASS/WARN/FAIL for PulseAudio, devices, noVNC, Chrome CDP, WhatsApp
   login, auto_answer, `.env`, gateway, a realtime key and `api.openai.com`, with the exact fix for each failure.
6. **(manual)** Have someone WhatsApp voice-call this account. Don't answer on the phone. Ask whether they heard the AI voice.
7. `make stop` stops `auto_answer.py` (Chrome keeps running; `bash scripts/demo.sh stop --chrome` closes it too).

Without a phone: `make sim` (E0 `basic_qa` simulated call on private sinks; `TAG=...` names the run).

Manual equivalents (what `make demo` runs): `bash scripts/install.sh`, `bash scripts/audio_setup.sh` (then `bash scripts/test_virtmic.sh`
should print AUDIO PRESENT), `bash scripts/launch_chrome.sh`, `python3 scripts/cdp_eval.py status` (`chatList: True` once logged in),
`setsid nohup python3 -u scripts/auto_answer.py > scripts/auto_answer.log 2>&1 < /dev/null &` (`--once` stops after one call;
`--mode greeting` plays the fixed greeting instead of the live agent). Manual alternative to auto-answer: answer in noVNC Chrome,
click Allow, then run `bash scripts/call_check.sh`.

Storage (phones have little): Chrome's output is discarded by default. `CHROME_LOG=/tmp/chrome.log bash scripts/launch_chrome.sh`
keeps ERROR-level lines, capped at 5 MB (`CHROME_LOG_MAX_BYTES`), for debugging a Chrome that won't start. A call records
about 23 MB per minute. `scripts/calls/` is pruned oldest-first to `CALLS_MAX_MB` (default 1000) before each call, and below
`DISK_MIN_FREE_GB` free (default 2) calls are answered but not recorded. `python3 scripts/diskguard.py` shows both.

## Verified results

- Step 3 (tone → virtmic): RMS 2762.6 (−21.5 dBFS), AUDIO PRESENT. Silence control: RMS 0.
- Step 4 (speak.py → virtmic): RMS 1609.5 (−26.2 dBFS), AUDIO PRESENT. edge-tts needs about 4 s of network time before playback starts.
- Gateway TTS (gpt-4o-mini-tts) → virtmic: RMS 3080.9 (−20.5 dBFS), AUDIO PRESENT. About 4 s per request.
- Step 5: Chrome 158 headed on :1, CDP on :9222, WhatsApp Web loaded and showing its QR code.
- Step 6 call test (2026-11-18 07:36): auto-answered through the Accept button, with no mic prompt thanks to the CDP grant. Chrome played the call into callout_sink.
  The caller recording had RMS 1307 (that audio was later deleted by mistake; the transcript survives in `calls/20261118_073603/`). Transcript: caller said "Hello", and right after the AI greeting, **"I can hear you."**
  **Result:** the friend said they heard the AI voice. Clarity was not confirmed, because the user wasn't on the call. Later calls are recorded on both sides in `calls/` so the sent audio can be checked.
  Known gap: we can record what we send and what we receive, but not what the caller's phone actually played. Network breakups on their side wouldn't show up.

- Call 2026-11-18 07:53 (friend, 30 s, `calls/20261118_075302/`): the caller said "Hello" several times. The greeting played only at 0:20, because a gateway TTS request took about 12 s during that call (1.3 s normally). The caller hung up about 7 s after it without replying.
  Fix: the greeting is now generated when the watcher starts (`greeting.wav`) and plays as soon as Chrome's mic is live.
- **Call 2026-11-18 07:56 (test caller, 42 s, `calls/20261118_075626/`): PASS.** Answered automatically, greeting at 0:03.
  The caller replied **"Yes."** (0:10) and **"I could hear you."** (0:14). Both sides were recorded and transcribed.
  The TTS voice works as the WhatsApp Web microphone. The caller confirmed it by voice; it was not rated for clarity.

- The test caller's chat feedback after the 07:56 call: "same… can you hear me say yes… that's all". The AI only ever said one fixed line. **Change:** the AI now holds a live realtime conversation (gpt-realtime). In a simulated test it heard "What is two plus two?" and answered "Two plus two is four." 0.3 s later. Not yet tested on a real call.

## Notes / gotchas
- WhatsApp Web call signalling is an E2E-encrypted binary WebSocket. Incoming calls are detected from the DOM (`aria-label="Accept"`), not from network traffic.
- Our own `parecord`/`paplay` streams are also Pulse clients. Only streams whose process is Chrome are moved, otherwise the recorder gets rerouted.
- `module-suspend-on-idle` is unloaded by `audio_setup.sh`. Otherwise `virtmic` is suspended while silent, `ai.wav` only starts when the greeting plays, and the AI/caller timelines drift apart. The two calls above were realigned afterwards.
- Speech-to-text on very short noises produces junk ("Gua", "Logo.", Korean text), even with `language=en`. Treat 1-word lines with low confidence.
- LLM gateway limits: (1) it can't proxy WebSocket upgrades (`missing Sec-WebSocket-Key`), so `/openai/v1/realtime` and Gemini Live can't be used through it directly. (2) It caches identical POST bodies (`X-Cache`), so the same ephemeral key/session came back. (3) It returns 429 on bursts. (4) Gemini `auth_tokens` could not be tested (429).
- Mic permission granted over CDP lasts only for that Chrome session. `auto_answer.py` grants it again on every start.

## Nova - AI teammate on Google Meet (`scripts/nova/`, skill nova-meet / nova-gws)
| script | what |
|---|---|
| `nova/nova.py` | one CLI: `join <url>`, `leave`, `status`, `probe [--text]`, `login-check`, `upcoming`, `autojoin`, `notes`, `meetings`, `chrome up/down` |
| `nova/autojoin.sh` | supervisor for the Calendar watcher (heartbeat, restarts, keeps Chrome + maya_* devices ready) |
| `nova/calendar_watch.py` | Calendar via gws: events with Meet links, which ones to join (`~/.config/nova/autojoin.json`) |
| `nova/notes.py` | post-meeting notes (detached): Meet transcript/Gemini notes from the Calendar event + Nova's captions -> notes.md, optional email |
| `nova/google_login.py` | text-only Google login of Nova's Chrome (password on stdin, never stored) |
| `nova/install_gws.sh` | install gws on native Termux (static musl build + proot resolv.conf wrapper) |
| `meet/` | the meeting agent itself (formerly "Maya", E4): browser control, captions/chat reader, addressing rules |

## Nova's screen-share demos (`scripts/demo/`; skill nova-meet)
Nova drives ONE browser tab like a person and sees it as TEXT: no screenshots, no video.
- `screen.js` (injected into the tab): the screen map from the DOM + geometry: stable numbers `[n]` per control,
  regions (POPUP first, MAIN in full lines, NAV/HEADER/SIDE as one compact line each), position words
  (`@top-right`), table rows (`Edit (row "Globex")`), what is ABOVE/BELOW the fold. ~2k chars, ~80 ms on GitHub /
  Wikipedia. Plus the visible cursor (eased glide), click ripple and highlight for the people watching.
- `hands.py`: raw CDP over one websocket (no Playwright), REAL mouse/keyboard input. Commands: `state`, `find`,
  `point`, `click`, `type` (one character at a time), `press`, `scroll`, `highlight`, `select`, `read`, `back`,
  `goto`, `tabs`, `tab`, `follow <spoken words>` (point at the thing the words name, no model), `changes`.
  Every action returns what changed on screen. `python -m scripts.demo.hands [--port 9333] [--tab x] <cmd>`;
  `repl` = one command per line on stdin, JSON out.
- `director.py`: voice <-> hands. Her streamed words move the cursor to what she names; a hand-off while presenting
  -> fast model plans hands commands (re-plans after a page/popup change or a blocked click, max 3 rounds), her
  voice gets the screen back in plain words. Pre-plans when a client's sentence ends.
- Meet: `browser.share_tab` / `stop_sharing` (no picker: Chrome flag + the tab renamed to `SHARE_MARK`);
  `nova.py join --demo <url>`, `nova.py present <url>|now|stop`; by voice: "share your screen" / "stop sharing".
- Tests: `tests/test_demo_hands.py`, `tests/test_demo_director.py`, `tests/test_demo_present.py`,
  `tests/nova_sim/run_demo_sim.py` (full voice sim).
