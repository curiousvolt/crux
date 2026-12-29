// The TCP broker: one thread, non-blocking sockets, select().
//
// Large messages are stored once, and the outboxes hold pointers to them. Small ones, where a pointer and its
// bookkeeping cost about as much as the message, are copied into a block of each client.
// All outboxes share one budget. When it is used up, the client that is furthest behind is cut off.
//
// Include this before anything that might include <winsock2.h>: FD_SETSIZE
// must be set first, or select() can only watch 64 sockets.
#pragma once
#ifndef FD_SETSIZE
#define FD_SETSIZE 512
#endif
#include <winsock2.h>
#include <ws2tcpip.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <deque>
#include <memory>
#include <stdexcept>
#include <string>
#include <string_view>
#include <thread>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

#include "bus.hpp"

static_assert(FD_SETSIZE >= 128, "winsock2.h was included before FD_SETSIZE was raised");

namespace bus::broker {

using Clock = std::chrono::steady_clock;

constexpr std::size_t kMaxBody = 1 + kMaxTopicLength + 1 + kMaxPayload;  // kind, topic, 0, payload
constexpr std::size_t kOutboxBudget = 12 << 20;  // bytes of waiting frames, for all clients together
constexpr std::size_t kSendBlock = 1 << 16;      // a client's own copies lie in blocks of up to this size
constexpr std::size_t kSmall = 256;              // frames up to this size are copied for each client
constexpr std::size_t kMaxClients = FD_SETSIZE - 2;  // minus the listening socket and one spare
constexpr auto kLingerLimit = std::chrono::seconds(1);
constexpr timeval kPollInterval{0, 100'000};  // how often select() returns to check for a stop

// Set when standard input ends; read by the broker loop.
inline std::atomic<bool> stdin_ended{false};

inline void watch_stdin() {
    std::thread([] {
        char buf[256];
        while (std::fread(buf, 1, sizeof buf, stdin) > 0) {}
        stdin_ended = true;
    }).detach();  // blocked in a read it cannot cancel; the process exit ends it
}

inline std::uint32_t read_le32(const char* p) {
    const auto* u = reinterpret_cast<const unsigned char*>(p);
    return u[0] | (u[1] << 8) | (u[2] << 16) | (std::uint32_t{u[3]} << 24);
}

inline std::string make_frame(char kind, std::string_view body) {
    std::string frame;
    frame.reserve(5 + body.size());
    const auto length = static_cast<std::uint32_t>(1 + body.size());
    for (int shift = 0; shift < 32; shift += 8) frame.push_back(static_cast<char>(length >> shift));
    frame.push_back(kind);
    frame.append(body);
    return frame;
}

// Owns a socket handle and closes it.
class Socket {
public:
    Socket() = default;
    explicit Socket(SOCKET s) : s_(s) {}
    Socket(Socket&& o) noexcept : s_(std::exchange(o.s_, INVALID_SOCKET)) {}
    Socket& operator=(Socket&& o) noexcept {
        if (this != &o) {
            reset();
            s_ = std::exchange(o.s_, INVALID_SOCKET);
        }
        return *this;
    }
    ~Socket() { reset(); }

    SOCKET get() const { return s_; }
    void reset() {
        if (s_ != INVALID_SOCKET) closesocket(s_);
        s_ = INVALID_SOCKET;
    }

private:
    SOCKET s_ = INVALID_SOCKET;
};

using Frame = std::shared_ptr<const std::string>;

struct Client {
    Socket socket;
    std::string in;                       // bytes received, starting at a frame boundary
    std::deque<Frame> out;                // shared frames, and blocks of small frames of this client alone
    bool last_is_ours = false;            // out.back() is such a block, so more can go into it
    std::size_t sent = 0;                 // bytes of out.front() already handed to the kernel
    std::size_t pending = 0;              // bytes of out not yet handed to the kernel
    std::unordered_set<std::string> topics;
    bool full = false;                    // the kernel took no more; wait until select() calls it writable
    bool closing = false;                 // an E frame is on its way; input is ignored
    bool write_shut = false;              // sent FIN after the last byte
    bool dead = false;                    // to be removed at the end of this loop pass
    Clock::time_point linger_until;

    void queue(Frame frame) {
        pending += frame->size();
        out.push_back(std::move(frame));
        last_is_ours = false;
    }

    // Copies a small frame behind the last one. The copies of one client lie in blocks of its own.
    void queue_copy(std::string_view frame, std::size_t& waiting) {
        if (!last_is_ours || out.back()->size() + frame.size() > kSendBlock) {
            out.push_back(Frame(new std::string, [&waiting](const std::string* block) {
                waiting -= block->size();
                delete block;
            }));
            last_is_ours = true;
        }
        const_cast<std::string&>(*out.back()).append(frame);  // no other client has a pointer to this block
        waiting += frame.size();
        pending += frame.size();
    }
};

class Broker {
public:
    explicit Broker(std::uint16_t port) {
        listener_ = Socket(socket(AF_INET, SOCK_STREAM, IPPROTO_TCP));
        sockaddr_in addr{};
        addr.sin_family = AF_INET;
        addr.sin_port = htons(port);
        addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        u_long nonblocking = 1;
        if (listener_.get() == INVALID_SOCKET || bind(listener_.get(), reinterpret_cast<sockaddr*>(&addr), sizeof addr) != 0 ||
            listen(listener_.get(), SOMAXCONN) != 0 || ioctlsocket(listener_.get(), FIONBIO, &nonblocking) != 0) {
            throw std::runtime_error("cannot listen on 127.0.0.1:" + std::to_string(port) + " (winsock error " +
                                     std::to_string(WSAGetLastError()) + ")");
        }
    }

    // Runs until a client sends X or stdin ends.
    void run() {
        while (!stop_ && !stdin_ended) {
            fd_set readable, writable;
            FD_ZERO(&readable);
            FD_ZERO(&writable);
            FD_SET(listener_.get(), &readable);
            for (const auto& c : clients_) {
                FD_SET(c->socket.get(), &readable);
                if (c->pending > 0) FD_SET(c->socket.get(), &writable);
            }
            timeval timeout = kPollInterval;
            if (select(0, &readable, &writable, nullptr, &timeout) == SOCKET_ERROR) {
                throw std::runtime_error("select failed (winsock error " + std::to_string(WSAGetLastError()) + ")");
            }

            if (FD_ISSET(listener_.get(), &readable)) accept_clients();
            for (std::size_t i = 0; i < clients_.size() && !stop_; ++i) {  // routing never adds or removes clients
                Client& c = *clients_[i];
                if (FD_ISSET(c.socket.get(), &readable)) read_from(c);
            }
            const auto now = Clock::now();
            for (const auto& c : clients_) {
                if (FD_ISSET(c->socket.get(), &writable)) c->full = false;
                if (c->pending > 0 && !c->full && !c->dead) flush(*c);
                if (c->closing && now >= c->linger_until) c->dead = true;
            }
            remove_dead_clients();
        }
    }

private:
    void accept_clients() {
        for (;;) {
            Socket accepted(accept(listener_.get(), nullptr, nullptr));
            if (accepted.get() == INVALID_SOCKET) return;  // nothing more waiting (or a transient error)
            u_long nonblocking = 1;
            ioctlsocket(accepted.get(), FIONBIO, &nonblocking);
            const BOOL no_delay = TRUE;
            setsockopt(accepted.get(), IPPROTO_TCP, TCP_NODELAY, reinterpret_cast<const char*>(&no_delay), sizeof no_delay);
            if (clients_.size() >= kMaxClients) {
                const std::string full = make_frame('E', "full");
                send(accepted.get(), full.data(), static_cast<int>(full.size()), 0);  // best effort
                continue;
            }
            clients_.push_back(std::make_unique<Client>());
            clients_.back()->socket = std::move(accepted);
        }
    }

    void read_from(Client& c) {
        char buf[65536];
        const int n = recv(c.socket.get(), buf, sizeof buf, 0);
        if (n == 0 || (n < 0 && WSAGetLastError() != WSAEWOULDBLOCK)) {
            c.dead = true;
        } else if (n > 0 && !c.closing) {
            c.in.append(buf, static_cast<std::size_t>(n));
            parse_frames(c);
        }
    }

    // Handles every complete frame in c.in; a partial frame stays for the next read.
    void parse_frames(Client& c) {
        std::size_t pos = 0;
        while (!c.closing && !stop_ && c.in.size() - pos >= 4) {
            const std::size_t length = read_le32(c.in.data() + pos);
            if (length < 1 || length > kMaxBody) return reject(c, "bad length");
            if (c.in.size() - pos < 4 + length) break;
            handle_frame(c, std::string_view(c.in).substr(pos + 4, length));
            pos += 4 + length;
        }
        c.in.erase(0, pos);
    }

    void handle_frame(Client& c, std::string_view frame) {
        const char kind = frame[0];
        const std::string_view body = frame.substr(1);
        switch (kind) {
            case 'S':
            case 'U': {
                if (!valid_topic(body)) return reject(c, "bad topic");
                kind == 'S' ? subscribe(c, body) : unsubscribe(c, body);
                break;
            }
            case 'P': {
                const std::size_t zero = body.find('\0');
                if (zero == std::string_view::npos) return reject(c, "bad publish");
                const std::string_view topic = body.substr(0, zero);
                const std::string_view payload = body.substr(zero + 1);
                if (!valid_topic(topic)) return reject(c, "bad topic");
                if (payload.size() > kMaxPayload) return reject(c, "payload too large");
                route(topic, payload);
                break;
            }
            case 'X':
                if (!body.empty()) return reject(c, "bad shutdown");
                stop_ = true;
                break;
            default:
                reject(c, "unknown kind");
        }
    }

    void subscribe(Client& c, std::string_view topic) {
        if (c.topics.emplace(topic).second) subscribers_[std::string(topic)].push_back(&c);
    }

    void unsubscribe(Client& c, std::string_view topic) {
        if (c.topics.erase(std::string(topic)) != 0) forget(c, topic);
    }

    // Removes c from the subscriber list of one topic.
    void forget(Client& c, std::string_view topic) {
        const auto it = subscribers_.find(topic);
        auto& list = it->second;
        list.erase(std::find(list.begin(), list.end(), &c));
        if (list.empty()) subscribers_.erase(it);
    }

    void route(std::string_view topic, std::string_view payload) {
        const auto it = subscribers_.find(topic);
        if (it == subscribers_.end()) return;
        std::string body(topic);
        body.push_back('\0');
        body.append(payload);
        std::string bytes = make_frame('M', body);
        if (bytes.size() <= kSmall) {
            for (Client* c : it->second) {
                if (!c->closing) c->queue_copy(bytes, waiting_);
            }
        } else {
            const Frame frame = counted_frame(std::move(bytes));
            for (Client* c : it->second) {
                if (!c->closing) c->queue(frame);
            }
        }
        while (waiting_ > kOutboxBudget) {
            Client* behind = furthest_behind();
            if (behind == nullptr) break;  // only half-sent frames of clients that are already closing
            drop_slow(*behind);
        }
    }

    // A frame that adds its size to waiting_ now and takes it off again when the last outbox lets go of it.
    Frame counted_frame(std::string bytes) {
        waiting_ += bytes.size();
        return Frame(new std::string(std::move(bytes)), [this](const std::string* frame) {
            waiting_ -= frame->size();
            delete frame;
        });
    }

    Client* furthest_behind() {
        Client* most = nullptr;
        for (const auto& c : clients_) {
            if (!c->closing && c->pending > 0 && (most == nullptr || c->pending > most->pending)) most = c.get();
        }
        return most;
    }

    // Protocol error: queue E behind whatever is already waiting, then close this client only.
    void reject(Client& c, std::string_view text) {
        c.queue(std::make_shared<const std::string>(make_frame('E', text)));
        start_closing(c);
    }

    // Too far behind. Unsent frames are discarded, except the one already partly sent, so the
    // stream stays well formed up to the E frame (best effort: the client may not be reading).
    void drop_slow(Client& c) {
        std::string rest;
        if (c.sent > 0) {
            const std::string& front = *c.out.front();
            std::size_t end = 0;
            while (end < c.sent) end += 4 + read_le32(front.data() + end);
            rest = front.substr(c.sent, end - c.sent);
        }
        c.out.clear();
        c.sent = c.pending = 0;
        c.queue(std::make_shared<const std::string>(rest + make_frame('E', "slow")));
        start_closing(c);
    }

    // Stops routing to c and lets its outbox drain. The socket stays open briefly: closing at once
    // with unread input still queued makes Windows reset the connection and the client loses the E frame.
    // Its subscriptions are removed later, in remove_dead_clients (route() may be iterating them now).
    void start_closing(Client& c) {
        c.closing = true;
        c.linger_until = Clock::now() + kLingerLimit;
    }

    // Hands the outbox to the kernel until it is empty or the kernel buffer is full.
    void flush(Client& c) {
        while (c.pending > 0) {
            const Frame& front = c.out.front();
            const std::size_t size = front->size() - c.sent;
            const int n = send(c.socket.get(), front->data() + c.sent, static_cast<int>(size), 0);
            if (n == SOCKET_ERROR) {
                c.full = true;
                if (WSAGetLastError() != WSAEWOULDBLOCK) c.dead = true;
                return;
            }
            forget_sent(c, static_cast<std::size_t>(n));
            c.full = static_cast<std::size_t>(n) < size;
            if (c.full) return;
        }
        if (c.closing && !c.write_shut) {
            shutdown(c.socket.get(), SD_SEND);
            c.write_shut = true;
        }
    }

    void forget_sent(Client& c, std::size_t n) {
        c.pending -= n;
        c.sent += n;
        while (!c.out.empty() && c.sent >= c.out.front()->size()) {
            c.sent -= c.out.front()->size();
            c.out.pop_front();
            if (c.out.empty()) c.last_is_ours = false;
        }
    }

    void remove_dead_clients() {
        for (auto& c : clients_) {
            if (!c->dead) continue;
            for (const auto& topic : c->topics) forget(*c, topic);
            c.reset();
        }
        std::erase(clients_, nullptr);
    }

    struct TopicHash {
        using is_transparent = void;
        std::size_t operator()(std::string_view s) const { return std::hash<std::string_view>{}(s); }
    };

    Socket listener_;
    std::size_t waiting_ = 0;                      // bytes of all frames in outboxes, each counted once
    std::vector<std::unique_ptr<Client>> clients_;  // after waiting_: its frames still count when they go
    std::unordered_map<std::string, std::vector<Client*>, TopicHash, std::equal_to<>> subscribers_;
    bool stop_ = false;
};

// serve PORT: returns the process exit code.
inline int serve(std::uint16_t port) {
    WSADATA wsa;
    if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) {
        std::fprintf(stderr, "WSAStartup failed\n");
        return 1;
    }
    int code = 0;
    try {
        Broker broker(port);
        watch_stdin();
        std::printf("READY\n");
        std::fflush(stdout);
        broker.run();
    } catch (const std::exception& e) {
        std::fprintf(stderr, "bus: %s\n", e.what());
        code = 1;
    }
    WSACleanup();
    return code;
}

}  // namespace bus::broker
