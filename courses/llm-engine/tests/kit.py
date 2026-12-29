"""Shared by the stage tests of the llm-engine course.

Compiles the learner's C++ (main.cpp, or a harness around llm.hpp), downloads the pinned model and llama.cpp,
and runs llama.cpp as the yardstick. Everything works from the course contract only.
"""
import contextlib
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from crux_test import Fail

TESTS = Path(__file__).resolve().parent
GPP_DIR = r"C:\msys64\ucrt64\bin"
COMPILE_TIMEOUT = 180


def _load(name, file):
    import importlib.util
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, TESTS / file)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


G = _load("llm_gguf", "gguf.py")  # the tests' own GGUF reader and writer


def clip(text, n=300):
    text = str(text)
    return text if len(text) <= n else text[:n - 3] + "..."


# ======================================================================== compiling

def find_gpp():
    found = shutil.which("g++")
    if found:
        return found
    candidate = Path(GPP_DIR) / "g++.exe"
    if candidate.exists():
        return str(candidate)
    raise RuntimeError("g++ was not found on PATH or in C:\\msys64\\ucrt64\\bin. Install MSYS2 "
                       "(https://www.msys2.org) and run `pacman -S mingw-w64-ucrt-x86_64-gcc`, then try again. "
                       "This is a problem with the machine, not with your code.")


