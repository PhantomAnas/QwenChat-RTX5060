# How the profiles were tuned

The model settings in `profiles.json` were measured on a Ryzen 5 5600 / 32 GB DDR4-3200 / RTX 5060 8 GB.
The full log is in [OpenClaude-RTX5060 › docs/TUNING-LOG.md](https://github.com/PhantomAnas/OpenClaude-RTX5060/blob/main/docs/TUNING-LOG.md): it has every experiment, all the numbers and every failed attempt.

## What mattered most

- **All MoE experts on CPU (`--n-cpu-moe 40`), VRAM spent on batch size (`-ub`)**
  - prompt speed went 224 → 612 → 928 tok/s for ub 512 → 2048 → 4096
  - one expert layer on the GPU costs 0.42 GB for only ~2.5% more speed
  - overflowing VRAM into Windows "shared GPU memory" is very slow; a CUDA out-of-memory error can crash instead
- **Context is cheap:** q8_0 KV cache, and only 10 of 40 layers use full attention, so it costs ~0.85 GB VRAM per 64k tokens. 128k is the practical maximum on 8 GB.
- **`--load-mode none`** (MAX, ULTRA): experts are loaded into RAM once, giving +12% prompt speed and 2.3 GB more RAM free. Startup is slower.
- **`--spec-type ngram-mod`:** lossless speculative decoding, +70% speed when the answer repeats text already in the chat (code edits, quoting).
- **MTP draft head** (ULTRA): +36-41% writing speed. It only fits with `-ub 2048` and `--spec-draft-n-ubatch 1024`, and the Q4_0 head is used instead of Q8.
- **Threads:** `-t 5` is as fast as 6 or 12 and leaves a core free.
- **The 11 GB "engram" table** in Qwen4 is memory-mapped and only a few rows are read per token, so the model needs ~19 GB of RAM, not 31.

## Thinking levels (hard test: 6 coding tasks with hidden tests + 4 trick questions)

| Thinking | Score | Time |
|---|---|---|
| off | 8/10 | 258 s |
| low | 9/10 | 725 s |
| high | 9/10 | 925 s |
| xhigh | 8/10 | 1302 s |

Generation speed is the same at every level, so the extra time is spent thinking, not lost to a bottleneck.

In Llama Chat, every thinking option works with Qwen4 (Default, Off, Low, High, Extra High). The UI sends `enable_thinking` + `reasoning_effort` with `reasoning_control`, which the server accepts.
