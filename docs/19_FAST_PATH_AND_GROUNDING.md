# 19 — Fast path and UI grounding

## Goals

Measure from the PC's receipt of text or end of speech to dispatch, verified
effect and completion. Report observed application waits separately. Optimize
the steps the agent controls. A valid question replaces a guess.

## Routing

```mermaid
flowchart LR
    Text["Text or verified transcript"] --> Skills["L0 skills"]
    Skills -->|No match| Cache["L0b validated cache"]
    Cache -->|No hit| Compile["L1 one Fast model call"]
    Skills --> Run["Gated program executor"]
    Cache --> Run
    Compile -->|Valid, confidence ≥ 0.70| Run
    Compile -->|Missing or ambiguous| Question["L3 concrete question"]
    Run -->|Verified| Result["Evidence and timings"]
    Run -->|Two failed checks| Recovery["L2 legacy planner for unfinished work"]
    Recovery -->|Still uncertain| Question
```

Use normalized Hinglish syntax while preserving the case and punctuation of
quoted text, search terms and paths. The skills registry resolves known apps,
handles compound clauses, and keeps deictic commands tied to a fresh target.
The cache accepts only programs that produced verified outcomes. Revalidate
cached arguments, gate permissions and live targets on every use.

L1 sends a static system prefix, the enabled allowlisted tools relevant to the
request, and the utterance. Ask for one structured program with temperature
zero and a short output budget. Treat an empty or invalid response as missing
information. Confidence below 0.70, an essential missing slot, or tied targets
never grants authority to act. The legacy planner may refine a failed verified
route. If the target is still unclear, present one question with two or three
concrete choices.

## Program

```json
{
  "say": "Notepad aur Calculator",
  "confidence": 0.98,
  "missing": [],
  "steps": [
    {
      "id": "a",
      "do": "windows.open_app",
      "args": {"app_path": "Notepad"},
      "after": [],
      "expect": {"type": "window_title_contains", "value": "Notepad"},
      "risk": "MEDIUM"
    }
  ]
}
```

Use the registry's actual parameter names. Validate every argument, dependency,
cycle, step limit and check before side effects. The program's risk label is
advisory. The gate computes risk from the actual calls and current policy. A
step completes when its objective check passes. Retain evidence and completed
steps when the old planner takes over.

## Execution and owner control

- A DAG expresses required order. Independent work can run concurrently when
  its resources permit. Acquire locks in a stable order and use current
  identities for `input`, `window:<hwnd>` and `browser:<tab>`.
- Hold `input` while checking focus and sending keyboard or pointer input.
  Keep legacy UI sequences serialized until their target can be rechecked.
  Release resources between steps. Restore focus only while the task still
  owns the foreground and the owner's input has remained idle.
- Cap simultaneous tasks at three when parallel execution is enabled.
  Priority requests move ahead of queued work. Stop cancels queued and active
  programs and prevents further dispatch. Native effects already issued may
  have completed and are reported accordingly.
- Wait for relevant Windows/UIA events, with an immediate probe and a bounded
  final probe. When the event bridge is unavailable, use the old bounded
  polling path. Never treat an event alone as proof.
- Collect approval-required steps into one owner card with their actual
  arguments and risk. Gate decisions and one-use approval remain bound to
  the unchanged action. The phone can request a task and the trusted owner
  surfaces control consent.

## Grounding

1. Bulk-cache the target window's UIA properties and supported patterns.
   Key snapshots by window and process identity and invalidate on relevant
   changes. Include physical rectangles, identifiers, roles and ancestry.
2. Try exact name, per-app aliases, then fuzzy similarity. Snapshots are
   untrusted data. With several close candidates, expose at most five short
   choices to the resolver. Ask when a tie remains.
3. Use Invoke, Toggle, Select, Value or ExpandCollapse as appropriate.
   Fall back to validated element-centre input, then a known shortcut.
   Recheck identity, enabled state, focus and the expected effect.
4. Edge automation may use Playwright with an explicit per-user profile
   beneath `data/browser_profile`. Bind CDP to loopback on an ephemeral port
   and use the owned process's endpoint. The standard Edge profile and native
   accessibility remain available. Test public pages without a login.
5. When sharing is explicitly allowed, send a redacted screenshot of the
   target with numbered UIA and OCR boxes. Accept a single existing mark ID.
   Recheck the rectangle and target immediately before clicking.
6. Record a verified selector with app identity and phrase. Re-resolve on
   the current window before each replay. Bench the optional agent-desktop
   adapter against native UIA and use it only when it improves verified work.

## Speech, warm state and feedback

In Auto mode try a verified, configured cloud ASR route and fall back to warm
local Whisper. Keep explicit Local and Cloud choices. Cap endpoint and provider
waits, publish the transcript as soon as it is available and submit once.
Refresh the installed Windows app index daily and cache stable process and
window identities briefly. Reuse provider clients and the optional browser
connection. Overlap independent orientation with compiler calls.

Store optional `/bad` feedback against the matching local task trace. Convert
confirmed feedback into a golden test after reviewing its expected action.
The pill acknowledges tasks and shows the verified progress and timing.
An earcon is optional.

## Rollout and risks

Use `agent.fast_path.enabled` for the new router, separate switches for event
waiting, parallel work, and desktop/browser grounding, and retain the previous
flow as a fallback. Treat native app and provider latency as separate waits.
Bound model and UI work so one failed request cannot stall the queue.

Owner confirmation, target identity and privacy checks precede side effects.
Keep CDP local and isolated from the default profile. Page and accessibility
text may contain injection attempts. Stale selectors, dropped desktop events
and overconfident model output must produce a fresh observation or a question.

## Evaluation

Run the protected benchmark through Telegram handler, dev worker and Link.
Keep input, stage, observed outcome, attempts and app load separate. The golden
set covers at least 60 owner-style utterances with exact expected tool and
arguments, multi-step dependencies and expected questions. Unit tests use
recorded compiler outputs and live Windows evaluates the safe subset. Open
the captured target screenshots and resolve any mismatch before scoring.
