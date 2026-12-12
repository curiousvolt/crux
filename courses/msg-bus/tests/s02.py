"""Stage 2: spsc. The same Ring, safe for one producer thread and one consumer thread."""
import importlib.util
import sys
from pathlib import Path


def _load_kit():
    name = "msgbus_kit"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / "kit.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


kit = _load_kit()

BODY = r"""
struct Item {
    std::uint64_t a, b, c, d;
};
static Item make_item(std::uint64_t i) { return Item{i, i ^ 0x9E3779B97F4A7C15ull, ~i, i * 3 + 7}; }

template <std::size_t N>
static void run_u64(const std::string& what, std::uint64_t items, double limit, bool slow_consumer = false) {
    h::begin(what, limit);
    auto q = std::make_unique<bus::Ring<std::uint64_t, N>>();
    std::atomic<int> gate{0};
    std::thread producer([&] {
        h::start_gate(gate, 2);
        for (std::uint64_t i = 0; i < items; ++i)
            while (!q->try_push(i)) {
            }
    });
    h::start_gate(gate, 2);
    for (std::uint64_t i = 0; i < items; ++i) {
        std::optional<std::uint64_t> v;
        while (!(v = q->try_pop())) {
        }
        if (*v != i)
            h::fail(what + ": the consumer expected item number " + h::S(i) + " (items must arrive in order, none lost, none repeated)", h::S(i), h::S(*v));
        if (slow_consumer && (i % 1000) == 999) {
            // The test's own clock: stage 2 must not depend on now_ns(), which comes in stage 4.
            auto until = std::chrono::steady_clock::now() + std::chrono::microseconds(3);
            while (std::chrono::steady_clock::now() < until) {
            }
        }
    }
    producer.join();
    h::expect_eq(what + ": size() after every item was taken out", 0, (int)q->size());
    h::expect_eq(what + ": try_pop() after every item was taken out", false, q->try_pop().has_value());
}

template <std::size_t N>
static void run_struct(const std::string& what, std::uint64_t items, double limit) {
    h::begin(what, limit);
    auto q = std::make_unique<bus::Ring<Item, N>>();
    std::atomic<int> gate{0};
    std::thread producer([&] {
        h::start_gate(gate, 2);
        for (std::uint64_t i = 0; i < items; ++i) {
            Item it = make_item(i);
            while (!q->try_push(it)) {
            }
        }
    });
    h::start_gate(gate, 2);
    for (std::uint64_t i = 0; i < items; ++i) {
        std::optional<Item> v;
        while (!(v = q->try_pop())) {
        }
        Item e = make_item(i);
        if (v->a != e.a || v->b != e.b || v->c != e.c || v->d != e.d)
            h::fail(what + ": item number " + h::S(i) + " came out torn or in the wrong place (its four fields must belong together)",
                    "{" + h::S(e.a) + "," + h::S(e.b) + "," + h::S(e.c) + "," + h::S(e.d) + "}",
                    "{" + h::S(v->a) + "," + h::S(v->b) + "," + h::S(v->c) + "," + h::S(v->d) + "}");
    }
    producer.join();
}

// Both threads wait by watching size(), which only reads the two indices. If an index is a plain
// integer, the compiler may read it once and never again, and the waiting thread spins forever.
static void run_size_spin(const std::string& what, std::uint64_t items, double limit) {
    h::begin(what, limit);
    auto q = std::make_unique<bus::Ring<std::uint64_t, 1024>>();
    std::atomic<int> gate{0};
    std::thread producer([&] {
        h::start_gate(gate, 2);
        for (std::uint64_t i = 0; i < items; ++i) {
            while (q->size() == q->capacity()) {
            }
            if (!q->try_push(i))
                h::fail(what + ": try_push(" + h::S(i) + ") right after size() said there was room", "true", "false");
        }
    });
    h::start_gate(gate, 2);
    for (std::uint64_t i = 0; i < items; ++i) {
        while (q->size() == 0) {
        }
        auto v = q->try_pop();
        if (!v || *v != i)
            h::fail(what + ": try_pop() right after size() said there was an item (items must arrive in order)", h::S(i), h::S(v));
    }
    producer.join();
}

static void body(std::uint64_t seed) {
    using namespace bus;
    (void)seed;
    h::begin("single thread: a full ring says no and an empty ring says nothing (Ring<int, 4>)");
    {
        Ring<int, 4> r;
        for (int i = 0; i < 4; ++i) h::expect_eq("Ring<int, 4>: try_push(" + h::S(i) + ")", true, r.try_push(i));
        h::expect_eq("Ring<int, 4>: try_push(9) when full", false, r.try_push(9));
        for (int i = 0; i < 4; ++i) h::expect_eq("Ring<int, 4>: try_pop()", i, r.try_pop().value_or(-1));
        h::expect_eq("Ring<int, 4>: try_pop() when empty has a value", false, r.try_pop().has_value());
    }
    run_u64<1024>("one producer thread and one consumer thread: 20 million std::uint64_t through Ring<std::uint64_t, 1024>, run 1 of 3", 20000000, 10);
    run_u64<2>("one producer thread and one consumer thread: 3 million items through Ring<std::uint64_t, 2> (always nearly full or empty), run 2 of 3", 3000000, 10);
    run_struct<64>("one producer thread and one consumer thread: 20 million 32-byte structs through Ring<Item, 64>, run 3 of 3", 20000000, 10);
    run_u64<16>("one producer thread and a slow consumer thread: 4 million items through Ring<std::uint64_t, 16> (the ring is often full)", 4000000, 10, true);
    run_size_spin("one producer thread and one consumer thread that wait by calling size() in a loop: 5 million items through Ring<std::uint64_t, 1024>", 5000000, 10);
    h::end_check();
}
"""


def run(ctx):
    kit.run_harness(ctx, BODY, "the two-thread Ring test program", "bus::Ring<std::uint64_t, N> with two threads", timeout=40)
