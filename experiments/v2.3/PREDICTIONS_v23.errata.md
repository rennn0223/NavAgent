# PREDICTIONS_v23.md — errata (user decision 2026-12-16 round 13, item 3)

`PREDICTIONS_v23.md` is left unchanged (SHA-256 `b88017e2de75810e29f0d5eabebfab12b511686104fdeb17f4359bebcbb2de4d`,
committed a5c0c07 before the first formal episode). Two defects in that file:

1. **Table format, section 四.** A table header (`| # | 預測 | 量法 |` and its separator) appears with no rows
   immediately under the section heading, before the "最終條件下的重算" paragraph. The real N-a / N-b / N-c table
   follows later under its own header. Formatting only; no prediction is affected.
2. **N-c threshold wording.** The N-c row says "**≥ 43/48**" and, for a reduced denominator, "門檻 = ⌈0.9 × 分母⌉
   （48 時 = 43）". But ⌈0.9 × 48⌉ = 44, so the parenthesis contradicts the formula.
   - The analysis (`analyze_v23.py`, `nc_threshold`) used the bold value: 43 at denominator 48, and ⌈0.9 × denominator⌉
     only when a task leaves the denominator.
   - Result: 48/48 (no task without an S0 majority), so N-c is a hit under either reading (43 or 44).
