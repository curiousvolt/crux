// bus.exe serve PORT   run the broker on 127.0.0.1:PORT
// bus.exe bench        measure the queues, no networking
#include "broker.hpp"  // first: it sets FD_SETSIZE before winsock2.h is seen

#include <charconv>
#include <cstdio>
#include <cstring>
#include <thread>

#include "bus.hpp"

namespace {

using bus::now_ns;

// Items per second through a queue with `producers` threads pushing and this thread popping.
template <class Queue>
std::uint64_t throughput(unsigned producers, std::uint64_t items_each) {
    Queue queue;
    const std::uint64_t total = producers * items_each;
    std::vector<std::thread> threads;
    const std::uint64_t start = now_ns();
    for (unsigned p = 0; p < producers; ++p) {
        threads.emplace_back([&queue, items_each] {
            for (std::uint64_t i = 0; i < items_each; ++i) {
                while (!queue.try_push(i)) {}
            }
        });
    }
    for (std::uint64_t received = 0; received < total;) {
        if (queue.try_pop()) ++received;
    }
    const std::uint64_t elapsed = now_ns() - start;
    for (auto& t : threads) t.join();
    return total * 1'000'000'000 / std::max<std::uint64_t>(elapsed, 1);
}

// Round-trip times of a message sent to a second thread and echoed back.
bus::Histogram ping_pong(std::uint64_t rounds) {
    constexpr std::uint64_t kWarmup = 10'000;
    bus::Ring<std::uint64_t, 64> there, back;
    std::thread echo([&] {
        for (std::uint64_t i = 0; i < rounds + kWarmup; ++i) {
            std::optional<std::uint64_t> v;
            while (!(v = there.try_pop())) {}
            while (!back.try_push(*v)) {}
        }
    });
    bus::Histogram latency;
    for (std::uint64_t i = 0; i < rounds + kWarmup; ++i) {
        const std::uint64_t start = now_ns();
        while (!there.try_push(i)) {}
        while (!back.try_pop()) {}
        if (i >= kWarmup) latency.record(now_ns() - start);
    }
    echo.join();
    return latency;
}

int bench() {
    const std::uint64_t spsc = throughput<bus::Ring<std::uint64_t, 1024>>(1, 20'000'000);
    const std::uint64_t mpsc = throughput<bus::MpscQueue<std::uint64_t, 1024>>(4, 2'000'000);
    const bus::Histogram rtt = ping_pong(200'000);
    std::printf("spsc_msgs_per_sec %llu\n", static_cast<unsigned long long>(spsc / 1000));
    std::printf("mpsc_msgs_per_sec %llu\n", static_cast<unsigned long long>(mpsc / 1000));
    std::printf("pingpong_p50_ns %llu\n", static_cast<unsigned long long>(rtt.percentile(50)));
    std::printf("pingpong_p99_ns %llu\n", static_cast<unsigned long long>(rtt.percentile(99)));
    std::printf("pingpong_max_ns %llu\n", static_cast<unsigned long long>(rtt.max()));
    return 0;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc == 2 && std::strcmp(argv[1], "bench") == 0) return bench();
    if (argc == 3 && std::strcmp(argv[1], "serve") == 0) {
        unsigned port = 0;
        const char* end = argv[2] + std::strlen(argv[2]);
        const auto [ptr, ec] = std::from_chars(argv[2], end, port);
        if (ec == std::errc() && ptr == end && port >= 1 && port <= 65535) return bus::broker::serve(static_cast<std::uint16_t>(port));
    }
    std::fprintf(stderr, "usage: bus serve PORT | bus bench\n");
    return 2;
}
