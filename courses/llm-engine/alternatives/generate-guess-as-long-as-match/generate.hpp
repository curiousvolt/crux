// Stage 11 and 13: two decisions of a program that writes text. Neither of them touches the model.
#pragma once
#include <algorithm>
#include <vector>

namespace llm {

// ------------------------------------------------------------------ stage 11: guess the next tokens

inline constexpr int kMaxGuess = 31;  // one pass runs the last token and at most this many guesses

// Looks for the last tokens earlier in the text. The longer the match, the longer the guess.
class Drafter {
public:
    std::vector<int> guess(const std::vector<int>& text) {
        const int n = (int)text.size();
        for (int end = n - 1; end >= kShortest; --end) {  // the latest place first
            int match = 0;
            while (match < end && match < kMaxGuess && text[end - 1 - match] == text[n - 1 - match]) ++match;
            if (match < kShortest) continue;
            auto from = text.begin() + end;
            return {from, from + std::min({2 * match, kMaxGuess, n - end})};
        }
        return {};
    }
    // Told after each pass: of `guessed` tokens, the first `right` were right. This design does not need it.
    void result(int guessed, int right) { (void)guessed, (void)right; }

private:
    static constexpr int kShortest = 4;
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
    while (forget < (int)turns.size() && (kept > window / 2 || kept + need > window)) kept -= turns[forget++];
    return {forget, true};
}

}  // namespace llm
