"""Local site and JSON API, on 127.0.0.1 only. See CONTRACT.md section 8."""

import json
import mimetypes
import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import buildlog
import catalog
import cruxie
import progress
import review
from progress import CruxError

MAX_BODY = 64 * 1024
TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".json": "application/json",
         ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}


def ui_dir():
    return Path(os.environ.get("CRUX_UI") or progress.ROOT / "ui")


# ---------- API logic (no HTTP in here) ----------

def api_guide():
    """The getting-started guide, GUIDE.md at the top of the Crux folder."""
    path = progress.ROOT / "GUIDE.md"
    return {"guide": path.read_text(encoding="utf-8") if path.is_file() else ""}


def course_meta(course):
    """Optional course details shown on cards and course pages."""
    return {"added": course.get("added", ""), "track": course.get("track", "Other"), "level": course.get("level", ""),
            "language": course.get("language"), "checked_against": course.get("checked_against", []),
            "parts": course.get("parts", [])}


def course_future(course):
    """The course's future scope: future.md in the course folder, ideas past what the tests check."""
    path = course["_dir"] / "future.md"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def platform_name():
    """The system the runner is on: windows, macos, wsl or linux."""
    if os.name == "nt":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    try:
        if "microsoft" in Path("/proc/version").read_text(errors="ignore").lower():
            return "wsl"
    except OSError:
        pass
    return "linux"


def vscode_candidates(system):
    """Where VS Code's `code` command usually lives when it is not on PATH."""
    if system == "windows":
        found = []
        local = os.environ.get("LOCALAPPDATA")
        if local:
            found.append(Path(local) / "Programs" / "Microsoft VS Code" / "bin" / "code.cmd")
        for var in ("ProgramFiles", "ProgramFiles(x86)"):
            if os.environ.get(var):
                found.append(Path(os.environ[var]) / "Microsoft VS Code" / "bin" / "code.cmd")
        return found
    if system == "macos":
        return [Path("/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code")]
    if system == "wsl":
        return [Path("/mnt/c/Program Files/Microsoft VS Code/bin/code.cmd")]
    return [Path("/usr/bin/code"), Path("/snap/bin/code"), Path("/usr/share/code/bin/code")]


def vscode_path(system=None):
    """The command that opens VS Code, or None when VS Code is not found on this computer."""
    import shutil
    system = system or platform_name()
    found = shutil.which("code")
    if found:
        return found
    for path in vscode_candidates(system):
        if path.exists():
            return str(path)
    return None


def open_plan(how, folder, system, code=None, exe=None):
    """The command to run for one open request, and the words to show the learner: (argv, message).

    On Windows, `exe` is Code.exe next to code.cmd when it exists: starting it directly is more reliable than cmd.
    """
    if how == "code":
        if system == "windows":
            if exe:
                return [exe, folder], f"Asked VS Code to open {folder}."
            # code is a .cmd file: cmd needs this exact quoting to keep both paths intact
            return f'cmd /s /c ""{code}" "{folder}""', f"Asked VS Code to open {folder}."
        if system == "macos" and code is None:
            return ["open", "-a", "Visual Studio Code", folder], f"Asked VS Code to open {folder}."
        if system == "wsl" and code and code.lower().endswith(".cmd"):
            return ["cmd.exe", "/c", code, win_path(folder)], f"Asked VS Code to open {folder}."
        return [code, folder], f"Asked VS Code to open {folder}."
    if system == "windows":
        return None, f"Asked Windows to open {folder}. Look in the taskbar if no window appears."  # os.startfile
    if system == "wsl":
        return ["explorer.exe", win_path(folder)], f"Asked Windows to open {folder}. Look in the taskbar if no window appears."
    if system == "macos":
        return ["open", folder], f"Asked macOS to open {folder}."
    return ["xdg-open", folder], f"Asked Linux to open {folder}. If nothing appears, open that folder in your file manager."


def win_path(folder):
    """A Windows path for a folder seen from WSL."""
    import subprocess
    try:
        return subprocess.run(["wslpath", "-w", folder], capture_output=True, text=True, timeout=4).stdout.strip() or folder
    except (OSError, subprocess.SubprocessError):
        return folder


