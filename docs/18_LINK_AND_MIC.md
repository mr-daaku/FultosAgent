# 18 — Link and microphone

## Architecture

```mermaid
flowchart LR
    Phone <-->|LAN WebSocket /link| Link[Link listener]
    Link --> Bridge[Link bridge]
    Link <-->|JPEG| Screen[Windows desktop capture]
    Mic[PC microphone] --> Audio[PCM utterance + VAD]
    Bridge --> Audio
    Audio --> STT[Local CPU or configured STT API]
    STT --> Intake[InboundMessage intake]
    Bridge -->|typed command| Intake
    Telegram --> Intake
    Intake --> Worker[TaskManager and agent gate]
    Worker --> Bus[EventBus]
    Bus --> Bridge
    Bus --> Overlay[Qt pill and Settings process]
    Overlay -->|private local control pipe| Runtime[Application services]
    Runtime --> Link
    Runtime --> Mic
```

The Windows agent owns the event loop, WebSocket listener, single task worker, and SQLite
connection. Audio callbacks enqueue bounded chunks via `call_soon_threadsafe`. Capture and
JPEG encoding, device probing, keyring I/O, and CPU STT run in worker threads. Cloud STT uses
async HTTP. Qt runs in the existing child process and presents key, device and job status
over private JSON lines. Stop closes the listener, cancels stream and audio tasks, and follows
the existing worker shutdown path. The local API remains bound to 127.0.0.1.

## Files and responsibilities

| Area | Paths and responsibilities |
|---|---|
| Link | `link/protocol.py` wire validation and framing, `auth.py` key and lockout, `session.py` controller state, `server.py` sockets, `netinfo.py` LAN adapters, `firewall.py` UAC action |
| Media | `link/screen_stream.py` capture and pacing, `link/bridge.py` inbound and outbound messages, `channels/voice/audio_in.py` utterance assembly, `vad.py` energy endpoint, `stt.py` provider choice, `integrations/whisper_local.py` CPU adapter, `mic_pc.py` input driver, `mic_stream.py` PTT and levels |
| App | `core/link_settings.py` validated config, `core/link_runtime.py` listener and overlay controls, `core/inbound.py` task intake, `core/voice_runtime.py` mic lifecycle. Existing task manager, gate, and Telegram adapters carry provenance and status. |
| Desktop | `cursor/pill_host.py` Qt integration, `cursor/status_pill.py` layout, `cursor/pill_position.py` drag and bounds, `cursor/pill_link.py` pairing and capture privacy, `ui/theme.py` palette, `ui/pill_widgets.py` indicators, `ui/settings_window.py` navigation, one settings page per file |
| QA | `scripts/mock_phone.py` client, `scripts/ui_snap.py` DPI renders, unit tests per subsystem, `tests/integration/test_link_voice.py` voice-to-task path, `docs/PHONE_TEST.md` phone checks |

Source files stay within 200 lines. See doc 07 for exact paths, doc 05 for the local API,
and doc 09 for the L1–L9 sequence.

## Threat model and local controls

- Link is off by default. Enable selects one on-link IPv4 adapter and binds a separate
  listener. Loopback is available for diagnostics. A browser Origin and an off-subnet
  peer are rejected. Plaintext on the LAN is for home Wi-Fi or the owner's hotspot.
- A 60-bit key proves knowledge through the challenge. Every socket has a fresh 128-bit
  nonce. Compare MACs in constant time. Lock out an IP for five minutes after its fifth
  failed proof in 60 seconds. Limit pending handshakes, messages and utterances. Regenerate
  rotates the key and closes the controller. Persistent mode uses Windows keyring only.
- Treat Link text and any voice transcript as lower trust. HIGH and CRITICAL calls require
  Telegram or desktop approval. Until that confirmation flow exists, the gate denies them
  from these sources in every security mode. The v1 control actions are stop, pause and
  resume for task execution.
- Log audit event names and outcomes. Keep keys, MACs and audio out of logs and audit
  detail. While viewing, the desktop hides the pairing key and masks secret fields before
  screen capture starts. The owner can copy and regenerate from local controls.
- Anyone on the same network who can intercept traffic can see commands, audio and screen
  frames or interfere with a connection. A fresh nonce prevents reuse of a captured proof
  in a new handshake. AES-GCM session encryption is v1.1 hardening. Keep the link off on
  other networks. Mirroring replies to Telegram requires the owner to enable it.

## Media pipeline

Phone audio arrives as PCM16 16 kHz mono. Push-to-talk and toggle finish on `audio.stop`.
Auto mode is experimental and ends an utterance after 1.2 seconds of silence following
speech. Keep up to 60 seconds in memory and transcribe once. One utterance per source is
active at a time. A cancelled or empty utterance is discarded.

Auto STT tries the installed and cached local model before an eligible cloud route.
Cloud sends a WAV to the configured ASR model's OpenAI-compatible `/audio/transcriptions`
endpoint. Use the configured language or auto-detect. Bias with Hinglish app names.
Use model `small`, CPU int8 and VAD for the optional faster-whisper adapter. Model
downloads and software installation are explicit setup steps. A missing PC input device
displays **No mic**. The phone and mic use the same task queue as Telegram.

