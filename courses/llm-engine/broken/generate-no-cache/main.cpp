// llm.exe: the command line of the engine. See the course contract for every command.
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <iterator>
#include <sstream>
#include <string>
#include <vector>

#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

#include "llm.hpp"

using namespace llm;

static std::string read_stdin() {
    return std::string(std::istreambuf_iterator<char>(std::cin), std::istreambuf_iterator<char>());
}

// A whole number from the command line, or exit with a message (atoi would turn "abc" into 0).
static long long to_number(const std::string& text, const char* what) {
    std::size_t used = 0;
    long long v = 0;
    try { v = std::stoll(text, &used); } catch (const std::exception&) { used = 0; }
    if (used == 0 || used != text.size()) {
        std::fprintf(stderr, "%s must be a whole number, not '%s'\n", what, text.c_str());
        std::exit(2);
    }
    return v;
}
static float to_float(const std::string& text, const char* what) {
    std::size_t used = 0;
    float v = 0;
    try { v = std::stof(text, &used); } catch (const std::exception&) { used = 0; }
    if (used == 0 || used != text.size()) {
        std::fprintf(stderr, "%s must be a number, not '%s'\n", what, text.c_str());
        std::exit(2);
    }
    return v;
}

static std::vector<int> read_ids(const std::string& text) {
    std::vector<int> ids;
    std::istringstream in(text);
    long long v;
    while (in >> v) ids.push_back((int)v);
    return ids;
}

static void print_ids(const std::vector<int>& ids) {
    std::string line;
    for (std::size_t k = 0; k < ids.size(); ++k) line += (k ? " " : "") + std::to_string(ids[k]);
    std::printf("%s\n", line.c_str());
}

static double seconds_since(std::chrono::steady_clock::time_point t0) {
    return std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
}

static int cmd_info(const std::string& path) {
    Gguf g(path);
    std::printf("version %u\ntensors %zu\nkvs %zu\n", g.version, g.tensors.size(), g.kvs.size());
    for (const KeyValue& kv : g.kvs) {
        std::printf("kv %s %s ", kv.key.c_str(), gguf_type_name(kv.type));
        switch (kv.type) {
            case GGUF_ARRAY: std::printf("%s %llu\n", gguf_type_name(kv.elem_type), (unsigned long long)kv.length); break;
            case GGUF_STRING: std::printf("%s\n", escape(kv.s).c_str()); break;
            case GGUF_BOOL: std::printf("%s\n", kv.i ? "true" : "false"); break;
            case GGUF_F32: case GGUF_F64: std::printf("%.9g\n", kv.f); break;
            case GGUF_U8: case GGUF_U16: case GGUF_U32: case GGUF_U64:
                std::printf("%llu\n", (unsigned long long)kv.u); break;
            default: std::printf("%lld\n", (long long)kv.i);
        }
    }
    for (const TensorInfo& t : g.tensors) {
        std::printf("tensor %s %s", t.name.c_str(), ggml_type_name(t.type));
        for (auto d : t.dims) std::printf(" %llu", (unsigned long long)d);
        std::printf(" %llu\n", (unsigned long long)t.offset);
    }
    return 0;
}

static int cmd_row(const std::string& path, const std::string& name, long long row) {
    Gguf g(path);
    const TensorInfo* t = g.tensor(name);
    if (!t) { std::fprintf(stderr, "no tensor %s\n", name.c_str()); return 1; }
    if (row < 0 || (std::uint64_t)row >= t->rows()) { std::fprintf(stderr, "no row %lld\n", row); return 1; }
    std::vector<float> out(t->row_length());
    dequantize_row(*t, (std::uint64_t)row, out.data());
    std::string buf;
    char tmp[32];
    for (float v : out) {
        std::snprintf(tmp, sizeof tmp, "%.9g\n", v);
        buf += tmp;
    }
    std::fwrite(buf.data(), 1, buf.size(), stdout);
    return 0;
}

static int cmd_split() {
    for (const std::string& piece : split_pieces(read_stdin())) {
        for (unsigned char b : piece) std::printf("%02x", b);
        std::printf("\n");
    }
    return 0;
}

