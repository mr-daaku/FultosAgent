# 10 — FEATURE DEVELOPMENT (how to add/modify any feature)

Goal: adding or fixing a feature touches ONE file (+ its test). This doc is the recipe.

## 1. Add a new tool (the 7-step recipe)
1. Pick category folder under `fultos/tools/` (create folder + `__init__.py` only if truly new category; then update `07_FILE_TREE.md`).
2. Create `fultos/tools/<category>/<feature>.py`. Tool name MUST equal `<category>.<feature>`.
3. Fill the template below.
4. Choose the correct `risk` (see `11_AUTH_AND_SECURITY.md §3`).
5. Write `tests/unit/tools/<category>/test_<feature>.py` using `FakeDriver`.
6. Run `python scripts/dev_tool.py <category>.<feature> '{"arg": 1}'`.
7. Add changelog line. Done — registry auto-discovers it; no other file edits.

## 2. Tool template
```python
"""mouse.click — click at screen coordinates or on a UI element using the agent cursor."""
from pydantic import BaseModel, Field
from fultos.tools.base import Tool, ToolResult, Risk, ToolContext

class Params(BaseModel):
    x: int | None = Field(None, description="Screen X in physical pixels")
    y: int | None = Field(None, description="Screen Y in physical pixels")
    element: str | None = Field(None, description="UI element name (preferred over x,y)")
    button: str = Field("left", pattern="^(left|right|middle)$")

class Click(Tool):
    name = "mouse.click"
    description = "Click at (x,y) or on a named UI element. Prefer 'element' when known."
    risk = Risk.MEDIUM
    Params = Params
    timeout_s = 10

    async def run(self, args: Params, ctx: ToolContext) -> ToolResult:
        try:
            target = await ctx.drivers.input.resolve(args.element, args.x, args.y)
            await ctx.cursor.move(target.x, target.y)      # overlay animation first
            await ctx.cursor.click(target.x, target.y, args.button)
            await ctx.drivers.input.click(target, args.button)
            return ToolResult(ok=True, data={"x": target.x, "y": target.y})
        except Exception as e:                              # never raise out of a tool
            ctx.log.exception("click failed")
            return ToolResult(ok=False, error=f"{type(e).__name__}: {e}")

TOOL = Click()
```
Rules: tool returns data the LLM can use (not giant blobs); truncate outputs; no imports from other tools; no global state; log via `ctx.log` (goes to `logs/<category>.log`); all blocking calls in `asyncio.to_thread`.

## 3. Modify an existing feature
1. Find file via the "Where do I look" table in `07_FILE_TREE.md`.
2. Read only that file + its test + `tools/base.py`.
3. Change; keep `Params` backward compatible (add optional fields; don't rename).
4. Update the test; run `pytest tests/unit/tools/<category>/test_<feature>.py`.
5. If description/params changed, nothing else needed — LLM schemas regenerate from `Params`.

## 4. Add a channel / integration / driver
- **Channel**: subclass `channels/base.py::Channel` in `channels/<name>/`; implement `start/stop/send`; emit `InboundMessage`; register in `core/app.py` channel list + `settings.yaml → channels`.
- **Driver**: implement the ABC in `drivers/<area>/base.py`; add to `selector.py`.
- **Integration**: new file in `integrations/`, expose a small async interface, configure via `models.json` or `.env`.

## 5. Feature flags
Each category/tool can be disabled in `config/permissions.yaml`:
```yaml
tools:
  disabled: ["system.power", "files.delete_file"]
  require_confirm: ["shell.run_command", "files.write_file"]
```
Disabled tools are not shown to the LLM at all.

## 6. Feature checklist (copy into PR/commit description)
- [ ] File in correct category, name matches tool name
- [ ] Params typed + described (LLM reads descriptions!)
- [ ] Risk level justified
- [ ] Timeout set
- [ ] Errors returned, not raised
- [ ] Overlay cursor used for any on-screen action
- [ ] Output truncated, secrets redacted
- [ ] Unit test + dev_tool run
- [ ] File tree / changelog updated

## 7. Examples of good tool descriptions (the LLM relies on them)
- `files.read_file`: "Read a text file (UTF-8) up to max_bytes. Returns content and truncation flag. Don't use for binaries."
- `shell.run_command`: "Run a PowerShell command, wait up to timeout_s, return stdout/stderr/exit code. Prefer dedicated tools over shell when one exists."
- `screen.find_text`: "OCR the screen (or region) and return bounding boxes of text matches. Use before clicking text you can't address by UI element."

## 8. Extending behavior without touching code
- Persona/behavior → `brain/prompts/system.md`.
- Which model → `models.json`.
- What is allowed → `config/permissions.yaml`.
- UX knobs → `config/settings.yaml`.
