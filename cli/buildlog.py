"""The build log, the course badge, and `crux verify`.

A build log is the learner's record for one finished course: each stage, when it was passed and how many failed
tries it took. It is hashed with SHA-256 and the badge is drawn from that hash, so the same log always gives the
same badge, and `verify` can redraw it to check the file.

Honest limit: this is tamper-evident, not tamper-proof. Crux has no secret key and no server, so anyone could write
a log by hand. Verify proves the file is consistent, was not edited afterwards, and matches the course's stage list.
"""

import hashlib
import json
import re
import time
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

import progress
from progress import CruxError

VERSION = 1
GRID = 20
MAX_FILE = 1_000_000
STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def canonical(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def digest(payload):
    return hashlib.sha256(canonical(payload).encode("ascii")).hexdigest()


def course_log(slug, data=None):
    """The build log of a finished course. Raises CruxError while stages are still open."""
    course = progress.load_course(slug)
    data = data or progress.load_progress()
    state = progress.states(course, progress.course_entry(data, slug))
    done = [s for s in course["stages"] if state[s["id"]]["status"] == "passed" and state[s["id"]].get("passed_at")]
    if len(done) != len(course["stages"]):
        raise CruxError(f'Finish every stage of "{course["title"]}" first: {len(done)} of {len(course["stages"])} passed.', 409)
    payload = {"v": VERSION, "course": slug, "title": course["title"],
               "stages": [{"id": s["id"], "passed_at": state[s["id"]]["passed_at"], "attempts": state[s["id"]]["attempts"]}
                          for s in course["stages"]]}
    return {"payload": payload, "hash": digest(payload)}


# ---------- the dot-gradient badge ----------

def grid(hash_hex):
    """GRID x GRID dot sizes (0 to 3): a diagonal gradient, roughened by bytes of the hash."""
    noise, counter = b"", 0
    while len(noise) < GRID * GRID:
        noise += hashlib.sha256(f"{hash_hex}:{counter}".encode("ascii")).digest()
        counter += 1
    rows = []
    for y in range(GRID):
        row = ""
        for x in range(GRID):
            t = (x + y) / (2 * GRID - 2)
            level = round(3.4 * (1 - t) + (noise[y * GRID + x] / 255 - 0.5) * 1.8)
            row += str(max(0, min(3, level)))
        rows.append(row)
    return "".join(rows)


def badge_svg(log):
    payload, hash_hex = log["payload"], log["hash"]
    cells, pad, pitch = grid(hash_hex), 40, 16
    size = 2 * pad + GRID * pitch  # the square the dots sit in
    last = max(s["passed_at"] for s in payload["stages"])[:10]
    dots = []
    for i, ch in enumerate(cells):
        level = int(ch)
        if level:
            x, y = pad + (i % GRID) * pitch + pitch / 2, pad + (i // GRID) * pitch + pitch / 2
            dots.append(f'<circle cx="{x:g}" cy="{y:g}" r="{(0.9, 1.9, 3.0)[level - 1]}" opacity="{(0.45, 0.75, 1)[level - 1]}"/>')
    tries = sum(s["attempts"] for s in payload["stages"])
    title_size = max(14, min(26, int((size - 2 * pad) / (len(payload["title"]) * 0.56))))  # long titles shrink to fit
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size + 112}" viewBox="0 0 {size} {size + 112}" '
            f'role="img" aria-label="Crux badge: {escape(payload["title"])}, {len(payload["stages"])} stages" '
            f'data-crux-badge="1" data-grid="{cells}" data-hash="{hash_hex}">\n'
            f'<metadata id="crux-buildlog">{escape(canonical(log))}</metadata>\n'
            f'<rect width="{size}" height="{size + 112}" rx="20" fill="#0b0b0c"/>\n'
            f'<g fill="#f59e0b">{"".join(dots)}</g>\n'
            f'<g font-family="Geist Mono, ui-monospace, Menlo, Consolas, monospace" fill="#f4f4f5">'
            f'<text x="{pad}" y="{size - 14}" font-size="{title_size}" font-weight="600" font-family="Geist, system-ui, sans-serif">{escape(payload["title"])}</text>'
            f'<text x="{pad}" y="{size + 16}" font-size="13" fill="#a1a1aa">{len(payload["stages"])} stages · {tries} tries · {last}</text>'
            f'<text x="{pad}" y="{size + 40}" font-size="12" fill="#71717a">crux · sha256 {hash_hex[:16]}</text>'
            f'<text x="{pad}" y="{size + 62}" font-size="12" fill="#71717a">check: crux.py verify badge.svg</text></g>\n</svg>\n')


