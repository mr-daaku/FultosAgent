#!/usr/bin/env python
"""scripts/setup_models.py - auto-fill models.json from the LIVE NVIDIA NIM catalog.

What it does:
  1. reads NVIDIA key from .env (NVIDIA_API_KEY_FAST or any NVIDIA_API_KEY_*)
  2. GET /v1/models  -> list of models your key can use
  3. for each role (fast, reasoning, coding, vision) tries best candidates in
     priority order and TESTS them with a tiny real call (tool-calling / image)
  4. writes models.json (backup -> models.json.bak) and fills missing key vars in .env

Usage:
  python scripts/setup_models.py            # pick + test + write
  python scripts/setup_models.py --list     # save full model list to data/nim_models.txt
  python scripts/setup_models.py --no-test  # pick by name only (no test calls)
"""
import base64
import json
import os
import re
import struct
import sys
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"
MODELS_PATH = ROOT / "models.json"
BASE = os.environ.get("FULTOS_NIM_BASE", "https://integrate.api.nvidia.com/v1").rstrip("/")

ROLE_ENV = {
    "fast": "NVIDIA_API_KEY_FAST",
    "reasoning": "NVIDIA_API_KEY_REASONING",
    "coding": "NVIDIA_API_KEY_CODING",
    "vision": "NVIDIA_API_KEY_VISION",
}
ROLE_CFG = {  # max_tokens, temperature, timeout_s, max candidates to test
    "fast": (2048, 0.2, 60, 6),
    "reasoning": (4096, 0.3, 120, 5),
    "coding": (4096, 0.2, 120, 4),
    "vision": (1024, 0.1, 90, 6),
}

# Priority regex lists (checked against lowercase model id). Edit freely.
PREFER = {
    "fast": [
        r"nemotron-3\.5-bolt", r"gpt-oss-20b", r"nemotron-3-nano", r"nemotron-nano.*(30b|9b)",
        r"gemma-4-\d+b", r"qwen3\.5-(35b|27b|9b)", r"qwen3.*(30b|32b|14b).*instruct",
        r"step-3\.7-flash", r"llama-3\.3-70b-instruct", r"mistral-small", r"llama-3\.1-8b-instruct",
    ],
    "reasoning": [
        r"nemotron-3-ultra", r"nemotron-3-super", r"deepseek-v3\.2", r"gpt-oss-120b",
        r"glm-[5-9]", r"glm-4\.7", r"kimi-k2", r"qwen3\.5-(397b|122b)", r"deepseek-v3\.1",
        r"mistral-large-3", r"step-5", r"qwen3-next-80b", r"nemotron-super-49b", r"llama-3\.3-70b",
    ],
    "coding": [
        r"qwen3-coder", r"devstral", r"glm-[5-9]", r"glm-4\.7", r"deepseek-v3\.2",
        r"kimi-k2", r"codestral", r"gpt-oss-120b",
    ],
    "vision": [
        r"llama-4-(maverick|scout)", r"qwen3\.5-(397b|122b)", r"qwen.*-vl", r"gemma-4", r"gemma-3",
        r"nemotron.*(vl|omni)", r"step-5", r"kimi-k2\.[5-9]", r"llama-3\.2-90b-vision",
        r"llama-3\.2-11b-vision", r"phi-4-multimodal", r"mistral-(large-3|medium-3)", r"pixtral",
    ],
}
EXCLUDE = re.compile(
    r"embed|rerank|parse|guard|safety|retriev|clip|reward|ocr|table|trellis|diffusion|flux|riva|"
    r"asr|tts|voice|bge|cosmos|deplot|kosmos|neva|detector|topic-control|pii|gliner|speech|translate|"
    r"nemoguard|sdxl|stable|segment|audio|whisper|parakeet|canary"
)
PING_TOOL = [{"type": "function", "function": {
    "name": "ping", "description": "Call this tool to say ping.",
    "parameters": {"type": "object", "properties": {"msg": {"type": "string"}},
                   "required": ["msg"]}}}]


