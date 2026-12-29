"""Shared by the stage tests of the msg-bus course.

Part 1 (stages 1 to 8): compile a C++ harness against the learner's bus.hpp and read its report.
Part 2 (stages 9 to 12): compile main.cpp to .build/bus.exe, start the broker and talk to it over sockets.

Everything works from the course contract only. Randomness always comes from ctx.rng (a seed is passed
to the C++ harness as its first argument).
"""
import os
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

from crux_test import Fail, Session

GPP_DIR = r"C:\msys64\ucrt64\bin"
COMPILE_TIMEOUT = 120


def load_kit(test_file):
    """Used by the stage tests: import this file under a name of its own."""
    import importlib.util
    path = Path(test_file).resolve().parent / "kit.py"
    name = "msgbus_kit"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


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


def compile_cpp(ctx, source, exe, shown, syntax_only=False, extra_includes=(), also=()):
    """Compile with the exact flags of the course contract. A compile error is a Fail.
    extra_includes: folders of the test's own third-party headers, searched after the learner's folder.
    also: more .cpp files of the test, compiled into the same program."""
    gpp = find_gpp()
    command = [gpp, "-std=c++20", "-O2", "-pthread", "-static", "-Wall", "-I", str(ctx.solution_dir)]
    for folder in extra_includes:
        command += ["-isystem", str(folder)]
    command.append(str(source))
    command += [str(file) for file in also]
    if syntax_only:
        command.append("-fsyntax-only")
    else:
        command += ["-o", str(exe)]
    command.append("-lws2_32")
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


# ======================================================================== real tools to compare against

# Downloaded from GitHub on first use, pinned to one commit or release and checked by SHA-256, then kept in
# ~/.crux/vendor. These are well-known, independent implementations: the learner's code is measured next to them.
VENDOR = {
    # rigtorp/SPSCQueue (MIT): a widely used single-producer single-consumer queue.
    "SPSCQueue.h": ("https://raw.githubusercontent.com/rigtorp/SPSCQueue/"
                    "cd49c7cb430fbb298d981c1793c0d46348c4c9d5/include/rigtorp/SPSCQueue.h",
                    "206b58bf70d62da689a8dcd0063a3f64e09548d8357d2189e34cde6c1c1b3b2d"),
    # rigtorp/MPMCQueue (MIT): a bounded queue for many producers and many consumers.
    "MPMCQueue.h": ("https://raw.githubusercontent.com/rigtorp/MPMCQueue/"
                    "62f249d170330c7f66557c4b4539fb98c78ad1ab/include/rigtorp/MPMCQueue.h",
                    "20486399e74a65d434c7f57b38a9a9844754427e6a385dbd3ee36255a09e3485"),
    # nats-server (Apache-2.0): a widely used message broker, the yardstick for the broker's round trip.
    "nats-server.zip": ("https://github.com/nats-io/nats-server/releases/download/v2.15.3/"
                        "nats-server-v2.15.3-windows-amd64.zip",
                        "b202c46689a56b17e88939b6c53a25294021b000b9c7225209bcb1bbda347bad"),
}


def vendor_dir():
    folder = Path(os.environ.get("CRUX_VENDOR") or Path.home() / ".crux" / "vendor")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def vendor(name):
    """Path to a pinned third-party file, downloading and checking it the first time."""
    import hashlib
    import urllib.request
    url, sha = VENDOR[name]
    path = vendor_dir() / name
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == sha:
        return path
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read()
    except OSError as error:
        raise RuntimeError(f"Could not download {name} from GitHub ({url}): {error}. The test compares your code "
                           f"with it, so it needs the internet once; after that it is kept in {vendor_dir()}. "
                           "This is a problem with the connection, not with your code.") from None
    got = hashlib.sha256(data).hexdigest()
    if got != sha:
        raise RuntimeError(f"{name} downloaded from {url} is not the pinned version (SHA-256 {got}, expected {sha}). "
                           "This is a problem with the course, not with your code.")
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return path


# ======================================================================== C++ harness for stages 1 to 8

