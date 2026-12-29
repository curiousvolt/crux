"""Rebuilds broken/ and alternatives/ from reference/: each one is the reference with one change, made by exact text
edits. BROKEN has a bug or misses a limit, ALTERNATIVES holds other designs that pass.

    python make_broken.py

Every edit must match exactly once, so a change to the reference that moves the code is caught here."""
import json
import shutil
from pathlib import Path

import designs

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "reference"

BROKEN = [
    ("gguf-alignment-ignored", "gguf", "Always aligns the tensor data to 32 bytes, ignoring general.alignment",
     "gguf.hpp", [('            if (kv.key == "general.alignment" && kv.type == GGUF_U32) alignment = kv.u;\n', "")]),
    ("gguf-strings-not-escaped", "gguf", "Prints string values as they are, so a newline in a string breaks the line",
     "main.cpp", [('case GGUF_STRING: std::printf("%s\\n", escape(kv.s).c_str()); break;',
                   'case GGUF_STRING: std::printf("%s\\n", kv.s.c_str()); break;')]),
    ("gguf-u64-as-signed", "gguf", "Prints unsigned integers as signed, so values above 2^63 come out negative",
     "main.cpp", [('std::printf("%llu\\n", (unsigned long long)kv.u); break;',
                   'std::printf("%lld\\n", (long long)kv.u); break;')]),
    ("weights-f16-subnormal-zero", "weights", "Turns subnormal half floats into zero",
     "gguf.hpp", [("    return _cvtsh_ss(h);  // one instruction on processors that have F16C\n",
                   "    if ((h & 0x7C00) == 0) return (h & 0x8000) ? -0.0f : 0.0f;\n    return _cvtsh_ss(h);\n"),
                  ("            int e = -1;\n            do { man <<= 1; ++e; } while (!(man & 0x400));\n"
                   "            bits = sign | ((std::uint32_t)(127 - 15 - e) << 23) | ((man & 0x3FF) << 13);\n",
                   "            bits = sign;\n")]),
    ("weights-q8-row-offset", "weights", "Moves to row R of a q8_0 tensor by R * length bytes, forgetting that 32 "
     "values take 34 bytes", "gguf.hpp",
     [("    const std::uint8_t* p = t.data + row * row_bytes(t.type, n);",
       "    const std::uint8_t* p = t.data + row * (t.type == GGML_Q8_0 ? n : row_bytes(t.type, n));")]),
    ("weights-q8-scale-as-bf16", "weights", "Reads the q8_0 block scale as a bfloat16 instead of a half float",
     "gguf.hpp", [("            float d = half_to_float(b[blk].d);\n",
                   "            float d;\n            { std::uint32_t u = (std::uint32_t)b[blk].d << 16; "
                   "std::memcpy(&d, &u, 4); }\n")]),
    ("split-no-contractions", "split", "Leaves out the contractions ('s, 't, 're ...), the first part of the pattern",
     "tokenizer.hpp", [("        if (cp(i) == '\\'' && i + 1 < n) {", "        if (false) {")]),
    ("split-space-run-whole", "split", "Takes a whole run of spaces, instead of leaving the last one for the next word",
     "tokenizer.hpp", [("                end = k - 1;  // \\s+(?!\\S): leave the last space for the next word",
                        "                end = k;")]),
    ("split-stops-at-first-newline", "split", "Ends white space at the first newline instead of the last one",
     "tokenizer.hpp", [("                if (is_nl(j)) last_nl = j + 1;",
                        "                if (is_nl(j)) { last_nl = j + 1; break; }")]),
    ("tokens-no-special-tokens", "tokens", "Never looks for special tokens such as <|im_start|> in the text",
     "tokenizer.hpp", [("            if (text[i] == '<') {  // every special token of Qwen starts with '<'",
                        "            if (false) {")]),
    ("tokens-merge-first-pair", "tokens", "Merges the first pair that has any merge, not the pair with the lowest rank",
     "tokenizer.hpp", [("                if (it != rank_.end() && it->second < best) { best = it->second; at = k; }",
                        "                if (it != rank_.end() && best == std::numeric_limits<int>::max()) "
                        "{ best = it->second; at = k; }")]),
    ("tokens-detokenize-vocab-text", "tokens", "detokenize prints the vocabulary strings as they are, without "
     "mapping their characters back to bytes", "tokenizer.hpp",
     [("        if (std::find(specials_.begin(), specials_.end(), id) != specials_.end()) return vocab_[id];",
       "        return vocab_[id];")]),
    ("kernels-rmsnorm-sum", "kernels", "Divides by the root of the sum of squares instead of their mean",
     "kernels.hpp", [("    float scale = (float)(1.0 / std::sqrt(ss / n + eps));",
                      "    float scale = (float)(1.0 / std::sqrt(ss + eps));")]),
    ("kernels-softmax-no-max", "kernels", "Takes exp of the raw values, which overflows for large inputs",
     "kernels.hpp", [("        x[k] = std::exp(x[k] - mx);", "        x[k] = std::exp(x[k]);")]),
    ("kernels-rope-interleaved", "kernels", "Rotates neighbouring pairs (2k, 2k+1), the GPT-J layout, instead of "
     "k with k + head_dim/2", "kernels.hpp",
     [("        float a = x[k], b = x[k + half];\n        x[k] = a * c - b * s;\n        x[k + half] = a * s + b * c;",
       "        float a = x[2 * k], b = x[2 * k + 1];\n        x[2 * k] = a * c - b * s;\n"
       "        x[2 * k + 1] = a * s + b * c;")]),
    ("kernels-matvec-first-scale", "kernels", "Uses the scale of a row's first block for every block of the row",
     "kernels.hpp", [("        acc = _mm256_fmadd_ps(_mm256_set1_ps(half_to_float(w[b].d) * x[b].d), p, acc);",
                      "        acc = _mm256_fmadd_ps(_mm256_set1_ps(half_to_float(w[0].d) * x[b].d), p, acc);")]),
    ("threads-ignored", "threads", "set_threads does nothing: every matvec runs on one thread",
     "kernels.hpp", [("inline void set_threads(int n) { ThreadPool::get().set_threads(n); }",
                      "inline void set_threads(int n) { (void)n; ThreadPool::get().set_threads(1); }")]),
    ("simd-float-loop", "simd", "Turns every weight and input into a float and multiplies one pair at a time",
     "kernels.hpp", [("inline float dot_q8(const BlockQ8_0* w, const BlockQ8x* x, int n) {\n    int nb = n / 32;\n"
                      "#ifdef __AVX2__",
                      "inline float dot_q8(const BlockQ8_0* w, const BlockQ8x* x, int n) {\n    int nb = n / 32;\n"
                      "    float fsum = 0;\n    for (int b = 0; b < nb; ++b)\n"
                      "        for (int k = 0; k < 32; ++k)\n"
                      "            fsum += (half_to_float(w[b].d) * w[b].qs[k]) * (x[b].d * x[b].qs[k]);\n"
                      "    return fsum;\n#if 0")]),
    ("attention-no-scale", "attention", "Forgets to divide the scores by sqrt(head_dim)",
     "kernels.hpp", [("scores[t] = rows.dot(qh, t, kvh) * scale;", "scores[t] = rows.dot(qh, t, kvh);"),
                     ("    float scale = 1.0f / std::sqrt((float)head_dim);\n", "")]),
    ("attention-group-modulo", "attention", "Picks key-value head h % n_kv_head instead of h / (n_head / n_kv_head)",
     "kernels.hpp", [("        int kvh = h / group;", "        int kvh = h % n_kv_head;")]),
    ("layer-no-qk-norm", "layer", "Skips Qwen3's RMSNorm on each query and key head",
     "model.hpp", [("                    rmsnorm(qh, qh, L.q_norm.data(), c.head_dim, c.eps);\n", ""),
                   ("                    rmsnorm(kh, kh, L.k_norm.data(), c.head_dim, c.eps);\n", "")]),
    ("layer-rope-theta-10000", "layer", "Uses the usual rotary base 10000 instead of the file's 1000000",
     "model.hpp", [('        c.theta = (float)g.get_float(key("rope.freq_base"));', "        c.theta = 10000.0f;")]),
    ("layer-wrong-kv-head", "layer", "In the model, query head h reads key-value head h % 8 instead of h / 2",
     "model.hpp", [("int kvh = hh / (c.n_head / c.n_kv_head);", "int kvh = hh % c.n_kv_head;")]),
    ("logits-no-final-norm", "logits", "Skips the final RMSNorm before the output matrix",
     "model.hpp", [("            rmsnorm(h.data() + (std::size_t)(t - first) * D, x.data() + (std::size_t)t * D, "
                    "out_norm_.data(), D, c.eps);",
                    "            std::copy(x.data() + (std::size_t)t * D, x.data() + (std::size_t)(t + 1) * D, "
                    "h.data() + (std::size_t)(t - first) * D);")]),
    ("generate-no-cache", "generate", "Runs the whole sequence through the model again for every new token",
     "main.cpp", [("        logits = m.forward(pass, \"all\");\n",
                   "        m.truncate(0);\n"
                   "        pass = text;\n"
                   "        pass.insert(pass.end(), guess.begin(), guess.end());\n"
                   "        logits = m.forward(pass, \"all\");\n"
                   "        logits.erase(logits.begin(), logits.end() - (std::ptrdiff_t)(guess.size() + 1) * V);\n")]),
    ("generate-prints-stop-token", "generate", "Prints the stop token as part of the output",
     "main.cpp", [("        if (tok.is_stop(next)) {\n            if (stopped) *stopped = true;\n            break;",
                   "        if (tok.is_stop(next)) {\n            out.push_back(next);\n            break;")]),
    ("generate-cache-positions", "generate", "Numbers the positions of each new batch from 0, so tokens added to the "
     "cache later get the wrong rotary position", "model.hpp",
     [("                int p = pos_ + t;", "                int p = t;")]),
    ("generate-ignores-seed", "sample", "Starts the random generator from a fixed number, so --seed changes nothing",
     "model.hpp", [("p_(p), rng_(seed) {}", "p_(p), rng_(12345) { (void)seed; }")]),
    ("sample-ignores-temp", "sample", "Ignores --temp, so generate always takes the greedy argmax",
     "model.hpp", [("        if (p_.temp <= 0) return argmax(logits, n);", "        if (p_.temp < 1e9f) return argmax(logits, n);")]),
    ("sample-temperature-first", "sample", "Applies the temperature before top-p and min-p instead of last",
     "model.hpp", [("        probs(1.0f);\n        double cum = 0;", "        probs(sp.temp > 0 ? sp.temp : 1.0f);\n"
                    "        double cum = 0;"),
                   ("        probs(1.0f);\n        float limit", "        probs(sp.temp > 0 ? sp.temp : 1.0f);\n"
                    "        float limit")]),
    ("sample-top-p-stops-short", "sample", "Top-p keeps the tokens before the one that reaches p, not that one too",
     "model.hpp", [("            if (cum >= sp.top_p) { keep = k + 1; break; }",
                    "            if (cum >= sp.top_p) { keep = k > 0 ? k : 1; break; }")]),
    ("chat-runs-history-again", "chat", "Encodes the whole conversation again each turn and runs it from the start",
     "main.cpp", [("        std::vector<int> prompt;\n        if (turns.empty()) {",
                   "        std::vector<int> prompt;\n        m.truncate(0);\n        prompt.swap(text);\n"
                   "        if (turns.empty()) {")]),
    ("chat-reply-not-closed", "chat", "Starts the next turn without <|im_end|>, so the model never sees the reply end",
     "main.cpp", [('close = tok.encode("<|im_end|>\\n");', 'close = tok.encode("\\n");')]),
    ("prefill-one-token-at-a-time", "prefill", "Runs the prompt through the model one token at a time",
     "model.hpp", [("        const int T = (int)tokens.size();\n        const int D = c.dim;\n        if (T == 0) return {};",
                    "        const int T = (int)tokens.size();\n        const int D = c.dim;\n        if (T == 0) return {};\n"
                    "        if (T > 1 && logits_for == \"last\" && stop_after < 0) {\n"
                    "            std::vector<float> l;\n"
                    "            for (int tok : tokens) l = forward({tok}, \"last\", -1);\n"
                    "            return l;\n        }")]),
]