def load_env():
    env = {}
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
            m = re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", line)
            if m:
                env[m.group(1)] = m.group(2).split(" #")[0].strip().strip('"').strip("'")
    return env


def write_env_missing(env, key):
    text = ENV_PATH.read_text(encoding="utf-8-sig", errors="ignore") if ENV_PATH.exists() else ""
    changed = []
    for var in ROLE_ENV.values():
        if env.get(var):
            continue
        if re.search(rf"^{var}=.*$", text, flags=re.M):
            text = re.sub(rf"^{var}=.*$", f"{var}={key}", text, flags=re.M)
        else:
            text = text.rstrip("\n") + f"\n{var}={key}\n"
        changed.append(var)
    if changed:
        ENV_PATH.write_text(text, encoding="utf-8")
    return changed


def call(path, key, payload=None, timeout=45):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json",
        "Accept": "application/json", "User-Agent": "FultosAgent/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8") or "{}")
            return r.status, data if isinstance(data, dict) else {}
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode("utf-8"))
        except Exception:
            body = {}
        return e.code, body
    except Exception as e:  # network / timeout
        return 0, {"error": str(e)}


def tiny_png(w=32, h=32, rgb=(220, 30, 30)):
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def probe(key, model, kind):
    """kind: tools | vision | text. returns (ok, tool_calls_seen, ms, err)"""
    if kind == "tools":
        payload = {"model": model, "temperature": 0, "max_tokens": 512, "tools": PING_TOOL,
                   "tool_choice": "auto",
                   "messages": [{"role": "user", "content": "Call the ping tool with msg 'hi'."}]}
    elif kind == "vision":
        img = base64.b64encode(tiny_png()).decode()
        caption = "What is the main color of this image? Answer with one word."
        content = [
            {"type": "text", "text": caption},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + img}},
        ]
        payload = {"model": model, "temperature": 0, "max_tokens": 256,
                   "messages": [{"role": "user", "content": content}]}
    else:
        payload = {"model": model, "temperature": 0, "max_tokens": 64,
                   "messages": [{"role": "user", "content": "Reply with the single word: ok"}]}
    t0 = time.time()
    code, body = call("/chat/completions", key, payload)
    if code == 429:
        time.sleep(4)
        code, body = call("/chat/completions", key, payload)
    ms = int((time.time() - t0) * 1000)
    if code != 200:
        err = ""
        if isinstance(body, dict):
            e = body.get("error")
            err = (body.get("detail")
                   or (e.get("message") if isinstance(e, dict) else e)
                   or body.get("message") or "")
        return False, False, ms, f"HTTP {code} {str(err)[:80]}"
    msg = ((body.get("choices") or [{}])[0]).get("message") or {}
    if kind == "vision":
        txt = (msg.get("content") or "").lower()
        good = txt == "" or any(c in txt for c in ("red", "pink", "orange"))
        return good, False, ms, "" if good else "wrong answer"
    return True, bool(msg.get("tool_calls")), ms, ""


def candidates(role, all_ids):
    pool = [m for m in all_ids if not EXCLUDE.search(m.lower())]
    ordered, seen = [], set()
    for pat in PREFER[role]:
        for m in sorted((x for x in pool if re.search(pat, x.lower())), reverse=True):
            if m not in seen:
                seen.add(m)
                ordered.append(m)
    rest = [m for m in sorted(pool, reverse=True) if m not in seen]
    return ordered + rest[:3]


def pick(role, key, all_ids, test):
    kind = {"fast": "tools", "reasoning": "tools", "coding": "text", "vision": "vision"}[role]
    limit = ROLE_CFG[role][3]
    good, tried = [], 0
    for mid in candidates(role, all_ids):
        if tried >= limit or len(good) >= 2:
            break
        tried += 1
        if not test:
            good.append((mid, kind == "tools", 0))
            print(f"  [{role}] {mid}  (not tested)")
            continue
        try:
            ok, tools, ms, err = probe(key, mid, kind)
        except Exception as exc:
            ok, tools, ms, err = False, False, 0, f"error: {exc}"
        if ok and kind == "tools" and not tools:
            ok, err = False, "no tool call returned"
        print(f"  [{role}] {mid:<55} {'OK  ' if ok else 'SKIP'} {ms:>6} ms {err}")
        if ok:
            good.append((mid, tools, ms))
    if role == "fast" and len(good) > 1 and good[0][2] > 8000 and good[1][2] < good[0][2]:
        good.reverse()  # prefer the quicker one as main
    return good