PRELUDE = r"""
#pragma GCC diagnostic ignored "-Wmismatched-new-delete"
#define NOMINMAX
#define WIN32_LEAN_AND_MEAN
#include "bus.hpp"
#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <numeric>
#include <optional>
#include <random>
#include <set>
#include <sstream>
#include <string>
#include <thread>
#include <vector>
#include <windows.h>
#include <psapi.h>

namespace h {
inline std::mutex g_out;
inline std::mutex g_what_mu;
inline std::string g_what = "start";
inline std::atomic<long long> g_deadline_ms{0};
inline std::atomic<double> g_limit_s{0};

inline long long now_ms() {
    return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now().time_since_epoch()).count();
}
inline std::string clean(std::string s) {
    for (char& c : s) if (c == '\t' || c == '\n' || c == '\r') c = ' ';
    if (s.size() > 600) s = s.substr(0, 597) + "...";
    return s;
}
template <class T> inline std::string S(const T& v) { std::ostringstream o; o << v; return o.str(); }
inline std::string S(bool v) { return v ? "true" : "false"; }
inline std::string S(const char* v) { return std::string(v); }
inline std::string S(const std::string& v) { return v; }
inline std::string S(unsigned char v) { return std::to_string((int)v); }
template <class T> inline std::string S(const std::optional<T>& v) { return v ? S(*v) : std::string("empty (no value)"); }

[[noreturn]] inline void fail(const std::string& what, const std::string& expected, const std::string& actual) {
    std::lock_guard<std::mutex> lk(g_out);
    std::printf("FAIL\t%s\t%s\t%s\n", clean(what).c_str(), clean(expected).c_str(), clean(actual).c_str());
    std::fflush(stdout);
    std::_Exit(0);
}
inline void info(const std::string& text) {
    std::lock_guard<std::mutex> lk(g_out);
    std::printf("INFO\t%s\n", clean(text).c_str());
    std::fflush(stdout);
}
// A cost of the learner's design. The Python side reads it with kit.costs().
inline void cost(const std::string& name, long long value) { info("COST " + name + " " + std::to_string(value)); }
inline void cost(const std::string& name, double value) {
    char buf[64];
    std::snprintf(buf, sizeof buf, "%.3f", value);
    info("COST " + name + " " + buf);
}
inline void watchdog() {
    for (;;) {
        std::this_thread::sleep_for(std::chrono::milliseconds(25));
        long long d = g_deadline_ms.load();
        if (d && now_ms() > d) {
            std::string what;
            { std::lock_guard<std::mutex> lk(g_what_mu); what = g_what; }
            char buf[64];
            std::snprintf(buf, sizeof buf, "%.0f seconds", g_limit_s.load());
            fail(what + " did not finish in time. It is probably stuck in a loop that never ends "
                 "(for example a value that one thread never sees change, or a queue that never reports room).",
                 std::string("finished within ") + buf, "still running, stopped by the test");
        }
    }
}
// Start a check. `what` says what is being done; limit_s is how long it may take.
inline void begin(const std::string& what, double limit_s = 10) {
    static std::once_flag once;
    std::call_once(once, [] { std::thread(watchdog).detach(); });
    { std::lock_guard<std::mutex> lk(g_what_mu); g_what = what; }
    g_limit_s = limit_s;
    g_deadline_ms = now_ms() + (long long)(limit_s * 1000);
    std::lock_guard<std::mutex> lk(g_out);
    std::printf("BEGIN\t%s\n", clean(what).c_str());
    std::fflush(stdout);
}
inline void end_check() { g_deadline_ms = 0; }
template <class A, class B> inline void expect_eq(const std::string& what, const A& expected, const B& actual) {
    if (!(expected == actual)) fail(what, S(expected), S(actual));
}
inline void expect(bool cond, const std::string& what, const std::string& expected, const std::string& actual) {
    if (!cond) fail(what, expected, actual);
}
// Wait for a condition; yield to other threads now and then so many spinning threads still make progress.
inline std::atomic<bool> g_always_yield{false};
struct Backoff {
    int n = 0;
    void operator()() {
        if (g_always_yield.load(std::memory_order_relaxed) || ++n > 2000) { std::this_thread::yield(); }
    }
    void reset() { n = 0; }
};
inline void start_gate(std::atomic<int>& gate, int total) {
    gate.fetch_add(1);
    Backoff b;
    while (gate.load() < total) b();
}
// Speed tests pin each thread to its own physical core, so that every run, yours and the yardstick's,
// is measured on the same pair of cores. Without this, Windows may put both threads on the two halves
// of one core (much faster round trips) in one run and on two cores in the next. Core 0 is skipped
// because the operating system handles most interrupts there. slot 0, 1, 2, ... picks the cores in turn.
inline std::vector<int> g_pin_cpus;
inline void pin_to(int slot) {
    static std::once_flag once;
    std::call_once(once, [] {
        ULONG len = 0;
        GetSystemCpuSetInformation(nullptr, 0, &len, GetCurrentProcess(), 0);
        std::vector<char> buf(len);
        auto* info = reinterpret_cast<SYSTEM_CPU_SET_INFORMATION*>(buf.data());
        std::map<int, std::pair<int, int>> by_core;  // core index -> (efficiency class, logical processor)
        if (len && GetSystemCpuSetInformation(info, len, &len, GetCurrentProcess(), 0)) {
            for (ULONG off = 0; off < len;) {
                auto* e = reinterpret_cast<SYSTEM_CPU_SET_INFORMATION*>(buf.data() + off);
                if (e->Type == CpuSetInformation && e->CpuSet.Group == 0 && e->CpuSet.LogicalProcessorIndex < 64) {
                    int core = e->CpuSet.CoreIndex, eff = e->CpuSet.EfficiencyClass, lp = e->CpuSet.LogicalProcessorIndex;
                    auto it = by_core.find(core);
                    if (it == by_core.end() || lp < it->second.second) by_core[core] = {eff, lp};
                }
                off += e->Size;
            }
        }
        int best = 0;
        for (auto& [core, v] : by_core) best = std::max(best, v.first);
        for (auto& [core, v] : by_core)
            if (v.first == best && v.second != 0) g_pin_cpus.push_back(v.second);
    });
    if (g_pin_cpus.size() < 2) return;  // too few cores to choose from: leave it to Windows
    SetThreadAffinityMask(GetCurrentThread(), DWORD_PTR(1) << g_pin_cpus[(std::size_t)slot % g_pin_cpus.size()]);
}
inline std::size_t peak_working_set() {
    PROCESS_MEMORY_COUNTERS pmc{};
    pmc.cb = sizeof pmc;
    if (K32GetProcessMemoryInfo(GetCurrentProcess(), &pmc, sizeof pmc)) return (std::size_t)pmc.PeakWorkingSetSize;
    return 0;
}
}  // namespace h
"""

