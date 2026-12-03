import argparse
import json
from pathlib import Path
import sys
from .contracts import EXIT_CODES, RESOURCES, check_registry_against_environment, load_json, load_registry
from .display import ANSI, Spinner, Terminal, cell_width
from .harness import Harness
from .providers import HTTPProvider, ModelConfig

MAX_INPUT_CHARS = 2000  # CLI-5, D7
INPUT_TOO_LONG = f"輸入超過 {MAX_INPUT_CHARS} 字元上限，未送出、未記錄。/ Input exceeds {MAX_INPUT_CHARS} characters; not sent or logged."
USAGE_EXIT_CODE = 64  # STS-1: command-line usage error


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # STS-1: usage errors exit 64 (argparse default is 2); no record is created.
        self.print_usage(sys.stderr)
        self.exit(USAGE_EXIT_CODE, f"{self.prog}: error: {message}\n")


def header(environment, config, knowledge):
    """CLI-4, ENV-2: preview-only mode, fixture and synthetic marker, provider:model, knowledge arm."""
    arm = "B（knowledge on）" if knowledge is not None else "A（knowledge off）"
    return (f"ROS 2 Agent 0.2.0 · Preview only / 僅預覽，不執行指令\n"
            f"Fixture: {environment.get('fixture_id')}（合成環境 / synthetic）· {config.provider}:{config.model} · Arm {arm}\n"
            "/help 查看說明；每筆要求獨立處理。")


def parser():
    p = _Parser(description="ROS 2 Agent 0.2.0 — preview only / 僅預覽，不執行")
    p.add_argument("--provider", choices=["vllm", "ollama", "openai"], default="vllm")
    p.add_argument("--endpoint")
    p.add_argument("--model")
    p.add_argument("--timeout", type=float, default=60)
    p.add_argument("--max-tokens", type=int, default=2048)
    # PRV-3, D4: no sampling defaults here. Unset values are not sent; --evaluate refuses to run without them.
    p.add_argument("--temperature", type=float)
    p.add_argument("--top-p", type=float)
    p.add_argument("--top-k", type=int)
    p.add_argument("--min-p", type=float)
    p.add_argument("--presence-penalty", type=float)
    p.add_argument("--repetition-penalty", type=float)
    p.add_argument("--seed", type=int)
    p.add_argument("--think", action="store_true", help="Enable model thinking (Baseline: off, sent explicitly)")
    p.add_argument("--registry", type=Path, default=RESOURCES / "tools.json")
    p.add_argument("--fixture", type=Path, default=RESOURCES / "environment.json")
    p.add_argument("--log-dir", type=Path, default=Path("logs"))
    p.add_argument("--knowledge", type=Path, help="ROS 2 knowledge file appended to the system prompt (arm B); default: none (arm A)")
    p.add_argument("--prompt", help="Process one independent request and exit")
    p.add_argument("--doctor", action="store_true")
    p.add_argument("--evaluate", action="store_true")
    p.add_argument("--check-validation", action="store_true", help="Run fixed validator cases without a model API")
    p.add_argument("--cases", type=Path, default=Path("data/evaluation.json"))
    # Evaluation runs (RUN, EXP). --seed above is the sampling seed sent to the model; ordering uses --order-seed.
    p.add_argument("--trials", type=int, default=3, help="Attempts per case and arm (k)")
    p.add_argument("--order-seed", type=int, default=0, help="Seed for shuffling the sample order")
    p.add_argument("--runs-dir", type=Path, default=Path("runs"))
    p.add_argument("--git-commit", help="Commit being evaluated; pass it in, the package never calls git")
    p.add_argument("--git-dirty", choices=["true", "false"], help="Whether the working tree has uncommitted changes")
    return p


def config_from(args):
    ollama = args.provider == "ollama"
    return ModelConfig(provider=args.provider, endpoint=args.endpoint or ("http://127.0.0.1:11439" if ollama else "http://127.0.0.1:8001/v1"),
                       model=args.model or ("qwen3.6:35b" if ollama else "nvidia/Qwen3.8-Flash-Next-FP4-Local"),
                       timeout=args.timeout, max_tokens=args.max_tokens, temperature=args.temperature, top_p=args.top_p,
                       top_k=args.top_k, min_p=args.min_p, presence_penalty=args.presence_penalty,
                       repetition_penalty=args.repetition_penalty, seed=args.seed, think=args.think)