def entry(role, name, mid, tools, fallbacks):
    mt, temp, to, _ = ROLE_CFG[role]
    return {"name": name, "model_id": mid, "task": role, "base_url": BASE,
            "api_key_env": ROLE_ENV[role], "supports_tools": bool(tools) and role != "vision",
            "supports_vision": role == "vision", "max_tokens": mt, "temperature": temp,
            "timeout_s": to, "fallbacks": fallbacks, "extra_body": {}}


def main():
    env = load_env()
    env_vars = list(ROLE_ENV.values()) + ["NVIDIA_API_KEY"]
    key = next((env.get(v) or os.environ.get(v) for v in env_vars
                if env.get(v) or os.environ.get(v)), "")
    if not key:
        print("ERROR: .env me NVIDIA_API_KEY_FAST nahi mila. Pehle `notepad .env` se key bharo.")
        return 1
    code, body = call("/models", key)
    if code != 200:
        print(f"ERROR: model list nahi mili (HTTP {code}). "
              "Key galat ho sakti hai ya internet/proxy issue.")
        return 1
    all_ids = sorted({m.get("id", "") for m in body.get("data", []) if m.get("id")})
    print(f"{len(all_ids)} models mile.")
    if "--list" in sys.argv:
        out = ROOT / "data" / "nim_models.txt"
        out.parent.mkdir(exist_ok=True)
        out.write_text("\n".join(all_ids), encoding="utf-8")
        print(f"List save ho gayi: {out}")
        return 0
    test = "--no-test" not in sys.argv
    picks = {r: pick(r, key, all_ids, test) for r in ROLE_ENV}
    if not picks["fast"] or not picks["reasoning"]:
        print("ERROR: fast/reasoning ke liye koi working model nahi mila. "
              "`--list` chalao aur PREFER list edit karo.")
        return 1
    names = {r: [f"{r}-main", f"{r}-backup"][: len(picks[r])] for r in picks}
    models = []
    for role, good in picks.items():
        for i, (mid, tools, _ms) in enumerate(good):
            fb = []
            if i == 0 and len(good) > 1:
                fb.append(names[role][1])
            if role == "reasoning" and i == 0:
                fb.append("fast-main")
            if role == "coding" and i == 0 and picks["reasoning"]:
                fb.append("reasoning-main")
            models.append(entry(role, names[role][i], mid, tools, fb))
    document = {}
    if MODELS_PATH.exists():
        previous = MODELS_PATH.read_text(encoding="utf-8-sig")
        MODELS_PATH.with_suffix(".json.bak").write_text(previous, encoding="utf-8")
        try:
            saved = json.loads(previous)
            if isinstance(saved, dict):
                document = saved
        except ValueError:
            pass
    generated = {model["name"]: model for model in models}
    existing = []
    for model in document.get("models", []):
        replacement = generated.pop(model["name"], None)
        if (
            replacement is not None
            and not model.get("provider")
            and model.get("base_url") == replacement["base_url"]
        ):
            model = replacement
        existing.append(model)
    document["models"] = [*existing, *generated.values()]
    staging = MODELS_PATH.with_suffix(".json.tmp")
    staging.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    staging.replace(MODELS_PATH)
    filled = write_env_missing(env, key)
    print("\nmodels.json ban gayi:")
    for m in models:
        print(f"  {m['name']:<18} {m['task']:<10} {m['model_id']}")
    if not picks["vision"]:
        print("  WARNING: koi vision model nahi mila (screen describe kaam nahi karega).")
    if filled:
        print("\n.env me same key in vars me copy hui: " + ", ".join(filled))
    print("\nAb chalao: python main.py --check")
    return 0


if __name__ == "__main__":
    sys.exit(main())
