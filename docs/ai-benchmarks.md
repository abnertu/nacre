# Local AI benchmark record

## Default model, 2026-12-24

These measurements replaced the default model. The goal was at least 50 tok/s and a first token within 10 seconds, in 14 GiB of device memory.

Environment: AMD RX 9060 XT 16 GiB, Ryzen 7 7700, 32 GB RAM, kernel 7.3.9, Mesa 26.3.2, Vulkan0. The candidates ran on llama.cpp build 13678, commit `8fc66207115f6d567061819b19b01c632b1d4de9`. KV cache: q8_0. Each speed is the median of three runs with a new prompt of about 7,700 tokens and 256 generated tokens.

| Model and settings | Prompt tok/s | First token | Generation tok/s | Device MiB | Tasks passed |
| --- | ---: | ---: | ---: | ---: | ---: |
| **Selected: Qwen4 35B A3B UD-IQ2_S, 48K context, 2 draft tokens** | 1,918 | 4.0 s | 110.1 | 14,148 | 24 of 24 |
| Same, no draft | 2,101 | 3.7 s | 85.7 | 13,479 | — |
| Inkling 2 Mini UD-Q3_K_XL, 32K context, no draft | 1,055 | 7.3 s | 50.0 | 13,575 | — |
| Same, 2 DSpark draft tokens | 1,034 | 7.4 s | 44.4 | 14,534 | 21 of 24 |
| Gemma 4 26B A4B QAT UD-Q4_K_XL, 32K context, no draft | 2,865 | 2.7 s | 95.0 | 14,217 | — |
| Same, 2 draft tokens | 2,860 | 2.7 s | 123.5 | 14,444 | 23 of 24 |

- Every run used batch 2048, ubatch 256 and eight CPU threads.
- Device MiB is the memory of the server process. No run moved device memory to the host.
- The tasks are 8 small Python functions with unit tests, 8 tool calls and 8 instructions in Traditional Chinese. The set is too small to rank models in general.
- Qwen4 passed the most tasks. It also fits a longer context in the goal than Gemma, which exceeds the goal with drafting.
- Drafting made Inkling slower on this GPU.
- With the selected settings, a 46,005-token prompt took 27.2 s.
- With a 4 GiB host prompt cache, a return to another conversation processed 19 tokens instead of 6,240 and took 0.3 s.
- Codex read a file through its shell tool and reported the content.
- A 64K context with drafting used 14,416 MiB, more than the 14,336 MiB goal.

### Previous default

Nacre used this model until 2026-12-24. To use it again:

1. Declare it in `programs.ai.llama.artifacts` with the values below.
2. Move an existing file from `/var/lib/llama/models/` to `/var/lib/llama/models/<name>/`. Otherwise preparation downloads it again.
3. Run `nacre ai prepare model`.

| Item | Value |
| --- | --- |
| Inventory name | `qwen3.6-35b-a3b-mxfp4-moe` |
| API ID | `Qwen3.6-35B-A3B-GGUF:MXFP4_MOE` |
| Source | `unsloth/Qwen3.6-35B-A3B-GGUF` at `a483e9e6cbd595906af30beda3187c2663a1118c` |
| File | `Qwen3.6-35B-A3B-MXFP4_MOE.gguf`, 21,706,144,736 bytes |
| SHA-256 | `2fdd20997c4d88ee25f70f500c61f8b999378d92ab055f9d450fc70d617158d3` |
| llama.cpp | `434ddbbc0e30522e897670681e503b797c12b7c1`, grammar threshold 20000 |
| Settings | Vulkan0, context 32768, GPU layers 99, CPU MoE layers 26, KV q8_0, batch 2048, ubatch 128, threads 8, parallel 1 |
| Default sampling (thinking-general) | thinking on, temperature 1.0, top-p 0.95, top-k 20, min-p 0, presence penalty 1.5, repetition penalty 1.0 |
| thinking-coding | temperature 0.6, top-p 0.95, presence penalty 0 |
| instruct | thinking off, temperature 0.7, top-p 0.8, presence penalty 1.5 |
| preserved-thinking | as thinking-coding, keeps earlier reasoning |
| Generation, 256 tokens | 20.1 tok/s (short prompt), 19.9 tok/s (7,717-token prompt) |
| Prompt processing | 151 tok/s at 7,717 tokens, 51.2 s before the first token |
| First request without a loaded model, 256 tokens | 35.2 s in total, 22 s of it load |
| Memory | 9.2 GiB of device memory, 13.9 GiB of host memory |

A 10 GiB device limit kept 26 expert layers on the CPU. That made this model slow.

## Experiment of 2026-10-06

Measurements from 2026-10-06 used synthetic prompts and checksum-verified GGUFs on the workstation below. The measurements selected a workstation profile at that time. They do not describe the current inventory defaults. Requalify settings for the current hardware and workload.

