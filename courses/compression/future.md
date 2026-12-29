The stages are done when their tests pass. These ideas go past what the tests can check. Each one is a real limit of this project, and a good answer when someone asks "what would you do next?" Pick one, try it, and write down what you measured.

## One number against gzip

Compress the same files with your program and with `gzip -6`, then compare the size and the time. Use a known set of files, such as the Silesia corpus or the [Canterbury corpus](https://corpus.canterbury.ac.nz/). Put both numbers in your README. Being slower in Python is expected; explain where the time goes with a profiler (`python -m cProfile`).

## Better matches

The test of stage 6 knows the cheapest list of tokens for the fixed codes. It starts at the end of the file and tries every match at every place. [Zopfli](https://github.com/google/zopfli/blob/master/src/zopfli/squeeze.c) does something like this for dynamic codes: it chooses tokens, builds the codes, and chooses again with the new costs. Try two rounds of that, and measure what they cost and what they save.

## Use every core

[pigz](https://zlib.net/pigz/) compresses one file on many cores at once, by cutting it into blocks. Try it in your program and measure the speedup.

## Fuzz your decoder

Feed your `inflate` millions of random and damaged inputs and check that it never crashes or hangs, only exits with an error. Compare its answers with `zlib` on every input. Tools such as [Atheris](https://github.com/google/atheris) do this for Python.

## A newer format

zstd and Brotli use the same ideas with better entropy coding. Read the [zstd format document](https://github.com/facebook/zstd/blob/dev/doc/zstd_compression_format.md) and decode one simple frame.