The screen worker resizes captures to the negotiated width, skips unchanged samples and
JPEG-encodes changed frames. Drop frames while the socket buffer exceeds 512 KiB. Reduce
the capture rate and JPEG quality under pressure. Report sent rate, frame size and capture
time. Use monitor 0 for the whole virtual desktop and 1+ for a selected monitor.

## Settings defaults

| Key | Default |
|---|---|
| `link.enabled`, `link.bind`, `link.port` | false, auto adapter, 8766 |
| `link.key_mode`, `link.allow_confirm_from_phone`, `link.allow_remote_shutdown` | per_start, false, false |
| `link.mirror_to_telegram` | false |
| `link.screen.fps`, `quality`, `max_w`, `monitor` | 8, 55, 1280, 0 |
| `voice.stt.provider`, `voice.stt.language`, `voice.mic_device` | auto, auto, system default |
| `voice.mic_enabled` | true with push-to-talk and graceful device detection |
| Pill appearance | 100% opacity and normal size, per-user saved placement |

Save the local controls with non-secret runtime preferences. Apply bind, port or key-mode
changes together because they restart the listener. The firewall button requests UAC with
a TCP port rule scoped to the local subnet. Windows can classify hotspot Wi-Fi as Public.
The local network test checks a local socket. Phone and firewall reachability need a peer.

## Pill and Settings

`ui/theme.py` defines bg-deep #240A12, surface #4A1020, primary-deep #7A1F3D,
primary #A83D5A, accent-light #D98A9B, neutral #4A3A40, text #FBEFF3, text-muted
#C9A9B3, border rgba(217,138,155,0.28), and danger-glow #FF6B8A. Status dots use
ok #7BE0A8, warn #F5C774, and error #FF6B8A. Use adjacent vertical gradients,
a one-pixel light rim, soft burgundy shadow, and rounded corners. Use local Inter
or Segoe UI and a minimum 36 px target. Text contrast is at least 4.5:1.

The 52 px pill shows drag grip, pairing and eye chip, Telegram dot, mic and level,
elided task and step count, status, Stop, and Settings. The transcript bubble fades
after four seconds. Double-click on the grip toggles a dot-and-Stop pill. Drag
snaps near work-area edges and restores a valid monitor after changes.

The ~780×560 Settings window has six pages. Models contains provider, key, connection
test and per-role selections. Link contains enable, key, adapter, port, mode, firewall
and device controls. Voice contains STT route, language, mic picker and level test.
Screen contains resolution, rate, quality and monitor. Appearance contains size,
opacity and position reset. About contains version, logs and README. Use short labels,
helper text, masked secret fields with local show/copy controls, inline test chips,
autosave feedback and Apply for changes that restart the listener.

## Tests and risks

Exercise framing, one-controller races, lockout expiry, voice fallback, silence,
oversized messages, capture pressure, and task gating in tests. Verify mock-phone
handshake, real Windows JPEGs, WAV-to-task, mic absence, rotation and Stop. Inspect
all synthetic UI states at 100%, 125% and 150% and compare to a live screenshot.
Measure changed-screen rate, JPEG size, CPU, ping and capture latency. Report real
phone, hotspot, hardware mic or UAC gaps from this PC.

Port conflicts and adapter readdressing surface in the Link page. A silent screen
produces fewer frames than the requested rate. Cloud model availability varies by
account and must be verified against its endpoint. CPU model cold starts and
provider timeouts are reported separately from device absence.

## Audio recovery and QR pairing (F1–F4)

Validate binary frame structure in Link, and align PCM in the utterance accumulator.
An empty payload is a no-op. Carry one split sample byte into the next frame and drop
it at the utterance end if unmatched. LAST records the boundary; hold and toggle still
wait for `audio.stop`, so cancel discards the recording. A malformed header, kind or
flags cancels only the recording and returns `BAD_MEDIA`. Limits still close the socket.
Log counts, sizes, audio duration and end reason without recording audio or IDs.
Bound STT to 28 seconds, leaving time to deliver a transcript or error and an idle status
before normal task updates. Publish no-provider guidance to the phone, pill and Voice page.
One local worker can finish an expired inference without accepting a duplicate job.
Build the pairing URI from the bound address and current LAN candidates. Render a Segno
level-M matrix with Qt and a four-module quiet zone. Both desktop entry points open one
card. Address changes refresh it without extending its 60-second lifetime. Key rotation
and Link off close it. See [Phone steps](PHONE_TEST.md) and `ui_snap.py --link-only`.

## Shared contract

```text
=========== SHARED CONTRACT: FULTOS LINK PROTOCOL v1 (PC agent <-> phone app; local network only) ===========
Transport: WebSocket `ws://<PC_IP>:<PORT>/link`, default PORT 8766, one controller at a time. Text frames = JSON `{"t":"<type>",...}`; binary frames = media. UTF-8, integers little-endian.

