# ruff：已知但未修的項目

設定：`ruff.toml`，只開 E9 與 F。

- 自動修正只套用在 `navagent/{chat,cli,doctor,zh,rules_mode,mock}.py` 與 `tests/`（2026-12-22，maintenance 分支第 4 項）。修了 2 項：
  - `tests/test_chat_tty.py`：多餘的 `import re`；
  - `tests/test_install_sh.py`：一個沒有佔位符的 f-string。
- `navagent/` 其他模組沒有任何發現。
- 下表的程式屬於實驗或輔助腳本，本輪不改。`ruff.toml` 逐檔只忽略列出的規則，所以同一檔案出現其他種類的新問題仍會被抓到。

| 檔案 | 規則 | 內容 | 判斷 |
|---|---|---|---|
| `experiments/nav2_agent/run_m1.py:75, 169` | F821 | 型別註記用到 `RosNav`，但只在 `main` 內延後匯入（第 530 行） | 不影響執行：檔案有 `from __future__ import annotations`，註記不求值。延後匯入是 round 20 為了讓 --preflight 與測試不需 ROS。 |
| `experiments/memory_v2/affected_tasks.py:44` | F841 | `z` 指派後未使用 | 無害 |
| `experiments/v2.3/diag/static_replay/match.py:43` | F841 | `best` 未使用 | 無害 |
| `experiments/v2.3/diag/unstick_probe.py:92` | F841 | `moved_from` 未使用 | 無害 |
| `experiments/v2.3/r12/stall_analysis.py:80` | F841 | `why` 未使用 | 無害 |
| `experiments/v2.4/supp11/r1_offline.py:34` | F841 | `except ... as e` 的 `e` 未使用 | 無害 |
| `experiments/v2.5/posthoc/r22_posthoc.py:89` | F841 | `dist` 未使用 | 無害：`pose_at` 回傳的是另一個變數 `d` |
| `experiments/tasks/render_audit.py:15` | F401 | `math` 未使用 | 無害 |
| `experiments/v2.1_stage4/candidates.py:72` | F401 | `rclpy` 未使用 | 無害：同一段裡實際用到的是 `from rclpy.action import ...` 等子模組匯入 |
| `experiments/v2.2/diag/switch_probe.py:81` | F401 | 三個 `rclpy.qos` 名稱未使用 | 無害 |
| `experiments/v2.3/analyze_v23.py:20` | F401 | `defaultdict` 未使用 | 無害 |
| `experiments/v2.3/diag/contact_classes.py:15` | F401 | `math` 未使用 | 無害 |
| `experiments/v2.3/diag/static_replay/record.py:2` | F401 | `sys` 未使用 | 無害 |
| `experiments/v2.3/env_v1.5/approach_drive.py:17` | F401 | `math` 未使用 | 無害 |
| `experiments/v2.3/env_v1.5/compare_snaps.py:12` | F401 | `math` 未使用 | 無害 |
| `experiments/v2.3/env_v1.5_r10/amcl_replay.py:32` | F401 | `shutil` 未使用 | 無害 |
| `experiments/v2.3/env_v1.5_r10/approach_probe.py:23` | F401 | `math` 未使用 | 無害 |
| `experiments/v2.4/findref_search/search.py:28` | F401 | `navagent.rules` 未使用 | 無害 |
| `experiments/v2.4/supp11/r1_offline.py:6` | F401 | `types` 未使用 | 無害 |
| `scripts/usd_landmarks.py:142` | F401 | `pxr.Sdf` 未使用 | 無害。該行的 `# noqa:` 後面接的是說明文字而非規則代碼，ruff 因此另外印出一行警告。 |

表中「無害」的依據是讀過該行附近的程式：值沒有被使用，或匯入沒有副作用。我沒有執行這些腳本。