# Counts what a program takes with `new`, which is also what std::vector, std::string and std::map use. Every form of
# operator new and delete is replaced, so nothing is missed and the numbers are the same on every machine.
COUNT_HEAP = r"""
#include <atomic>
#include <cstdint>
#include <cstdlib>
#include <new>
namespace heap {
inline std::atomic<long long> live{0}, peak{0}, calls{0};  // bytes held now, the most ever held, calls to new
struct Header { void* raw; std::size_t size; };            // kept just before the memory that is handed out
inline void* take(std::size_t n, std::size_t align) {
    if (align < 16) align = 16;
    void* raw = std::malloc(n + align + sizeof(Header));
    if (!raw) throw std::bad_alloc();
    const auto at = (reinterpret_cast<std::uintptr_t>(raw) + sizeof(Header) + align - 1) / align * align;
    reinterpret_cast<Header*>(at)[-1] = {raw, n};
    calls.fetch_add(1);
    const long long now = live.fetch_add((long long)n) + (long long)n;
    long long old = peak.load();
    while (now > old && !peak.compare_exchange_weak(old, now)) {}
    return reinterpret_cast<void*>(at);
}
inline void give(void* p) {
    if (!p) return;
    const Header h = static_cast<Header*>(p)[-1];
    live.fetch_sub((long long)h.size);
    std::free(h.raw);
}
}  // namespace heap
void* operator new(std::size_t n) { return heap::take(n, 16); }
void* operator new(std::size_t n, std::align_val_t a) { return heap::take(n, (std::size_t)a); }
void operator delete(void* p) noexcept { heap::give(p); }
void operator delete(void* p, std::size_t) noexcept { heap::give(p); }
void operator delete(void* p, std::align_val_t) noexcept { heap::give(p); }
void operator delete(void* p, std::size_t, std::align_val_t) noexcept { heap::give(p); }
"""

