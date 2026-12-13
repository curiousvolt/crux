// Stage 3 and 4: split text into pieces like Qwen's pre-tokenizer, then byte-level BPE.
#pragma once
#include <algorithm>
#include <cstdint>
#include <limits>
#include <string>
#include <unordered_map>
#include <vector>

#include "gguf.hpp"
#include "unicode_class.hpp"

namespace llm {

// ------------------------------------------------------------------ UTF-8

// Decodes UTF-8 into code points. A byte that does not start a valid sequence becomes U+FFFD... but keeps
// its byte length, so offsets still line up with the original bytes.
struct CodePoint {
    std::uint32_t cp;
    std::size_t start, len;  // where it is in the original bytes
};

inline std::vector<CodePoint> decode_utf8(const std::string& s) {
    std::vector<CodePoint> out;
    std::size_t i = 0;
    while (i < s.size()) {
        unsigned char c = (unsigned char)s[i];
        std::size_t len = c < 0x80 ? 1 : (c >> 5) == 6 ? 2 : (c >> 4) == 14 ? 3 : (c >> 3) == 30 ? 4 : 0;
        bool ok = len != 0 && i + len <= s.size();
        std::uint32_t cp = 0;
        if (ok) {
            cp = len == 1 ? c : len == 2 ? (c & 0x1F) : len == 3 ? (c & 0x0F) : (c & 0x07);
            for (std::size_t k = 1; k < len; ++k) {
                unsigned char cc = (unsigned char)s[i + k];
                if ((cc & 0xC0) != 0x80) { ok = false; break; }
                cp = (cp << 6) | (cc & 0x3F);
            }
        }
        if (!ok) { cp = 0xFFFD; len = 1; }
        out.push_back({cp, i, len});
        i += len;
    }
    return out;
}

inline void append_utf8(std::string& out, std::uint32_t cp) {
    if (cp < 0x80) {
        out += (char)cp;
    } else if (cp < 0x800) {
        out += (char)(0xC0 | (cp >> 6));
        out += (char)(0x80 | (cp & 0x3F));
    } else if (cp < 0x10000) {
        out += (char)(0xE0 | (cp >> 12));
        out += (char)(0x80 | ((cp >> 6) & 0x3F));
        out += (char)(0x80 | (cp & 0x3F));
    } else {
        out += (char)(0xF0 | (cp >> 18));
        out += (char)(0x80 | ((cp >> 12) & 0x3F));
        out += (char)(0x80 | ((cp >> 6) & 0x3F));
        out += (char)(0x80 | (cp & 0x3F));
    }
}

// ------------------------------------------------------------------ stage 3: the pre-tokenizer
//
// Qwen2's pattern, tried in this order at each position:
//   (?i:'s|'t|'re|'ve|'m|'ll|'d) | [^\r\n\p{L}\p{N}]?\p{L}+ | \p{N} | ?[^\s\p{L}\p{N}]+[\r\n]*
//   | \s*[\r\n]+ | \s+(?!\S) | \s+

inline std::vector<std::string> split_pieces(const std::string& text) {
    std::vector<CodePoint> cps = decode_utf8(text);
    const std::size_t n = cps.size();
    auto cls = [&](std::size_t k) { return k < n ? unicode_class(cps[k].cp) : -1; };
    auto cp = [&](std::size_t k) -> std::uint32_t { return k < n ? cps[k].cp : 0; };
    auto lower = [&](std::size_t k) -> std::uint32_t {
        std::uint32_t c = cp(k);
        return c >= 'A' && c <= 'Z' ? c + 32 : c;
    };
    auto is_nl = [&](std::size_t k) { return k < n && (cps[k].cp == '\r' || cps[k].cp == '\n'); };
    std::vector<std::string> pieces;
    std::size_t i = 0;
    while (i < n) {
        std::size_t end = i;
        // 1. contractions
        if (cp(i) == '\'' && i + 1 < n) {
            std::uint32_t a = lower(i + 1), b = lower(i + 2);
            if ((a == 'r' && b == 'e') || (a == 'v' && b == 'e') || (a == 'l' && b == 'l')) end = i + 3;
            else if (a == 's' || a == 't' || a == 'm' || a == 'd') end = i + 2;
        }
        // 2. an optional non-letter, non-number, non-newline, then letters
        if (end == i) {
            std::size_t k = i;
            if (cls(k) != kLetter && cls(k) != kNumber && !is_nl(k) && cls(k + 1) == kLetter) ++k;
            if (cls(k) == kLetter) {
                while (cls(k) == kLetter) ++k;
                end = k;
            }
        }
        // 3. one number
        if (end == i && cls(i) == kNumber) end = i + 1;
        // 4. an optional space, then symbols, then newlines
        if (end == i) {
            std::size_t k = i;
            if (cp(k) == ' ') ++k;
            int c = cls(k);
            if (k < n && c != kSpace && c != kLetter && c != kNumber) {
                while (k < n && cls(k) != kSpace && cls(k) != kLetter && cls(k) != kNumber) ++k;
                while (is_nl(k)) ++k;
                end = k;
            }
        }
        // 5 to 7. white space
        if (end == i && cls(i) == kSpace) {
            std::size_t k = i;
            while (cls(k) == kSpace) ++k;  // the whole run of white space: i .. k
            std::size_t last_nl = i;
            for (std::size_t j = i; j < k; ++j)
                if (is_nl(j)) last_nl = j + 1;
            if (last_nl > i) {
                end = last_nl;  // \s*[\r\n]+ ends after the last newline in the run
            } else if (k < n && k - i > 1) {
                end = k - 1;  // \s+(?!\S): leave the last space for the next word
            } else {
                end = k;  // the run reaches the end of the text, or is one character (\s+)
            }
        }
        if (end == i) end = i + 1;  // cannot happen with the pattern above, but never loop forever
        std::size_t from = cps[i].start, to = end < n ? cps[end].start : text.size();
        pieces.push_back(text.substr(from, to - from));
        i = end;
    }
    return pieces;
}

// ------------------------------------------------------------------ stage 4: byte-level BPE

// Token types in tokenizer.ggml.token_type (the same numbers as llama.cpp's LLAMA_TOKEN_TYPE_*).
constexpr int kControl = 3, kUserDefined = 4;

class Tokenizer {
public:
    explicit Tokenizer(const Gguf& g) {
        const KeyValue* model = g.find("tokenizer.ggml.model");
        const KeyValue* pre = g.find("tokenizer.ggml.pre");
        if (!model || model->s != "gpt2" || !pre || pre->s != "qwen2")
            throw std::runtime_error("this tokenizer handles byte-level BPE with Qwen2's pre-tokenizer only");
        const KeyValue& tokens = g.need("tokenizer.ggml.tokens");
        const KeyValue& types = g.need("tokenizer.ggml.token_type");
        const KeyValue& merges = g.need("tokenizer.ggml.merges");
        vocab_ = tokens.strings;
        for (std::size_t id = 0; id < vocab_.size(); ++id) {
            id_of_[vocab_[id]] = (int)id;
            int type = id < types.ints.size() ? (int)types.ints[id] : 1;
            if (type == kControl || type == kUserDefined) specials_.push_back((int)id);
        }
        std::sort(specials_.begin(), specials_.end(), [&](int a, int b) {
            return vocab_[a].size() > vocab_[b].size();  // longest first
        });
        for (std::size_t r = 0; r < merges.strings.size(); ++r) {
            const std::string& m = merges.strings[r];
            // "a b": the two parts are split at the space. A byte-level token never holds a raw space (GPT-2's table
            // turns it into U+0120) or byte 0x01, so the space is unambiguous and '\x01' is a safe separator.
            std::size_t sp = m.find(' ', 1);
            rank_[m.substr(0, sp) + '\x01' + m.substr(sp + 1)] = (int)r;
        }
        // GPT-2's byte to character table: printable bytes map to themselves, the rest to 256 and up.
        int extra = 0;
        for (int b = 0; b < 256; ++b) {
            bool keep = (b >= '!' && b <= '~') || (b >= 0xA1 && b <= 0xAC) || (b >= 0xAE && b <= 0xFF);
            std::uint32_t c = keep ? (std::uint32_t)b : 256 + extra++;
            append_utf8(byte_char_[b], c);
            char_byte_[c] = b;
        }
        eos_ = (int)g.get_uint("tokenizer.ggml.eos_token_id");
        for (int id : specials_)
            if (vocab_[id] == "<|endoftext|>") endoftext_ = id;
    }