def run_opener(argv, folder_ok_codes=(0,), timeout=4, env=None, creationflags=0):
    """Start the opener and wait up to `timeout` seconds. Returns (ok, first line of its error text)."""
    import subprocess
    import tempfile
    with tempfile.TemporaryFile() as errors:
        try:
            proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=errors, env=env, creationflags=creationflags)
        except OSError as error:
            return False, f"Could not run {argv[0] if isinstance(argv, list) else argv.split()[0]}: {error.strerror or error}."
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return True, ""  # still running after a few seconds: the program is up, which is what we need
        if code in folder_ok_codes:
            return True, ""
        errors.seek(0)
        text = errors.read().decode("utf-8", "replace").strip().splitlines()
        return False, (text[0] if text else f"the command exited with code {code}.")


def win_exe(code):
    """Code.exe for a code.cmd found in VS Code's bin folder, if it is there."""
    if not code:
        return None
    exe = Path(code).parent.parent / "Code.exe"
    return str(exe) if exe.exists() else None


def allow_foreground():
    """Let the window we start come to the front (best effort, Windows only; the browser may still stay on top)."""
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY
    except Exception:
        pass


def api_open(slug, body):
    """Open the learner's code folder in VS Code ("with": "code") or in the file manager ("with": "folder")."""
    import subprocess
    how = body.get("with")
    if how not in ("code", "folder"):
        raise CruxError('"with" must be "code" or "folder".', 400)
    folder = progress.course_entry(progress.load_progress(), slug).get("solution_dir")
    progress.load_course(slug)
    if not folder or not Path(folder).is_dir():
        raise CruxError("This course has no code folder yet. Start the course first.", 400)
    system = platform_name()
    folder = os.path.normpath(folder)
    code = vscode_path(system) if how == "code" else None
    if how == "code" and not code:
        raise CruxError("VS Code was not found on this computer. Open the folder yourself, or install VS Code with its `code` command.", 400)
    exe = win_exe(code) if system == "windows" and how == "code" else None
    argv, message = open_plan(how, folder, system, code, exe)
    env = None
    flags = 0
    if system == "windows":
        allow_foreground()
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if exe:  # Code.exe started by hand: drop the variable that makes it behave as plain Node when Crux runs in a VS Code terminal
        env = {k: v for k, v in os.environ.items() if k != "ELECTRON_RUN_AS_NODE"}
    if argv is None:  # Windows folder: the shell opens it, and explorer is the fallback
        shown = f"os.startfile({folder})"
        try:
            os.startfile(folder)
            ok, detail = True, ""
        except OSError:
            shown = f"explorer {folder}"
            ok, detail = run_opener(["explorer", folder], folder_ok_codes=(0, 1))
    else:
        shown = argv if isinstance(argv, str) else " ".join(argv)
        ok, detail = run_opener(argv, folder_ok_codes=(0, 1) if (argv[0] if isinstance(argv, list) else "").lower() in ("explorer.exe", "explorer") else (0,), env=env, creationflags=flags)
    print(f"open {how}: system={system} command={shown} result={'ok' if ok else 'failed: ' + detail}", flush=True)
    if not ok:
        raise CruxError(f"{detail} Your code folder is {folder}", 500)
    return {"ok": True, "system": system, "command": shown, "message": message}


def api_courses():
    data = progress.load_progress()
    out = []
    for slug in progress.list_slugs():
        try:
            course = progress.load_course(slug)
        except CruxError:
            continue
        entry = progress.course_entry(data, slug)
        state = progress.states(course, entry)
        out.append({"enrolled": progress.is_enrolled(entry), "slug": slug, "title": course["title"], "summary": course["summary"], **course_meta(course),
                    "stages_total": len(course["stages"]),
                    "stages_passed": sum(s["status"] == "passed" for s in state.values())})
    return {"courses": out}


def api_course(slug):
    course = progress.load_course(slug)
    entry = progress.course_entry(progress.load_progress(), slug)
    state = progress.states(course, entry)
    return {"slug": slug, "title": course["title"], "summary": course["summary"], **course_meta(course),
            "enrolled": progress.is_enrolled(entry),
            "solution_dir": entry.get("solution_dir"), "editor": bool(vscode_path()),
            "future": course_future(course),
            "stages": [progress.stage_summary(s, state[s["id"]]) for s in course["stages"]]}


