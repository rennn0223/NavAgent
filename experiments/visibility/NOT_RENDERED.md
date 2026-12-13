# not_rendered 物件的原因調查（2026-12-13，只查不改）

使用者要求：

- 列出 `not_rendered` 物件的數量和種類；
- 查原因（prim 被隱藏、USD 引用遺失、只有碰撞體……）；
- 只查，不改場景、不改標記。

## 數量與種類

`not_rendered` 共 **62** 個：box 42、door 6、shelf 3、table 3、chair 3、cabinet 2、barrier 2、water cooler 1。

## 查過的項目

讀的是 Isaac Sim 本機快取中的 office 場景圖層，用 Isaac 內附的 `pxr`、只用 CPU、唯讀開啟。
- 場景本體：`USD/NavAgent.usd` 的 `/World/office` 以 payload 載入 NVIDIA 的 `Isaac/6.2/Isaac/Environments/Office/office.usd`。

| 可能原因 | 結果 |
|---|---|
| prim 被隱藏（`visibility = invisible`）或停用（`active = false`） | **否**。62 個都沒有這兩個屬性；我們的 `NavAgent.usd` 對 office 只覆寫了燈光和相機，沒碰到這些物件 |
| USD 引用遺失 | **不是主因**。62 個中有 60 個和看得到的物件一樣，都是 instanceable 的 `./Props/*.usd` 參照；而且同一個資產（如 `SM_BoxPortableF`、`SM_Personenleitsystem_Band`）在兩組都有。Props 檔本身不在本機快取裡，沒辦法直接打開確認內容 |
| 只有碰撞體、沒有可視網格 | 沒有證據。物件外框是用 `default` 和 `render` purpose 算出來的，碰撞或 guide 幾何不算在內 |
| **在別的樓層** | **是，61 / 62**。這些物件的世界座標高度整個在地板（z = 0）以下，多數在 z = −3.3 到 −1 m，也就是 office 場景的下一層。機器人在 z = 0 這層，相機拍不到。只有 XY 外框和本層重疊，所以投影到巡檢影像上時，看到的是本層的地板、牆和家具 |
| 細長物件被外框誤判 | 1 / 62：`SM_Personenleitsystem_A10`（圍欄，z 0–0.98 m，在本層）。這是方法文件已記錄的限制：外框遠大於細長物件本身，比對分數 0.19。不是場景問題 |

## 62 個 not_rendered（box 以外逐一列出）

| id | 類別 | 世界高度 z (m) | 判定 |
|---|---|---|---|
| `BP_DoorB2_356` | door | -3.3 – -1.177 | 整個在地板以下 |
| `BP_DoorC_Security_350` | door | -3.3 – -1.177 | 整個在地板以下 |
| `SM_ChairOffice_A31` | chair | -3.3 – -2.115 | 整個在地板以下 |
| `SM_ChairOffice_A32` | chair | -3.3 – -2.115 | 整個在地板以下 |
| `SM_ChairOffice_A33` | chair | -3.3 – -2.115 | 整個在地板以下 |
| `SM_FileCabinet_15` | cabinet | -3.3 – -1.959 | 整個在地板以下 |
| `SM_FileCabinet_16` | cabinet | -3.3 – -1.959 | 整個在地板以下 |
| `SM_Personenleitsystem_A10` | barrier | 0.0 – 0.982 | 在本層 |
| `SM_Personenleitsystem_Band_279` | barrier | -3.3 – -2.39 | 整個在地板以下 |
| `SM_Rack1m_20` | shelf | -3.3 – -2.3 | 整個在地板以下 |
| `SM_RackA2` | shelf | -3.3 – -1.471 | 整個在地板以下 |
| `SM_RackA_27` | shelf | -3.3 – -1.471 | 整個在地板以下 |
| `SM_TableWorkSecurity7` | table | -3.3 – -2.553 | 整個在地板以下 |
| `SM_TableWorkSecurity8` | table | -3.3 – -2.553 | 整個在地板以下 |
| `SM_TableWorkSecurity9` | table | -3.3 – -2.553 | 整個在地板以下 |
| `SM_Wall_3m_door11_254` | door | -3.3 – -0.3 | 整個在地板以下 |
| `SM_Wall_3m_door12_274` | door | -3.3 – -0.3 | 整個在地板以下 |
| `SM_Wall_3m_doorElevator12_258` | door | -3.3 – -0.3 | 整個在地板以下 |
| `SM_Wall_3m_doorElevator13_259` | door | -3.3 – -0.3 | 整個在地板以下 |
| `SM_WaterCooler6_304` | water cooler | -3.3 – -2.2 | 整個在地板以下 |

box 42 個：在地板以下 42 個、本層 0 個。

## 影響

1. **L1 的 water-cooler-far**
   - 場景有兩台飲水機：
     - `SM_WaterCooler6_304` 在下一層（z −3.3 到 −2.2）；
     - `SM_WaterCooler5_381` 在本層，但巡檢沒拍到（not_covered）。
   - oracle 條件下，agent 每次都選 6_304；成功是用 XY 距離判定，所以這題的「成功」是開到**下一層那台飲水機正上方的平面位置**。
   - 依使用者指示照跑，報告中註明。
   - 這題在 L1 計成功；但從場景語意看，到達的地方本層沒有飲水機。
2. **oracle 記憶**：`objects.json` 有 1097 個物件，其中 **121 個整個在地板以下**：
   - box 45、wall 36、door 23；
   - barrier、table、chair、shelf 各 3；cabinet、pillar 各 2；water cooler 1。
   - 這些物件都會出現在 oracle 記憶和 find 結果裡。
   - 題組草稿 N2、N3 用到的 `SM_TableWorkSecurity7` 就是其中之一。
3. **可見性標記的誤判**（方法已凍結，不改；列為限制）
   - 有 19 個整個在地板以下的物件被判成 `visible`。
   - 大多是牆上的門片，z −3.3 到 −0.3，正上方剛好有本層同一道牆或門，深度對得上。
   - 另有 2 個圍欄。
   - 清單：`BP_DoorEntrance_2651`, `BP_PanicDoor4`, `BP_PanicDoor5`, `SK_DoorsOutside_Floor1`, `SK_Elevator_doors_inside`, `SK_Elevator_doors_outside`, `SM_Personenleitsystem_274`, `SM_Personenleitsystem_Band2`, `SM_Wall_3m_door13_277`, `SM_Wall_3m_doorElevator10_246`, `SM_Wall_3m_doorElevator11_247`, `SM_Wall_3m_doorElevator14_262`, `SM_Wall_3m_doorElevator15_263`, `SM_Wall_3m_doorElevator16_264`, `SM_Wall_3m_doorElevator5_236`, `SM_Wall_3m_doorElevator6_240`, `SM_Wall_3m_doorElevator7_241`, `SM_Wall_3m_doorElevator8_242`, `SM_Wall_3m_doorElevator9_243`。
4. **M2 找不到飲水機**：依使用者決定改歸 **SCENE_MISMATCH**（ground truth 中的物件在畫面上不存在）。原因是它在下一層。

## 沒有做的事

- 沒有改場景、物件清單、記憶或可見性標記。
- 是否把「不在本層」的物件從 oracle 記憶和評分中排除，屬於實驗條件的改動，要由使用者決定。

## 重現

- `usd_spec_probe.py`：比較兩組 prim 的屬性和參照。
- `usd_instance_probe.py`：比較 transform 和 `NavAgent.usd` 的覆寫。
- 這兩支都用 Isaac 內附的 `pxr` 執行（`PYTHONPATH` 指向 `extscache/omni.usd.libs-*`），只讀檔案。