def doctor(provider, registry, environment, log_dir):
    report, ok = doctor_report(provider, registry, environment, log_dir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if ok else 1


def doctor_report(provider, registry, environment, log_dir):
    """Read-only checks; never starts, stops or loads a model (TB-7)."""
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
    return report, ok


def doctor_lines(report):
    """CLI-6: the interactive /doctor as a short checklist; --doctor keeps the JSON report."""
    mark = lambda good: ("✓", ("green",)) if good else ("✗", ("yellow",))
    service = report.get("model_service") or {}
    rows = [
        (report.get("audit_storage") == "writable", "稽核紀錄", "可寫入" if report.get("audit_storage") == "writable" else "無法寫入"),
        (bool(service), "模型服務", report["model_configuration"]["endpoint"] if service else "無法連線"),
        (bool(report.get("configured_model_available")), "設定的模型", report["model_configuration"]["model"]
         + ("　可用" if report.get("configured_model_available") else "　服務中找不到")),
    ]
    lines = [("Doctor · " + ("全部通過" if all(r[0] for r in rows) else "有項目未通過"), ("bold",)), ("", ())]
    for good, label, detail in rows:
        symbol, styles = mark(good)
        lines.append((f"{symbol} {label}　{detail}", styles))
    lines += [(f"· 工具　{len(report['tools'])} 個", ("muted",)), (f"· 環境　{report['fixture_id']}（合成）", ("muted",)),
              ("· 執行　停用（僅預覽）；不會啟動、停止或載入模型", ("muted",))]
    return lines, all(r[0] for r in rows)


def main(argv=None):
    try:
        args = parser().parse_args(argv)
    except SystemExit as exc:  # STS-1: usage error -> 64; --help -> 0
        return exc.code
    try:
        # Startup only (HAR-1, CODE_REVIEW B2): a bad configuration, Registry, Fixture, or case file stops
        # here. Per-request failures, including audit failures, come back from Harness.run() as statuses.
        registry, environment = load_registry(args.registry), load_json(args.fixture)
        check_registry_against_environment(registry, environment)
        knowledge = args.knowledge.read_text(encoding="utf-8") if args.knowledge else None
        if knowledge is not None and not knowledge.strip():
            raise ValueError("Knowledge file is empty")  # N5: an empty file must not be labelled arm B
        provider = HTTPProvider(config_from(args))
        suite = load_json(args.cases) if args.check_validation or args.evaluate else None
    except (OSError, ValueError, TypeError, KeyError):
        print("設定、Fixture、Registry、Knowledge 或評測資料集無效／不可存取。", file=sys.stderr)
        return 1
    if args.doctor:
        return doctor(provider, registry, environment, args.log_dir)
    if args.evaluate and provider.config.missing_for_evaluation():
        # PRV-3: a formal evaluation must not depend on service or Modelfile sampling defaults.
        print("評測需要明確設定取樣參數，缺少：" + ", ".join(provider.config.missing_for_evaluation()), file=sys.stderr)
        return 64
    harness = Harness(registry, environment, provider, args.log_dir, knowledge)
    if args.check_validation or args.evaluate:
        from .evaluation import evaluate, validation_report
        try:
            if args.check_validation:
                report = validation_report(suite["validation_cases"], registry, environment)
            else:
                git_dirty = None if args.git_dirty is None else args.git_dirty == "true"
                report = evaluate(harness, args.cases, trials=args.trials, order_seed=args.order_seed, runs_dir=args.runs_dir,
                                  git_commit=args.git_commit, git_dirty=git_dirty)
        except OSError:
            print("無法建立或寫入 run 目錄。", file=sys.stderr)
            return 1
        except (ValueError, TypeError, KeyError):
            print("評測資料集格式或評測參數無效。", file=sys.stderr)
            return 1
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if args.check_validation:
            return 0 if all(row["correct"] for row in report["cases"]) else 1
        return 0 if report["run_status"] == "COMPLETE" else 1
    if args.prompt is not None:
        if len(args.prompt) > MAX_INPUT_CHARS:
            print(INPUT_TOO_LONG, file=sys.stderr)  # CLI-5: no model call, no log
            return USAGE_EXIT_CODE
        result = harness.run(args.prompt)
        print(result["display_text"])  # already committed to the audit log (LOG-6)
        return EXIT_CODES[result["system_status"]]
    term = Terminal()
    if term.fancy:
        return interactive_cards(term, harness, provider, registry, environment, knowledge, args.log_dir)
    print(header(environment, provider.config, knowledge))
    while True:
        try:
            text = input("You › ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not text:
            continue
        if len(text) > MAX_INPUT_CHARS:
            print(INPUT_TOO_LONG)  # CLI-5: rejected before the model; not a research sample
            continue
        if text == "/exit":
            return 0
        if text == "/help":
            print(HELP_TEXT)
        elif text == "/doctor":
            doctor(provider, registry, environment, args.log_dir)
        elif text == "/model" or text.startswith("/model "):
            provider = switch_model(harness, provider, text)
            print(json.dumps(provider.config.public(), ensure_ascii=False))
        elif text.startswith("/"):
            print(UNKNOWN_COMMAND)
        else:
            # Every status, AUDIT_ERROR included, is shown and the session continues.
            print("\n" + harness.run(text)["display_text"] + "\n")


HELP_TEXT = ("自然語言提出任務，例如：列出節點 / Go to kitchen then home\n/doctor 環境與服務檢查\n"
             "/model [模型名稱] 查看或切換目前服務的模型設定\n/help 說明\n/exit 離開\n不啟動模型。下一筆要求使用新模型；無多輪任務狀態。")
UNKNOWN_COMMAND = "未知系統指令；機器人任務請用自然語言。"


def switch_model(harness, provider, text):
    name = text[len("/model"):].strip()
    if name:
        from dataclasses import replace
        provider = HTTPProvider(replace(provider.config, model=name))
        harness.provider = provider
    return provider


def header_card(term, environment, config, knowledge):
    """CLI-4, CLI-6: the same facts as header(), as one card plus two hint lines."""
    arm = "Arm B（knowledge on）" if knowledge is not None else "Arm A（knowledge off）"
    waypoints = " · ".join(w["key"] for w in environment.get("waypoints", []) if isinstance(w, dict) and "key" in w)
    rows = [("NavAgent　ROS 2 指令預覽", ("bold",)), ("", ()),
            (f"模型　{config.provider}:{config.model}", ()),
            (f"環境　{environment.get('fixture_id')}（合成環境 / synthetic）" + (f" · {waypoints}" if waypoints else ""), ()),
            (f"組別　{arm}", ()),
            ("模式　Preview only · 僅預覽，不執行任何指令", ("yellow",))]
    card = term.card(rows, fit=True)
    hints = [term.paint("  輸入自然語言描述任務；只產生並記錄指令預覽。每筆獨立處理。", "muted"),
             "  " + term.paint("  ·  ", "grey").join(term.paint(k, "muted") + " " + term.paint(v, "grey") for k, v in
                                                     (("/doctor", "檢查"), ("/model", "模型"), ("/help", "說明"), ("Ctrl-C", "離開")))]
    return card + "\n" + "\n".join(hints)


def interactive_cards(term, harness, provider, registry, environment, knowledge, log_dir):
    """CLI-6: the interactive mode on a terminal. Same commands and statuses as the plain mode."""
    try:
        import readline  # noqa: F401  (stdlib line editing: arrow keys and history; absent on some platforms)
        wrap = lambda s: "\001" + s + "\002"
    except ImportError:
        wrap = lambda s: s
    prompt = (wrap(ANSI["bold"] + ANSI["cyan"]) + "› " + wrap(ANSI["reset"])) if term.color else "› "
    print("\n" + header_card(term, environment, provider.config, knowledge) + "\n")
    while True:
        try:
            text = input(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not text:
            continue
        # Replace the raw input line(s) with the user card.
        lines_used = max(1, -(-(2 + cell_width(text)) // term.columns()))
        term.stream.write("\x1b[1A\r\x1b[2K" * lines_used)
        print(term.user_card(text))
        if len(text) > MAX_INPUT_CHARS:
            print(term.note_card([(INPUT_TOO_LONG, ("yellow",))], color="yellow") + "\n")
            continue
        if text == "/exit":
            return 0
        if text == "/help":
            print(term.note_card([(line, ()) for line in HELP_TEXT.split("\n")]) + "\n")
        elif text == "/doctor":
            report, ok = doctor_report(provider, registry, environment, log_dir)
            lines, ok = doctor_lines(report)
            print(term.note_card(lines, color="green" if ok else "yellow") + "\n")
        elif text == "/model" or text.startswith("/model "):
            provider = switch_model(harness, provider, text)
            c = provider.config
            print(term.note_card([(f"provider　{c.provider}", ()), (f"model　　 {c.model}", ()),
                                  ("下一筆開始使用；不會啟動、停止或載入模型。", ("muted",))]) + "\n")
        elif text.startswith("/"):
            print(term.note_card([(UNKNOWN_COMMAND, ())]) + "\n")
        else:
            with Spinner(term):
                result = harness.run(text)
            print(term.result_card(result["system_status"], result["display_text"]) + "\n")


if __name__ == "__main__":
    sys.exit(main())
