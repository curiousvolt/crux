"""The tests' own Qwen2 pre-tokenizer, written from the pattern, and the random texts used to check it.

(?i:'s|'t|'re|'ve|'m|'ll|'d)|[^\\r\\n\\p{L}\\p{N}]?\\p{L}+|\\p{N}| ?[^\\s\\p{L}\\p{N}]+[\\r\\n]*|\\s*[\\r\\n]+|\\s+(?!\\S)|\\s+

Checked once against HF tokenizers (oracle/check_pretok.py)."""
import unicodedata

WHITE_SPACE = set([*range(0x09, 0x0E), 0x20, 0x85, 0xA0, 0x1680, *range(0x2000, 0x200B), 0x2028, 0x2029, 0x202F,
                   0x205F, 0x3000])


def is_letter(ch):
    return unicodedata.category(ch)[0] == "L"


def is_number(ch):
    return unicodedata.category(ch)[0] == "N"


def is_space(ch):
    return ord(ch) in WHITE_SPACE


def other(ch):  # [^\s\p{L}\p{N}]
    return not (is_space(ch) or is_letter(ch) or is_number(ch))


def match_at(s, i):
    """Length of the pattern's match at position i (the first alternative that matches)."""
    n = len(s)
    # (?i:'s|'t|'re|'ve|'m|'ll|'d)
    if s[i] == "'":
        for c in ("re", "ve", "ll", "s", "t", "m", "d"):
            if s[i + 1:i + 1 + len(c)].lower() == c:
                return 1 + len(c)
    # [^\r\n\p{L}\p{N}]?\p{L}+
    for start in ([i + 1] if s[i] not in "\r\n" and not is_letter(s[i]) and not is_number(s[i]) else []) + [i]:
        j = start
        while j < n and is_letter(s[j]):
            j += 1
        if j > start:
            return j - i
    # \p{N}
    if is_number(s[i]):
        return 1
    # ' ?[^\s\p{L}\p{N}]+[\r\n]*'
    for start in ([i + 1] if s[i] == " " else []) + [i]:
        j = start
        while j < n and other(s[j]):
            j += 1
        if j > start:
            while j < n and s[j] in "\r\n":
                j += 1
            return j - i
    # \s*[\r\n]+  (greedy \s*, then back off until [\r\n]+ can match)
    k = i
    while k < n and is_space(s[k]):
        k += 1
    for j in range(k, i - 1, -1):
        m = j
        while m < n and s[m] in "\r\n":
            m += 1
        if m > j:
            return m - i
    # \s+(?!\S)
    for j in range(k, i, -1):
        if j == n or is_space(s[j]):
            return j - i
    # \s+
    if k > i:
        return k - i
    return 1


def split(s):
    out, i = [], 0
    while i < len(s):
        m = match_at(s, i)
        out.append(s[i:i + m])
        i += m
    return out


# ------------------------------------------------------------------ random texts

POOLS = [
    "abcdefghijklmnopqrstuvwxyz", "ABCDEFGHIJKLMNOPQRSTUVWXYZ", "0123456789", "      ", "\n\n\r\t",
    ".,;:!?-_()[]{}<>/\\|@#$%^&*+=~`\"", "''''", "éèüñçßÅ",
    "你好世界中文字", "あいうカタ", "абвГД",
    " 　 ", "½²٣Ⅷ", "\U0001F600\U0001F680❤—…",
]
WORDS = ["the", "The", " and", "I'm", "don't", "WE'LL", "they've", "it's", "you'd", "'S", "hello", "world",
         "2026", "3.14", "x=1", "  ", "\n", " \n ", "\r\n", "\t", "...", "!!", " -", "naïve", "日本語"]


def random_text(rng, n=None):
    n = n or rng.randrange(1, 60)
    parts = []
    for _ in range(n):
        if rng.random() < 0.5:
            parts.append(rng.choice(WORDS))
        else:
            pool = rng.choice(POOLS)
            parts.append("".join(rng.choice(pool) for _ in range(rng.randrange(1, 5))))
    return "".join(parts)