static int cmd_hidden(const std::string& path, int layers) {
    Gguf g(path);
    Model m(g);
    std::vector<int> ids = read_ids(read_stdin());
    if (ids.empty()) throw std::runtime_error("hidden needs at least one token id on stdin");
    if (layers < 0 || layers > m.c.n_layer)
        throw std::runtime_error("L must be from 0 to " + std::to_string(m.c.n_layer));
    std::vector<float> x = m.forward(ids, "none", layers);
    const float* last = x.data() + (ids.size() - 1) * m.c.dim;
    for (int k = 0; k < m.c.dim; ++k) std::printf("%.6g\n", last[k]);
    return 0;
}

static int cmd_logits(const std::string& path, int top) {
    Gguf g(path);
    Model m(g);
    std::vector<int> ids = read_ids(read_stdin());
    std::vector<float> logits = m.forward(ids, "all");
    int V = m.c.vocab;
    top = std::clamp(top, 0, V);
    for (std::size_t t = 0; t < ids.size(); ++t) {
        const float* row = logits.data() + t * V;
        std::vector<int> order(V);
        for (int k = 0; k < V; ++k) order[k] = k;
        std::partial_sort(order.begin(), order.begin() + top, order.end(),
                          [&](int a, int b) { return row[a] != row[b] ? row[a] > row[b] : a < b; });
        for (int k = 0; k < top; ++k) std::printf(k ? " %d %.4f" : "%d %.4f", order[k], row[order[k]]);
        std::printf("\n");
    }
    return 0;
}

static int cmd_sample() {
    std::istringstream in(read_stdin());
    SamplerParams p;
    double u;
    in >> p.temp >> p.top_k >> p.top_p >> p.min_p >> u;
    std::vector<float> logits;
    float v;
    while (in >> v) logits.push_back(v);
    if (logits.empty()) throw std::runtime_error("sample needs a line of settings and then at least one logit");
    auto c = filter_candidates(logits.data(), (int)logits.size(), p);
    for (const auto& x : c) std::printf("%d %.6f\n", x.id, x.p);
    std::printf("pick %d\n", pick(c, u));
    return 0;
}

// Feeds prompt, then generates up to n tokens; returns them without the stop token.
// stopped is set if a stop token ended it.
static std::vector<int> generate(Model& m, const Tokenizer& tok, const std::vector<int>& prompt, int n,
                                 Sampler& s, bool* stopped = nullptr) {
    std::vector<int> out;
    if (stopped) *stopped = false;
    if (n <= 0) return out;
    if (prompt.empty()) throw std::runtime_error("the prompt has no tokens");
    std::vector<float> logits = m.forward(prompt);
    for (;;) {
        int next = s.next(logits.data(), m.c.vocab);
        if (tok.is_stop(next)) {
            if (stopped) *stopped = true;
            break;
        }
        out.push_back(next);
        if ((int)out.size() >= n) break;
        m.truncate(0);
        std::vector<int> all = prompt;
        all.insert(all.end(), out.begin(), out.end());
        logits = m.forward(all);
    }
    return out;
}

struct Options {
    SamplerParams sp;
    std::uint64_t seed = 1;
    int threads = 0;
};

static int cmd_generate(const std::string& path, int n, const Options& o) {
    Gguf g(path);
    Tokenizer tok(g);
    Model m(g);
    Sampler s(o.sp, o.seed);
    print_ids(generate(m, tok, tok.encode(read_stdin()), n, s));
    return 0;
}

static int cmd_chat(const std::string& path, int n, const Options& o) {
    Gguf g(path);
    Tokenizer tok(g);
    Model m(g);
    Sampler s(o.sp, o.seed);
    std::string line;
    bool first = true;
    while (std::getline(std::cin, line)) {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        std::string text = first ? "" : "<|im_end|>\n";
        text += "<|im_start|>user\n" + line + "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n";
        first = false;
        std::vector<int> prompt = tok.encode(text);
        std::printf("prefill %zu\n", prompt.size());
        bool stopped = false;
        std::vector<int> reply = generate(m, tok, prompt, n, s, &stopped);
        // A reply cut off by the length limit: its last token was chosen but never run through the model.
        // Run it now, so the cache holds the whole reply before the next turn.
        if (!stopped && !reply.empty()) m.forward({reply.back()}, "none");
        print_ids(reply);
        std::printf("reply %s\n", escape(tok.decode(reply)).c_str());
        std::fflush(stdout);
    }
    return 0;
}

