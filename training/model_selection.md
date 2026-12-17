# SZM AI — Base Model Selection (Tesla T4, 14.56 GiB)

## Constraint
Fine-tune on a single Colab Tesla T4 (14.56 GiB VRAM) using Unsloth 4-bit QLoRA.
Model must be:
- commercially suitable (permissive open-weight license)
- small enough to load + train in 4-bit with LoRA on 14.56 GiB

## Candidates evaluated (all loaded in 4-bit, LoRA r=8, q_proj/v_proj)

| Model | License | VRAM allocated (4-bit) | Free VRAM | Fits T4? |
|-------|---------|------------------------|-----------|----------|
| Qwen2.5-0.5B-Instruct | Apache 2.0 | 1.31 GiB | 13.24 GiB | Yes |
| Qwen2.5-1.5B-Instruct | Apache 2.0 | 2.23 GiB | 12.31 GiB | Yes |
| Qwen2.5-3B-Instruct | Apache 2.0 | 3.00 GiB | 11.54 GiB | Yes |

## Selection
**unsloth/Qwen2.5-3B-Instruct (Apache 2.0)** — strongest commercially suitable model that fits the T4, leaving ~11.5 GiB headroom for activations/optimizer during QLoRA training.

## Why not larger
Qwen2.5-7B (4-bit ~6-7 GiB allocated) would leave too little headroom for LoRA training activations + optimizer states on a 14.56 GiB T4 at a usable batch size. Qwen2.5-3B is the pragmatic maximum.

## License check
Qwen2.5 is released under **Apache 2.0** — commercially permissible, no copyleft, suitable for SZM AI product use.
