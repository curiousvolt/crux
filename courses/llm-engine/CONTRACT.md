# LLM inference engine course: contract

Platform rules are in the root `CONTRACT.md` (sections 2 and 4 to 9). This file replaces its section 3 for this course.

**What the learner ends with:** a C++ program that loads a real language model (Qwen3-0.6B, 8-bit, the official GGUF file), turns text into tokens exactly as llama.cpp does, runs the model, chats, and runs at a measured fraction of llama.cpp's speed on the same machine.

**Reader:** knows basic C++ (classes, `std::vector`, references, reading files). Knows what a matrix product is. Has not written SIMD code, threads that share work, or a tokenizer, and has not read a transformer paper.

**Tools:** C++20, standard library, compiler intrinsics. Compiler: g++ (MSYS2 UCRT64). No other libraries. Windows is the main platform. Most stages run only on Windows, because the llama.cpp build they compare with is the Windows one. Stages 3, 5 and 8 also run on Linux, and so do the decision parts of 11 and 13: they need no model and no llama.cpp.

## Real tools and files

Downloaded on first use, pinned, SHA-256 checked, kept in `~/.crux/vendor` (or `CRUX_VENDOR`):

| File | From | Used for |
|---|---|---|
| `Qwen3-0.6B-Q8_0.gguf` (639 MB) | huggingface.co/Qwen/Qwen3-0.6B-GGUF, SHA-256 `9465e63a...043bb031` | the model every stage runs |
| `llama-b13171-bin-win-cpu-x64.zip` (26 MB) | github.com/ggml-org/llama.cpp release b13171 | `llama-tokenize`, `llama-server` and `llama-bench`: the yardstick |

Recorded once and stored in `tests/golden/` (small JSON): expected hidden states and logits from an exact float64 NumPy forward pass over the same GGUF weights (`oracle/exact.py`), itself checked against HF Transformers on the original bf16 weights (`oracle/record_hf.py`, results in `oracle/hf_check.txt`).

## How code is built and tested

The learner's folder holds `llm.hpp` (included by test harnesses in stages 5 to 8, 11 and 13), `main.cpp` (the command line), `unicode_class.hpp` (given: which code points are letters, numbers or white space) and any other headers. `crux.json` is `{"course": "llm-engine", "run": [".build/llm.exe"]}`.

`g++ -std=c++20 -O2 -march=native -pthread -static -Wall -I <solution> <file>.cpp -o <exe>`

