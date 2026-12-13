"""Rebuilds broken/ from reference/: each broken solution is the reference with one bug, made by exact text edits.

    python make_broken.py

Every edit must match exactly once, so a change to the reference that moves the code is caught here."""
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "reference"
OUT = ROOT / "broken"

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
     "kernels.hpp", [("            scores[t] = s * scale;", "            scores[t] = s;")]),
    ("attention-group-modulo", "attention", "Picks key-value head h % n_kv_head instead of h / (n_head / n_kv_head)",
     "kernels.hpp", [("        int kvh = h / group;", "        int kvh = h % n_kv_head;")]),
    ("layer-no-qk-norm", "layer", "Skips Qwen3's RMSNorm on each query and key head",
     "model.hpp", [("                    rmsnorm(qh, qh, L.q_norm.data(), c.head_dim, c.eps);\n", ""),
                   ("                    rmsnorm(kh, kh, L.k_norm.data(), c.head_dim, c.eps);\n", "")]),
    ("layer-rope-theta-10000", "layer", "Uses the usual rotary base 10000 instead of the file's 1000000",
     "model.hpp", [('        c.theta = (float)g.get_float(key("rope.freq_base"));', "        c.theta = 10000.0f;")]),
    ("layer-wrong-kv-head", "layer", "In the model, query head h reads key-value head h % 8 instead of h / 2",
     "model.hpp", [("        int kvh = hh / (c.n_head / c.n_kv_head);", "        int kvh = hh % c.n_kv_head;")]),
    ("logits-no-final-norm", "logits", "Skips the final RMSNorm before the output matrix",
     "model.hpp", [("            rmsnorm(h.data() + (std::size_t)(t - first) * D, x.data() + (std::size_t)t * D, "
                    "out_norm_.data(), D, c.eps);",
                    "            std::copy(x.data() + (std::size_t)t * D, x.data() + (std::size_t)(t + 1) * D, "
                    "h.data() + (std::size_t)(t - first) * D);")]),
    ("generate-no-cache", "generate", "Runs the whole sequence through the model again for every new token",
     "main.cpp", [("        logits = m.forward({next});\n    }\n    return out;",
                   "        m.truncate(0);\n        std::vector<int> all = prompt;\n"
                   "        all.insert(all.end(), out.begin(), out.end());\n        logits = m.forward(all);\n"
                   "    }\n    return out;")]),
    ("generate-prints-stop-token", "generate", "Prints the stop token as part of the output",
     "main.cpp", [("        if (tok.is_stop(next)) {\n            if (stopped) *stopped = true;\n            break;",
                   "        if (tok.is_stop(next)) {\n            out.push_back(next);\n            break;")]),
    ("generate-cache-positions", "generate", "Numbers the positions of each new batch from 0, so tokens added to the "
     "cache later get the wrong rotary position", "model.hpp",
     [("                int p = pos_ + t;", "                int p = t;")]),
    ("sample-temperature-first", "sample", "Applies the temperature before top-p and min-p instead of last",
     "model.hpp", [("        probs(1.0f);\n        double cum = 0;", "        probs(sp.temp > 0 ? sp.temp : 1.0f);\n"
                    "        double cum = 0;"),
                   ("        probs(1.0f);\n        float limit", "        probs(sp.temp > 0 ? sp.temp : 1.0f);\n"
                    "        float limit")]),
    ("sample-top-p-stops-short", "sample", "Top-p keeps the tokens before the one that reaches p, not that one too",
     "model.hpp", [("            if (cum >= sp.top_p) { keep = k + 1; break; }",
                    "            if (cum >= sp.top_p) { keep = k > 0 ? k : 1; break; }")]),
    ("chat-runs-history-again", "chat", "Encodes the whole conversation again each turn and runs it from the start",
     "main.cpp", [("    std::string line;\n    bool first = true;", "    std::string line, convo;\n    bool first = true;"),
                  ("        std::vector<int> prompt = tok.encode(text);\n        std::printf(\"prefill %zu\\n\", "
                   "prompt.size());\n        bool stopped = false;\n"
                   "        std::vector<int> reply = generate(m, tok, prompt, n, s, &stopped);",
                   "        convo += text;\n        m.truncate(0);\n        std::vector<int> prompt = tok.encode(convo);\n"
                   "        std::printf(\"prefill %zu\\n\", prompt.size());\n        bool stopped = false;\n"
                   "        std::vector<int> reply = generate(m, tok, prompt, n, s, &stopped);\n"
                   "        convo += tok.decode(reply);")]),
    ("chat-reply-not-closed", "chat", "Starts the next turn without <|im_end|>, so the model never sees the reply end",
     "main.cpp", [('        std::string text = first ? "" : "<|im_end|>\\n";', '        std::string text = first ? "" : "\\n";')]),
    ("prefill-one-token-at-a-time", "prefill", "Runs the prompt through the model one token at a time",
     "model.hpp", [("        const int T = (int)tokens.size();\n        const int D = c.dim;\n        if (T == 0) return {};",
                    "        const int T = (int)tokens.size();\n        const int D = c.dim;\n        if (T == 0) return {};\n"
                    "        if (T > 1 && logits_for == \"last\" && stop_after < 0) {\n"
                    "            std::vector<float> l;\n"
                    "            for (int tok : tokens) l = forward({tok}, \"last\", -1);\n"
                    "            return l;\n        }")]),
]


def main():
    tmp = OUT.with_name("broken.new")
    if tmp.exists():
        shutil.rmtree(tmp)
    for name, stage, why, file, edits in BROKEN:
        folder = tmp / name
        shutil.copytree(REF, folder, ignore=shutil.ignore_patterns(".build", "__pycache__"))
        path = folder / file
        text = path.read_text(encoding="utf-8")
        for old, new in edits:
            count = text.count(old)
            if count != 1:
                raise SystemExit(f"{name}: edit found {count} times in {file}: {old[:80]!r}")
            text = text.replace(old, new)
        path.write_text(text, encoding="utf-8", newline="\n")
        (folder / "broken.json").write_text(json.dumps({"fails_stage": stage, "why": why}, indent=2) + "\n",
                                            encoding="utf-8")
    if OUT.exists():
        shutil.rmtree(OUT)
    tmp.rename(OUT)
    print(len(BROKEN), "broken solutions written")


if __name__ == "__main__":
    main()
