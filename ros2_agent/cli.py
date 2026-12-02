import argparse
import json
from pathlib import Path
import sys
from .contracts import EXIT_CODES, RESOURCES, load_json, load_registry
from .harness import Harness
from .providers import HTTPProvider, ModelConfig


def parser():
    p = argparse.ArgumentParser(description="ROS 2 Agent 0.2.0 — preview only / 僅預覽，不執行")
    p.add_argument("--provider", choices=["vllm", "ollama", "openai"], default="vllm")
    p.add_argument("--endpoint")
    p.add_argument("--model")
    p.add_argument("--timeout", type=float, default=60)
    p.add_argument("--max-tokens", type=int, default=2048)
    p.add_argument("--registry", type=Path, default=RESOURCES / "tools.json")
    p.add_argument("--fixture", type=Path, default=RESOURCES / "environment.json")
    p.add_argument("--log-dir", type=Path, default=Path("logs"))
    p.add_argument("--prompt", help="Process one independent request and exit")
    p.add_argument("--doctor", action="store_true")
    p.add_argument("--evaluate", action="store_true")
    p.add_argument("--check-validation", action="store_true", help="Run fixed validator cases without a model API")
    p.add_argument("--cases", type=Path, default=Path("data/evaluation.json"))
    return p


def config_from(args):
    ollama = args.provider == "ollama"
    return ModelConfig(provider=args.provider, endpoint=args.endpoint or ("http://127.0.0.1:11439" if ollama else "http://127.0.0.1:8001/v1"),
                       model=args.model or ("qwen3.6:35b" if ollama else "nvidia/Qwen3.8-Flash-Next-FP4-Local"),
                       timeout=args.timeout, max_tokens=args.max_tokens)


def doctor(provider, registry, environment, log_dir):
    report = {"model_configuration": provider.config.public(), "tools": list(registry), "fixture_id": environment.get("fixture_id"),
              "execution": "disabled", "model_launch": "never performed", "gpu_memory": "unknown (inspect externally before loading models)"}
    try:
        mem = Path("/proc/meminfo").read_text().splitlines()
        report["host_memory"] = [line for line in mem if line.startswith(("MemTotal:", "MemAvailable:"))]
    except OSError:
        report["host_memory"] = "unknown"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        import tempfile
        with tempfile.TemporaryFile(dir=log_dir) as probe:
            probe.write(b"audit probe")
        report["audit_storage"] = "writable"
        report["model_service"] = provider.doctor()
        available = report["model_service"]["available_models"]
        report["configured_model_available"] = any(provider.config.model in (m.get("id"), m.get("name"), m.get("model")) for m in available)
        ok = report["configured_model_available"]
    except Exception:
        report["error"] = "Audit storage or model metadata check failed"
        ok = False
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if ok else 1


def display(result):
    print("\nAgent › 本 POC 未執行任何指令 / No commands executed")
    status = result["system_status"]
    validation = result.get("validation")
    if status == "ACCEPTED":
        print("指令預覽 — 尚未執行 / PREVIEW ONLY — NOT EXECUTED")
        print("  順序僅代表提案順序；未等待導航完成。")
        for i, preview in enumerate(validation["previews"], 1):
            print(f"  {i}. {preview['command']}")
    elif status == "NO_ACTION":
        labels = {"CLARIFICATION": "需要澄清", "UNSUPPORTED": "不支援", "NO_TOOL": "無需工具"}
        decision = result["model_decision"]
        print(f"[{labels[decision]} / {decision}]")
        print(result["proposal"]["message"])
    elif status == "REJECTED":
        # Reason codes only; error records never contain model-provided keys (VAL-8).
        print("提案未通過驗證 / Proposal rejected")
        for error in validation["errors"]:
            where = "" if error["call_index"] is None else f"calls[{error['call_index']}] "
            field = "" if error["field"] is None else f" ({error['field']})"
            print(f"  {where}{error['code']}{field}")
    else:
        print(f"[{status}] {result.get('error') or 'Request failed'}")
        for code in result.get("reason_codes", []):
            print(f"  {code}")
    print()


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        registry, environment = load_registry(args.registry), load_json(args.fixture)
        provider = HTTPProvider(config_from(args))
        if args.doctor:
            return doctor(provider, registry, environment, args.log_dir)
        harness = Harness(registry, environment, provider, args.log_dir)
        if args.check_validation:
            from .evaluation import validation_report
            suite = load_json(args.cases)
            report = validation_report(suite["validation_cases"], registry, environment)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if all(row["correct"] for row in report["cases"]) else 1
        if args.evaluate:
            from .evaluation import evaluate
            report = evaluate(harness, args.cases)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if report["run_status"] == "COMPLETE" else 1
        if args.prompt is not None:
            result = harness.run(args.prompt)
            display(result)
            return EXIT_CODES[result["system_status"]]
        print("ROS 2 Agent 0.2.0 · Preview only / 不執行指令\n/help 查看說明；每筆要求獨立處理。")
        while True:
            try:
                text = input("You › ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return 0
            if not text:
                continue
            if text == "/exit":
                return 0
            if text == "/help":
                print("自然語言提出任務，例如：列出節點 / Go to kitchen then home\n/doctor 環境與服務檢查\n/model [模型名稱] 查看或切換目前服務的模型設定\n/help 說明\n/exit 離開\n不啟動模型。下一筆要求使用新模型；無多輪任務狀態。")
            elif text == "/doctor":
                doctor(provider, registry, environment, args.log_dir)
            elif text == "/model" or text.startswith("/model "):
                name = text[len("/model"):].strip()
                if name:
                    from dataclasses import replace
                    provider = HTTPProvider(replace(provider.config, model=name))
                    harness.provider = provider
                print(json.dumps(provider.config.public(), ensure_ascii=False))
            elif text.startswith("/"):
                print("未知系統指令；機器人任務請用自然語言。")
            else:
                display(harness.run(text))
    except (OSError, ValueError, TypeError, KeyError):
        print("設定、Fixture、Registry 或 Log 無效／不可存取。", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
