# DECISIONS

Record ambiguous-spec decisions here: date — decision — reason.

2026-12-04 — T0.1 re-run although ticked in `09_PROJECT_IMPLEMENTATION.md` and claimed in
`CHANGELOG.md`: the repo contained only `README.md` + `docs/` (no code files existed).
Simplest consistent option: rebuild Phase 0 from T0.1 and keep the original CHANGELOG lines.
2026-12-04 — Runtime uses Python 3.13 (only interpreter on this machine; spec asks 3.11+,
`py` launcher unavailable). No code change; noted per working rule 6.
2026-12-04 — `assets/cursor.svg`, `assets/tray_icon.png`, `assets/sounds/*` left absent:
they are owner-supplied (02_DESIGN §2, 07_FILE_TREE). Fallbacks in code handle missing files.
2026-12-04 — FastAPI port: `config/settings.yaml → api.port` is the settings source of truth;
`.env FULTOS_API_PORT` (08 §4) overrides it when set — resolved at API startup (T1.13).
2026-12-04 — T0.3: `core/logger.py` redacts secrets with its own pattern list (11 §7 subset);
when `security/secrets.py` lands in T1.2 the logger will delegate to `secrets.redact()`.
2026-12-04 — T0.4: timestamps use `datetime.now(UTC).isoformat()` (ISO-8601 UTC per 04 §2)
instead of deprecated `datetime.utcnow()`; helper lives in `utils/time.py::utcnow_iso()`.
2026-12-06 — T0.6/T0.7: `registry.execute` has only an audit stub; `security.gate` +
real audit replace it in T1.2 — BEFORE any production caller exists (brain T1.5,
Telegram T1.6). Nothing tool-running ships ungated; ordering enforced by 09's task order.
2026-12-06 — T0.7: `--check` reports overlay (T1.8) and Telegram (T1.6) as SKIP until
those components exist (08 §7 wants them checked; Phase 0 cannot — noted, not failed).
2026-12-05 — T1.1: live LLM smoke (`python scripts/dev_tool.py --llm-smoke`) cannot pass
while `models.json` still holds the shipped `<model id from provider>` placeholders —
builder must not invent model ids (13 §1). Fake-server tests cover the check meanwhile;
re-run the smoke after the owner fills real ids.
2026-12-05 — T1.1: `.env.example` had been renamed to `.env` by the owner (copy instead
of rename is the documented flow, 08 §3); restored `.env.example` with the exact keys
from 08 §4 so `--check` and tests keep working.
2026-12-06 — T1.4: tools use `class <Tool>Params(BaseModel)` + `Params = <Tool>Params`
and `class X(Tool[<Tool>Params])` instead of the 10 §2 template's same-name `Params`.
Reason: mypy cannot resolve `args: Params` when the class body shadows the `ClassVar`
(`valid-type`), and narrowing `run(args: BaseModel)` without generics trips LSP
(`override`). `Tool` is now `Generic[P]` — same runtime shape, schema, and template
semantics; all future tools follow the `<Tool>Params` pattern.
2026-12-06 — T1.6: the `--check` items moved out of `core/app.py` into the new
`fultos/core/checks.py` (both files would exceed the ~200-line cap otherwise).
Coverage-preserving split: `core/app.py` re-exports `Check` and `run_check`, so
`main.py` and `tests/unit/test_app.py` keep importing from `core.app`.
2026-12-06 — T1.6: busy owner (06 §9). New text is still queued automatically
(FIFO, one worker — simplest correct behaviour) and answered with the exact 06 §9
prompt "Task chal raha hai — queue karun, ya stop karke naya shuru karun?" instead
of an interactive choice; a real choose-queue-or-replace flow would need a
confirmation round-trip that belongs to T1.10.
2026-12-06 — T1.6: e2e check lives at `tests/integration/test_telegram_flow.py`
(14 §1 fake Updates) rather than `tests/unit`: it wires the real TaskManager,
agent loop, gate and registry with only the LLM and the Telegram transport faked.
Added to `docs/07_FILE_TREE.md`; it runs in the suite via the explicit
`tests/integration` argument (the DoD command still covers unit/security/agent).