# Designs that give right answers and cost too much: they miss a limit of a decision stage.
LIMIT = [
    ("attention-cache-as-floats", "attention", "Keeps every number as a 32-bit float: exact, and nearly twice the memory "
     "there is", "kernels.hpp", [(designs.CACHE_F16, designs.CACHE_F32)]),
    ("attention-one-scale-per-head", "attention", "One scale for the 128 numbers of a head. Fine for ordinary keys; one "
     "large number makes the steps too coarse for the other 127", "kernels.hpp",
     [(designs.CACHE_F16, designs.CACHE_Q8.replace("kBlock = 32", "kBlock = 128"))]),
    ("attention-cache-in-4-bits", "attention", "Blocks of 32 numbers with 4 bits each: a quarter of the memory of "
     "16-bit floats would do, but the steps are 18 times as coarse as with 8 bits", "kernels.hpp",
     [(designs.CACHE_F16, designs.CACHE_Q4)]),
    ("generate-never-guesses", "generate", "Never guesses, so every token is a pass of its own over all the weights",
     "generate.hpp", [("        const int n = (int)text.size();\n", "        const int n = 0;\n")]),
    ("generate-guesses-after-two", "generate", "Two tokens that match are enough to guess ten more. Good for a file; in "
     "fresh text two tokens repeat all the time, and most of the guesses are run for nothing", "generate.hpp",
     [("kMatch = 8;", "kMatch = 2;"), ("std::min<std::ptrdiff_t>(kMaxGuess, ", "std::min<std::ptrdiff_t>(10, ")]),
    ("generate-waits-for-24", "generate", "Waits until 24 tokens match. Almost nothing is wasted, but after every change "
     "in a file 24 tokens go by one at a time", "generate.hpp", [("kMatch = 8;", "kMatch = 24;")]),
    ("chat-forgets-just-enough", "chat", "Forgets the fewest turns that make room and reads the rest again: nearly the "
     "whole window, at nearly every message", "generate.hpp",
     [("(kept > window / 2 || kept + need > window)", "kept + need > window")]),
    ("chat-keeps-thirty-turns", "chat", "Keeps the newest 30 turns and reads them again. Right for short messages; with "
     "long ones 30 turns are more than the window, so it reads nearly all of it each time", "generate.hpp",
     [("(kept > window / 2 || kept + need > window)", "((int)turns.size() - forget > 30 || kept + need > window)")]),
    ("chat-starts-again-empty", "chat", "Forgets the whole chat when the window is full. Nobody waits, and nothing is "
     "remembered", "generate.hpp", [("kept > window / 2 ||", "kept > 0 ||")]),
]

