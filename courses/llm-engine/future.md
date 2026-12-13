The stages are done when their tests pass. These ideas go past what the tests can check. Each one is a real limit of this project, and a good answer when someone asks "what would you do next?" Pick one, try it, and write down what you measured.

## Run it on the GPU

Your engine runs on the processor only. Most of the cost is reading 600 MB of weights for every token, and a graphics card reads memory several times faster. Write the matrix-vector product as a CUDA or Vulkan compute kernel and keep the weights on the card. llama.cpp's Vulkan build (`llama-b13171-bin-win-vulkan-x64.zip`, the same release the tests use) is the yardstick on the same GPU. A laptop RTX 4050 with 6 GB holds this model easily.

## Measure energy per token

Tokens per second is only half the story. On an NVIDIA card, NVML reports power and a total-energy counter; read the counter only at the start and end of a window of 10 seconds or more, because reading it often can inflate it. On the processor, Intel and AMD expose energy counters (RAPL) on Linux. Compare joules per token for your engine and llama.cpp, for prefill and for decode separately.

## Check against HF Transformers live

The tests compare with an exact float64 computation recorded once, which itself agrees with HF Transformers on the original bf16 weights to within the 8-bit rounding (`oracle/hf_check.txt`). With Python, PyTorch and Transformers installed, you could compare every layer's output live, and on any prompt.

## More models

The engine knows one family. Qwen3-1.7B and Qwen3-4B have the same layout with more layers and wider matrices: try them unchanged. Llama 3.2 1B differs in small ways (no q and k norms, a different pre-tokenizer). 4-bit weights (Q4_0, Q4_K) halve the memory read per token; implementing one of them is a good test of your dequantization code.

## Long context

The cache is kept in 32-bit floats and grows by about 230 KB per token. Store it in 16-bit floats like llama.cpp does, and measure how decode speed falls as the context grows to several thousand tokens. Then read about FlashAttention, which avoids writing the score matrix out.

## Other machines

The ratios in the speed stages come from one laptop, a Ryzen 7 7840HS, where llama.cpp picks AVX-512 kernels and your code uses AVX2. On an Intel laptop without AVX-512 the gap should shrink. On ARM (an Apple Silicon Mac, a Raspberry Pi 5, or a free ARM runner on GitHub Actions for public repositories) you would rewrite the dot product with NEON intrinsics such as `vdotq_s32`.

## Serve it

llama.cpp's server speaks an OpenAI-style HTTP API. Put a small HTTP server in front of your engine with the same `/completion` endpoint, and point the tests' llama-server client at your own program.