# Compiled next to the learner's main.cpp to count what the broker does. On Windows a call to send() goes through the
# pointer __imp_send, which normally comes from ws2_32.lib. This file defines that pointer (and those of recv, select and
# WSASend) itself, so the learner's own code is not changed. The file named by CRUX_HOLD holds one line, "name port port
# ...": the socket of a client on one of these ports looks full, except for an E frame. select() calls such a socket
# writable only every 5 milliseconds, so a broker does not spend its time on trying. The file is read again after every
# successful recv, and each new line ends one phase and starts the next. CRUX_REPORT gets the numbers at the end.
COUNT_NET = COUNT_HEAP + r"""
#ifndef NOMINMAX
#define NOMINMAX
#endif
#undef FD_SETSIZE
#define FD_SETSIZE 4096  // at least as large as the learner's
#include <winsock2.h>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <string>
namespace count {
struct Phase { char name[32]; long long start, peak, calls, sends; };
inline Phase phases[16];
inline int phase = 0;  // phases[phase] is the one that runs now
inline char line[1024];
inline int held[128];
inline int held_count = 0;
inline SOCKET refused[128];  // the sockets of those clients, from their first refused send on
inline int refused_count = 0;

inline void finish_phase() {
    phases[phase].peak = heap::peak.load();
    phases[phase].calls = heap::calls.load() - phases[phase].calls;
}
inline void look_for_phase() {
    static const char* path = std::getenv("CRUX_HOLD");
    std::FILE* file = path ? std::fopen(path, "rb") : nullptr;
    if (!file) return;
    char now[sizeof line];
    const std::size_t n = std::fread(now, 1, sizeof now - 1, file);
    std::fclose(file);
    now[n] = 0;
    if (n == 0 || now[n - 1] != '\n' || std::strcmp(now, line) == 0 || phase == 15) return;
    std::strcpy(line, now);
    finish_phase();
    Phase& next = phases[++phase];
    char* word = std::strtok(now, " \n");
    std::snprintf(next.name, sizeof next.name, "%s", word ? word : "?");
    held_count = refused_count = 0;
    while ((word = std::strtok(nullptr, " \n")) && held_count < 128) held[held_count++] = std::atoi(word);
    next.start = heap::live.load();
    next.calls = heap::calls.load();
    next.sends = 0;
    heap::peak = next.start;
    if (std::FILE* seen = std::fopen((std::string(path) + ".seen").c_str(), "wb")) {  // tells the test that it may go on
        std::fputs(next.name, seen);
        std::fclose(seen);
    }
}
inline bool is_held(SOCKET s) {
    if (held_count == 0) return false;
    sockaddr_in a{};
    int size = sizeof a;
    if (getpeername(s, (sockaddr*)&a, &size) != 0) return false;
    for (int i = 0; i < held_count; ++i) if (held[i] == ntohs(a.sin_port)) return true;
    return false;
}
inline int refuse(SOCKET s) {
    bool known = false;
    for (int i = 0; i < refused_count; ++i) known = known || refused[i] == s;
    if (!known && refused_count < 128) refused[refused_count++] = s;
    WSASetLastError(WSAEWOULDBLOCK);
    return SOCKET_ERROR;
}
template <class F> F real(const char* name) { return (F)(void*)GetProcAddress(GetModuleHandleA("ws2_32.dll"), name); }

inline int WSAAPI my_recv(SOCKET s, char* data, int n, int flags) {
    static auto call = real<int(WSAAPI*)(SOCKET, char*, int, int)>("recv");
    const int got = call(s, data, n, flags);
    if (got > 0) look_for_phase();
    return got;
}
inline int WSAAPI my_send(SOCKET s, const char* data, int n, int flags) {
    static auto call = real<int(WSAAPI*)(SOCKET, const char*, int, int)>("send");
    if (is_held(s) && !(n >= 5 && data[4] == 'E')) return refuse(s);
    const int sent = call(s, data, n, flags);
    if (sent > 0) ++phases[phase].sends;
    return sent;
}
inline int WSAAPI my_wsasend(SOCKET s, LPWSABUF parts, DWORD n, LPDWORD done, DWORD flags, LPWSAOVERLAPPED o,
                             LPWSAOVERLAPPED_COMPLETION_ROUTINE r) {
    static auto call = real<int(WSAAPI*)(SOCKET, LPWSABUF, DWORD, LPDWORD, DWORD, LPWSAOVERLAPPED,
                                         LPWSAOVERLAPPED_COMPLETION_ROUTINE)>("WSASend");
    if (is_held(s) && !(n >= 1 && parts[0].len >= 5 && parts[0].buf[4] == 'E')) return refuse(s);
    const int result = call(s, parts, n, done, flags, o, r);
    if (result == 0) ++phases[phase].sends;
    return result;
}
inline int WSAAPI my_select(int n, fd_set* readable, fd_set* writable, fd_set* failed, const timeval* timeout) {
    static auto call = real<int(WSAAPI*)(int, fd_set*, fd_set*, fd_set*, const timeval*)>("select");
    using Clock = std::chrono::steady_clock;
    static Clock::time_point last;
    if (refused_count == 0 || !writable) return call(n, readable, writable, failed, timeout);
    if (Clock::now() - last >= std::chrono::milliseconds(5)) {
        last = Clock::now();
        return call(n, readable, writable, failed, timeout);
    }
    for (int i = 0; i < refused_count; ++i) FD_CLR(refused[i], writable);
    timeval brief{0, 5000};
    if (timeout && timeout->tv_sec == 0 && timeout->tv_usec < brief.tv_usec) brief = *timeout;
    return call(n, readable, writable, failed, &brief);
}
struct Report {
    ~Report() {
        const char* path = std::getenv("CRUX_REPORT");
        std::FILE* file = path ? std::fopen(path, "wb") : nullptr;
        if (!file) return;
        finish_phase();
        for (int i = 1; i <= phase; ++i)
            std::fprintf(file, "%s %lld %lld %lld\n", phases[i].name, phases[i].peak - phases[i].start, phases[i].calls, phases[i].sends);
        std::fclose(file);
    }
} report;
}  // namespace count
extern "C" {
void* crux_imp_recv __asm__("__imp_recv") = (void*)count::my_recv;
void* crux_imp_send __asm__("__imp_send") = (void*)count::my_send;
void* crux_imp_select __asm__("__imp_select") = (void*)count::my_select;
void* crux_imp_wsasend __asm__("__imp_WSASend") = (void*)count::my_wsasend;
}
"""

MAIN_TAIL = r"""
int main(int argc, char** argv) {
    std::uint64_t seed = argc > 1 ? std::strtoull(argv[1], nullptr, 10) : 1;
    body(seed);
    h::end_check();
    { std::lock_guard<std::mutex> lk(h::g_out); std::printf("DONE\n"); std::fflush(stdout); }
    return 0;
}
"""


class HarnessResult:
    def __init__(self, infos):
        self.infos = infos


def run_harness(ctx, body, shown, uses, timeout=30, extra_sources=None, extra_includes=()):
    """Compile PRELUDE + body (which defines `static void body(std::uint64_t seed)`) with the learner's bus.hpp
    and run it. Any problem is a Fail. Returns the INFO lines the harness printed."""
    folder = ctx.tmp / "harness"
    folder.mkdir(exist_ok=True)
    source = folder / "harness.cpp"
    source.write_text(PRELUDE + body + MAIN_TAIL, encoding="utf-8")
    exe = folder / "harness.exe"
    try:
        compile_cpp(ctx, source, exe, f"A small test program that does #include \"bus.hpp\" and uses {uses}",
                    extra_includes=extra_includes)
    except Fail as fail:
        hint = "" if "No such file" not in str(fail.actual) else " Is your code in a file called bus.hpp?"
        raise Fail(fail.message + hint, fail.expected, fail.actual) from None
    return run_exe(ctx, exe, [ctx.rng.getrandbits(32)], timeout, shown)


def costs(infos):
    """The numbers a harness reported with h::cost(name, value), as {name: value}."""
    found = {}
    for line in infos:
        if line.startswith("COST "):
            name, value = line[5:].rsplit(" ", 1)
            found[name] = float(value) if "." in value else int(value)
    return found