ALTERNATIVES = [
    ("attention-blocks-of-8-bits", "attention", "Blocks of 32 numbers that share one scale, 8 bits for each number: about "
     "half the memory of 16-bit floats, and a larger error.", "kernels.hpp", [(designs.CACHE_F16, designs.CACHE_Q8)]),
    ("generate-guess-as-long-as-match", "generate", "Guesses twice as many tokens as the match is long, from 4 matching "
     "tokens on: fewer passes, and more tokens run for nothing.", "generate.hpp",
     [(designs.DRAFTER, designs.DRAFTER_BY_LENGTH)]),
    ("chat-moves-the-cache", "chat", "Forgets the fewest turns that make room and moves the rows of the others down. Nobody "
     "waits and most is kept, but the cache still carries what it saw of the forgotten text.", "generate.hpp",
     [("(kept > window / 2 || kept + need > window)", "kept + need > window"),
      ("return {forget, true};", "return {forget, false};"),
      ("// When the window is full, keep the newest turns up to half of it and read them again.",
       "// When the window is full, forget the fewest turns that make room and move the rows of the others down.")]),
]


def build(kind, name, info, file, edits):
    """Writes one folder. An info file that already says the same is left as it is."""
    folder = ROOT / kind / name
    path = folder / (kind.removesuffix("s") + ".json")
    old_info = path.read_bytes() if path.exists() else None
    if folder.exists():
        shutil.rmtree(folder)
    shutil.copytree(REF, folder, ignore=shutil.ignore_patterns(".build", "__pycache__"))
    code = folder / file
    text = code.read_text(encoding="utf-8")
    for old, new in edits:
        count = text.count(old)
        if count != 1:
            raise SystemExit(f"{name}: edit found {count} times in {file}: {old[:80]!r}")
        text = text.replace(old, new)
    code.write_text(text, encoding="utf-8", newline="\n")
    if old_info and json.loads(old_info) == info:
        path.write_bytes(old_info)
    else:
        path.write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8", newline="\n")


def main():
    for name, stage, why, file, edits in BROKEN:
        build("broken", name, {"fails_stage": stage, "why": why}, file, edits)
    for name, stage, why, file, edits in LIMIT:
        build("broken", name, {"fails_stage": stage, "limit": True, "why": why}, file, edits)
    for name, stage, design, file, edits in ALTERNATIVES:
        build("alternatives", name, {"stage": stage, "design": design}, file, edits)
    for kind, names in (("broken", BROKEN + LIMIT), ("alternatives", ALTERNATIVES)):
        extra = {p.name for p in (ROOT / kind).iterdir()} - {n[0] for n in names}
        if extra:
            raise SystemExit(f"{kind}/ has folders that this script does not make: {', '.join(sorted(extra))}")
        print(len(names), kind, "written")


if __name__ == "__main__":
    main()
