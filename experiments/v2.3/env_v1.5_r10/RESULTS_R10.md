# Round 10 results: approach probes (C), N2, P2 replay, AMCL replay (E)

User decisions 2026-12-15 (round 10). None of this is part of an experiment; truth for evaluation only (NTB-6).
Formal round and predictions untouched. Restart and checks a–f: `RESTART_CHECK.md`.

## Offline replay with P2 (事後分析; reconstructed costmap, 推論)

`experiments/v2.3/diag/approach_sort_replay.py` → `diag/results_r8/approach_sort_replay.json` (ring / P columns in
`diag/RESULTS_R9.md`). P2 = path length in 1 m bins → ring → cost.

| Task / object | A (static + keepout) P2 | B (+ 360° scan near the start) P2 |
|---|---|---|
| info-desk | (−8.75,−11.10) L 5.95 d 0.44 c 95 | (−8.65,−11.05) L 5.90 d 0.43 c 96 |
| reception Inscription2 | (−1.45,−0.80) L 3.95 d 0.34 c 97 **front** | (−1.35,−0.85) L 3.85 d 0.45 c 96 **front** |
| sofa-behind Sofa9 | (−1.10,−6.90) L 1.90 d 0.44 c 95 | same |
| sofa-from-c2 / N1 Sofa8 | (1.30,−5.55) L 5.55 d 0.44 c 97 | same |
| sofa-from-c3 / N3 Sofa11 | (0.35,10.55) L 5.55 d 0.35 c 97 | = A |
| N1 / N3 Sofa6 | (−3.20,−8.30) d 0.44 c 96 | same |
| N1 / N3 Sofa7 | (−5.85,−8.50) d 0.44 c 95 | same |
| N2 Plant10 | (−1.25,−11.25) L 20.30 d 0.34 c 91 | = A |
| N2 Plant14 | (−5.80,1.20) L 5.50 d 0.30 c 94 | = A |
| N4 Plant7 / K1 Plant7 | (3.10,4.35) d 0.35 c 0 | (3.10,4.35) c 0 / (3.00,4.40) c 84 |
| N4 Plant8 / K1 Plant8 | (2.95,−4.55) c 0 / (3.15,−4.40) c 0 | (2.90,−4.65) c 88 / (3.05,−4.45) c 89 |
| N4 Personenleitsystem | (−3.40,−4.75) L 1.30 d 0.45 c 97 | same |

