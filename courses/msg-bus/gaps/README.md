# Bugs the tests cannot catch on this machine

These are real bugs. The tests run on x86 (Intel and AMD) with g++ on Windows, and there they do not
show up: the hardware keeps loads and stores in order, and ThreadSanitizer does not run on Windows.
They are kept here as evidence, not in `broken/`, because `crux validate` requires every broken
solution to fail.

| Folder | Bug | Why it is not caught | What would catch it |
|---|---|---|---|
| `spsc-plain-tail` | The consumer index is a plain integer that the producer reads | On x86 the producer only ever sees an old, smaller value, so it thinks the ring is fuller than it is: slower, never wrong | ThreadSanitizer (`-fsanitize=thread`) on Linux or macOS, or running on ARM |
| `fast-no-cache-line-no-cached-index` | Producer and consumer indices share a cache line, and each side reads the other's index on every call | Measured against rigtorp::SPSCQueue on the same two cores (Ryzen 7 7840HS, 10 runs): round trip 1.26 to 1.40 times rigtorp's, speed 0.64 to 0.67 times. The reference is 1.00 to 1.04 and 0.77 to 0.94, so a line between them would also fail correct code on a noisy day. The stage passes at 1.5 times. | A quieter machine with isolated cores |
| `fast-sleep-when-blocked` | Calls `sleep_for(1 microsecond)` when the ring is full or empty | With this g++ on Windows a 1 microsecond sleep returns at once, so it measured 1.04 to 1.20 times rigtorp's round trip: not slower in practice | A longer sleep, which the stage does catch |
