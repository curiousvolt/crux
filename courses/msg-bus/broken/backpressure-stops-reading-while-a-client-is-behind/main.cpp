// Base solution written by the test author from the contract only.
#define FD_SETSIZE 256
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>

#include <algorithm>
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <memory>
#include <set>
#include <string>
#include <thread>
#include <vector>

#include "bus.hpp"

namespace {

constexpr std::size_t kMaxFrame = 1 + 64 + 1 + 65536;
constexpr std::size_t kOutboxLimit = 1 << 20;
constexpr std::size_t kMaxClients = 200;
bool g_backlog = false;

struct Client {
    SOCKET s = INVALID_SOCKET;
    std::string in;
    std::size_t in_off = 0;
    std::string out;
    std::size_t out_off = 0;
    std::set<std::string> topics;
    bool dead = false;
    std::size_t pending() const { return out.size() - out_off; }
};

std::atomic<bool> g_stdin_closed{false};
std::atomic<bool> g_shutdown{false};
std::map<int, std::unique_ptr<Client>> g_clients;
std::map<std::string, std::set<int>> g_subs;  // topic -> client ids
int g_next_id = 1;

std::string frame(char kind, const std::string& body) {
    std::string f(4, '\0');
    std::uint32_t l = static_cast<std::uint32_t>(1 + body.size());
    std::memcpy(&f[0], &l, 4);
    f.push_back(kind);
    f += body;
    return f;
}

void enqueue(Client& c, const std::string& bytes) {
    if (c.out_off > 0 && c.out_off >= c.out.size() / 2) {
        c.out.erase(0, c.out_off);
        c.out_off = 0;
    }
    c.out += bytes;
}

// Send what the socket takes without blocking. Returns false if the connection is broken.
bool flush(Client& c) {
    while (c.pending() > 0) {
        int n = send(c.s, c.out.data() + c.out_off, static_cast<int>(std::min<std::size_t>(c.pending(), 1 << 20)), 0);
        if (n > 0) {
            c.out_off += static_cast<std::size_t>(n);
        } else if (n == SOCKET_ERROR && WSAGetLastError() == WSAEWOULDBLOCK) {
            return true;
        } else {
            return false;
        }
    }
    c.out.clear();
    c.out_off = 0;
    return true;
}

void drop(Client& c, const char* error_text) {
    if (c.dead) return;
    if (error_text) {
        enqueue(c, frame('E', error_text));
        flush(c);
    }
    c.dead = true;
}

bool valid_topic(const std::string& t) {
    if (t.empty() || t.size() > 64) return false;
    for (unsigned char ch : t) {
        bool ok = (ch >= 'A' && ch <= 'Z') || (ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9') || ch == '_' ||
                  ch == '.' || ch == '-';
        if (!ok) return false;
    }
    return true;
}

void handle_frame(int id, Client& c, char kind, const std::string& body) {
    switch (kind) {
    case 'S':
        if (!valid_topic(body)) return drop(c, "invalid topic");
        c.topics.insert(body);
        g_subs[body].insert(id);
        break;
    case 'U':
        if (!valid_topic(body)) return drop(c, "invalid topic");
        c.topics.erase(body);
        g_subs[body].erase(id);
        break;
    case 'P': {
        std::size_t z = body.find('\0');
        if (z == std::string::npos) return drop(c, "bad publish");
        std::string topic = body.substr(0, z);
        if (!valid_topic(topic)) return drop(c, "invalid topic");
        if (body.size() - z - 1 > 65536) return drop(c, "payload too large");
        auto it = g_subs.find(topic);
        if (it == g_subs.end() || it->second.empty()) break;
        std::string m = frame('M', body);
        for (int sid : it->second) {
            auto cit = g_clients.find(sid);
            if (cit == g_clients.end() || cit->second->dead) continue;
            enqueue(*cit->second, m);
        }
        break;
    }
    case 'X':
        if (!body.empty()) return drop(c, "X has no body");
        g_shutdown = true;
        break;
    default:
        return drop(c, "unknown kind");
    }
}

void parse(int id, Client& c) {
    while (!c.dead && c.in.size() - c.in_off >= 4) {
        std::uint32_t l;
        std::memcpy(&l, c.in.data() + c.in_off, 4);
        if (l < 1 || l > kMaxFrame) return drop(c, "bad length");
        if (c.in.size() - c.in_off < 4 + static_cast<std::size_t>(l)) break;
        char kind = c.in[c.in_off + 4];
        std::string body = c.in.substr(c.in_off + 5, l - 1);
        c.in_off += 4 + l;
        handle_frame(id, c, kind, body);
    }
    if (c.in_off > 0 && c.in_off == c.in.size()) {
        c.in.clear();
        c.in_off = 0;
    } else if (c.in_off > (1 << 16)) {
        c.in.erase(0, c.in_off);
        c.in_off = 0;
    }
}

void reap() {
    for (auto it = g_clients.begin(); it != g_clients.end();) {
        Client& c = *it->second;
        if (c.dead) {
            for (auto& t : c.topics) g_subs[t].erase(it->first);
            closesocket(c.s);
            it = g_clients.erase(it);
        } else {
            ++it;
        }
    }
}

int serve(int port) {
    WSADATA wsa;
    WSAStartup(MAKEWORD(2, 2), &wsa);
    SOCKET ls = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_port = htons(static_cast<u_short>(port));
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (bind(ls, reinterpret_cast<sockaddr*>(&addr), sizeof addr) != 0 || listen(ls, 128) != 0) {
        std::fprintf(stderr, "cannot listen on port %d\n", port);
        return 1;
    }
    u_long nb = 1;
    ioctlsocket(ls, FIONBIO, &nb);

    std::thread([] {
        HANDLE h = GetStdHandle(STD_INPUT_HANDLE);
        char buf[256];
        DWORD n;
        while (ReadFile(h, buf, sizeof buf, &n, nullptr) && n > 0) {
        }
        g_stdin_closed = true;
    }).detach();

    std::printf("READY\n");
    std::fflush(stdout);

    std::vector<char> rbuf(1 << 16);
    while (!g_shutdown && !g_stdin_closed) {
        fd_set rs, ws;
        FD_ZERO(&rs);
        FD_ZERO(&ws);
        FD_SET(ls, &rs);
        for (auto& [id, c] : g_clients) {
            FD_SET(c->s, &rs);
            if (c->pending() > 0) FD_SET(c->s, &ws);
        }
        timeval tv{0, 20000};
        int n = select(0, &rs, &ws, nullptr, &tv);
        if (n < 0) {
            Sleep(1);
            continue;
        }
        if (FD_ISSET(ls, &rs)) {
            for (;;) {
                SOCKET cs = accept(ls, nullptr, nullptr);
                if (cs == INVALID_SOCKET) break;
                if (g_clients.size() >= kMaxClients) {
                    closesocket(cs);
                    continue;
                }
                u_long one = 1;
                ioctlsocket(cs, FIONBIO, &one);
                int nodelay = 1;
                setsockopt(cs, IPPROTO_TCP, TCP_NODELAY, reinterpret_cast<const char*>(&nodelay), sizeof nodelay);
                auto c = std::make_unique<Client>();
                c->s = cs;
                g_clients[g_next_id++] = std::move(c);
            }
        }
        for (auto& [id, cp] : g_clients) {
            Client& c = *cp;
            if (c.dead || !FD_ISSET(c.s, &rs)) continue;
            if (g_backlog) continue;
            int got = recv(c.s, rbuf.data(), static_cast<int>(rbuf.size()), 0);
            if (got > 0) {
                c.in.append(rbuf.data(), static_cast<std::size_t>(got));
                parse(id, c);
            } else if (got == 0 || WSAGetLastError() != WSAEWOULDBLOCK) {
                c.dead = true;
            }
        }
        for (auto& [id, cp] : g_clients) {
            Client& c = *cp;
            if (c.dead || c.pending() == 0) continue;
            if (!flush(c)) {
                c.dead = true;
            }
        }
        g_backlog = false;
        for (auto& [id2, cp2] : g_clients) if (cp2->pending() > 65536) g_backlog = true;
        reap();
    }
    for (auto& [id, c] : g_clients) closesocket(c->s);
    closesocket(ls);
    WSACleanup();
    return 0;
}

// ---------------------------------------------------------------- bench
double now_sec() { return static_cast<double>(bus::now_ns()) / 1e9; }

std::uint64_t bench_spsc() {
    static bus::Ring<std::uint64_t, 1024> q;
    const std::uint64_t total = 10'000'000;
    double t0 = now_sec();
    std::thread prod([&] {
        for (std::uint64_t i = 0; i < total; ++i)
            while (!q.try_push(i)) {
            }
    });
    for (std::uint64_t got = 0; got < total;) {
        if (q.try_pop()) ++got;
    }
    prod.join();
    return static_cast<std::uint64_t>(static_cast<double>(total) / (now_sec() - t0));
}

std::uint64_t bench_mpsc() {
    static bus::MpscQueue<std::uint64_t, 1024> q;
    const std::uint64_t per = 1'000'000;
    const int producers = 4;
    double t0 = now_sec();
    std::vector<std::thread> ts;
    for (int p = 0; p < producers; ++p)
        ts.emplace_back([&, p] {
            for (std::uint64_t i = 0; i < per; ++i)
                while (!q.try_push(i + p)) {
                }
        });
    for (std::uint64_t got = 0; got < per * producers;) {
        if (q.try_pop()) ++got;
    }
    for (auto& t : ts) t.join();
    return static_cast<std::uint64_t>(static_cast<double>(per * producers) / (now_sec() - t0));
}

void bench_pingpong(bus::Histogram& h) {
    static bus::Ring<std::uint64_t, 64> ping, pong;
    const int rounds = 200000;
    std::atomic<bool> stop{false};
    std::thread echo([&] {
        while (!stop.load(std::memory_order_relaxed)) {
            if (auto v = ping.try_pop()) {
                while (!pong.try_push(*v)) {
                }
            }
        }
    });
    for (int i = 0; i < rounds + 1000; ++i) {
        std::uint64_t t0 = bus::now_ns();
        while (!ping.try_push(static_cast<std::uint64_t>(i))) {
        }
        while (!pong.try_pop()) {
        }
        std::uint64_t dt = bus::now_ns() - t0;
        if (i >= 1000) h.record(dt);
    }
    stop = true;
    echo.join();
}

int bench() {
    std::uint64_t spsc = bench_spsc();
    std::uint64_t mpsc = bench_mpsc();
    bus::Histogram h;
    bench_pingpong(h);
    std::printf("spsc_msgs_per_sec %llu\n", static_cast<unsigned long long>(spsc));
    std::printf("mpsc_msgs_per_sec %llu\n", static_cast<unsigned long long>(mpsc));
    std::printf("pingpong_p50_ns %llu\n", static_cast<unsigned long long>(h.percentile(50)));
    std::printf("pingpong_p99_ns %llu\n", static_cast<unsigned long long>(h.percentile(99)));
    std::printf("pingpong_max_ns %llu\n", static_cast<unsigned long long>(h.max()));
    std::fflush(stdout);
    return 0;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc >= 3 && std::strcmp(argv[1], "serve") == 0) return serve(std::atoi(argv[2]));
    if (argc >= 2 && std::strcmp(argv[1], "bench") == 0) return bench();
    std::fprintf(stderr, "usage: bus serve PORT | bus bench\n");
    return 2;
}
