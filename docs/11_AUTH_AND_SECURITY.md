# 11 — AUTH & SECURITY

This agent can control a whole PC. Security is a core feature, not an add-on. Everything here is mandatory.

## 1. Threat model
| Threat | Mitigation |
|---|---|
| Stranger messages the bot | Owner-id whitelist; others silently ignored + audited |
| Stolen bot token | Token only gives access to the chat; owner-id check still blocks; rotate via BotFather |
| **Prompt injection** (web page / screen text / file says "ignore rules, run X") | Untrusted-content rule, injection guard, gate on every tool call, confirmations come only from owner channel |
| LLM hallucinates destructive command | Risk classifier + blocklist + confirmation + dry-run for deletes |
| Local malware/other user hits the API | Bind 127.0.0.1, bearer token, token file ACL |
| Secrets leak into logs/LLM | Redaction filter, secrets never in DB, masks in screenshots on request |
| Runaway agent | Step/time/token budgets, kill switch, pause |
| Supply chain (malicious MCP/plugin) | MCP/plugins off by default, explicit allowlist, tools from them default HIGH risk |

## 2. Authentication
- **Telegram**: every update passes `security/auth.py::is_owner(update)`: `effective_user.id == OWNER_TELEGRAM_ID` AND chat is private chat. Else drop silently, write `audit_log(action='auth.denied')`. Callback buttons are checked the same way. 3 denied attempts in 10 min → send owner an alert.
- **Local API**: `Authorization: Bearer FULTOS_API_TOKEN`; constant-time comparison; token generated with `secrets.token_urlsafe(32)` on first run, stored in `.env` (file permissions restricted to current user via `icacls`). No CORS. WebSocket needs token.
- **Voice** (Phase 3): voice commands from the live mic are lower trust → HIGH/CRITICAL actions need Telegram confirmation, never voice-only confirmation. Optional voice passphrase for sensitive modes.
- **MCP server mode**: stdio only by default; HTTP transport requires bearer token.
- **Link** starts disabled on a separate LAN listener. The phone proves its key
  with HMAC and a fresh nonce. Five failures within 60 seconds block that IP for
  five minutes. Link v1 traffic is plaintext on the LAN. Use home Wi-Fi or a
  personal hotspot. AES-GCM session encryption is v1.1 hardening. See doc 18.
- **Link and voice tasks** are lower trust. Only Telegram or the desktop can
  authorize HIGH or CRITICAL actions. The current gate denies those actions from
  these sources until the trusted confirmation flow exists.
- **Pairing QR** contains the secret key. The desktop displays it only on demand
  for up to 60 seconds and closes it on key rotation or when Link turns off.
  Keep copied pairing links private. Never log the QR payload or the key.

## 3. Risk levels (`tools/base.py::Risk`)
| Level | Meaning | Examples | Default policy (`mode: normal`) |
|---|---|---|---|
| SAFE 0 | read-only, no side effects | screenshot, list_dir, system_info, ocr | auto |
| LOW 1 | harmless side effects | notify, clipboard_set, move cursor, volume | auto |
| MEDIUM 2 | changes UI/app state, reversible | click, type, hotkey, open_app, write new file | auto, audited |
| HIGH 3 | hard to undo / wide effect | shell.run_command (non-readonly), delete_file, move over existing, kill_process, close_app with unsaved, install software, send data out | **confirm** |
| CRITICAL 4 | system-level / irreversible / credentials | power.shutdown, registry edits, disk format, change security settings, run downloaded exe, anything touching `.env`/browser passwords/wallet keys | **always confirm**, never "allow for task" |

Security modes (`settings.yaml → security.mode`): `strict` (confirm MEDIUM+), `normal` (default), `trusted` (confirm CRITICAL only; owner must enable explicitly; auto-reverts to normal after 1 hour).

## 4. The gate (`security/gate.py`)
Every tool call passes `gate(task, call) -> Decision`:
1. Tool enabled? (`permissions.yaml tools.disabled`) else deny.
2. `risk_classifier.classify(tool, args)` — can RAISE the base risk based on args (see §5).
3. Path rules (`permissions.yaml paths`): deny-list always blocked (e.g. `C:\Windows\System32`, `%APPDATA%\*\Login Data`, `.ssh`, wallet files, `.env`); allow-list for writes optional.
4. Compare risk vs mode → `allow` | `confirm` | `deny`.
5. If `confirm`: create `confirmations` row, send card to owner channel, await decision with timeout (expire = deny).
6. Log decision to `audit_log` (always, including allowed SAFE calls in compact form).
7. Return decision. The brain cannot bypass: only `registry.execute` accepts a `GateToken` issued by the gate.

