"""B-3a predictions, written BEFORE measuring (pre-registration). Needs huggingface_hub (analysis only, not core).

Model: single-stream decode is memory-bandwidth bound. Bytes read per output token =
  dense linear weights of the language model (attention, linear-attention, dense MLP, norms)
  + expert weights x (experts_per_token / experts) + shared expert            (MoE only)
  + lm_head (the embedding table when tied)
  + linear-attention recurrent state, read and written once per token (fp32)
Not read per token: the input embedding and Qwen4's PLE n-gram tables (row lookups; PLE is kept in CPU memory
by vLLM), the vision tower, the MTP head (speculative decoding is off).
4B is converted to FP8 at load (--quantization fp8): its BF16 linear weights become 1 byte/param; embeddings
(tied lm_head) stay BF16.

Version 1 (nominal): bandwidth = 273 GB/s (DGX Spark spec).
Version 2 (calibrated): effective bandwidth = measured 4B decode tok/s x 4B bytes/token. ONLY the 4B measurement
is used (user decision 2026-12-13); 27B and 35B-A3B are then predicted with it.
TTFT (prefill, compute bound): no nominal compute figure is used; calibrated version scales the 4B TTFT by
active parameters per token (same prompt): TTFT_m = TTFT_4B x P_m / P_4B.
Loaded weight memory: checkpoint bytes that vLLM places on the GPU side (all but Qwen4's PLE, which it keeps on
CPU; on GB10 both are the same physical memory).

    python3 experiments/v2.1_stage2/predict.py --out predictions.json [--calibrate-4b-tok-s X --calibrate-4b-ttft-s Y]
"""
from __future__ import annotations

import argparse
import json
import re

BYTES = {"BF16": 2, "F16": 2, "F8_E4M3": 1, "F32": 4, "I64": 8}
NOMINAL_BW = 273e9
MODELS = {
    "Qwen3.5-4B (FP8 at load)": {"repo": "Qwen/Qwen3.5-4B", "fp8_at_load": True},
    "Qwen3.5-27B-FP8": {"repo": "Qwen/Qwen3.5-27B-FP8", "fp8_at_load": False},
    "Qwen4-35B-A3B-FP8": {"repo": "Qwen/Qwen4-35B-A3B-FP8", "fp8_at_load": False},
}


def category(name: str) -> str:
    if "visual" in name or "vision" in name:
        return "vision"
    if name.startswith("mtp") or ".mtp." in name:
        return "mtp"
    if ".ple." in name:
        return "ple"
    if "embed_tokens" in name:
        return "embed"
    if "lm_head" in name:
        return "lm_head"
    if re.search(r"\.experts\.", name):
        return "experts"
    if "shared_expert" in name:
        return "shared_expert"
    return "dense"


def tally(repo: str, fp8_at_load: bool) -> dict:
    from huggingface_hub import get_safetensors_metadata, hf_hub_download, model_info
    md = get_safetensors_metadata(repo)
    disk, loaded, params = {}, {}, {}
    for fm in md.files_metadata.values():
        for name, t in fm.tensors.items():
            n = 1
            for s in t.shape:
                n *= s
            c = category(name)
            b = n * BYTES[t.dtype]
            disk[c] = disk.get(c, 0) + b
            params[c] = params.get(c, 0) + n
            lb = b
            if fp8_at_load and t.dtype == "BF16" and len(t.shape) == 2 and c in ("dense", "vision", "mtp"):
                lb = n   # linear weight -> FP8
            loaded[c] = loaded.get(c, 0) + lb
    cfg = json.load(open(hf_hub_download(repo, "config.json")))
    tc = cfg.get("text_config", cfg)
    tied = bool(cfg.get("tie_word_embeddings", tc.get("tie_word_embeddings")))
    types = tc.get("layer_types") or []
    n_lin = sum(1 for x in types if x == "linear_attention")
    state = n_lin * tc["linear_num_value_heads"] * tc["linear_key_head_dim"] * tc["linear_value_head_dim"] * 4 * 2
    frac = tc["num_experts_per_tok"] / tc["num_experts"] if tc.get("num_experts") else 0.0
    head = loaded.get("embed", 0) if tied else loaded.get("lm_head", 0)
    per_tok = loaded.get("dense", 0) + loaded.get("shared_expert", 0) + frac * loaded.get("experts", 0) + head + state
    head_p = params.get("embed", 0) if tied else params.get("lm_head", 0)
    active_p = params.get("dense", 0) + params.get("shared_expert", 0) + frac * params.get("experts", 0) + head_p
    on_gpu = sum(v for k, v in loaded.items() if k != "ple")
    return {"repo": repo, "revision": model_info(repo).sha, "tied_lm_head": tied, "linear_attention_layers": n_lin,
            "experts_fraction": frac, "disk_GB": {k: round(v / 1e9, 3) for k, v in disk.items()},
            "loaded_GB": {k: round(v / 1e9, 3) for k, v in loaded.items()},
            "pred_weights_GiB": round(on_gpu / 2**30, 2), "pred_cpu_side_GiB": round(loaded.get("ple", 0) / 2**30, 2),
            "bytes_per_token_GB": round(per_tok / 1e9, 3), "state_rw_MB": round(state / 1e6, 1),
            "active_params_B": round(active_p / 1e9, 3)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--calibrate-4b-tok-s", type=float, default=None)
    ap.add_argument("--from-json", default=None, help="reuse the model tallies of an earlier output (no network)")
    ap.add_argument("--calibrate-4b-ttft-s", type=float, default=None, help="4B median TTFT, cache off")
    a = ap.parse_args(argv)
    if a.from_json:
        rows = json.load(open(a.from_json))["models"]
    else:
        rows = {k: tally(v["repo"], v["fp8_at_load"]) for k, v in MODELS.items()}
    k4 = "Qwen3.5-4B (FP8 at load)"
    bw_eff = a.calibrate_4b_tok_s * rows[k4]["bytes_per_token_GB"] * 1e9 if a.calibrate_4b_tok_s else None
    for r in rows.values():
        r["nominal_decode_tok_s"] = round(NOMINAL_BW / (r["bytes_per_token_GB"] * 1e9), 1)
        r["nominal_ms_per_token"] = round(1000 / r["nominal_decode_tok_s"], 2)
        if bw_eff:
            r["calibrated_decode_tok_s"] = round(bw_eff / (r["bytes_per_token_GB"] * 1e9), 1)
        if a.calibrate_4b_ttft_s:
            r["calibrated_ttft_s"] = round(a.calibrate_4b_ttft_s * r["active_params_B"] / rows[k4]["active_params_B"], 3)
    out = {"nominal_bandwidth_GBps": NOMINAL_BW / 1e9,
           "effective_bandwidth_GBps_from_4b": None if bw_eff is None else round(bw_eff / 1e9, 1),
           "calibration_inputs": {"4b_tok_s": a.calibrate_4b_tok_s, "4b_ttft_s": a.calibrate_4b_ttft_s},
           "models": rows}
    with open(a.out, "w") as fh:
        json.dump(out, fh, indent=1)
    for k, r in rows.items():
        print(f"{k:28s} w {r['pred_weights_GiB']:6.2f} GiB  B/tok {r['bytes_per_token_GB']:6.3f} GB  "
              f"active {r['active_params_B']:6.2f} B  nominal {r['nominal_decode_tok_s']:6.1f} tok/s"
              + (f"  calib {r.get('calibrated_decode_tok_s')} tok/s" if bw_eff else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