1) Pairing key: 12 chars from the Crockford base32 alphabet 0123456789ABCDEFGHJKMNPQRSTVWXYZ (CSPRNG), displayed XXXX-XXXX-XXXX. Normalize before use: uppercase, strip spaces and dashes, O->0, I/L->1. The key is never sent over the network.

2) Handshake
 C->S {"t":"hello","v":1,"device":"Pixel 7","dev_id":"<uuid kept on phone>","app":"0.1.0"}
 S->C {"t":"challenge","v":1,"nonce":"<32 hex chars = 16 random bytes>","server":"FultosAgent","ver":"0.5.0"}
 C->S {"t":"auth","mac":"<hex lowercase of HMAC-SHA256(key=utf8(normalized_key), msg=utf8(nonce + ":" + dev_id))>"}
 S->C {"t":"ready","session":"<uuid>","features":{"view":true,"audio":true,"stt":"local|cloud|none","pc_mic":false,"confirm":false},"monitors":[{"id":1,"w":1920,"h":1080,"primary":true}]}
 or {"t":"error","code":"BAD_KEY|BUSY|DISABLED|BAD_VERSION|RATE_LIMITED","msg":"..."} then close.
 Nothing except hello/auth is accepted before `ready` (close 1008). Handshake timeout 10 s. Same dev_id reconnecting replaces its old socket (no BUSY); a different device while one is connected gets BUSY.
 TEST VECTOR: key "K7QM92XD4T8Z" (typed as "k7qm-92xd-4t8z"), nonce "00112233445566778899aabbccddeeff", dev_id "device-1" -> mac "0c93d62486a09e3b4e5b2ab998f75a0b78f304279675b9fc557efab7ccc2b3a4".

3) JSON messages after ready
 Phone -> PC
  {"t":"ping","ts":<ms>}  -> PC replies {"t":"pong","ts":<same>}
  {"t":"view.set","on":true,"fps":8,"quality":55,"max_w":1280,"monitor":1}   (on:false stops frames)
  {"t":"audio.start","utt":"<id>","rate":16000,"ch":1,"fmt":"s16le","mode":"hold|toggle|auto","lang":"auto|hi|en"}
  {"t":"audio.stop","utt":"<id>","reason":"released|toggled|vad|cancel"}   (cancel = discard)
  {"t":"text","text":"...","lang":"hi|en"}    (typed command or phone-side STT result; handled like a Telegram/voice message)
  {"t":"control","action":"stop_task|pause|resume"}
 PC -> phone
  {"t":"status","state":"idle|listening|transcribing|thinking|working|paused|offline","task":"short title","step":"2/4","detail":"..."}  (on change, max 5/s)
  {"t":"transcript","utt":"<id>","text":"...","final":true,"lang":"hi","source":"phone|pc"}
  {"t":"reply","text":"...","kind":"info|done|error|question"}
  {"t":"plan","items":[{"id":1,"goal":"Open Notepad","status":"done|doing|pending|failed"}]}
  {"t":"monitors","items":[{"id":1,"w":1920,"h":1080,"primary":true}]}   (when displays change)
  {"t":"error","code":"STT_FAILED|NO_MIC|NO_PROVIDER|...","msg":"..."}   (non-fatal)
 Reserved, do NOT implement in v1: confirm.request/confirm.answer, tts audio, remote mouse/keyboard.

4) Binary frames: header = u8 kind, u8 flags, u32 seq, then payload.
 kind 1 = screen frame PC->phone: header + u16 width + u16 height + JPEG bytes (flags bit0 = full frame).
 kind 2 = audio chunk phone->PC: header + raw PCM s16le mono 16 kHz; 100 ms = 3200 bytes per chunk (last one may be smaller; flags bit1 = last chunk).
 Limits: audio chunk <= 64 KB, one utterance <= 60 s, JSON message <= 64 KB; violation -> error + close. The phone treats screen frames as latest-wins (drop old frames, never queue).

5) Liveness: phone pings every 5 s; PC drops sessions silent for 20 s; phone auto-reconnects with backoff 1,2,4,8,15 s and re-runs the handshake.
6) Optional later (v1.1, not required): UDP discovery on port 8767 ("FULTOS?" -> JSON {name,ip,port,ver}); AES-GCM payload encryption.

7) Pairing QR / link (PC shows it, phone scans it)
 URI: fultos://pair?v=1&host=<ipv4>&port=<1-65535>&key=<XXXX-XXXX-XXXX>&name=<url-encoded PC name>[&alt=<ipv4>[,<ipv4>...]]
 Example: fultos://pair?v=1&host=192.168.1.20&port=8766&key=K7QM-92XD-4T8Z&name=My%20PC&alt=10.23.38.230
 `host` = the best LAN IPv4; `alt` = other LAN IPv4s of the PC (phone tries host first, then each alt, 2.5 s timeout each). QR error correction level M. The URI contains the secret key.
```