def open_stage(slug, stage_id):
    """Returns (course, stage, state). A locked stage is a 403."""
    course = progress.load_course(slug)
    stage = progress.find_stage(course, stage_id)
    state = progress.states(course, progress.course_entry(progress.load_progress(), slug))[stage["id"]]
    if state["status"] == "locked":
        raise CruxError("That stage is locked.", 403)
    return course, stage, state


def api_stage(slug, stage_id):
    course, stage, state = open_stage(slug, stage_id)
    return progress.stage_detail(course, stage, state)


def api_hint(slug, stage_id):
    course, stage, state = open_stage(slug, stage_id)
    if not progress.stage_detail(course, stage, state)["hint_available"]:
        raise CruxError(f"The hint opens after {progress.HINT_AFTER} tries.", 403)
    return {"hint": stage.get("hint", "")}


def api_solution(slug, stage_id):
    course, stage, state = open_stage(slug, stage_id)
    if not progress.stage_detail(course, stage, state)["solution_available"]:
        raise CruxError(f"The solution opens after {progress.SOLUTION_AFTER} tries.", 403)
    files = []
    for name in stage.get("solution_files", []):
        content = progress.read_inside(course["_dir"] / "reference", name)
        if content is None:
            raise CruxError(f"Solution file {name} is missing.", 500)
        files.append({"name": name, "content": content.decode("utf-8", "replace")})
    return {"files": files}


def api_start(slug):
    """Set up the course's solution folder (solutions/<course> by default) so the learner can begin at once."""
    import crux
    crux.ensure_folder(slug)
    return api_course(slug)


def api_enroll(slug, body):
    """Tick or untick "I'm working on this"."""
    enrolled = body.get("enrolled")
    if not isinstance(enrolled, bool):
        raise CruxError('"enrolled" must be true or false.', 400)
    progress.load_course(slug)
    progress.set_enrolled(slug, enrolled)
    return {"enrolled": enrolled}


def api_test(slug, body):
    stage_id = body.get("stage")
    if stage_id is not None and not isinstance(stage_id, str):
        raise CruxError('"stage" must be a stage id.', 400)
    course = progress.load_course(slug)
    solution_dir = progress.course_entry(progress.load_progress(), slug).get("solution_dir")
    if not solution_dir:
        raise CruxError(f"No solution folder yet. Run: python cli/crux.py init {slug} FOLDER", 400)
    if stage_id is not None:
        progress.find_stage(course, stage_id)
    return progress.run_tests(slug, solution_dir, stage_id)


def api_stats():
    """Streaks, what was passed when, and badges, from the progress file."""
    data = progress.load_progress()
    passed, finished = [], []
    for slug in progress.list_slugs():
        try:
            course = progress.load_course(slug)
        except CruxError:
            continue
        entry = progress.course_entry(data, slug)
        if not progress.is_enrolled(entry):
            continue
        state = progress.states(course, entry)
        done = [s for s in course["stages"] if state[s["id"]]["status"] == "passed"]
        passed += [{"course": slug, "title": s["title"], "stage": s["id"], "n": s["n"],
                    "passed_at": state[s["id"]].get("passed_at", "")} for s in done]
        finished.append({"course": slug, "title": course["title"], "earned": len(done) == len(course["stages"])})
    days = progress.active_days(data)
    now, best = progress.streaks(days)
    milestones = [("First stage", len(passed) >= 1), ("10 stages", len(passed) >= 10), ("25 stages", len(passed) >= 25),
                  ("3-day streak", best >= 3), ("7-day streak", best >= 7)]
    return {"streak": now, "best_streak": best, "days": days,
            "passed": sorted(passed, key=lambda p: p["passed_at"], reverse=True),
            "milestones": [{"title": t, "earned": e} for t, e in milestones], "courses": finished}


def api_export():
    """Everything Crux keeps on the server side, for the learner to save. Notes live in the browser and are added by the UI."""
    return {"crux_export": 1, "progress": progress.load_progress()}


def api_import(body):
    data = body.get("progress")
    with progress.LOCK:
        progress.save_progress(progress.validate_progress(data))
    return {"ok": True, "courses": len(data["courses"])}


def api_reset(body):
    if body.get("confirm") != "reset":
        raise CruxError('Send {"confirm": "reset"} to clear all progress.', 400)
    with progress.LOCK:
        progress.save_progress({"version": 1, "courses": {}})
    return {"ok": True}


def api_buildlog(slug):
    log = buildlog.course_log(slug)
    return {**log, "svg": buildlog.badge_svg(log)}


