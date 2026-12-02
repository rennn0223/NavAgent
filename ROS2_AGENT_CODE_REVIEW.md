# ROS 2 Agent POC — 原始碼審查稿

**結論：確認兩項 P1 問題、一項 P2 問題。一般失敗樣本未被排除於評分分母。** 本輪未修改程式或 Prompt，未連線模型。

## Standards：Log 與憑證處理

- **P1｜Log 寫入失敗仍可能顯示成功。**  
  已注入單次寫入故障重現：Harness 回傳 `TOOL_CALL` 並附帶 Log error，但 CLI 忽略 error、顯示正常預覽，單筆模式仍回傳 exit code 0。若持續寫入失敗，例外會向外拋出，整場評測中止且沒有報表。見 `ros2_agent/harness.py:64`、`ros2_agent/cli.py:69`。

- **P2｜跨來源 Redirect 可能攜帶 API Key。**  
  使用預設 `urlopen`，已在無網路連線的測試中確認：Redirect 到不同主機時仍保留 Authorization。見 `ros2_agent/providers.py:42`。

- **紀錄政策待釐清。**  
  使用者輸入與模型可見回覆未遮罩；貼入的憑證會原樣保存。目前只能主張「不主動記錄 Authorization」，不能保證「Log 不含憑證」。需先定義完整原始紀錄與敏感資訊保護的優先原則。見 `ros2_agent/harness.py:48`。

## Spec：信任邊界與評分

- **P1｜模型輸出可干擾終端顯示。**  
  非工具決策的 `message`，以及含模型欄位名稱的驗證錯誤，都會原樣輸出。已確認清屏／游標控制序列未被過濾，可干擾「未執行」提示；模型也可直接宣稱已抵達目的地。未發現能因此執行 ROS 2 或 shell。見 `ros2_agent/cli.py:66`、`ros2_agent/cli.py:77`。

**已確認符合：**

- 未發現模型覆寫 Registry 或 Fixture 的路徑。
- 任一操作非法，整筆預覽清空；順序與重複目標保留。
- `ERROR`、`TRUNCATED` 保留在評分分母。全失敗模擬仍包含全部 27 筆，準確率為 0。
- `REJECTED` 仍可取得原始分類／工具選擇的部分分數；這是評分口徑，不能解讀為有效提案或有效澄清能力。見 `ros2_agent/evaluation.py:21`。

**驗證：**既有 20 項測試通過；另以暫存資料與 mock 重現上述問題，未新增測試檔。

Standards：2 項缺陷、1 項政策限制，最高 P1；Spec：1 項缺陷，最高 P1。
