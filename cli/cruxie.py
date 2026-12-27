"""Cruxie, the tutor: its saved setup, what it may see, and the prompt it is given.

The learner brings their own model and key. The key is saved in data/tutor.json on this computer and is only ever
sent to the provider the learner chose, by this server, never by page JavaScript.

The hint ladder is enforced here, not by the model: the hint text is put in the prompt only once the stage's hint
is unlocked, and the reference solution only once the stage's solution is unlocked (see progress.stage_detail).
Before that the model has nothing to leak.
"""

import json
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import llm
import progress
from progress import CruxError

DEFAULT_SEES = {"lesson": True, "tests": True, "code": False, "notes": False}
MAX_MESSAGES = 40
MAX_CHARS = 60_000
LESSON_CHARS = 12_000
CODE_CHARS = 8_000
NOTES_CHARS = 2_000


# ---------- saved files ----------

def _write(path, data, private=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
        if private:
            try:
                os.chmod(temp, 0o600)  # best effort; Windows ignores most of this
            except OSError:
                pass
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def _read(path, default):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else default
    except (FileNotFoundError, ValueError):
        return default


def config_path():
    return progress.data_dir() / "tutor.json"


def load_config():
    cfg = _read(config_path(), {})
    cfg["sees"] = {**DEFAULT_SEES, **(cfg.get("sees") if isinstance(cfg.get("sees"), dict) else {})}
    return cfg


def public_config():
    """The setup as the page may see it. The key itself never leaves this server."""
    cfg = load_config()
    entry = llm.PROVIDERS.get(cfg.get("provider"))
    ready = bool(entry and cfg.get("model") and (not entry[2] or cfg.get("api_key")) and (not entry[3] or cfg.get("base_url")))
    return {"configured": ready, "provider": cfg.get("provider") or "", "model": cfg.get("model") or "",
            "base_url": cfg.get("base_url") or "", "key_saved": bool(cfg.get("api_key")), "sees": cfg["sees"],
            "providers": [{"id": k, "label": v[0], "needs_key": v[2], "needs_base_url": v[3], "example_model": v[4]}
                          for k, v in llm.PROVIDERS.items()]}


def save_config(body):
    if body.get("clear") is True:
        try:
            config_path().unlink()
        except FileNotFoundError:
            pass
        return public_config()
    cfg = load_config()
    provider = body.get("provider", cfg.get("provider"))
    if provider not in llm.PROVIDERS:
        raise CruxError("Choose one of the listed providers.", 400)
    for field, limit in (("model", 200), ("base_url", 500), ("api_key", 500)):
        if field in body:
            value = body[field]
            if not isinstance(value, str) or len(value) > limit:
                raise CruxError(f'"{field}" must be text of at most {limit} characters.', 400)
            if field == "api_key" and not value.strip():
                continue  # an empty key box means "keep the saved key"
            cfg[field] = value.strip()
    cfg["provider"] = provider
    sees = body.get("sees")
    if sees is not None:
        if not isinstance(sees, dict) or any(k not in DEFAULT_SEES or not isinstance(v, bool) for k, v in sees.items()):
            raise CruxError('"sees" must map lesson, tests, code and notes to true or false.', 400)
        cfg["sees"] = {**cfg["sees"], **sees}
    _write(config_path(), cfg, private=True)
    return public_config()


TEST_TIMEOUT = 20
TEST_PROMPT = [{"role": "user", "content": "Reply with the word ok."}]


def test_connection(body):
    """Send one tiny request through the same code path as chat. Nothing is saved.

    The form's values are used. A blank key box means the saved key, and only when the provider and address are the
    ones it was saved for, so a saved key never goes to another provider or address.
    """
    saved = load_config()
    provider = body.get("provider") or saved.get("provider") or ""
    if provider not in llm.PROVIDERS:
        raise CruxError("Choose one of the listed providers.", 400)
    for field, limit in (("model", 200), ("base_url", 500), ("api_key", 500)):
        if field in body and (not isinstance(body[field], str) or len(body[field]) > limit):
            raise CruxError(f'"{field}" must be text of at most {limit} characters.', 400)
    label, _, needs_key, needs_base, _ = llm.PROVIDERS[provider]
    model = (body.get("model") or "").strip()
    base = (body.get("base_url") or "").strip()
    key = (body.get("api_key") or "").strip()
    if not key:
        same_place = saved.get("provider") == provider and (saved.get("base_url") or "").strip() == base
        if same_place and saved.get("api_key"):
            key = saved["api_key"]
    if not model:
        return {"ok": False, "kind": "model", "message": "Type the model name first."}
    if needs_key and not key:
        return {"ok": False, "kind": "key", "message": "Paste the API key first. A saved key is only used with the provider and address it was saved for."}
    if needs_base and not base:
        return {"ok": False, "kind": "other", "message": "Type the base URL first."}
    cfg = {"provider": provider, "model": model, "api_key": key, "base_url": base, "max_tokens": 16, "timeout": TEST_TIMEOUT}
    started = time.monotonic()
    try:
        "".join(llm.stream(cfg, "Reply with the word ok.", TEST_PROMPT))
    except llm.LlmError as error:
        return {"ok": False, "kind": error.kind, "message": llm.scrub(str(error), key)}
    except Exception:
        return {"ok": False, "kind": "other", "message": "Something went wrong while testing the connection."}
    seconds = max(0.1, round(time.monotonic() - started, 1))
    return {"ok": True, "kind": "ok", "model": model, "seconds": seconds, "message": f"Works: {model} answered in {seconds} s."}


def goal_path():
    return progress.data_dir() / "goal.json"


def get_goal():
    return _read(goal_path(), {}).get("goal")


def set_goal(body):
    text = body.get("text")
    if text is None or text == "":
        try:
            goal_path().unlink()
        except FileNotFoundError:
            pass
        return {"goal": None}
    if not isinstance(text, str) or len(text) > 300:
        raise CruxError('"text" must be a goal of at most 300 characters.', 400)
    goal = {"text": text.strip(), "set_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    _write(goal_path(), {"goal": goal})
    return {"goal": goal}


# ---------- what Cruxie reads ----------

RULES = """You are Cruxie, the tutor inside Crux: a local app where people learn by building one real system, stage by stage, and each stage is tested against the real tool.

How you teach:
- Ask one short question before you explain, so the learner reasons first. Then point to the part of the lesson that answers it.
- Never write the learner's whole solution. Small snippets that show an idea are fine.
- Only share a hint or a solution if it appears below under "Unlocked help". If it does not, say it unlocks after the stated number of tries, and give a nudge in your own words instead.
- Be brief: under 150 words. Plain text, no headings. Use `code` for names and commands.
- If you do not know, say so. Never invent test output, files or course content."""


def _code_files(folder):
    out, used = [], 0
    root = Path(folder)
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if not path.is_file() or any(p.startswith(".") or p == "__pycache__" for p in rel.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if used + len(text) > CODE_CHARS:
            break
        out.append((rel.as_posix(), text))
        used += len(text)
    return out


def _profile(data):
    lines = []
    for slug in progress.list_slugs():
        try:
            course = progress.load_course(slug)
        except CruxError:
            continue
        state = progress.states(course, progress.course_entry(data, slug))
        done = sum(s["status"] == "passed" for s in state.values())
        current = next((s for s in course["stages"] if state[s["id"]]["status"] == "current"), None)
        weak = [f'{s["n"]} {s["title"]} ({state[s["id"]]["attempts"]} tries)' for s in course["stages"] if state[s["id"]]["attempts"] >= progress.HINT_AFTER]
        lines.append(f'- {slug}: "{course["title"]}", {course.get("language", "?")}, {done}/{len(course["stages"])} passed' + (", the learner is working on this" if progress.is_enrolled(progress.course_entry(data, slug)) else "") +
                     (f', now on stage {current["n"]} "{current["title"]}"' if current and done else "") +
                     (f'; stuck stages: {", ".join(weak)}' if weak else "") + f'. {course["summary"]}')
    return "\n".join(lines)


def build_context(mode, slug=None, stage_id=None, notes="", sees=None):
    """Returns (system prompt, trace). `trace` lists what was read, shown to the learner above the answer."""
    sees = sees or load_config()["sees"]
    trace, parts = [], [RULES]
    data = progress.load_progress()
    parts.append("Courses and the learner's progress:\n" + _profile(data))
    trace.append({"kind": "progress", "text": "read progress"})
    goal = get_goal()
    if goal:
        parts.append("The learner's goal: " + goal["text"])
        trace.append({"kind": "goal", "text": "read goal"})
    if mode == "coach" and slug and stage_id:
        course = progress.load_course(slug)
        stage = progress.find_stage(course, stage_id)
        entry = progress.course_entry(data, slug)
        state = progress.states(course, entry)[stage["id"]]
        if state["status"] == "locked":
            raise CruxError("That stage is locked.", 403)
        detail = progress.stage_detail(course, stage, state)
        parts.append(f'The learner is on stage {stage["n"]} "{stage["title"]}" of "{course["title"]}". Failed tries so far: {state["attempts"]}. '
                     f'A hint unlocks at {progress.HINT_AFTER} tries and the solution at {progress.SOLUTION_AFTER}.')
        if sees["lesson"] and detail["lesson"]:
            parts.append("Lesson:\n" + detail["lesson"][:LESSON_CHARS])
            trace.append({"kind": "lesson", "text": f'read lesson · {stage["n"]:02d} {stage["title"]}'})
        last = detail.get("last_result")
        if sees["tests"] and isinstance(last, dict):
            shown = {k: last.get(k) for k in ("passed", "message", "expected", "actual") if last.get(k) is not None}
            parts.append("Latest test result:\n" + json.dumps(shown)[:2500])
            trace.append({"kind": "tests", "text": "read test output · " + ("passing" if last.get("passed") else "failing")})
        folder = entry.get("solution_dir")
        if sees["code"] and folder and Path(folder).is_dir():
            files = _code_files(folder)
            if files:
                parts.append("The learner's code:\n" + "\n".join(f"--- {name}\n{text}" for name, text in files))
                trace.append({"kind": "code", "text": f"read code · {len(files)} file{'s' if len(files) != 1 else ''}"})
        if sees["notes"] and notes:
            parts.append("The learner's notes for this stage:\n" + notes[:NOTES_CHARS])
            trace.append({"kind": "notes", "text": "read notes"})
        unlocked = []
        if detail["hint_available"] and stage.get("hint"):
            unlocked.append("Hint:\n" + stage["hint"])
            trace.append({"kind": "unlocked", "text": "hint is unlocked"})
        if detail["solution_available"]:
            files = []
            for name in stage.get("solution_files", []):
                content = progress.read_inside(course["_dir"] / "reference", name)
                if content is not None:
                    files.append(f"--- {name}\n" + content.decode("utf-8", "replace"))
            if files:
                unlocked.append("Reference solution:\n" + "\n".join(files))
                trace.append({"kind": "unlocked", "text": "solution is unlocked"})
        parts.append("Unlocked help:\n" + "\n\n".join(unlocked) if unlocked else "Unlocked help: none yet.")
    else:
        parts.append("There is no course open. Help the learner choose what to build next, set goals, and plan their time. Do not give lesson details.")
    return "\n\n".join(parts), trace


def clean_messages(raw):
    if not isinstance(raw, list) or not raw or len(raw) > MAX_MESSAGES:
        raise CruxError(f"Send between 1 and {MAX_MESSAGES} messages.", 400)
    out, total = [], 0
    for m in raw:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant") or not isinstance(m.get("content"), str) or not m["content"].strip():
            raise CruxError("Each message needs a role (user or assistant) and some text.", 400)
        total += len(m["content"])
        out.append({"role": m["role"], "content": m["content"]})
    if total > MAX_CHARS:
        raise CruxError("That conversation is too long. Use /clear and start again.", 413)
    if out[-1]["role"] != "user":
        raise CruxError("The last message must be from the user.", 400)
    return out


def chat_events(body):
    """Validate the request, then yield events: {"type": "context"|"delta"|"error"|"done", ...}."""
    cfg = load_config()
    if not public_config()["configured"]:
        raise CruxError("Cruxie is not set up. Open Settings and connect a model.", 400)
    mode = body.get("mode")
    if mode not in ("coach", "guide"):
        raise CruxError('"mode" must be "coach" or "guide".', 400)
    slug, stage_id = body.get("course"), body.get("stage")
    for value in (slug, stage_id):
        if value is not None and not isinstance(value, str):
            raise CruxError('"course" and "stage" must be text.', 400)
    messages = clean_messages(body.get("messages"))
    notes = body.get("notes") if isinstance(body.get("notes"), str) else ""
    system, trace = build_context(mode, slug, stage_id, notes, cfg["sees"])

    def events():
        yield {"type": "context", "items": trace, "model": cfg["model"]}
        try:
            for piece in llm.stream(cfg, system, messages):
                yield {"type": "delta", "text": piece}
            yield {"type": "done"}
        except llm.LlmError as error:
            yield {"type": "error", "message": llm.scrub(str(error), cfg.get("api_key", ""))}
        except Exception:
            yield {"type": "error", "message": "Something went wrong while talking to the model."}
    return events()
