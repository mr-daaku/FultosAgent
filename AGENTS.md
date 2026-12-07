# AGENTS.md — standing rules for any AI working on FultosAgent

Read this at the start of EVERY session, then `README.md`, the tail of `docs/CHANGELOG.md` and `docs/DECISIONS.md`.
Specs live in `docs/01`…`docs/17`. This file wins on workflow; `docs/01_PRD.md` wins on product questions.

## 1. Golden rules (unchanged, condensed)
1. One task at a time from `docs/09_PROJECT_IMPLEMENTATION.md`, in order. Tick the box, add a line to `docs/CHANGELOG.md`.
2. Files only at paths in `docs/07_FILE_TREE.md` (add the path there first if new). One feature = one file, ≤ ~200 lines.
3. Tool contract = `fultos/tools/base.py` (`Tool[Params]`, `ToolResult`, `Risk`, `TOOL = …`). Tools never raise, never import other tools.
4. Dependencies point down only (`docs/03 §3`). Nothing runs without `security.gate`.
5. No secrets, no hard-coded model ids/paths. Keys come from `.env`, models from `models.json`.
6. Every change: type hints, unit test, log line in the category log, CHANGELOG line. Never weaken or delete tests to go green.
7. Ambiguity → simplest option consistent with docs → write it in `docs/DECISIONS.md` → continue. Ask the owner only for security or missing credentials.
8. Don't refactor unrelated files. Don't add dependencies outside `docs/08_SETUP.md` without a CHANGELOG note.

## 2. Talking to the owner
Hinglish, short, practical. After each task: `T<id> done — files — tests — next`. When something fails, say what failed, why, and the next step. Never claim "done" without a passing test or a live check.

## 3. "git push" protocol (HIGH PRIORITY)
**Never commit or push on your own.** Do it only when the owner says "git push" (or "push kar do"/"release"). Then, in order:

1. `python -m pytest -q` and `ruff check .` — if anything new fails, STOP and report. (Known Windows-only failures must be listed, not hidden.)
2. `git status` — nothing from `.env`, `.env.*` (except `.env.example`), `data/`, `logs/`, `.venv/`, `*.bak`, `*.db`, `screenshots/` may be staged. If `.gitignore` lacks any of these, add them first.
3. Scan `git diff --cached` for the literal prefixes formed by `nvapi` and `sk`, each immediately followed by a hyphen. Also scan for a Telegram token matching `\d{8,10}:[A-Za-z0-9_-]{35}`, `Bearer ` followed by a long token, and the owner's numeric Telegram ID outside `.env.example` placeholders. Unstage and report any match.
4. Pick the **next version** (current is in `fultos/__init__.py`):
   - bug fix / small change → patch (0.2.2 → 0.2.3)
   - new feature or finished roadmap task(s) → minor (0.2.x → 0.3.0)
   - major (1.0.0) only if the owner says so.
5. Bump it in `fultos/__init__.py` (`__version__`) and `pyproject.toml`; add a `## vX.Y.Z — YYYY-MM-DD` block at the top of `docs/CHANGELOG.md` (3–8 bullets: what changed, what was verified live); update the status line in `README.md`.
6. `git add -A` (after step 2 check), commit message exactly: `Release vX.Y.Z - <short summary>`.
7. `git pull --rebase origin main`, then `git push origin main`, then `git tag vX.Y.Z && git push origin vX.Y.Z`.
8. Reply to the owner: version, commit hash, number of files changed, what's inside in 3 bullets, and what to pull on other machines. Never `--force`. On a conflict: stop and ask.

## 4. Live-check habit
Before saying a feature works: `python main.py --check`, then run it once through the real path (`python scripts/dev_tool.py …` or a Telegram task with `python main.py --debug`) and paste the key log lines in your report. Windows-only code can't be proven by Linux tests — say so and give the owner the exact command to verify.

## 5. Current roadmap pointer
After v0.2.2 the next work is **docs/09 "PHASE 1.5"** (agent intelligence + desktop backend, specs in `docs/17_AGENT_INTELLIGENCE.md` and `docs/16_DESKTOP_BACKEND.md`), then back to T1.10 → T1.13.
