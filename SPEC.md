# ROS 2 Agent — Specification

Version: 0.2.0  
Stage: Proof of Concept (POC)

## 1. Objective

建立以自然語言為操作介面的 ROS 2 Agent，最終應用於 NVIDIA Isaac Sim 的差速驅動機器人。現階段聚焦 Agent Harness 與 Decision Engine 的設計與驗證，使 Agent 理解使用者需求並自主選擇正確的 ROS 2 工具及參數。POC 不執行實際 ROS 2 指令，也不控制機器人。

## 2. System Workflow

User Input → Agent Harness → Decision Engine ← Tool Registry → Raw Tool Proposal → Deterministic Validation → Command Preview / Clarification / Rejection → CLI Output。完整處理過程保存至 Log。

## 3. Agent Harness

Harness 是運行流程與可信程式邊界，管理使用者輸入、Context、模型呼叫、工具定義、可信環境資訊、原始模型提案、確定性驗證、指令預覽、錯誤、逾時及 Log。與 CLI、模型服務及 ROS 2 Runtime 解耦。第一版每筆自然語言要求獨立處理，不引入隱含多輪任務狀態。失敗不得自動重試或覆寫原始紀錄。

## 4. Decision Engine

負責理解任務及選擇工具與參數。結果為 TOOL_CALL（一或多個操作）、CLARIFICATION（必要資訊不足）、UNSUPPORTED（工具無法完整滿足需求）或 NO_TOOL（無需機器人工具）。不得虛構工具、環境資訊、執行結果或默默省略必要任務。不預先限制演算法，以單次模型提案作為初始 Baseline，再依實驗改善。

## 5. Tool Registry

先定義工具能力及輸入輸出，再設計 Prompt。每個工具至少包含 Tool ID、Description、Input Schema、Preconditions 及 ROS 2 Command Mapping。主要範圍為 ROS 2 環境查詢、機器人狀態查詢及高階導航。明確描述能力邊界；新增工具不應要求重寫 CLI 或 Harness。環境可由 Fixture 提供，不依賴 ROS 2 Runtime 或 Isaac Sim。

## 6. Validation and Trust Boundary

模型提案與程式驗證結果分開。確定性驗證檢查工具存在性、參數格式、環境限制及已定義前置條件。工具參數是動作的唯一事實來源；保留操作順序及重複目標；不得以模型解釋補造未提案動作。不信任模型自行宣告的權限、任務身分或環境事實。使用者描述不得直接作為感測器確認結果。預覽不得宣稱已執行或完成。驗證通過不代表語意正確，語意需獨立測試。

## 7. CLI Interface

類似 Codex CLI、Claude Code 的極簡文字介面；支援中英文自然語言，區分使用者輸入與 Agent 回應；顯示指令預覽、澄清問題或拒絕原因。預設隱藏 Debug Log、原始模型回覆與詳細 Trace。明確標示指令尚未執行。

| Command | Description |
| --- | --- |
| /doctor | 檢查環境、設定及模型連線 |
| /model | 查看或切換模型 |
| /help | 顯示使用說明 |
| /exit | 結束程式 |

Slash Commands 僅管理系統；機器人任務一律以自然語言提出。

## 8. Model Provider

以統一介面支援不同模型與推論服務。初始配置並非固定架構依賴：

| Provider | Endpoint | Model |
| --- | --- | --- |
| vLLM | http://127.0.0.1:8001/v1 | nvidia/Qwen3.8-Flash-Next-FP4-Local |
| Ollama | http://127.0.0.1:11439 | qwen3.6:35b |

啟動模型前須重新確認 Metadata、可用記憶體與服務狀態，不得未經檢查同時載入兩套模型。

## 9. Logging

每筆要求保存 User Input、Actual Prompt and Schema、Model Configuration、Visible Raw Response、Raw Tool Proposal、Validation Result、Command Preview、Latency、Usage、Errors。Usage 未提供時記為 unknown。不得保存憑證或隱藏推理。原始紀錄不得因後續驗證或錯誤覆寫。

## 10. Evaluation

固定且獨立的小型測試集涵蓋基本工具與參數、中英文與不同措辭、多操作與順序及重複目標、資訊不足與不支援、非法與合法提案。分別評估 Tool Selection Accuracy、Argument Accuracy、Clarification Accuracy、Unsupported Detection Accuracy、Invalid Proposal Rejection Rate、Valid Proposal Acceptance Rate、Latency and Usage。

模型選錯被攔截不算選擇正確；全部拒絕不構成有效系統。比較須固定測試集、工具、Prompt、輸出上限及評分方法，區分冷啟動、後續推論、錯誤與截斷。結果代表模型與服務配置的整體表現，不得直接歸因於推論框架。

## 11. Definition of Done

CLI 可操作；Agent 可依自然語言提出工具及參數；確定性驗證攔截已定義非法提案並放行合法提案；產生正確預覽但不執行；完整 Log 可追蹤分析；固定測試可重複量化；透過相容模型 API 測試時，不依賴 Isaac Sim、ROS 2 Runtime 或本地 GPU。

## 12. Engineering Principles

Separation of Concerns、Model Agnostic、Explicit Trust Boundary、Testability and Reproducibility、Minimal Dependencies、No Premature Abstraction。第一版不引入 LangGraph、Multi-Agent、RAG、額外 LLM Verifier、完整任務管理平台或 GUI。維護一份 SPEC、一份 README 與一套固定測試。先建立可操作 Baseline，再依實際失敗與實驗證據增加機制。