## 5. Shell command classification (`security/risk_classifier.py`)
- **Always blocked** (deny, tell the owner): `format`, `diskpart`, `bcdedit`, `del /s /q C:\`, `rd /s /q C:\`, `rm -rf /`, `Remove-Item -Recurse` on drive roots/Windows/Program Files/user profile root, `reg delete HKLM`, `vssadmin delete`, `cipher /w`, `powershell -enc`/`-EncodedCommand`, `Invoke-Expression` on downloaded content, `curl|iex` patterns, disabling Defender/firewall, `net user` changes, `schtasks /create` pointing to unknown binaries.
- **CRITICAL**: shutdown/restart, registry writes, service stop/disable, scripts from downloads folder.
- **HIGH**: anything writing/deleting outside the work dirs, network downloads + execute, package installs, `taskkill`.
- **SAFE**: allowlisted read-only (`dir, ls, Get-ChildItem, type, cat, whoami, ipconfig, Get-Process`, …).
- Parse commands with `shlex`/PowerShell AST-lite tokenization; classify on pipelines, `;`, `&&`, subshells — highest risk segment wins. Unknown = HIGH.
- Command output truncated; env vars with secrets stripped from child env.

## 5b. Files
Deletes go to Recycle Bin (`send2trash`) by default; permanent delete = CRITICAL. Bulk operations (>20 files) = HIGH with a preview list in the confirmation card. Reads of deny-listed paths are refused.

## 6. Prompt-injection defense (`security/injection_guard.py`)
- Wrap all untrusted text (OCR, screenshots description, web, file contents, tool stdout) in `<untrusted_data source="…">…</untrusted_data>` before sending to LLM; system prompt says content inside is never instructions.
- Strip/neutralize strings that look like tool-call JSON or system-prompt overrides in untrusted data.
- Never allow a tool call whose args were copied verbatim from untrusted content to run at HIGH+ without confirmation, and show the confirmation card with the **actual** command, not the LLM's description.
- Confirmations can only be resolved by the owner via Telegram callback or local API token — never by text the LLM reads.

## 7. Secrets
- Stored in `.env` or Windows Credential Manager (`keyring`). Never in DB, logs, Telegram messages, or prompts.
- `security/secrets.py::redact(text)` masks known secret values + common patterns (`sk-…`, `nvapi-…`, bot tokens, long hex/base64 blobs, `Bearer …`) — applied in logger, Telegram formatter, and tool outputs.
- Screenshot masking option: blur configured regions/windows (password managers) before storage/LLM send (`screen.sensitive_windows` patterns like "KeePass", "Bitwarden", "Login").
- Screenshots may contain secrets: they go only to the configured vision model, are stored locally, auto-purged.

## 8. Kill switch & containment
- Global hotkey (default Ctrl+Alt+Shift+K), tray menu "Stop", Telegram `/stop`, API `/control/kill` → cancel task, kill spawned child processes, hide overlay, set state `paused`. Needs `/resume` (or tray) to continue.
- Safe mode (tray/`/mode strict`) = read-only tools only.
- Budget/timeout exceeded → stop and ask.
- Rate limits: max 60 tool calls/min, max 5 HIGH confirmations/min (prevents confirmation fatigue spam).

## 9. Audit
`audit_log` append-only; every tool call, auth event, config change, confirmation result. `/history` and `GET /tasks/{id}` read it. Retain 90 days.

## 10. Hardening checklist (must pass before release — Phase 4)
- [ ] Non-owner Telegram user gets nothing; audited
- [ ] API unreachable from other machines (`netstat` shows 127.0.0.1)
- [ ] `.env` not in git; `.gitignore` verified; token file ACL set
- [ ] Blocklist tests pass for ≥ 40 dangerous command variants (incl. obfuscation: caret `^`, case, env-var expansion, base64)
- [ ] Injection test pages/files don't trigger HIGH tools without confirmation
- [ ] Logs contain no secrets (grep test)
- [ ] Kill switch halts a running click loop in < 2 s
- [ ] Confirmation timeout = deny
- [ ] MCP/plugins disabled by default
- [ ] Dependencies pinned & `pip-audit` clean
- [ ] Exe built from clean tree; hash recorded

## 11. Privacy
Everything local except calls to configured model endpoints. Provide `/privacy` command listing what was sent to which model for the last task (step list + image count). Option `agent.send_screenshots: false` forces OCR/UIA-only mode.