static int cmd_bench(const std::string& path) {
    Gguf g(path);
    Model m(g);
    std::vector<int> prompt;
    for (int k = 0; k < 128; ++k) prompt.push_back(1000 + k * 37);
    m.forward({1, 2, 3, 4});  // warm up: map the weights into memory
    m.truncate(0);
    auto t0 = std::chrono::steady_clock::now();
    m.forward(prompt);
    double pp = 128 / seconds_since(t0);
    t0 = std::chrono::steady_clock::now();
    for (int k = 0; k < 64; ++k) m.forward({2000 + k});
    double tg = 64 / seconds_since(t0);
    std::printf("prefill_tok_s %.2f\ndecode_tok_s %.2f\n", pp, tg);
    return 0;
}

int main(int argc, char** argv) {
#ifdef _WIN32
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
#endif
    std::vector<std::string> args;
    Options o;
    for (int k = 1; k < argc; ++k) {
        std::string a = argv[k];
        auto value = [&]() -> std::string {
            if (k + 1 >= argc) { std::fprintf(stderr, "%s needs a value\n", a.c_str()); std::exit(2); }
            return argv[++k];
        };
        if (a == "--threads") o.threads = (int)to_number(value(), "--threads");
        else if (a == "--temp") o.sp.temp = to_float(value(), "--temp");
        else if (a == "--top-k") o.sp.top_k = (int)to_number(value(), "--top-k");
        else if (a == "--top-p") o.sp.top_p = to_float(value(), "--top-p");
        else if (a == "--min-p") o.sp.min_p = to_float(value(), "--min-p");
        else if (a == "--seed") o.seed = (unsigned long long)to_number(value(), "--seed");
        else args.push_back(a);
    }
    // Default: half the logical processors, which is the physical cores on a machine with two threads per core.
    int threads = o.threads > 0 ? o.threads : (int)std::max(1u, std::thread::hardware_concurrency() / 2);
    set_threads(threads);
    if (args.empty()) {
        std::fprintf(stderr, "usage: llm info|row|split|tokenize|detokenize|hidden|logits|sample|generate|chat|bench\n");
        return 2;
    }
    try {
        const std::string& c = args[0];
        auto need = [&](std::size_t n) {
            if (args.size() < n + 1) throw std::runtime_error(c + " needs " + std::to_string(n) + " arguments");
        };
        if (c == "info") { need(1); return cmd_info(args[1]); }
        if (c == "row") { need(3); return cmd_row(args[1], args[2], to_number(args[3], "R")); }
        if (c == "split") return cmd_split();
        if (c == "tokenize") {
            need(1);
            Gguf g(args[1]);
            print_ids(Tokenizer(g).encode(read_stdin()));
            return 0;
        }
        if (c == "detokenize") {
            need(1);
            Gguf g(args[1]);
            std::string out = Tokenizer(g).decode(read_ids(read_stdin()));
            std::fwrite(out.data(), 1, out.size(), stdout);
            return 0;
        }
        if (c == "hidden") { need(2); return cmd_hidden(args[1], (int)to_number(args[2], "L")); }
        if (c == "logits") { need(2); return cmd_logits(args[1], (int)to_number(args[2], "K")); }
        if (c == "sample") return cmd_sample();
        if (c == "generate") { need(2); return cmd_generate(args[1], (int)to_number(args[2], "N"), o); }
        if (c == "chat") { need(2); return cmd_chat(args[1], (int)to_number(args[2], "N"), o); }
        if (c == "bench") { need(1); return cmd_bench(args[1]); }
        std::fprintf(stderr, "unknown command %s\n", c.c_str());
        return 2;
    } catch (const std::exception& e) {
        std::fprintf(stderr, "error: %s\n", e.what());
        return 1;
    }
}
