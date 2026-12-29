// llm.exe: the command line of your engine. The tests compile this file with
//   g++ -std=c++20 -O2 -march=native -pthread -static -Wall -I <your folder> main.cpp -o .build/llm.exe
// Each stage's lesson says which command to fill in. The parsing below is done for you.
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <iterator>
#include <string>
#include <vector>

#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

#include "llm.hpp"

// Everything on stdin, as raw bytes.
static std::string read_stdin() {
    return std::string(std::istreambuf_iterator<char>(std::cin), std::istreambuf_iterator<char>());
}

struct Options {
    int threads = 0;  // 0: your choice
    float temp = 0.0f, top_p = 1.0f, min_p = 0.0f;
    int top_k = 0;
    unsigned long long seed = 1;
    bool guess = true;  // stage 11: --guess 0 switches the guesses off
    int ctx = 4096;     // stage 13: the most tokens a chat keeps in the cache
};

static int not_yet(const std::string& command) {
    std::fprintf(stderr, "%s is not written yet\n", command.c_str());
    return 1;
}

int main(int argc, char** argv) {
#ifdef _WIN32
    // Without this, Windows turns \n into \r\n on output and stops reading stdin at a byte 26.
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
        if (a == "--threads") o.threads = std::atoi(value().c_str());
        else if (a == "--temp") o.temp = (float)std::atof(value().c_str());
        else if (a == "--top-k") o.top_k = std::atoi(value().c_str());
        else if (a == "--top-p") o.top_p = (float)std::atof(value().c_str());
        else if (a == "--min-p") o.min_p = (float)std::atof(value().c_str());
        else if (a == "--seed") o.seed = std::strtoull(value().c_str(), nullptr, 10);
        else if (a == "--guess") o.guess = std::atoi(value().c_str()) != 0;
        else if (a == "--ctx") o.ctx = std::atoi(value().c_str());
        else args.push_back(a);
    }
    if (args.empty()) {
        std::fprintf(stderr, "usage: llm info|row|split|tokenize|detokenize|hidden|logits|sample|generate|chat|bench ...\n");
        return 2;
    }
    const std::string& command = args[0];
    // Stage 1: info MODEL               Stage 2: row MODEL TENSOR R
    // Stage 3: split                    Stage 4: tokenize MODEL, detokenize MODEL
    // Stage 9: hidden MODEL L           Stage 10: logits MODEL K
    // Stage 11: generate MODEL N        Stage 12: sample
    // Stage 13: chat MODEL N            Stage 14: bench MODEL
    return not_yet(command);
}