def compile_cpp(ctx, source, exe, shown):
    """Compile with the exact flags of the course contract. A compile error is a Fail."""
    gpp = find_gpp()
    command = [gpp, "-std=c++20", "-O2", "-march=native", "-pthread", "-static", "-Wall",
               "-I", str(ctx.solution_dir), str(source), "-o", str(exe)]
    env = {**os.environ, "PATH": str(Path(gpp).parent) + os.pathsep + os.environ.get("PATH", "")}
    try:
        done = subprocess.run(command, cwd=str(Path(source).parent), env=env, capture_output=True,
                              stdin=subprocess.DEVNULL, timeout=COMPILE_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise Fail(f"The compiler took more than {COMPILE_TIMEOUT} seconds on {shown} and was stopped.") from None
    out = (done.stdout + done.stderr).decode("utf-8", "replace").replace("\r", "")
    if done.returncode != 0:
        lines = out.strip().split("\n")
        shown_lines = "\n".join(lines[:40]) + (f"\n... ({len(lines) - 40} more lines)" if len(lines) > 40 else "")
        raise Fail(f"{shown} did not compile.", "no compiler errors", shown_lines)
    return out


def compile_main(ctx):
    """Compile <solution>/main.cpp to <solution>/.build/llm.exe. Returns an Llm runner."""
    main = ctx.solution_dir / "main.cpp"
    if not main.exists():
        raise Fail("There is no main.cpp in your solution folder. This stage compiles main.cpp.")
    build = ctx.solution_dir / ".build"
    build.mkdir(exist_ok=True)
    exe = build / "llm.exe"
    if exe.exists():
        try:
            exe.unlink()
        except OSError as error:
            raise Fail(f"Could not replace {exe.name}: is an old llm.exe still running? ({error})") from None
    compile_cpp(ctx, main, exe, "Your main.cpp")
    if not exe.exists():
        raise Fail("The compiler finished but .build/llm.exe was not made.")
    return Llm(exe)


class Output:
    def __init__(self, code, stdout, stderr, seconds):
        self.code, self.stdout, self.stderr, self.seconds = code, stdout, stderr, seconds

    def text(self):
        return self.stdout.decode("utf-8", "replace").replace("\r", "")

    def lines(self):
        t = self.text().rstrip("\n")
        return [line.rstrip() for line in t.split("\n")] if t.strip() else []


class Llm:
    """The learner's llm.exe."""

    def __init__(self, exe):
        self.exe = Path(exe)

    def run(self, args, stdin=b"", timeout=60, about=None, check=True):
        args = [str(a) for a in args]
        shown = "llm.exe " + " ".join(Path(a).name if os.sep in a or "/" in a else a for a in args)
        case = f" The input was {about}." if about else ""
        start = time.perf_counter()
        try:
            done = subprocess.run([str(self.exe)] + args, cwd=str(self.exe.parent.parent), input=stdin,
                                  capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise Fail(f"`{shown}` took longer than {timeout} seconds and was stopped.{case}") from None
        except OSError as error:
            raise Fail(f"Could not start your program: {error}") from None
        seconds = time.perf_counter() - start
        if check and done.returncode != 0:
            tail = done.stderr.decode("utf-8", "replace").strip()[-1500:]
            code = done.returncode
            shown_code = f"{code & 0xFFFFFFFF:#x}" if code < 0 or code > 255 else str(code)
            raise Fail(f"`{shown}` stopped with exit code {shown_code}.{case}", "exit code 0", tail or None)
        return Output(done.returncode, done.stdout, done.stderr, seconds)


# ======================================================================== harness (stages 5, 8, 11 and 13)

HARNESS_PRELUDE = r"""
#include "llm.hpp"
#include <cstdio>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>
#include <iostream>
#include <sstream>
// Reads commands from stdin, one per line, and prints one result line each. Floats are printed with %.9g.
static void out_floats(const float* v, int n) {
    std::string s; char b[32];
    for (int k = 0; k < n; ++k) { std::snprintf(b, sizeof b, k ? " %.9g" : "%.9g", v[k]); s += b; }
    std::printf("%s\n", s.c_str()); std::fflush(stdout);
}
"""


def run_harness(ctx, body, commands, uses, timeout=60, name="harness"):
    """Compile HARNESS_PRELUDE + body (which defines main) with the learner's llm.hpp and feed it `commands`
    (text). Returns its output lines. A test with two such programs gives each its own `name`."""
    folder = ctx.tmp / name
    folder.mkdir(exist_ok=True)
    source = folder / "harness.cpp"
    source.write_text(HARNESS_PRELUDE + body, encoding="utf-8")
    exe = folder / "harness.exe"
    try:
        compile_cpp(ctx, source, exe, f"A small test program that does #include \"llm.hpp\" and uses {uses}")
    except Fail as fail:
        hint = "" if "No such file" not in str(fail.actual) else " Is your code in a file called llm.hpp?"
        raise Fail(fail.message + hint, fail.expected, fail.actual) from None
    try:
        done = subprocess.run([str(exe)], cwd=str(folder), input=commands.encode(), capture_output=True,
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Fail(f"The test program that calls {uses} took more than {timeout} seconds and was stopped. "
                   "Is there a loop that never ends?") from None
    lines = done.stdout.decode("utf-8", "replace").replace("\r", "").rstrip("\n").split("\n")
    if done.returncode != 0:
        code = done.returncode
        shown_code = f"{code & 0xFFFFFFFF:#x}" if code < 0 or code > 255 else str(code)
        raise Fail(f"The test program that calls {uses} crashed (exit code {shown_code}) after {len(lines)} "
                   "answers. A crash like this is usually an index outside an array.", "a finished run",
                   done.stderr.decode("utf-8", "replace")[-800:] or None)
    return lines


# ======================================================================== pinned downloads

VENDOR = {
    # The official 8-bit GGUF of Qwen3-0.6B, published by the Qwen team on Hugging Face.
    "Qwen3-0.6B-Q8_0.gguf": ("https://huggingface.co/Qwen/Qwen3-0.6B-GGUF/resolve/"
                             "main/Qwen3-0.6B-Q8_0.gguf",
                             "9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031"),
    # llama.cpp (MIT), release b13171, CPU build for Windows x64: the yardstick.
    "llama-b13171-bin-win-cpu-x64.zip": ("https://github.com/ggml-org/llama.cpp/releases/download/b13171/"
                                         "llama-b13171-bin-win-cpu-x64.zip",
                                         "5d91f747a77f5418ba825ec7f6b7a51c31fdbada720a51ad6ba3c3982525fbef"),
}
_lock = threading.Lock()


@contextlib.contextmanager
def _vendor_lock():
    """Held while a pinned file is checked, downloaded or unpacked. `crux validate` runs several test
    processes at once, and on a fresh machine they would all start the same download: this lock lets the
    first one fetch the file while the others wait for it. The OS releases it if a process dies."""
    with _lock, open(vendor_dir() / ".lock", "a+b") as f:
        if sys.platform == "win32":
            import msvcrt
            while True:
                try:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)  # retries for about 10 s, then raises
                    break
                except OSError:
                    pass
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)


def vendor_dir():
    folder = Path(os.environ.get("CRUX_VENDOR") or Path.home() / ".crux" / "vendor")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def vendor(name):
    """Path to a pinned file, downloading and checking it the first time. A checked file is remembered
    with a small .ok marker, so the 639 MB model is hashed once, not on every test."""
    url, sha = VENDOR[name]
    path = vendor_dir() / name
    ok = path.with_name(path.name + ".ok")
    with _vendor_lock():
        if path.exists() and ok.exists() and ok.read_text().strip() == f"{sha} {path.stat().st_size}":
            return path
        if path.exists() and _sha256(path) == sha:
            ok.write_text(f"{sha} {path.stat().st_size}")
            return path
        print(f"Downloading {name} (once) from {url} ...", file=sys.stderr)
        tmp = path.with_name(path.name + ".part")
        h = hashlib.sha256()
        try:
            with urllib.request.urlopen(url, timeout=120) as response, open(tmp, "wb") as f:
                for chunk in iter(lambda: response.read(1 << 20), b""):
                    f.write(chunk)
                    h.update(chunk)
        except OSError as error:
            raise RuntimeError(f"Could not download {name} from {url}: {error}. The tests need it once; after "
                               f"that it is kept in {vendor_dir()}. This is a problem with the connection, not "
                               "with your code.") from None
        if h.hexdigest() != sha:
            raise RuntimeError(f"{name} downloaded from {url} is not the pinned version (SHA-256 {h.hexdigest()},"
                               f" expected {sha}). This is a problem with the course, not with your code.")
        os.replace(tmp, path)
        ok.write_text(f"{sha} {path.stat().st_size}")
        return path


def model_path():
    return vendor("Qwen3-0.6B-Q8_0.gguf")


def llama_dir():
    zip_path = vendor("llama-b13171-bin-win-cpu-x64.zip")
    folder = vendor_dir() / "llama-b13171-cpu"
    with _vendor_lock():
        if not (folder / "llama-server.exe").exists():
            if sys.platform != "win32":
                raise RuntimeError("The llama.cpp yardstick used by this stage is the Windows build. "
                                   "This is a limit of the course on this system, not a problem with your code.")
            # Unpack beside it and rename at the end, so an interrupted unpack never looks finished.
            part = folder.with_name(folder.name + ".part")
            shutil.rmtree(part, ignore_errors=True)
            with zipfile.ZipFile(zip_path) as z:
                z.extractall(part)
            shutil.rmtree(folder, ignore_errors=True)
            os.replace(part, folder)
    return folder


# ======================================================================== llama.cpp as the yardstick

def llama_tokenize(text_bytes, tmp):
    """Token ids from llama.cpp's own tokenizer, special tokens parsed."""
    f = Path(tmp) / f"tok-{time.perf_counter_ns()}.txt"
    f.write_bytes(text_bytes)
    exe = llama_dir() / "llama-tokenize.exe"
    done = subprocess.run([str(exe), "-m", str(model_path()), "-f", str(f), "--ids", "--log-disable"], capture_output=True, timeout=120)
    if done.returncode != 0:
        raise RuntimeError("llama-tokenize failed: " + done.stderr.decode("utf-8", "replace")[-600:])
    last = done.stdout.decode().strip().split("\n")[-1].strip()
    return json.loads(last)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class LlamaServer:
    """llama-server on 127.0.0.1, one slot, for greedy comparisons."""

    def __init__(self, threads=4, ctx_size=4096):
        self.port = free_port()
        exe = llama_dir() / "llama-server.exe"
        self.log = open(Path(os.environ.get("TEMP", ".")) / f"crux-llama-server-{self.port}.log", "wb")
        self.process = subprocess.Popen([str(exe), "-m", str(model_path()), "--host", "127.0.0.1", "--port",
                                         str(self.port), "-t", str(threads), "-c", str(ctx_size), "-np", "1",
                                         "--no-webui"], stdout=self.log, stderr=subprocess.STDOUT,
                                        stdin=subprocess.DEVNULL)
        deadline = time.monotonic() + 120
        while True:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except OSError:
                pass
            if self.process.poll() is not None or time.monotonic() > deadline:
                self.close()
                raise RuntimeError("llama-server did not start. This is a problem with the machine or the "
                                   "course, not with your code.")
            time.sleep(0.3)

    def post(self, path, body):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as r:
            return json.load(r)

    def greedy(self, ids, n):
        """Greedy continuation of the token ids: list of (id, gap), where gap is llama.cpp's difference between
        its top two log-probabilities at that step."""
        r = self.post("/completion", {"prompt": ids, "n_predict": n, "temperature": 0, "cache_prompt": False,
                                      "n_probs": 2, "return_tokens": True, "samplers": ["top_k"], "top_k": 1})
        out = []
        for tok, cp in zip(r["tokens"], r["completion_probabilities"]):
            top = cp["top_logprobs"]
            gap = top[0]["logprob"] - top[1]["logprob"] if len(top) > 1 else 99.0
            out.append((tok, gap))
        return out

    def close(self):
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait()
        self.log.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


STOP_IDS = (151643, 151645)  # <|endoftext|>, <|im_end|>
NEAR_TIE = 0.6  # log-probability gap below which two engines may honestly pick different tokens


def compare_greedy(ours, theirs, shown, decode):
    """ours: ids; theirs: [(id, gap)] from llama-server, which may end with a stop token. Raises Fail on a
    real disagreement. Returns how many tokens were compared."""
    expected = []
    for tok, gap in theirs:
        if tok in STOP_IDS:
            expected.append((None, gap))
            break
        expected.append((tok, gap))
    if len(ours) > len(expected) and (not expected or expected[-1][0] is not None):
        pass  # llama.cpp gave fewer tokens only if asked for fewer; the caller asks for the same number
    for k, (tok, gap) in enumerate(expected):
        mine = ours[k] if k < len(ours) else None
        if mine != tok and gap < NEAR_TIE:
            return k  # llama.cpp itself was nearly undecided here: both choices are fine, stop comparing
        if mine != tok:
            def show(ids):
                return " ".join(map(str, ids)) + f"   ({clip(repr(decode(ids)), 200)})"
            want = [t for t, _ in expected[:k + 1] if t is not None]
            raise Fail(f"{shown}: your token {k + 1} differs from llama.cpp's, at a point where llama.cpp was "
                       f"sure (its top two choices differ by {gap:.2f} in log-probability). "
                       + ("llama.cpp stopped here (end of turn)." if tok is None else ""),
                       show(want) + (" then stop" if tok is None else ""),
                       show(ours[:k + 1]) + (" (yours ended here)" if mine is None else ""))
    return len(expected)


def llama_bench(threads, prompt, gen, reps=2):
    """llama.cpp's own speed on this machine: tokens per second for prefill (prompt) or decode (gen)."""
    exe = llama_dir() / "llama-bench.exe"
    done = subprocess.run([str(exe), "-m", str(model_path()), "-t", str(threads), "-p", str(prompt), "-n",
                           str(gen), "-r", str(reps), "-o", "json"], capture_output=True, timeout=600)
    if done.returncode != 0:
        raise RuntimeError("llama-bench failed: " + done.stderr.decode("utf-8", "replace")[-600:])
    rows = json.loads(done.stdout.decode())
    return rows[0]["avg_ts"]


def physical_cores():
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "(Get-CimInstance Win32_Processor | Measure-Object NumberOfCores -Sum).Sum"],
                             capture_output=True, timeout=30).stdout.decode().strip()
        return max(1, int(out))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return max(1, (os.cpu_count() or 2) // 2)


# ======================================================================== decoding tokens for messages

_vocab = None


def decode(ids):
    """Token ids to text, from the model file's own vocabulary (for readable messages)."""
    global _vocab
    if _vocab is None:
        info = G.read(model_path(), header_only=True)
        toks = G.kv_dict(info)["tokenizer.ggml.tokens"][1]
        types = G.kv_dict(info)["tokenizer.ggml.token_type"][1]
        _vocab = (toks, types, byte_decoder())
    toks, types, dec = _vocab
    out = bytearray()
    for i in ids:
        if not 0 <= i < len(toks):
            continue
        if types[i] in (3, 4):
            out += toks[i].encode()
        else:
            out += bytes(dec[c] for c in toks[i] if c in dec)
    return out.decode("utf-8", "replace")


def byte_decoder():
    """GPT-2's table from the characters in the vocabulary back to bytes."""
    keep = list(range(ord("!"), ord("~") + 1)) + list(range(0xA1, 0xAD)) + list(range(0xAE, 0x100))
    chars, n = {}, 0
    for b in range(256):
        if b in keep:
            chars[chr(b)] = b
        else:
            chars[chr(256 + n)] = b
            n += 1
    return chars


def golden(name):
    return json.loads((TESTS / "golden" / name).read_text(encoding="utf-8"))


# ======================================================================== timing matvec on the real weights (6, 7)

TOKEN_BODY = r"""
#include <chrono>
#include <fstream>
#include <algorithm>
// stdin: MODEL_PATH, then THREADS REPEATS, then one line per matrix: OFFSET ROWS COLS.
// Runs matvec over every matrix once per repeat (one token's worth of matrix products) and prints the seconds of
// each repeat, then a checksum line of the outputs of the first and last matrix of the last repeat.
int main() {
    std::string path; int threads, repeats; std::cin >> path >> threads >> repeats;
    struct M { std::uint64_t off; int rows, cols; };
    std::vector<M> ms; M m;
    while (std::cin >> m.off >> m.rows >> m.cols) ms.push_back(m);
    std::ifstream f(path, std::ios::binary);
    f.seekg(0, std::ios::end); std::size_t size = (std::size_t)f.tellg(); f.seekg(0);
    std::vector<char> data(size); f.read(data.data(), (std::streamsize)size);
    int maxc = 0, maxr = 0; for (auto& x : ms) { maxc = std::max(maxc, x.cols); maxr = std::max(maxr, x.rows); }
    std::vector<float> x(maxc), out(maxr), first, last;
    for (int k = 0; k < maxc; ++k) x[k] = (float)std::sin(0.37 * k) * (k % 7 == 0 ? 4.0f : 1.0f);
    llm::set_threads(threads);
    for (int r = 0; r < repeats; ++r) {
        auto t0 = std::chrono::steady_clock::now();
        for (std::size_t i = 0; i < ms.size(); ++i) {
            llm::matvec(out.data(), (const llm::BlockQ8_0*)(data.data() + ms[i].off), x.data(), ms[i].rows, ms[i].cols);
            if (r == repeats - 1 && i == 0) first.assign(out.begin(), out.begin() + ms[i].rows);
            if (r == repeats - 1 && i + 1 == ms.size()) last.assign(out.begin(), out.begin() + ms[i].rows);
        }
        double s = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
        std::printf("%.6f\n", s); std::fflush(stdout);
    }
    out_floats(first.data(), (int)first.size());
    out_floats(last.data(), (int)last.size());
    return 0;
}
"""


def token_matrices():
    """Every 8-bit matrix one token passes through: 7 per layer for 28 layers, then the output (the embedding)."""
    info = G.read(model_path(), header_only=True)
    ms = []
    for t in info["tensors"]:
        if t["type"] == G.GGML_Q8_0 and t["name"].startswith("blk."):
            ms.append((t["abs"], t["dims"][1], t["dims"][0]))
    emb = next(t for t in info["tensors"] if t["name"] == "token_embd.weight")
    ms.append((emb["abs"], emb["dims"][1], emb["dims"][0]))
    return ms


class TokenTimer:
    """Compiles the timing program once; each call times one token's worth of matvec at some thread count."""

    def __init__(self, ctx):
        self.ctx = ctx
        folder = ctx.tmp / "timer"
        folder.mkdir(exist_ok=True)
        source = folder / "timer.cpp"
        source.write_text(HARNESS_PRELUDE + TOKEN_BODY, encoding="utf-8")
        self.exe = folder / "timer.exe"
        try:
            compile_cpp(ctx, source, self.exe, "A small test program that does #include \"llm.hpp\" and uses "
                        "set_threads and matvec")
        except Fail as fail:
            hint = "" if "No such file" not in str(fail.actual) else " Is your code in a file called llm.hpp?"
            raise Fail(fail.message + hint, fail.expected, fail.actual) from None
        self.matrices = token_matrices()

    def run(self, threads, repeats=5, timeout=240):
        text = f"{model_path()}\n{threads} {repeats}\n" + "\n".join(f"{o} {r} {c}" for o, r, c in self.matrices)
        try:
            done = subprocess.run([str(self.exe)], input=text.encode(), capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise Fail(f"One token's worth of matvec calls, repeated {repeats} times with {threads} threads, took "
                       f"more than {timeout} seconds.") from None
        lines = done.stdout.decode().replace("\r", "").strip().split("\n")
        if done.returncode != 0 or len(lines) < repeats + 2:
            raise Fail(f"The timing program (matvec on the real weights, {threads} threads) crashed.",
                       "a finished run", done.stderr.decode("utf-8", "replace")[-800:] or None)
        times = sorted(float(x) for x in lines[:repeats])
        first = [float(v) for v in lines[repeats].split()]
        last = [float(v) for v in lines[repeats + 1].split()]
        return times[len(times) // 2], first, last


# ======================================================================== a tiny model with random weights

TINY_SPECIALS = ["<|endoftext|>", "<|im_start|>", "<|im_end|>"], ["<think>", "</think>"]


def tiny_model(ctx, layers, name="tiny.gguf"):
    """Path to a small model file in the format of the real one: the same keys and tensors, random weights, and a
    vocabulary of the 256 bytes and the chat markers. It writes nonsense, but it runs in milliseconds, so rules about
    the cache can be checked on it exactly."""
    rng = ctx.rng
    dim, ffn, heads, kv_heads, head_dim = 32, 64, 4, 2, 32
    control, user = TINY_SPECIALS
    chars = {b: c for c, b in byte_decoder().items()}
    tokens = [chars[b] for b in range(256)] + control + user
    w = G.Writer()
    w.add("general.architecture", G.STRING, "qwen3")
    for key, value in (("block_count", layers), ("embedding_length", dim), ("feed_forward_length", ffn),
                       ("attention.head_count", heads), ("attention.head_count_kv", kv_heads),
                       ("attention.key_length", head_dim), ("attention.value_length", head_dim),
                       ("context_length", 4096)):
        w.add("qwen3." + key, G.U32, value)
    w.add("qwen3.attention.layer_norm_rms_epsilon", G.F32, 1e-6)
    w.add("qwen3.rope.freq_base", G.F32, 1e6)
    w.add("tokenizer.ggml.model", G.STRING, "gpt2")
    w.add("tokenizer.ggml.pre", G.STRING, "qwen2")
    w.add("tokenizer.ggml.tokens", G.ARRAY, (G.STRING, tokens))
    w.add("tokenizer.ggml.token_type", G.ARRAY, (G.I32, [1] * 256 + [3] * len(control) + [4] * len(user)))
    w.add("tokenizer.ggml.merges", G.ARRAY, (G.STRING, []))
    w.add("tokenizer.ggml.eos_token_id", G.U32, tokens.index("<|im_end|>"))
    w.add("tokenizer.ggml.add_bos_token", G.BOOL, False)

    def matrix(name, cols, rows, size):
        w.tensor(name, [cols, rows], G.GGML_Q8_0, b"".join(
            G.quantize_q8_0([rng.gauss(0, size) for _ in range(cols)]) for _ in range(rows)))

    def ones(name, n):
        w.tensor(name, [n], G.GGML_F32, struct.pack(f"<{n}f", *[rng.uniform(0.8, 1.2) for _ in range(n)]))

    matrix("token_embd.weight", dim, len(tokens), 1.0)
    ones("output_norm.weight", dim)
    for n in range(layers):
        p = f"blk.{n}."
        ones(p + "attn_norm.weight", dim)
        ones(p + "ffn_norm.weight", dim)
        ones(p + "attn_q_norm.weight", head_dim)
        ones(p + "attn_k_norm.weight", head_dim)
        matrix(p + "attn_q.weight", dim, heads * head_dim, 0.2)
        matrix(p + "attn_k.weight", dim, kv_heads * head_dim, 0.2)
        matrix(p + "attn_v.weight", dim, kv_heads * head_dim, 1.0)
        matrix(p + "attn_output.weight", heads * head_dim, dim, 0.8)
        matrix(p + "ffn_gate.weight", dim, ffn, 0.2)
        matrix(p + "ffn_up.weight", dim, ffn, 0.2)
        matrix(p + "ffn_down.weight", ffn, dim, 4.0)
    return ctx.write(name, w.to_bytes())