class Stream:
    """A route result that is sent as server-sent events instead of one JSON document."""

    def __init__(self, events):
        self.events = events


# ---------- HTTP ----------

# Websites that may use this server from the browser. The Crux website's app talks to the runner on the learner's
# own computer; nothing else may. Add more with CRUX_ALLOW_ORIGIN (comma separated, full origins).
ALLOWED_ORIGINS = {"https://crux.curiousvolt.com", "https://crux.curiousvolt.workers.dev"}


def allowed_origins():
    extra = {o.strip().lower() for o in os.environ.get("CRUX_ALLOW_ORIGIN", "").split(",") if o.strip()}
    return {o.lower() for o in ALLOWED_ORIGINS} | extra


class Handler(BaseHTTPRequestHandler):
    server_version = "Crux"
    _cors_origin = None

    def end_headers(self):
        if self._cors_origin:
            self.send_header("Access-Control-Allow-Origin", self._cors_origin)
            self.send_header("Vary", "Origin")
        super().end_headers()

    def do_OPTIONS(self):
        origin = (self.headers.get("Origin") or "").lower()
        try:
            self.check_host()
            if origin not in allowed_origins():
                raise CruxError("This website is not allowed to use Crux.", 403)
        except CruxError as error:
            self.send_json(error.status, {"error": str(error)})
            return
        self._cors_origin = origin
        self.send_response(204)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} {fmt % args}", file=sys.stderr)

    def do_GET(self):
        self.handle_request("GET")

    def do_POST(self):
        self.handle_request("POST")

    def do_PUT(self):
        self.handle_request("PUT")

    do_DELETE = do_PATCH = do_PUT

    def handle_request(self, method):
        try:
            self.check_host()
            origin = (self.headers.get("Origin") or "").lower()
            if origin in allowed_origins():
                self._cors_origin = origin
            path = urlsplit(self.path).path
            if path.startswith("/api/"):
                result = self.route(method, path)
                if isinstance(result, Stream):
                    self.send_stream(result.events)
                else:
                    self.send_json(200, result)
            elif method == "GET":
                self.send_static(path)
            else:
                raise CruxError("Method not allowed.", 405)
        except CruxError as error:
            self.send_json(error.status, {"error": str(error)})
        except Exception:
            traceback.print_exc()
            self.send_json(500, {"error": "Something went wrong inside Crux."})

    # -- checks --

    def allowed_hosts(self):
        port = self.server.server_address[1]
        return {f"127.0.0.1:{port}", f"localhost:{port}"}

    def check_host(self):
        host = (self.headers.get("Host") or "").lower()
        if host not in self.allowed_hosts():
            raise CruxError("Bad Host header.", 403)

    def read_json_body(self):
        origin = self.headers.get("Origin")
        if origin is not None and origin.lower() != "http://" + self.headers["Host"].lower() and origin.lower() not in allowed_origins():
            raise CruxError("Bad Origin header.", 403)
        if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            raise CruxError("Content-Type must be application/json.", 415)
        length = self.headers.get("Content-Length")
        if length is None:
            raise CruxError("Content-Length is required.", 411)
        if not length.isdigit():
            raise CruxError("Bad Content-Length.", 400)
        if int(length) > MAX_BODY:
            raise CruxError("Request body is too large.", 413)
        try:
            body = json.loads(self.rfile.read(int(length)).decode("utf-8"))
        except ValueError:
            raise CruxError("Body is not valid JSON.", 400) from None
        if not isinstance(body, dict):
            raise CruxError("Body must be a JSON object.", 400)
        return body

    # -- routes --

    def route(self, method, path):
        parts = path.strip("/").split("/")[1:]  # drop "api"
        if parts[:1] == ["v1"]:  # /api/v1/... is the versioned address; /api/... stays as an alias
            parts = parts[1:]
        if parts == ["ping"]:
            return self.only("GET", method, lambda: {"crux": True, "api": 1})
        if parts == ["stats"]:
            return self.only("GET", method, api_stats)
        if parts == ["export"]:
            return self.only("GET", method, api_export)
        if parts in (["import"], ["reset"]):
            if method != "POST":
                raise CruxError("Method not allowed.", 405)
            return (api_import if parts == ["import"] else api_reset)(self.read_json_body())
        if parts[:1] == ["cruxie"]:
            return self.cruxie_route(method, parts[1:])
        if parts == ["review"]:
            if method == "GET":
                return review.queue()
            if method == "POST":
                body = self.read_json_body()
                return review.mark_done(body.get("course"), body.get("stage"))
            raise CruxError("Method not allowed.", 405)
        if parts[:1] == ["buildlog"] and len(parts) == 2:
            return self.only("GET", method, api_buildlog, parts[1])
        if parts == ["catalog"]:
            return self.only("GET", method, catalog.build_catalog)
        if parts == ["guide"]:
            return self.only("GET", method, api_guide)
        if parts == ["courses"]:
            return self.only("GET", method, api_courses)
        if parts[:1] != ["courses"] or len(parts) < 2:
            raise CruxError("Not found.", 404)
        slug = parts[1]
        if len(parts) == 2:
            return self.only("GET", method, api_course, slug)
        if parts[2] == "test" and len(parts) == 3:
            if method != "POST":
                raise CruxError("Method not allowed.", 405)
            return api_test(slug, self.read_json_body())
        if parts[2] == "open" and len(parts) == 3:
            if method != "POST":
                raise CruxError("Method not allowed.", 405)
            return api_open(slug, self.read_json_body())
        if parts[2] == "enroll" and len(parts) == 3:
            if method != "POST":
                raise CruxError("Method not allowed.", 405)
            return api_enroll(slug, self.read_json_body())
        if parts[2] == "start" and len(parts) == 3:
            if method != "POST":
                raise CruxError("Method not allowed.", 405)
            self.read_json_body()
            return api_start(slug)
        if parts[2] == "stages" and len(parts) == 4:
            return self.only("GET", method, api_stage, slug, parts[3])
        if parts[2] == "stages" and len(parts) == 5 and parts[4] in ("hint", "solution"):
            return self.only("GET", method, api_hint if parts[4] == "hint" else api_solution, slug, parts[3])
        raise CruxError("Not found.", 404)

    def cruxie_route(self, method, parts):
        if parts == ["config"]:
            if method == "GET":
                return cruxie.public_config()
            if method == "POST":
                return cruxie.save_config(self.read_json_body())
        elif parts == ["goal"]:
            if method == "GET":
                return {"goal": cruxie.get_goal()}
            if method == "POST":
                return cruxie.set_goal(self.read_json_body())
        elif parts == ["chat"]:
            if method == "POST":
                return Stream(cruxie.chat_events(self.read_json_body()))
        elif parts == ["test"]:
            if method == "POST":
                return cruxie.test_connection(self.read_json_body())
        else:
            raise CruxError("Not found.", 404)
        raise CruxError("Method not allowed.", 405)

    @staticmethod
    def only(allowed, method, function, *args):
        if method != allowed:
            raise CruxError("Method not allowed.", 405)
        return function(*args)

    # -- output --

    def send(self, code, body, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def send_stream(self, events):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        try:
            for event in events:
                self.wfile.write(b"data: " + json.dumps(event).encode("utf-8") + b"\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass  # the page was closed mid-answer

    def send_json(self, code, data):
        self.send(code, json.dumps(data).encode("utf-8"), "application/json; charset=utf-8")

    def send_static(self, path):
        relative = unquote(path).lstrip("/") or "index.html"
        parts = relative.split("/")
        if any(p in ("", "..") or p.startswith(".") for p in parts) or "\\" in relative or ":" in relative or "\0" in relative:
            raise CruxError("Not found.", 404)
        base = ui_dir().resolve()
        target = (base / relative).resolve()
        if base not in target.parents or not target.is_file():
            raise CruxError("Not found.", 404)
        kind = TYPES.get(target.suffix.lower()) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if kind.startswith("text/") or kind in ("application/json", "image/svg+xml"):
            kind += "; charset=utf-8"
        self.send(200, target.read_bytes(), kind)


class Server(ThreadingHTTPServer):
    # On Windows, address reuse lets a second server bind a port that is already in use, and requests then
    # go to either one. Refuse instead, so a second `crux serve` fails clearly.
    allow_reuse_address = os.name != "nt"


def make_server(port=8787):
    return Server(("127.0.0.1", port), Handler)


def serve(port=8787):
    server = make_server(port)
    print(f"Crux is running at http://127.0.0.1:{server.server_address[1]}/  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        server.server_close()
