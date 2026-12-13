"""TTFT model v3 (user decision 2026-12-13): prefill is compute bound.

    TTFT_pred(N) = max( FLOPs(N) / F_eff ,  W_prefill(N) / BW_eff )

    FLOPs(N)     = 2 x (P_active - P_head) x N  +  2 x P_head      (vLLM computes logits for the last token only)
    W_prefill(N) = dense + shared expert + lm_head bytes
                   + expert bytes x touched(N),  touched(N) = 1 - (1 - k/E)^N
                   (uniform independent routing: with k/E = 8/256 and N >= 450, touched > 0.999999,
                    i.e. prefill reads essentially every expert)
    BW_eff       = 200.9 GB/s, from the 4B decode probe (B-3a calibration, unchanged)
    F_eff        = calibrated from Qwen3.5-4B ONLY: median over its replay requests of FLOPs_i / TTFT_i
                   (prefix caching off, all three rounds). Then 27B and Qwen4 are predicted.

Not modelled: attention score FLOPs (quadratic, < 2 % at N <= 1224), linear-attention scan cost, the fixed
per-request overhead (HTTP, tokenisation, scheduling, first sampling step), Qwen4's PLE row lookups in CPU memory.

Variant B (also 4B only, reported next to the main model, not a replacement): a least-squares line on the 4B
requests, TTFT = t0 + FLOPs/F_eff', separates a fixed overhead t0 from the compute rate.

This model was written AFTER the B-3a TTFT measurements were seen; it is not a blind prediction.

    python3 experiments/v2.1_stage2/ttft_model.py
"""
from __future__ import annotations

import json
import statistics as st
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = HERE.parent / "nav2_agent" / "runs" / "b3a"
K4, K27, KQ4 = "Qwen3.5-4B (FP8 at load)", "Qwen3.5-27B-FP8", "Qwen4-35B-A3B-FP8"
# measured configs, prefix caching off (on gives identical TTFT: 0 % hits)
MEASURED = {K4: ["q35_4b_pc_off"], K27: ["q35_27b_pc_off"], KQ4: ["qwen4_pc_off", "qwen4_pc_off_r2"]}
EXPERTS = {KQ4: (8, 256)}


def model_terms(r: dict, key: str) -> dict:
    lg = r["loaded_GB"]
    head_gb = lg["embed"] if r["tied_lm_head"] else lg["lm_head"]
    p_head = head_gb / 2          # BF16 head in all three
    k, e = EXPERTS.get(key, (0, 1))
    return {"p_active_B": r["active_params_B"], "p_head_B": p_head,
            "w_fixed_GB": lg.get("dense", 0) + lg.get("shared_expert", 0) + head_gb,
            "w_experts_GB": lg.get("experts", 0), "k_over_e": k / e}


def flops(t: dict, n: int) -> float:
    return 2e9 * (t["p_active_B"] - t["p_head_B"]) * n + 2e9 * t["p_head_B"]


def weight_bytes(t: dict, n: int) -> float:
    touched = 1 - (1 - t["k_over_e"]) ** n if t["k_over_e"] else 0.0
    return 1e9 * (t["w_fixed_GB"] + t["w_experts_GB"] * touched)


def rows(tag: str) -> list[dict]:
    d = json.load(open(RUNS / f"bench_{tag}.json"))
    return [r for r in d["rows"] if r["kind"] == "replay" and r.get("ttft_s")]


def main() -> int:
    pred = json.load(open(HERE / "predictions_v2_calibrated_4b.json"))
    bw = pred["effective_bandwidth_GBps_from_4b"] * 1e9
    terms = {k: model_terms(pred["models"][k], k) for k in MEASURED}
    # ---- calibration, 4B only
    r4 = [r for tag in MEASURED[K4] for r in rows(tag)]
    f_eff = st.median(flops(terms[K4], r["prompt_tokens"]) / r["ttft_s"] for r in r4)
    xs = [flops(terms[K4], r["prompt_tokens"]) for r in r4]
    ys = [r["ttft_s"] for r in r4]
    mx, my = st.mean(xs), st.mean(ys)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    t0 = my - slope * mx
    f_lin = 1 / slope
    out = {"bw_eff_GBps": bw / 1e9, "F_eff_TFLOPs_main": round(f_eff / 1e12, 1),
           "variantB": {"t0_s": round(t0, 4), "F_eff_TFLOPs": round(f_lin / 1e12, 1)},
           "calibrated_on": MEASURED[K4], "models": {}}
    for key, tags in MEASURED.items():
        t = terms[key]
        rs = [r for tag in tags for r in rows(tag)]
        ns = [r["prompt_tokens"] for r in rs]
        n_med = st.median(ns)
        comp = [flops(t, n) / f_eff for n in ns]
        mem = [weight_bytes(t, n) / bw for n in ns]
        main_p = [max(c, m) for c, m in zip(comp, mem)]
        var_p = [t0 + max(flops(t, n) / f_lin, weight_bytes(t, n) / bw) for n in ns]
        meas = [r["ttft_s"] for r in rs]
        ratio = [m / p for m, p in zip(meas, main_p)]
        ratio_b = [m / p for m, p in zip(meas, var_p)]
        out["models"][key] = {
            "configs": tags, "requests": len(rs), "prompt_tokens_median": n_med,
            "compute_s_median": round(st.median(comp), 4), "weight_read_s_median": round(st.median(mem), 4),
            "bound": "compute" if st.median(comp) >= st.median(mem) else "weight read",
            "weights_read_GB": round(weight_bytes(t, int(n_med)) / 1e9, 2),
            "pred_main_s_median": round(st.median(main_p), 4), "pred_variantB_s_median": round(st.median(var_p), 4),
            "measured_s_median": round(st.median(meas), 4),
            "measured_over_pred_main_median": round(st.median(ratio), 2),
            "measured_over_pred_variantB_median": round(st.median(ratio_b), 2),
            "old_v2_pred_s": pred["models"][key]["calibrated_ttft_s"]}
    (HERE / "ttft_model.json").write_text(json.dumps(out, indent=1) + "\n")
    print(f"F_eff (4B, median FLOPs/TTFT) = {out['F_eff_TFLOPs_main']} TFLOP/s;  variant B: t0 = {t0*1000:.1f} ms, "
          f"F = {out['variantB']['F_eff_TFLOPs']} TFLOP/s;  BW_eff = {bw/1e9:.1f} GB/s")
    for k, m in out["models"].items():
        print(f"{k:26s} N~{m['prompt_tokens_median']:.0f}  compute {m['compute_s_median']:.3f}s  "
              f"weights {m['weights_read_GB']} GB -> {m['weight_read_s_median']:.3f}s  [{m['bound']}]  "
              f"pred {m['pred_main_s_median']:.3f} / B {m['pred_variantB_s_median']:.3f}  meas {m['measured_s_median']:.3f}  "
              f"meas/pred {m['measured_over_pred_main_median']} / B {m['measured_over_pred_variantB_median']}  "
              f"(v2 pred {m['old_v2_pred_s']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