- Stages 1 to 4 and 9 to 14 compile `<solution>/main.cpp` to `<solution>/.build/llm.exe` and run it. Other `.cpp` files are not compiled; put code in headers.
- Stages 5 to 8 compile the test's own harness, which includes `llm.hpp`, in a temporary folder. Stages 11 and 13 do both.
- Stages 11 and 13 also run the program on a tiny model that `kit.tiny_model` writes: random weights, one or two layers, a vocabulary of the 256 bytes and the chat markers.
- A compile error is a normal failure (first 40 lines shown). Warnings are not failures. Each program is compiled once per test.
- `MODEL` below is the path of the GGUF file. Every command accepts `--threads T` anywhere on the line (default: the learner's choice).
- Text output is ASCII except where it is raw bytes. stdin is read as raw bytes (the learner sets binary mode on Windows).

## Stages

| # | id | Command | Result |
|---|---|---|---|
| 1 | `gguf` | `info MODEL` | Lines `version V`, `tensors N`, `kvs N`, then one line per key in file order: `kv KEY TYPE VALUE`, then one per tensor in file order: `tensor NAME TYPE DIM... OFFSET`. TYPE names: `u8 i8 u16 i16 u32 i32 f32 bool string array u64 i64 f64`; tensor types `f32 f16 q8_0`. Values: integers in decimal; `true`/`false`; floats as C `%.9g`; strings with `\` `\n` `\r` `\t` escaped as two characters; arrays as `ELEMTYPE LENGTH`. OFFSET is the tensor's absolute byte offset in the file (data section aligned to `general.alignment`, default 32). Tested on the real model and on synthetic files (every value type, arrays of strings and of arrays, alignments 8 to 256). |
| 2 | `weights` | `row MODEL TENSOR R` | The R-th row (dims[0] values; R=0 for a 1-D tensor), one `%.9g` per line. Types `f32`, `f16` (zeros, subnormals, infinities) and `q8_0`. Exact float32 values. |
| 3 | `split` | `split` (text on stdin) | Qwen2's pre-tokenizer pieces, each as lowercase hex of its UTF-8 bytes, one per line. Pattern: `(?i:'s\|'t\|'re\|'ve\|'m\|'ll\|'d)\|[^\r\n\p{L}\p{N}]?\p{L}+\|\p{N}\| ?[^\s\p{L}\p{N}]+[\r\n]*\|\s*[\r\n]+\|\s+(?!\S)\|\s+`, classes from `unicode_class.hpp`. Compared with the test's own splitter (`tests/pretok.py`), which matches HF tokenizers on 20 000 random texts (`oracle/check_pretok.py`). |
| 4 | `tokens` | `tokenize MODEL` (text on stdin), `detokenize MODEL` (ids on stdin) | Byte-level BPE with the file's merges. Text equal to a token of type 3 or 4 (such as `<\|im_start\|>`) becomes that one token. Ids on one line. Must equal `llama-tokenize` (b13171) live, on fixed and random texts. `detokenize` writes the raw bytes. |
| 5 | `kernels` | harness, `llm.hpp` | `namespace llm`: `struct BlockQ8_0 { std::uint16_t d; std::int8_t qs[32]; }` (34 bytes); `float half_to_float(std::uint16_t)`; `void rmsnorm(float* out, const float* x, const float* w, int n, float eps)` (out may equal x); `void softmax(float* x, int n)` (stable for large inputs); `float silu(float)`; `void rope(float* x, int head_dim, int pos, float theta)` (NeoX pairing: k with k + head_dim/2, frequency theta^(-2k/head_dim)); `void matvec(float* out, const BlockQ8_0* w, const float* x, int rows, int cols)`. `matvec` may round x to 8 bits per block of 32, as llama.cpp does: allowed error is what that rounding can cause, plus 1e-5 relative. |
| 6 | `threads` | harness, `llm.hpp` | Adds `void set_threads(int n)`; `matvec` then uses n threads. 100 `matvec` calls on one real 3072 x 1024 matrix (small enough to stay in cache) with min(4, cores) threads are at least 1.5 times as fast as with 1 (1.25 with 2 or 3 cores), and give the same numbers. |
| 7 | `simd` | harness, `llm.hpp` | The same token's worth of `matvec`, with as many threads as physical cores (at most 8), runs at least 0.5 times llama.cpp's whole-token decode speed (`llama-bench -p 0 -n 64`, same threads): median of 5 alternating rounds. |
| 8 | `attention` | harness, `llm.hpp` | `void attention(float* out, const float* q, const float* k_cache, const float* v_cache, int n_tokens, int n_head, int n_kv_head, int head_dim)`: one query over positions 0..n_tokens-1; cache rows of n_kv_head*head_dim; query head h uses kv head h / (n_head/n_kv_head); scale 1/sqrt(head_dim). Absolute error 2e-4. **Decision:** `class KvCache { KvCache(int n_kv_head, int head_dim, int positions); void append(const float* k, const float* v); int size() const; }` and `attention(out, q, const KvCache&, n_tokens, n_head, n_kv_head, head_dim)`, in the format the learner chooses. Limits below. |
| 9 | `layer` | `hidden MODEL L` (ids on stdin) | The last position's hidden state after L layers (L=0: its embedding row), one value per line. Compared with the exact goldens: relative error (norm of difference over norm) at most 0.002 for L=0 and 0.06 for L in 1, 2, 14, 28. The reference, rounding inputs to 8 bits, gets 0.01 to 0.03. |
| 10 | `logits` | `logits MODEL K` (ids on stdin) | One line per position: the K highest `id logit` pairs, highest first. Compared with the exact goldens, from the second position on: the top token is the exact one wherever the exact top two differ by more than 1.0; each exact top-5 logit minus the top logit is within 1.0 + 5% of the exact value. (The first position has huge activations, so 8-bit rounding moves its logits most.) |
| 11 | `generate` | `generate MODEL N` (prompt on stdin, special tokens parsed) | Greedy with a key-value cache; ids on one line, ending before `<\|im_end\|>` or `<\|endoftext\|>`, or after N. Checked three ways: each token is the top token of the learner's own `logits` over the whole sequence (unless its own top two are within 0.3); llama.cpp's greedy tokens (live `llama-server`), fed back through the learner's `logits`, give the same top token wherever llama.cpp's top two log-probabilities differ by at least 0.6 (at least 30 such tokens across the 4 prompts); and generation agrees with llama.cpp's up to their first near tie. After a long prompt, with `--guess 0`, 25 tokens take less than 6 times as long as 1. **Decision:** `class Drafter { std::vector<int> guess(const std::vector<int>& text); void result(int guessed, int right); }`. A pass runs the last token and at most 31 guesses. `--guess 0` switches them off and gives the same ids. Limits below. |
| 12 | `sample` | `sample` (stdin: `TEMP TOP_K TOP_P MIN_P U`, then logits) | llama.cpp's order: top-k (0 = off), top-p (the smallest prefix whose total reaches p), min-p (keep p >= min_p * top p), each on probabilities at temperature 1, then probabilities at TEMP. Prints kept `id p` (`%.6f`) most likely first, ties by smaller id, then `pick ID`: the first candidate whose running total exceeds U. Tolerance 1e-4. `generate` takes `--temp --top-k --top-p --min-p --seed`: the same seed gives the same tokens, temp 0 is greedy, and at temp 1.5 with 24 tokens, seeds 1 to 4 give at least two different texts. |
| 13 | `chat` | `chat MODEL N` (one user message per line) | Per message: `prefill P` (tokens put through the model this turn), the reply ids, `reply TEXT` (escaped as in stage 1). The turn is `<\|im_start\|>user\nMSG<\|im_end\|>\n<\|im_start\|>assistant\n<think>\n\n</think>\n\n`, preceded from the second turn on by `<\|im_end\|>\n`. Earlier turns stay in the cache, so P counts only the new tokens, and those that are read again after something was forgotten. **Decision:** with `--ctx C` (default 4096) the cache never holds more than C tokens. `struct Room { int forget; bool rerun; }` and `Room make_room(const std::vector<int>& turns, int need, int window)` say how many of the oldest turns go, and whether the rest is read again or its rows are moved. Limits below. Replies agree with `llama-server` on the same token history up to their first near tie. |
| 14 | `prefill` | `bench MODEL` | Prints `prefill_tok_s X` (one 128-token prompt in one batch) and `decode_tok_s Y` (64 tokens after it). With cores-many threads (at most 8), median of 5 alternating rounds against `llama-bench` (`-p 128 -n 0` and `-p 0 -n 64`): decode at least 0.4 and prefill at least 0.2 of llama.cpp, and prefill at least 1.5 times its own decode. The reference gets about 0.5 to 0.65 and 0.3 to 0.35 on a Ryzen 7 7840HS, where llama.cpp uses AVX-512. |

## The limits of the decision stages

| Stage | Cost | Floor | Limit | Where the limit comes from |
|---|---|---|---|---|
| `attention` | bytes for one position of one layer, 80 and 1,200 stored | 776: 1,024 values with log2(1 / 0.015) = 6.06 bits each | 4,681 | 512 MB for 4,096 positions of 28 layers |
| `attention` | error of the attention output, ordinary keys, and with one number of about 10 in each key head | none | 1.5% | stage 9 allows 6%, rounding the inputs uses up to 3%, half of the rest |
| `generate` | passes for 100 tokens of a rewritten file, a change in about every 60 tokens | 100 / 32 | 25 | 800 tokens at 30 ms a pass, in 6 seconds |
| `generate` | tokens run for nothing for 100 written: rewritten file, fresh text | none | 60, 20 | a fifth more arithmetic, three times that where it brings something |
| `chat` | most tokens read before an answer, short and long messages | the longest message | 2,700 | 30 seconds at 90 tokens a second |
| `chat` | fewest tokens of the chat still there | none | at least 1,000 | what people refer back to |
| `chat` | answers from a cache that has seen forgotten text | none | none, only shown | the learner decides |

The stages share one laptop: 512 MB for the cache, a window of 4,096 tokens, and the speeds that stage 14 measured on the reference machine. `oracle/make_broken.py` writes `broken/` and `alternatives/` from `reference/`; run it after every change of the reference.

Speed stages honour `CRUX_SKIP_TIMING=1` (they then check only that the program runs and prints the right format).

Lessons must say honestly: llama.cpp chooses AVX-512 kernels on processors that have them, so the ratios differ between machines; the engine runs one model family on the CPU only; the stage 13 history differs from Qwen's official chat template, which removes earlier think blocks.