def run_exe(ctx, exe, args, timeout, shown):
    process = subprocess.Popen([str(exe)] + [str(a) for a in args], cwd=str(Path(exe).parent),
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out_lines = []
    err = bytearray()

    def read_out():
        for line in process.stdout:
            out_lines.append(line.decode("utf-8", "replace").rstrip("\r\n"))

    def read_err():
        for line in process.stderr:
            err.extend(line)

    readers = [threading.Thread(target=read_out, daemon=True), threading.Thread(target=read_err, daemon=True)]
    for r in readers:
        r.start()
    timed_out = False
    try:
        process.wait(timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        process.kill()
        process.wait()
    for r in readers:
        r.join(2)
    infos, last_begin, done = [], None, False
    for line in out_lines:
        parts = line.split("\t")
        if parts[0] == "FAIL":
            parts += [""] * (4 - len(parts))
            raise Fail(parts[1], parts[2] or None, parts[3] or None)
        if parts[0] == "BEGIN":
            last_begin = parts[1]
        elif parts[0] == "INFO":
            infos.append(parts[1])
            print("INFO", parts[1], file=sys.stderr)
        elif parts[0] == "DONE":
            done = True
    if done:
        return infos
    stderr_tail = bytes(err).decode("utf-8", "replace").strip()[-800:] or None
    if timed_out:
        raise Fail(f"The test program took more than {timeout} seconds and was stopped"
                   + (f" while it was doing this: {last_begin}." if last_begin else "."), "a finished run",
                   stderr_tail)
    code = process.returncode
    shown_code = f"{code & 0xFFFFFFFF:#x}" if code < 0 or code > 255 else str(code)
    raise Fail(f"The test program crashed (exit code {shown_code})"
               + (f" while it was doing this: {last_begin}." if last_begin else "."),
               "a finished run", stderr_tail or "(no error text; a crash like this is usually a bad index or a "
                                                "pointer that is not valid)")


def check_compile_fails(ctx, source_text, lines, shown):
    """Compile source_text with -fsyntax-only; it must fail, and the errors must point at each of `lines`
    (1-based lines of the test file). Returns the compiler output."""
    folder = ctx.tmp / "harness"
    folder.mkdir(exist_ok=True)
    source = folder / "neg.cpp"
    source.write_text(source_text, encoding="utf-8")
    gpp = find_gpp()
    command = [gpp, "-std=c++20", "-O2", "-pthread", "-Wall", "-I", str(ctx.solution_dir), str(source),
               "-fsyntax-only"]
    env = {**os.environ, "PATH": str(Path(gpp).parent) + os.pathsep + os.environ.get("PATH", "")}
    done = subprocess.run(command, cwd=str(folder), env=env, capture_output=True, stdin=subprocess.DEVNULL,
                          timeout=COMPILE_TIMEOUT)
    out = (done.stdout + done.stderr).decode("utf-8", "replace").replace("\r", "")
    missing = [n for n in lines if f"neg.cpp:{n}:" not in out]
    if done.returncode == 0 or missing:
        raise Fail(shown, "a compile error (a static_assert) for every one of those sizes",
                   "it compiled without errors" if done.returncode == 0 else
                   "the compiler did not complain about the sizes on lines " + ", ".join(map(str, missing)))
    return out


# ======================================================================== compile main.cpp (stages 9 to 12)

def compile_main(ctx):
    """Compile <solution>/main.cpp to <solution>/.build/bus.exe. Returns the path."""
    main = ctx.solution_dir / "main.cpp"
    if not main.exists():
        raise Fail("There is no main.cpp in your solution folder. Stages 9 to 12 compile main.cpp.")
    build = ctx.solution_dir / ".build"
    build.mkdir(exist_ok=True)
    exe = build / "bus.exe"
    if exe.exists():
        try:
            exe.unlink()
        except OSError as error:
            raise Fail(f"Could not replace {exe.name}: is the old broker still running? ({error})") from None
    compile_cpp(ctx, main, exe, "Your main.cpp")
    if not exe.exists():
        raise Fail("The compiler finished but .build/bus.exe was not made.")
    return exe


def compile_counted(ctx):
    """Compile <solution>/main.cpp once more, together with COUNT_NET, into the test's own folder."""
    counter = ctx.write("count_net.cpp", COUNT_NET.encode("ascii"))
    exe = ctx.tmp / "counted.exe"
    compile_cpp(ctx, ctx.solution_dir / "main.cpp", exe, "Your main.cpp, together with the code that counts its calls,",
                also=[counter])
    return exe


def start_bus(ctx, exe, *args, shown=None, env=None):
    """Start bus.exe by absolute path (a relative run command is not found by Windows when cwd is changed)."""
    args = [str(a) for a in args]
    shown = shown or " ".join(["bus.exe"] + args)
    session = Session([str(exe)] + args, str(ctx.solution_dir), shown, env)
    ctx.sessions.append(session)
    return session


# ======================================================================== frames and clients

MAX_BODY = 1 + 64 + 1 + 65536
TOPIC_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.-"


def frame(kind, body=b""):
    if isinstance(kind, str):
        kind = kind.encode("ascii")
    if isinstance(body, str):
        body = body.encode("utf-8")
    return struct.pack("<I", 1 + len(body)) + kind + body


def publish_frame(topic, payload=b""):
    if isinstance(topic, str):
        topic = topic.encode("utf-8")
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    return frame(b"P", topic + b"\0" + payload)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def rand_topic(rng, lo=1, hi=12):
    return "".join(rng.choice(TOPIC_CHARS) for _ in range(rng.randint(lo, hi)))


def split_points(rng, n, many=False):
    """Random cut positions inside a stream of n bytes."""
    if n <= 1:
        return []
    count = rng.randint(1, 8) if not many else rng.randint(max(2, n // 40), max(3, n // 8))
    return sorted(set(rng.randint(1, n - 1) for _ in range(count)))


class Conn:
    """One client of the broker, with a thread that collects what the broker sends."""

    def __init__(self, port, name="client", read=True, rcvbuf=None):
        self.name = name
        self.port = port
        self.sock = socket.socket()
        if rcvbuf:
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, rcvbuf)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.sock.settimeout(10)
        self.sock.connect(("127.0.0.1", port))
        self.buf = bytearray()
        self.off = 0
        self.frames = []          # (kind, body) in order of arrival
        self.cond = threading.Condition()
        self.closed = threading.Event()
        self.close_reason = None
        self.bytes_in = 0
        self.thread = None
        self.on_frame = None      # optional callback(kind, body), called in the reader thread
        if read:
            self.start_reader()

    def start_reader(self):
        if self.thread is None:
            # Not in the reader thread: while the mode of a socket changes, a send in another thread can fail and lose its data.
            self.sock.settimeout(None)
            self.thread = threading.Thread(target=self._reader, daemon=True)
            self.thread.start()

    def _reader(self):
        while True:
            try:
                data = self.sock.recv(1 << 20)
            except OSError as error:
                self.close_reason = f"connection error: {error}"
                break
            if not data:
                self.close_reason = "closed by the broker"
                break
            self.bytes_in += len(data)
            self.buf += data
            new = []
            while len(self.buf) - self.off >= 4:
                (length,) = struct.unpack_from("<I", self.buf, self.off)
                if len(self.buf) - self.off < 4 + length:
                    break
                if length < 1:
                    break
                start = self.off + 4
                new.append((bytes(self.buf[start:start + 1]).decode("latin-1"), bytes(self.buf[start + 1:start + length])))
                self.off += 4 + length
            if self.off > (1 << 20) or self.off == len(self.buf):
                del self.buf[:self.off]
                self.off = 0
            if new:
                if self.on_frame:
                    for kind, body in new:
                        self.on_frame(kind, body)
                with self.cond:
                    self.frames.extend(new)
                    self.cond.notify_all()
        with self.cond:
            self.closed.set()
            self.cond.notify_all()

    # ---- sending
    def send(self, data):
        try:
            self.sock.sendall(data)
            return True
        except OSError:
            return False

    def send_split(self, data, rng, pause=0.0005, many=False):
        """Send data cut at random byte positions, each piece a separate send."""
        cuts = [0] + split_points(rng, len(data), many) + [len(data)]
        for a, b in zip(cuts, cuts[1:]):
            if not self.send(data[a:b]):
                return False
            if pause and rng.random() < 0.5:
                time.sleep(pause)
        return True

    def subscribe(self, topic):
        return self.send(frame(b"S", topic))

    def publish(self, topic, payload=b""):
        return self.send(publish_frame(topic, payload))

    # ---- receiving
    def wait_for(self, predicate, timeout):
        """Wait until predicate(frames) is true; returns True/False."""
        end = time.monotonic() + timeout
        with self.cond:
            while not predicate(self.frames):
                left = end - time.monotonic()
                if left <= 0:
                    return False
                self.cond.wait(min(left, 0.05))
            return True

    def wait_closed(self, timeout):
        return self.closed.wait(timeout)

    def kinds(self):
        with self.cond:
            return [k for k, _ in self.frames]

    def messages(self, skip_prefix="sync."):
        """(topic, payload) of every M frame, leaving out sync probes."""
        out = []
        with self.cond:
            frames = list(self.frames)
        for kind, body in frames:
            if kind == "M":
                topic, _, payload = body.partition(b"\0")
                if skip_prefix and topic.startswith(skip_prefix.encode()):
                    continue
                out.append((topic.decode("latin-1"), payload))
        return out

    def sync(self, timeout=10):
        """Subscribe to a private probe topic and publish to it: when the echo comes back, everything this
        client sent earlier has been handled by the broker. (Needs routing, stage 10.)"""
        topic = f"sync.{self.name}.{self.port}"
        marker = f"{topic}.{time.monotonic_ns()}".encode()
        self.send(frame(b"S", topic) + publish_frame(topic, marker))
        if not self.wait_for(lambda fr: any(k == "M" and b.endswith(b"\0" + marker) for k, b in fr), timeout):
            raise Fail(f"{self.name} subscribed to a probe topic and published to it, but never got its own message back.",
                       "the probe message", "nothing within %d seconds" % timeout)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class Broker:
    """A running `bus.exe serve PORT`."""

    def __init__(self, ctx, exe, ready_timeout=10, env=None):
        self.ctx = ctx
        self.exe = exe
        self.port = free_port()
        self.session = start_bus(ctx, exe, "serve", self.port, shown=None, env=env)
        self.clients = []
        first = self.session.receive(ready_timeout)
        if first is None:
            raise Fail("`bus.exe serve PORT` ended before it printed READY.", "READY", self.session.errors())
        if first.strip() != "READY":
            raise Fail("The first line `bus.exe serve PORT` printed was not READY.", "READY", clip(first))

    def connect(self, name=None, read=True, **kw):
        try:
            conn = Conn(self.port, name or f"client{len(self.clients)}", read, **kw)
        except OSError as error:
            raise Fail(f"Could not connect to the broker on port {self.port} (it printed READY): {error}") from None
        self.clients.append(conn)
        return conn

    def alive(self):
        return self.session.process.poll() is None

    def require_alive(self, when):
        if not self.alive():
            raise Fail(f"The broker stopped {when} (exit code {self.session.process.returncode}).",
                       "the broker keeps running", self.session.errors())

    def stop_with_x(self, conn, limit=2.0):
        """Send X, check that the broker exits with code 0 within `limit` seconds."""
        started = time.monotonic()
        conn.send(frame(b"X"))
        return self.wait_exit(started, limit, "after a client sent an X frame")

    def wait_exit(self, started, limit, when):
        p = self.session.process
        while time.monotonic() - started <= limit + 0.05:
            if p.poll() is not None:
                break
            time.sleep(0.005)
        took = time.monotonic() - started
        if p.poll() is None:
            raise Fail(f"The broker was still running {limit:.0f} seconds {when}.", f"exit within {limit:.0f} seconds",
                       "still running")
        if p.returncode != 0:
            raise Fail(f"The broker exited with code {p.returncode} {when}.", "exit code 0", self.session.errors())
        return took

    def kill(self):
        for conn in self.clients:
            conn.close()
        try:
            self.session.kill()
        except Exception:
            pass


class CountedBroker(Broker):
    """A broker built with compile_counted(). Clients can be put on hold: to the broker their sockets look full."""

    def __init__(self, ctx, exe, name):
        self.hold_file, self.report_file = ctx.tmp / f"{name}.hold", ctx.tmp / f"{name}.report"
        self.hold_file.write_bytes(b"")
        super().__init__(ctx, exe, env={"CRUX_HOLD": str(self.hold_file), "CRUX_REPORT": str(self.report_file)})
        self.control = self.connect("control")
        self.control.sync()

    def subscriber(self, name, topic):
        """A client that is subscribed for certain when this returns."""
        client = self.connect(name)
        client.subscribe(topic)
        client.sync()
        return client

    def phase(self, name, held=()):
        """Start a new phase of counting, with these clients on hold."""
        ports = [str(client.sock.getsockname()[1]) for client in held]
        self.hold_file.write_bytes((" ".join([name] + ports) + "\n").encode("ascii"))
        seen = self.hold_file.with_name(self.hold_file.name + ".seen")
        for _ in range(100):  # Windows can keep a new file from being opened for a moment
            self.control.sync()
            if seen.exists() and seen.read_bytes() == name.encode("ascii"):
                return
            time.sleep(0.05)
        raise RuntimeError(f"the counting code never saw the phase {name}")

    def finish(self):
        """Stop the broker and return {phase: {"held": most heap bytes above the start, "news": , "sends": }}."""
        self.stop_with_x(self.control)
        found = {}
        for line in self.report_file.read_text("ascii").splitlines():
            name, held, news, sends = line.split()
            found[name] = {"held": int(held), "news": int(news), "sends": int(sends)}
        return found


# ======================================================================== reading the learner's source

def _strip_comments(text):
    import re
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    return re.sub(r"//[^\n]*", " ", text)


def check_no_mutex(ctx, class_name):
    """The contract says `class_name` uses no mutex. Look through the learner's headers for the body of that
    class and fail if it names a lock."""
    import re
    token = re.compile(r"\b(?:std::)?(?:mutex|recursive_mutex|timed_mutex|shared_mutex|lock_guard|unique_lock|"
                       r"scoped_lock|shared_lock)\b|pthread_mutex|CRITICAL_SECTION|SRWLOCK|EnterCriticalSection|AcquireSRWLock")
    for path in sorted(ctx.solution_dir.rglob("*")):
        if path.suffix not in (".hpp", ".h", ".hh", ".hxx", ".ipp") or ".build" in path.parts:
            continue
        text = _strip_comments(path.read_text("utf-8", "replace"))
        for match in re.finditer(r"\b(?:class|struct)\s+" + re.escape(class_name) + r"\b[^;{]*\{", text):
            depth, i = 1, match.end()
            while i < len(text) and depth:
                depth += (text[i] == "{") - (text[i] == "}")
                i += 1
            found = token.search(text[match.end():i])
            if found:
                raise Fail(f"{class_name} in {path.name} uses a lock (`{found.group(0)}`). The rules for this stage say "
                           f"{class_name} must not use a mutex: producers have to agree with atomic operations.",
                           f"no mutex inside {class_name}", f"`{found.group(0)}` inside {class_name}")


def expect_error_close(conn, what, timeout=4.0):
    """After a bad frame: the broker sends an E frame and then closes this connection (it may wait up to 1 s)."""
    conn.wait_closed(timeout)
    kinds = conn.kinds()
    shown = "kinds of frames received: " + (", ".join(kinds) if kinds else "none")
    if not conn.closed.is_set():
        raise Fail(f"{what}: the broker did not close the connection within {timeout:.0f} seconds.",
                   "an E frame, then the connection closed", shown + "; connection still open")
    if "E" not in kinds:
        raise Fail(f"{what}: the broker closed the connection without sending an E frame first.",
                   "an E frame, then the connection closed", shown + f"; {conn.close_reason}")


def expect_quiet(conn, what, wait=0.4):
    """The connection must still be open and must not have been sent an E frame."""
    conn.wait_closed(wait)
    if conn.closed.is_set() or "E" in conn.kinds():
        err = [b for k, b in conn.frames if k == "E"]
        raise Fail(f"{what}: the broker treated a valid frame as an error.", "the connection stays open, no E frame",
                   ("E frame: " + clip(err[0].decode("latin-1")) if err else "") + f" {conn.close_reason or ''}".strip())


# ======================================================================== round trips: your broker against nats-server

def nats_server_exe():
    """Path to nats-server.exe, unpacked from the pinned release zip."""
    import zipfile
    zip_path = vendor("nats-server.zip")
    exe = vendor_dir() / "nats-server-v2.15.3" / "nats-server.exe"
    if not exe.exists():
        with zipfile.ZipFile(zip_path) as z:
            member = "nats-server-v2.15.3-windows-amd64/nats-server.exe"
            exe.parent.mkdir(parents=True, exist_ok=True)
            tmp = exe.with_suffix(".part")
            tmp.write_bytes(z.read(member))
            os.replace(tmp, exe)
    return exe


class NatsServer:
    """A real nats-server on 127.0.0.1, started for one test and stopped after it."""

    def __init__(self, ctx):
        self.port = free_port()
        self.process = subprocess.Popen([str(nats_server_exe()), "-a", "127.0.0.1", "-p", str(self.port)],
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.monotonic() + 10
        while time.monotonic() < end:
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=0.5).close()
                return
            except OSError:
                if self.process.poll() is not None:
                    break
                time.sleep(0.05)
        self.stop()
        raise RuntimeError("nats-server did not start (it is the yardstick for this test). "
                           "This is a problem with the machine or the course, not with your code.")

    def stop(self):
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait()


def _recv_exact(sock, n):
    data = bytearray()
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise ConnectionError("connection closed")
        data += chunk
    return bytes(data)


class _NatsClient:
    """The smallest NATS client that works: CONNECT, SUB, PUB, and MSG back (the NATS text protocol)."""

    def __init__(self, port, subject):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=10)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.buf = b""
        self._line()  # INFO {...}
        self.subject = subject
        self.sock.sendall(b'CONNECT {"verbose":false,"pedantic":false,"echo":true}\r\n'
                          + f"SUB {subject} 1\r\nPING\r\n".encode())
        while self._line() != b"PONG":
            pass

    def _line(self):
        while b"\r\n" not in self.buf:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("nats-server closed the connection")
            self.buf += chunk
        line, self.buf = self.buf.split(b"\r\n", 1)
        return line

    def round_trip(self, payload):
        self.sock.sendall(f"PUB {self.subject} {len(payload)}\r\n".encode() + payload + b"\r\n")
        while True:
            line = self._line()
            if line.startswith(b"MSG "):
                n = int(line.split()[-1])
                while len(self.buf) < n + 2:
                    self.buf += self.sock.recv(65536)
                body, self.buf = self.buf[:n], self.buf[n + 2:]
                return body
            if line == b"PING":
                self.sock.sendall(b"PONG\r\n")

    def close(self):
        self.sock.close()


class _BusClient:
    """The same client for your broker: S once, then P and wait for the M that comes back."""

    def __init__(self, port, subject):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=10)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.subject = subject.encode()
        self.sock.sendall(frame("S", self.subject))
        self.round_trip(b"warm")  # also proves the subscription is in place

    def round_trip(self, payload):
        self.sock.sendall(publish_frame(self.subject.decode(), payload))
        while True:
            (length,) = struct.unpack("<I", _recv_exact(self.sock, 4))
            body = _recv_exact(self.sock, length)
            if body[:1] == b"M":
                return body[1:].split(b"\0", 1)[1]
            if body[:1] == b"E":
                raise Fail("During the round trip test your broker answered with E.", "M frames only",
                           body[1:].decode("utf-8", "replace"))

    def close(self):
        self.sock.close()


def round_trips(client, count, size=64):
    """Median and 99th percentile in microseconds of `count` publish-and-receive-back trips."""
    payload = b"x" * size
    times = []
    for i in range(count):
        p = payload[:-8] + f"{i:08d}".encode()
        t0 = time.perf_counter_ns()
        got = client.round_trip(p)
        times.append(time.perf_counter_ns() - t0)
        if got != p:
            raise Fail(f"Round trip number {i}: the message that came back is not the one sent.", clip(p), clip(got))
    times.sort()
    return times[len(times) // 2] / 1000, times[int(len(times) * 0.99)] / 1000