## Measurement environment

| Item | Spec |
| --- | --- |
| GPU | AMD RX 9060 XT (gfx1200), 16,304 MiB VRAM, counters from `/sys/class/drm/card1/device` |
| CPU / RAM | Ryzen 7 7700 (8C/16T), ~32 GB |
| Software | Kernel `7.2.6-arch2-1`, Mesa/Vulkan Radeon `26.2.3-1`, ROCm `7.2.4-1` |
| llama.cpp | build 10884, commit `434ddbbc0e30522e897670681e503b797c12b7c1` |
| Router | llama-swap 224 with the Nix-generated config |

`llama-bench` measured PP512, PP4096 and TG128. It compared these values:

- ROCm0 / Vulkan0.
- q8 / q4 KV.
- ubatch 64–1024 and batch 1024 / 2048.
- Threads 4 / 8.

The selected run used these settings:

- Device: Vulkan0.
- Layers: all on GPU.
- Flash attention: on.
- KV: q8.
- Batch: 2048.
- Ubatch: 512.
- Threads: 8.

With ubatch 1024, 4B PP4096 dropped from 3,277 to 2,979 tok/s. Peak VRAM increased by ~508 MiB.

## Candidate measurements

| Model | PP512 tok/s | PP4096 tok/s | TG128 tok/s | Peak GPU MiB |
| --- | ---: | ---: | ---: | ---: |
| Previous Qwen3.6 35B A3B MXFP4, ROCm, 16 GPU layers | 486 | — | 20.8 | 9,940 |
| Qwen3.5 9B Q4_K_M, Vulkan | 1,923 | 2,054 | 49.3 | ~6,667 |
| Qwen3.5 4B Q4_K_M, Vulkan | 2,568 | 3,274 | 80.3 | 4,401 |
| Qwen2.5 Coder 1.5B Q8_0, Vulkan | 6,069 | 9,039 | 145.8 | 3,090 |
| Qwen2.5 Coder 3B Q4_K_M, Vulkan | 3,295 | 4,804 | 118.4 | 3,382 |

Peaks include desktop usage. The [artifact inventory](../modules/ai/artifacts.nix) pins model identities and checksums.

- **That experiment selected 4B as the agent**: 9B missed the 50 tok/s target.
- **That experiment selected 3B for completion**: it passed all four small Python, JavaScript and Nix tests. 1.5B passed three. The set is too small to rank general coding ability.
- FIM prefixes need a language hint. Without `# Nix expression`, both models misread a Nix snippet.

## Concurrent routing and context

The following runs kept both selected models resident:

| Scenario | Agent generation | Completion generation | First content (warm) | Peak GPU |
| --- | --- | --- | --- | --- |
| 9,518-token prompt | 74.8 tok/s alone; 67.1–67.3 concurrent | 61.0–62.2 tok/s | agent 48–50 ms, completion 10–35 ms | 6,536 MiB |
| Near the old 32K limit, concurrent | 48.0–48.2 tok/s | — | cold 13.9 s | — |
| Final 16K, 15,168-token prompt, 128 tokens out | 72.4 alone; 50.2–59.9 concurrent | 60.8–84.3 tok/s | agent 50–55 ms (cold 6.71 s) | 6,263 MiB |

Speed dropped sharply near 32K. That experiment used 16K agent context and 4K completion context. Larger contexts stay configurable, at a measured cost. These final samples exceeded 50 tok/s, with little margin at long context.

That configuration declared 6,144 MiB (agent) and 3,072 MiB (completion), within its 11,264 MiB budget. Sunshine streaming was not measured. Thus these results make no claim about frame stability.

## Observations

- The previous Qwen3.6 with `enable_thinking=false` answered `17 * 23` directly. With `true`, it used all of a 256-token limit before it answered. Both decoded at ~21 tok/s. Thus thinking off did not fix slow decoding.
- The chosen 4B answered directly through the plain alias. Through the thinking alias, it answered correctly after reasoning. Repeated requests used the prompt cache again. A synthetic tool call produced the expected `lookup_symbol` call.
- The previous model only partly fit in VRAM. The gains came from fully offloaded smaller models, Vulkan on this card, flash attention and a shorter context. One slot per backend lets both models work at once.
- The original GGUF has no MTP tensors, and the target was met without MTP.

References: [Unsloth Qwen3.6](https://unsloth.ai/docs/models/qwen3.6), [Qwen3.5 4B](https://huggingface.co/Qwen/Qwen3.5-4B), [Qwen2.5 Coder 1.5B](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B), [llama.cpp HIP prompt processing](https://github.com/ggml-org/llama.cpp/issues/18823), [MTP buffers](https://github.com/ggml-org/llama.cpp/issues/26038).