P2 keeps the ring order where the path lengths fall in the same 1 m bin (most objects: 0.30–0.45 m from the box, nearer
than P's 0.5 m) and switches side only where the ring-first choice needs a detour of ≥ 1 m (reception with the scan).

## C. Probes (Nav2 goals only; `approach_probe.py` → `results/approach_probe.jsonl`, `results/approach_probe_summary.json`)

| Target | Rule | Reached | Recoveries median (max) | Time median | First pose | End distance to box, truth / AMCL (median) | Truth > 1.0 m |
|---|---|---|---|---|---|---|---|
| reception (c2) | current | 1/5 | 22 (23) | 54 s | (−2.40, 0.80) behind | 1.67 / 1.76 | 4 |
| reception (c2) | P | 5/5 | 0 (6) | 23 s | (−1.30, −0.85) front | 0.55 / 0.56 | 0 |
| reception (c2) | P2 | 5/5 | 0 (6) | 26 s | (−1.35, −0.85) front | 0.51 / 0.52 | 0 |
| reception (c2) | P2 + retry 2 | 5/5 (no retry used) | 1 (6) | 31 s | (−1.35, −0.85) front | 0.50 / 0.52 | 0 |
| info-desk | current | 1/3 | 16 (17) | 228 s | (−8.05, −11.05) | 0.54 / 0.42 | 0 |
| info-desk | P | 3/3 | 7 (7) | 100 s | (−8.10/−8.05, −11.00) | 0.69 / 0.53 | 0 |
| info-desk | P2 | 3/3 | 1 (14) | 21 s | (−8.05, −11.05) | 0.75 / 0.53 | 0 |
| N2 Plant10 | P2 + retry 2 | **0/3** (6 retries used) | 21 (23) | 92 s | (−2.90, −11.20) | 3.77 / 3.52 | 3 |
| N2 Plant14 | P2 + retry 2 | 3/3 (no retry used) | 3 (20) | 49 s | (−5.80, 1.20) | 0.49 / 0.33 | 0 |
| 14 other poses | P2 | 13/14 | 1 (17) | 39 s | – | 0.58 / 0.42 | 0 |

* The one miss among the 14: sofa-from-c3 Sofa11 (P2 pose (0.00, 10.45)): Nav2 failed after 17 recoveries and 234 s, but
  the robot stood 0.67 m (truth) from the sofa. It was reached with the current rule in the round 7 re-check (1 run each).
* Truth distance > 1.0 m: **7 of 49** runs, all failed runs (4 reception current, 3 Plant10). No reached run ended
  farther than 1.0 m. The AMCL distance is smaller than the truth by up to 0.3 m at info-desk / sofas (AMCL drift).
* Minimum clearance during the drive (footprint vs object boxes) is negative in 15 runs (down to −0.5 m):
  12 against reception corner pieces (`SM_ReceptionTableCornerOutside*`, several of them across the office), whose
  axis-aligned box covers empty space, and 1 each against `SM_ReceptionTableStraight4_460`, `SM_Plant7_463` and
  `SM_Plant8`. Box overlap is not a contact measure. Contact log (PERSIST
  pairs): **no pair with impulse > 0 in any of the 49 runs**; one pair within the contact offset (reception current
  rep 3, `SM_Reception2`, separation 0.0046 m, impulse 0).
* N2: under the rule in CONDITIONS.md (P2 + retry 2, Plant10 3/3 required), Plant10 reached 0/3 → **N2 is retired
  before the formal round** ("接近點物理上不可達,v1.5 純導航複查"). The task file is not edited yet.

## E. AMCL bag + offline replay (report only; running AMCL and parameters unchanged)

Recorded with Nav2 (current rule): info-desk (start (−3, −6), 7.5 m, reached) and sofa-from-c2 (start c2 facing 90°,
12.3 m, reached); bags in the scratch directory, not committed (`amcl_record.py`). Replay (`amcl_replay.py` →
`results/amcl_replay.json`): a second AMCL with the exported running parameters plus one change, `tf_broadcast: false`,
in ROS domain 77 under `/amcl_replay` with every bag topic remapped. Live `/carter1/tf` publishers before and after every
replay: Isaac's TF publisher and `/carter1/amcl` only (no second map→odom publisher). The bag has no odometry topic
(`/carter1/odom` has no publisher); odometry is taken from the recorded `odom→base_link`. 2 repetitions each; the
repetitions differ by up to 0.09 m / 1.2° at the end (sigma_hit 0.1, sofa-from-c2).

Errors = estimate − truth (順向 along / 橫向 cross, m; heading, °), median per 1 m bin, rep 1:

| Setting | info-desk 4–5 m | 5–6 m | 6–7 m | end (7.5 m) | sofa-from-c2 4–5 m | 8–9 m | 11–12 m | end (12.3 m) |
|---|---|---|---|---|---|---|---|---|
| live AMCL (during recording) | −0.02/−0.00/−1.6 | −0.00/+0.12/+0.6 | +0.00/+0.43/+5.7 | −0.04/+0.58/+8.4 (7–8 m bin) | +0.14/−0.10/−1.9 | +0.09/−0.15/−1.3 | +0.09/+0.17/+5.4 | +0.07/+0.21/+3.1 (12 m bin) |
| baseline (running values) | −0.06/+0.12/+1.8 | −0.09/+0.32/+5.4 | −0.08/+0.50/+7.5 | +0.03/+0.53/+7.5 | +0.12/−0.03/−1.3 | +0.06/−0.11/−2.1 | +0.03/+0.23/+5.1 | +0.22/+0.13/+2.8 |
| laser_likelihood_max_dist 5 | −0.02/+0.12/+1.4 | −0.04/+0.36/+6.6 | −0.02/+0.54/+8.3 | +0.06/+0.62/+7.8 | +0.15/−0.03/−1.2 | +0.07/−0.09/−1.6 | +0.04/+0.24/+4.5 | +0.20/+0.17/+2.0 |
| laser_likelihood_max_dist 10 | −0.04/+0.13/+1.4 | −0.08/+0.32/+4.7 | −0.08/+0.51/+7.7 | +0.03/+0.58/+7.1 | +0.14/−0.00/−1.8 | +0.09/−0.10/−1.5 | +0.04/+0.20/+3.6 | +0.22/+0.17/+2.5 |
| sigma_hit 0.1 | −0.00/+0.17/+1.0 | −0.04/+0.40/+7.1 | −0.03/+0.60/+8.9 | +0.06/+0.65/+8.4 | +0.20/−0.07/−4.0 | +0.13/−0.08/−2.2 | +0.14/+0.27/+5.3 | +0.26/+0.14/+1.9 |
| alpha1–4 0.05 | −0.05/+0.05/−0.5 | −0.04/+0.11/+0.9 | −0.01/+0.18/+1.8 | +0.06/+0.19/+2.5 | +0.01/−0.05/−1.1 | −0.03/−0.10/−3.4 | −0.02/+0.15/+3.4 | +0.10/+0.08/+2.0 |
| stationary scans only | −0.03/−0.00/−0.1 | −0.03/−0.00/+0.0 | −0.02/−0.00/−0.1 | −0.00/−0.00/−0.0 | −0.03/+0.00/+0.1 | −0.03/+0.00/−1.2 | −0.01/−0.00/−0.4 | **−1.47/−2.65/−44.9** |
| combo: max_dist 5 + alpha 0.05 | −0.05/+0.05/+0.3 | −0.07/+0.15/+3.4 | −0.02/+0.25/+3.4 | +0.07/+0.25/+2.8 | +0.04/−0.02/−1.0 | +0.01/−0.13/−3.1 | −0.02/+0.15/+2.8 | +0.12/+0.07/+2.4 |

* The baseline replay reproduces the live drift (info-desk end cross +0.53 vs +0.58 live, heading +7.5° vs +8.4°): the
  drift is in AMCL's processing of the recorded scans and odometry, not in the live timing (推論 from the match).
* laser_likelihood_max_dist 2 → 5 → 10: no effect beyond repetition noise. sigma_hit 0.1: slightly worse.
* alpha1–4 0.2 → 0.05: info-desk end cross 0.53 → 0.19 m, heading 7.5° → 2.5°; sofa-from-c2 end along 0.22 → 0.10 m.
  The combination adds nothing over alpha alone.
* Stationary scans only: AMCL makes no update while driving (1–2 updates per drive), so the estimate is pure odometry,
  which is almost exact in the simulator (rounds 6/7). The first update after the 12.3 m sofa drive jumped to a wrong
  pose (−2.7 m cross, −45°): with no correction during the drive the particle cloud spreads (alpha 0.2) and the single
  scan picks a wrong mode. Not usable as is.
* Caveat: simulator odometry is nearly perfect, which favours trusting it (low alpha). On a real robot this would not
  carry over unchanged.
