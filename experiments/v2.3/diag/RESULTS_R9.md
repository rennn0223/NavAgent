# Round 9: approach order replay, 208 behaviour, contact classes (事後分析)

User decisions 2026-12-15 (round 9). Items A and F are offline; B and D are committed (6840436). C (probes) and E (AMCL
bag) were **not run**: the simulator had shut down (`sim.log` ends with "Simulation App Shutting Down" at
07:13 Taiwan time, 2026-12-15) and the round forbids restarting it.

## A. Approach order: current (ring → path → cost) vs variant P (path → ring → cost)

`approach_sort_replay.py` → `results_r8/approach_sort_replay.json`. Real `GoalValidator.approach` on the reconstructed
global costmap (A = static + keepout; B = A + one recorded 360° scan 1 m from the start; no cloud exists for c3, so B = A
there). Inference: the costmap is a reconstruction.

| Task / object | A ring | A path (P) | B ring | B path (P) |
|---|---|---|---|---|
| info-desk | (−8.65,−11.05) L 5.90 d 0.43 c 96 | (−8.70,−11.00) L 5.85 d 0.50 c 94 | same as A | same as A |
| **reception Inscription2** | (−1.45,−0.80) L 3.95 d 0.34 c 97 **front** | (−1.30,−0.85) L 3.80 d 0.50 c 93 **front** | (−2.45,0.60) L 10.67 d 0.33 c 97 **behind** | (−1.30,−0.85) L 3.80 d 0.50 c 95 **front** |
| sofa-behind Sofa9 | (−0.35,−7.15) L 2.65 d 0.33 c 97 | (−1.15,−6.85) L 1.85 d 0.49 c 94 | = | = |
| sofa-from-c2 / N1 Sofa8 | (1.75,−7.15) L 9.75 d 0.35 c 97 | (1.65,−5.50) L 5.50 d 0.47 c 95 | = | = |
| sofa-from-c3 / N3 Sofa11 | (0.35,10.55) L 5.55 d 0.35 c 97 | (0.35,10.40) L 5.40 d 0.50 c 93 | = | = |
| N1 Sofa6 | (−3.00,−8.20) L 8.20 d 0.44 c 97 | (−3.00,−8.15) L 8.15 d 0.49 c 95 | = | = |
| N1 Sofa7 | (−4.45,−8.20) L 8.20 d 0.44 c 96 | (−4.50,−8.15) L 8.15 d 0.48 c 95 | = | = |
| N2 Plant10 | (−1.25,−11.25) L 20.30 d 0.34 c 91 | (−1.10,−11.20) L 20.15 d 0.49 c 93 | = | = |
| N2 Plant14 | (−5.80,1.40) L 5.30 d 0.35 c 97 | (−5.80,1.60) L 5.10 d 0.48 c 97 | = | = |
| N3 Sofa6 | (−3.00,−8.20) L 13.20 d 0.44 c 97 | (−3.00,−8.15) L 13.15 d 0.49 c 95 | = | = |
| N3 Sofa7 | (−5.60,−8.20) L 13.20 d 0.45 c 96 | (−5.60,−8.15) L 13.15 d 0.50 c 94 | = | = |
| N4 / K1 Plant7 | (3.10,4.35) d 0.35 c 0 | (3.10,4.20) d 0.50 c 0 | c 0 / 85 (K1) | c 0 / 82 (K1) |
| N4 Plant8 | (2.90,−4.65) L 5.90 d 0.34 c 82 | (2.75,−4.60) L 5.75 d 0.50 c 81 | c 88 | (2.75,−4.65) c 84 |
| N4 Personenleitsystem | (−3.40,−4.75) L 1.30 d 0.45 c 97 | (−3.50,−5.00) L 1.08 d 0.47 c 97 | = | = |
| K1 Plant8 | (3.15,−4.40) L 4.40 d 0.35 c 0 | (3.15,−4.25) L 4.25 d 0.49 c 0 | c 91 | c 89 |

L = path length (m), d = distance to the box (m), c = max cost at base_link / body centre. Variant P keeps reception on
the visitor side in both maps; elsewhere it moves the pose to the 0.5 m ring on the robot's side (path 0.05–4.25 m
shorter), with cost equal or 1–4 lower.

## A. What happens on 208 today (已查證 from the E1 logs and `navagent/agent.py`)

* Nav2's behaviour tree retries with recoveries (~21) and then aborts. The LLM only sees `{"drive": "failed"}` from
  `wait`; the error code is never shown to it (only the STUCK log records `nav_error`).
* On the next `go_to` the LLM names an object id; the pose is computed by `GoalValidator.approach`, which excludes the
  poses that already failed for that id (within 0.5 m).
* The third goal (−2.95, 1.35) in the successful E1 episodes is the approach pose of `SM_ReceptionTableStraight4_460`
  (find rank 2): the **LLM chose the object**, the **validator chose the pose**. With ring-first ordering both sides of
  the desk are in ring 0.3, so the pose goes to the side with the shorter path from where the robot is.
* When the 2nd goal failed, the robot was either still inside the gap behind the counter (≈ (−2.9, 1.5): L8_rep1 S0,
  L8_rep2 S0/S1 → (−2.95, 1.35), success; L8_rep3 S1 chose Straight5 instead → (−2.95, 0.15), STUCK) or had been backed
  out by the recoveries to ≈ (−4.0, 3.3) (the other STUCK episodes → front-side poses (−1.45, 0.05 / 1.75), which then
  fail). STUCK rule 2 (3 failed goals within 0.15 m) ends those episodes before another try.

## F. Contact events (found) of rounds 6/7

`contact_classes.py` → `results_r8/contact_classes.json`. Truth clearance = footprint (clearance.py) to the object's
axis-aligned box at the nearest truth sample.

| Context | Events | Impulse | Min separation (m) | Truth clearance (m) | Speed (m/s) | Class |
|---|---|---|---|---|---|---|
| v1.4 / v1.5 check c, wall bump at 0.1 m/s, robot stopped | 2 + 2 | 0.0 | 0.0093–0.0100 | −0.008 / −0.012 | 0.1 → 0 | real contact (known) |
| E1 L4_rep2 S1, reception corner | 7 | 0.0 | 0.0244–0.0274 | −0.30 … −0.11 (box) | 0.06–0.65 | undetermined |
| E1 L4_rep2 S0, reception corner | 2 | 0.0 | 0.0242–0.0270 | −0.37 / −0.35 (box) | 0.05–0.07 | undetermined |
| E2 L4_rep1 S0, reception corner | 4 | 0.0 | 0.0135–0.0268 | −0.16 (box) | 0.07 | undetermined |
| E2 L4_rep2 S0, `SM_Reception2` | 1 | 0.0 | 0.0178 | −0.016 | 0.34 | undetermined |
| idle after check d, Plant12 | 2 | 0.0 | 0.0242 | 1.15 (last known pose) | – | likely artefact |

* **Every** event, including the two known real wall bumps, has impulse 0.0: `scripts/navagent_sim.py` logs only
  CONTACT_FOUND / CONTACT_LOST, and at FOUND PhysX reports shapes inside the contact offset before any impulse; the
  impulse appears in CONTACT_PERSIST events, which are skipped (已查證 in the code; the PhysX behaviour is 推論).
* The proposed definition "contact episode = impulse > 0" therefore classifies the wall bumps as near-contacts: it
  **fails the validation** with the current logs.
* The box clearances of the reception corner pieces are not reliable (the corner is not box-shaped), so these events
  cannot be classified offline.
