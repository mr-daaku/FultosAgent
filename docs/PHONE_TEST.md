# Test Fultos Link with a phone

## Pair on Wi-Fi or a personal hotspot

1. Start FultosAgent on Windows with `run_fultos.bat`. Open **+ → Link** on the
   pill. Link is off until enabled.
2. Join the same home Wi-Fi on both devices, or connect Windows to the phone's
   hotspot. Select the matching IPv4 adapter in **LAN address** if the automatic
   address is wrong. Keep port **8766** or set a free port, then click **Apply**.
3. On the PC, click **Enable Link → Show QR to connect phone**. On the phone,
   go to **Home → Scan & Connect** and scan the code. The card closes after 60
   seconds. For manual pairing, enter the displayed **IP**, **port**, and key.
   Hyphens and letter case are optional. **Test** checks the PC listener.
4. Confirm the Link page shows your phone. Turn on **View** on the phone. Check
   that the desktop and overlay cursor appear. Select display 0 for the entire
   desktop, or a specific display if the phone offers a monitor picker.
5. Press and hold the phone's talk button. Say **Notepad kholo** and release.
   Check the transcript, a task status update, the Notepad window and the reply.
   The direct Notepad command can return an empty plan.
6. Use **Regenerate** in Link Settings. The phone disconnects. Pair with the new
   key. The pill's **Stop** button shuts down the process and closes the port.

Link v1 uses plaintext WebSocket traffic. Keep it on your home Wi-Fi or
personal hotspot. Windows can classify the hotspot as **Public**. If the PC
listener test passes and the phone times out, use **Allow LAN access** and
approve the UAC prompt only for your intended port. The rule allows TCP on that
port from the local subnet.

## Run the mock phone on Windows

Run from the checkout with the virtual environment active. Enable Link, then
replace the address with the IPv4 shown in Settings. Enter the key at the
prompt. Keep key text out of the command line and issue reports.

```powershell
python scripts/mock_phone.py --host <PC_IP> --port 8766 --view --seconds 8 --output data/screenshots/mock-phone
python scripts/mock_phone.py --host <PC_IP> --port 8766 --wav data/artifacts/notepad-kholo.wav --seconds 60
```

For the second command, provide a PCM16, 16 kHz, mono WAV saying “Notepad kholo”.
The mock shows `ready`, `pong` timings, `transcript`, `status`, `plan`, and
`reply`. With `--view`, it saves PNGs locally and reports rate and average
JPEG size. A static screen sends fewer frames. Use `--reconnect` to retry
lost connections.

With a WAV, `--wav-case odd-split` splits a PCM16 sample at a chunk boundary.
`--wav-case empty-last` sends an empty final frame. Both should return a
transcript and task reply like the default `aligned` case. `--wav-case cancel`
should return idle with `Recording cancelled.`

To check lockout, run with `--attempts 6 --seconds 0.1` and enter a wrong
12-character key. Expect five `BAD_KEY` and then `RATE_LIMITED`. Wait five
minutes before pairing again from that address.

## No microphone and provider checks

Open **Voice**. **No microphone found** means Windows has no recording input.
Phone audio still works. A configured Cloud route needs an actual ASR model
and a provider that supports `/audio/transcriptions`. With Local Whisper, the
installed faster-whisper package uses cached Small model weights.
Use `logs/link.log` for connection and frame metrics and `logs/voice.log`
for STT timing and microphone state.

## Pairing link protocol

```text
7) Pairing QR / link (PC shows it, phone scans it)
 URI: fultos://pair?v=1&host=<ipv4>&port=<1-65535>&key=<XXXX-XXXX-XXXX>&name=<url-encoded PC name>[&alt=<ipv4>[,<ipv4>...]]
 Example: fultos://pair?v=1&host=192.168.1.20&port=8766&key=K7QM-92XD-4T8Z&name=My%20PC&alt=10.23.38.230
 `host` = the best LAN IPv4; `alt` = other LAN IPv4s of the PC (phone tries host first, then each alt, 2.5 s timeout each). QR error correction level M. The URI contains the secret key.
```