# ---------- verify ----------

def _load(text):
    text = text.strip()
    if text.startswith("{"):
        log = json.loads(text)
        return log, None
    root = ET.fromstring(text)
    meta = next((e for e in root.iter() if e.tag.endswith("metadata") and e.get("id") == "crux-buildlog"), None)
    if meta is None or not meta.text:
        raise ValueError("this SVG has no Crux build log inside")
    return json.loads(meta.text), root.get("data-grid")


def verify_file(path):
    """Returns (ok, lines). Never raises for a bad file; says what is wrong instead."""
    try:
        with open(path, "rb") as handle:
            raw = handle.read(MAX_FILE + 1)
    except OSError as error:
        return False, [f"Cannot read the file: {error.strerror or error}."]
    if len(raw) > MAX_FILE:
        return False, ["That file is too large to be a Crux badge."]
    try:
        log, drawn = _load(raw.decode("utf-8"))
        payload, claimed = log["payload"], log["hash"]
        if not isinstance(payload, dict) or payload.get("v") != VERSION or not isinstance(claimed, str):
            raise ValueError("unknown build log format")
        stages = payload["stages"]
        slug = payload["course"]
        if not isinstance(stages, list) or not stages or not isinstance(slug, str) or not progress.NAME_RE.match(slug):
            raise ValueError("malformed build log")
        for s in stages:
            if not (isinstance(s, dict) and isinstance(s.get("id"), str) and isinstance(s.get("passed_at"), str)
                    and STAMP.match(s["passed_at"]) and isinstance(s.get("attempts"), int) and s["attempts"] >= 0):
                raise ValueError("a stage entry is malformed")
    except (ValueError, KeyError, TypeError, ET.ParseError, UnicodeDecodeError) as error:
        return False, [f"Not a valid Crux badge or build log: {error}."]
    lines = []
    if digest(payload) != claimed:
        return False, ["FAILED: the log does not match its hash. The file was edited after it was made."]
    lines.append(f"hash ok: sha256 {claimed[:16]}…")
    if drawn is not None and drawn != grid(claimed):
        return False, lines + ["FAILED: the dots do not match the hash. The picture was changed."]
    if drawn is not None:
        lines.append("dots ok: the picture is the one this hash draws")
    stamps = [s["passed_at"] for s in stages]
    if stamps != sorted(stamps):
        return False, lines + ["FAILED: stages are marked passed out of order."]
    try:
        course = progress.load_course(slug)
    except CruxError:
        lines.append(f'course "{slug}" is not in this copy of Crux, so its stage list was not compared')
    else:
        if [s["id"] for s in course["stages"]] != [s["id"] for s in stages]:
            return False, lines + [f'FAILED: the stages do not match the course "{slug}" in this copy of Crux.']
        lines.append(f'stages ok: all {len(stages)} stages of "{course["title"]}" are there, in order')
    lines.append(f'{payload.get("title", slug)}: finished {stamps[-1][:10]}')
    lines.append("Note: this proves the file is consistent and untouched. Anyone could still write a log by hand; Crux has no secret to prevent that.")
    return True, lines


def write_badge(slug, out):
    log = course_log(slug)
    with open(out, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(badge_svg(log))
    return log