    int vocab_size() const { return (int)vocab_.size(); }
    int eos() const { return eos_; }
    int endoftext() const { return endoftext_; }
    bool is_stop(int id) const { return id == eos_ || id == endoftext_; }
    int id_of(const std::string& text) const {
        auto it = id_of_.find(text);
        return it == id_of_.end() ? -1 : it->second;
    }

    // Text to token ids. Special tokens written in the text (such as <|im_start|>) become one token.
    std::vector<int> encode(const std::string& text) const {
        std::vector<int> out;
        std::size_t i = 0, plain = 0;
        while (i < text.size()) {
            int found = -1;
            if (text[i] == '<') {  // every special token of Qwen starts with '<'
                for (int id : specials_)
                    if (text.compare(i, vocab_[id].size(), vocab_[id]) == 0) { found = id; break; }
            }
            if (found < 0) { ++i; continue; }
            encode_plain(text.substr(plain, i - plain), out);
            out.push_back(found);
            i += vocab_[found].size();
            plain = i;
        }
        encode_plain(text.substr(plain), out);
        return out;
    }

    // Token ids back to bytes. Special tokens give their own text.
    std::string decode(const std::vector<int>& ids) const {
        std::string out;
        for (int id : ids) out += piece(id);
        return out;
    }
    std::string piece(int id) const {
        if (id < 0 || id >= (int)vocab_.size()) return "";
        if (std::find(specials_.begin(), specials_.end(), id) != specials_.end()) return vocab_[id];
        std::string out;
        for (const CodePoint& c : decode_utf8(vocab_[id])) {
            auto it = char_byte_.find(c.cp);
            if (it != char_byte_.end()) out += (char)it->second;
        }
        return out;
    }

private:
    std::vector<std::string> vocab_;
    std::unordered_map<std::string, int> id_of_;
    std::unordered_map<std::string, int> rank_;
    std::vector<int> specials_;
    std::string byte_char_[256];
    std::unordered_map<std::uint32_t, int> char_byte_;
    int eos_ = -1, endoftext_ = -1;

    void encode_plain(const std::string& text, std::vector<int>& out) const {
        for (const std::string& piece : split_pieces(text)) bpe(piece, out);
    }

    void bpe(const std::string& piece, std::vector<int>& out) const {
        std::vector<std::string> parts;
        for (unsigned char b : piece) parts.push_back(byte_char_[b]);
        for (;;) {
            int best = std::numeric_limits<int>::max();
            std::size_t at = 0;
            for (std::size_t k = 0; k + 1 < parts.size(); ++k) {
                auto it = rank_.find(parts[k] + '\x01' + parts[k + 1]);
                if (it != rank_.end() && best == std::numeric_limits<int>::max()) { best = it->second; at = k; }
            }
            if (best == std::numeric_limits<int>::max()) break;
            parts[at] += parts[at + 1];
            parts.erase(parts.begin() + (long)at + 1);
        }
        for (const std::string& p : parts) {
            auto it = id_of_.find(p);
            if (it == id_of_.end())  // cannot happen with Qwen's vocabulary, but never lose text silently
                throw std::runtime_error("the piece " + p + " is not in the vocabulary");
            out.push_back(it->second);
        }
    }
};

}  // namespace llm
