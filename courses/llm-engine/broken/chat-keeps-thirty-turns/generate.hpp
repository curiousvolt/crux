// Stage 11 and 13: two decisions of a program that writes text. Neither of them touches the model.
#pragma once
#include <algorithm>
#include <vector>

namespace llm {

// ------------------------------------------------------------------ stage 11: guess the next tokens

inline constexpr int kMaxGuess = 31;  // one pass runs the last token and at most this many guesses

// Looks for the last 8 tokens earlier in the text and guesses that what followed them there follows again.
class Drafter {
public:
    std::vector<int> guess(const std::vector<int>& text) {
        const int n = (int)text.size();
        for (int at = n - kMatch - 1; at >= 0; --at) {  // the latest place first
            if (!std::equal(text.end() - kMatch, text.end(), text.begin() + at)) continue;
            auto from = text.begin() + at + kMatch;
            return {from, from + std::min<std::ptrdiff_t>(kMaxGuess, text.end() - from)};
        }
        return {};
    }
    // Told after each pass: of `guessed` tokens, the first `right` were right. This design does not need it.
    void result(int guessed, int right) { (void)guessed, (void)right; }

private:
    static constexpr int kMatch = 8;
};

// ------------------------------------------------------------------ stage 13: what to forget when the chat is full

struct Room {
    int forget;  // how many of the oldest turns to forget
    bool rerun;  // true: put the turns that stay through the model again. false: move their cache rows down
};

// turns: the tokens of each earlier turn, oldest first. need: the new message plus the longest reply.
// When the window is full, keep the newest turns up to half of it and read them again.
inline Room make_room(const std::vector<int>& turns, int need, int window) {
    int kept = 0;
    for (int t : turns) kept += t;
    if (kept + need <= window) return {0, false};
    int forget = 0;
    while (forget < (int)turns.size() && ((int)turns.size() - forget > 30 || kept + need > window)) kept -= turns[forget++];
    return {forget, true};
}

}  // namespace llm
