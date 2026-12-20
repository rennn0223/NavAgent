"""``navagent-doctor``: check what the chat front end needs, item by item. Stdlib only; never starts anything.

Required for the demo: Python >= 3.10, the navagent package with its chat modules, the two commands on PATH and a
writable log directory. The model endpoint is reported but not required: rule mode (--model rules) needs none.
``--ros`` adds the optional ROS 2 / Nav2 checks.
Only status codes are shown for the endpoint: no response body of an error and never the API key.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROS_DISTRO = "jazzy"
NAV2_VERSION = "1.3.14"
NAV2_PACKAGES = ("nav2_bringup", "nav2_msgs", "nav2_bt_navigator", "nav2_controller", "nav2_planner", "nav2_amcl")
ROS_PY = ("rclpy", "nav2_msgs", "tf2_ros", "nav_msgs", "geometry_msgs", "sensor_msgs", "lifecycle_msgs")
T = {
    "zh": {"ok": "通過", "miss": "缺少", "warn": "注意", "title": "NavAgent 環境檢查", "py": "Python 版本",
           "pkg": "navagent 套件",
           "s2t": "簡轉繁（選用）",
           "s2t_missing": "未安裝 OpenCC；模型回的簡體字會原樣顯示。要轉成繁體請執行：{cmd}",
           "s2t_other": "裝的是 {p}，不是指定的 OpenCC {want}；轉換結果可能不同。建議執行：{cmd}", "cmd": "命令", "logdir": "紀錄目錄可寫入", "ep": "模型端點",
           "ep_ok": "可連上（HTTP {code}），{n} 個模型{has}", "ep_has": "，含 {m}", "ep_not": "，不含 {m}",
           "ep_fail": "連不上：{why}。規則模式（navagent-chat --model rules）不需要模型端點；要接語言模型時才需要",
           "ep_rules": "規則模式不需要模型端點", "key": "API 金鑰環境變數 {env}", "key_set": "已設定（內容不顯示）",
           "key_unset": "未設定（本機服務通常不需要）", "skip": "略過", "ros": "ROS 2", "nav2": "Nav2 套件",
           "rospy": "ROS Python 模組", "nav2_ver": "Nav2 版本", "nav2_ver_d": "{v}（實驗用 {want}）", "sum_ok": "展示版所需項目全部通過。", "sum_bad": "有 {n} 項缺少，見上方。",
           "not_on_path": "不在 PATH 上", "not_found": "找不到，請重新安裝",
           "off_path": "已安裝在 {d}，但這個目錄不在 PATH 上",
           "path_hint": "  把這一行加到 ~/.bashrc（zsh 用 ~/.zshrc），再開一個新的終端機：",
           "path_hint2": "  （用 pipx 安裝的也可以執行 pipx ensurepath，效果相同）",
           "see": "ROS、Isaac Sim 與場景素材不由安裝腳本處理，請看 REPRODUCE.md 第 3 節。"},
    "en": {"ok": "ok", "miss": "missing", "warn": "note", "title": "NavAgent environment check", "py": "Python version",
           "pkg": "navagent package",
           "s2t": "Simplified->Traditional (optional)",
           "s2t_missing": "OpenCC not installed; Simplified Chinese from the model is shown as is. To convert, run: {cmd}",
           "s2t_other": "{p} is installed, not the pinned OpenCC {want}; output may differ. Suggested: {cmd}", "cmd": "command", "logdir": "log directory writable", "ep": "model endpoint",
           "ep_ok": "reachable (HTTP {code}), {n} model(s){has}", "ep_has": ", includes {m}", "ep_not": ", not {m}",
           "ep_fail": "not reachable: {why}. Rule mode (navagent-chat --model rules) needs no endpoint; a language model does",
           "ep_rules": "rule mode needs no model endpoint", "key": "API key variable {env}", "key_set": "set (value not shown)",
           "key_unset": "not set (local servers usually need none)", "skip": "skipped", "ros": "ROS 2",
           "nav2": "Nav2 packages", "nav2_ver": "Nav2 version", "nav2_ver_d": "{v} (experiments used {want})", "rospy": "ROS Python modules", "sum_ok": "Everything the demo needs is there.",
           "sum_bad": "{n} item(s) missing, see above.", "not_on_path": "not on PATH", "not_found": "not found; reinstall",
           "off_path": "installed in {d}, but that directory is not on PATH",
           "path_hint": "  Add this line to ~/.bashrc (zsh: ~/.zshrc) and open a new terminal:",
           "path_hint2": "  (for a pipx install, pipx ensurepath does the same)",
           "see": "ROS, Isaac Sim and the scene assets are not handled by the installer; see REPRODUCE.md section 3."},
}


def check_endpoint(endpoint: str, model: str, key_env: str, timeout_s: float = 5.0) -> tuple[bool, dict]:
    """GET <endpoint>/models. Returns (ok, info); info has code, n_models, has_model or an error class name."""
    req = urllib.request.Request(endpoint.rstrip("/") + "/models")
    key = os.environ.get(key_env, "") if key_env else ""
    if key:
        req.add_unredirected_header("Authorization", "Bearer " + key)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout_s) as resp:
            code = resp.status
            try:
                data = json.load(resp)
                ids = [m.get("id") for m in data.get("data", []) if isinstance(m, dict)]
            except (ValueError, AttributeError):
                ids = []
    except urllib.error.HTTPError as exc:
        return False, {"error": f"HTTP {exc.code}"}
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        return False, {"error": type(reason).__name__ if not isinstance(reason, str) else "URLError"}
    return True, {"code": code, "n_models": len(ids), "has_model": model in ids}


def ament_share(pkg: str) -> str | None:
    for prefix in os.environ.get("AMENT_PREFIX_PATH", "").split(os.pathsep):
        if prefix and (Path(prefix) / "share" / pkg).is_dir():
            return prefix
    return None


def package_version(pkg: str) -> str | None:
    prefix = ament_share(pkg)
    if prefix is None:
        return None
    try:
        text = (Path(prefix) / "share" / pkg / "package.xml").read_text(encoding="utf-8")
    except OSError:
        return None
    a, b = text.find("<version>"), text.find("</version>")
    return text[a + 9:b].strip() if 0 <= a < b else None


def installed_dir(cmd: str) -> str | None:
    """Where ``cmd`` is installed although PATH does not find it: next to the running doctor (pipx or install.sh
    link), $PIPX_BIN_DIR, ~/.local/bin, or the virtual environment's bin. None if nowhere."""
    cands = [os.path.dirname(os.path.abspath(sys.argv[0])) if sys.argv and sys.argv[0] else "",
             os.environ.get("PIPX_BIN_DIR", ""), os.path.join(os.path.expanduser("~"), ".local", "bin"),
             os.path.dirname(sys.executable)]
    for d in cands:
        f = os.path.join(d, cmd) if d else ""
        if f and os.path.isfile(f) and os.access(f, os.X_OK):
            return d
    return None


def zh_check(line, t) -> None:
    """Optional OpenCC (pip extra 'zh'): Simplified -> Traditional for model text on screen. Never a failure."""
    from . import zh
    pkg = zh.package()
    cmd = f"{sys.executable} -m pip install OpenCC=={zh.OPENCC_PIN}"
    if pkg is None or not zh.available():
        line("warn", t["s2t"], t["s2t_missing"].format(cmd=cmd))
    elif pkg != ("OpenCC", zh.OPENCC_PIN):
        line("warn", t["s2t"], t["s2t_other"].format(p=f"{pkg[0]} {pkg[1]}", want=zh.OPENCC_PIN, cmd=cmd))
    else:
        line(True, t["s2t"], f"{pkg[0]} {pkg[1]} ({zh.CONFIG})")


def run(args, out=print) -> int:
    t = T[args.lang]
    bad = 0

    def line(ok, name, detail=""):
        nonlocal bad
        mark = t["ok"] if ok is True else t["miss"] if ok is False else t["warn"] if ok == "warn" else t["skip"]
        if ok is False:
            bad += 1
        out(f"[{mark}] {name}" + (f"：{detail}" if args.lang == "zh" and detail else f": {detail}" if detail else ""))

    out(t["title"])
    v = sys.version_info
    line(v >= (3, 10), t["py"], f"{v.major}.{v.minor}.{v.micro}（需要 3.10 以上）" if args.lang == "zh"
         else f"{v.major}.{v.minor}.{v.micro} (needs 3.10+)")
    try:
        from importlib.metadata import PackageNotFoundError, version
        try:
            ver = version("navagent")
        except PackageNotFoundError:
            ver = "source tree"
        from . import chat, mock  # noqa: F401
        line(True, t["pkg"], f"{ver}, chat {chat.CHAT_VERSION}")
        zh_check(line, t)
    except Exception as exc:
        line(False, t["pkg"], type(exc).__name__)
    hint_dirs = []
    for cmd in ("navagent-chat", "navagent-doctor"):
        p = shutil.which(cmd)
        if p:
            line(True, f"{t['cmd']} {cmd}", p)
            continue
        where = installed_dir(cmd)
        if where is None:
            line(False, f"{t['cmd']} {cmd}", t["not_found"])
        else:
            line(False, f"{t['cmd']} {cmd}", t["off_path"].format(d=where))
            if where not in hint_dirs:
                hint_dirs.append(where)
    for d in hint_dirs:
        out(t["path_hint"])
        out(f'    export PATH="{d}:$PATH"')
        out(t["path_hint2"])
    from .chat import default_log_dir
    d = Path(args.log_dir) if args.log_dir else default_log_dir()
    try:
        d.mkdir(parents=True, exist_ok=True)
        probe = d / ".doctor_probe"
        probe.write_text("")
        probe.unlink()
        line(True, t["logdir"], str(d))
    except OSError as exc:
        line(False, t["logdir"], f"{d} ({type(exc).__name__})")
    key_set = bool(os.environ.get(args.api_key_env))
    line("warn" if not key_set else True, t["key"].format(env=args.api_key_env),
         t["key_set"] if key_set else t["key_unset"])
    if args.model == "rules":
        line(None, t["ep"], t["ep_rules"])
    elif args.skip_endpoint:
        line(None, t["ep"], args.endpoint)
    else:
        ok, info = check_endpoint(args.endpoint, args.model, args.api_key_env)
        if ok:
            has = (t["ep_has"] if info["has_model"] else t["ep_not"]).format(m=args.model)
            line(True if info["has_model"] else "warn", f"{t['ep']} {args.endpoint}",
                 t["ep_ok"].format(code=info["code"], n=info["n_models"], has=has))
        else:
            line("warn", f"{t['ep']} {args.endpoint}", t["ep_fail"].format(why=info["error"]))
    if args.ros:
        distro = os.environ.get("ROS_DISTRO")
        line(distro == ROS_DISTRO, t["ros"], f"ROS_DISTRO={distro or '-'}（需要 {ROS_DISTRO}）" if args.lang == "zh"
             else f"ROS_DISTRO={distro or '-'} (needs {ROS_DISTRO})")
        missing = [p for p in NAV2_PACKAGES if ament_share(p) is None]
        line(not missing, t["nav2"], ", ".join(missing) if missing else ", ".join(NAV2_PACKAGES))
        if not missing:
            ver = package_version("nav2_bringup")
            line(ver == NAV2_VERSION, t["nav2_ver"], t["nav2_ver_d"].format(v=ver or "?", want=NAV2_VERSION))
        import importlib.util
        miss_py = [m for m in ROS_PY if importlib.util.find_spec(m) is None]
        line(not miss_py, t["rospy"], (", ".join(miss_py) if miss_py else "ok") + f" ({sys.executable})")
        out(t["see"])
    out(t["sum_ok"] if bad == 0 else t["sum_bad"].format(n=bad))
    return 0 if bad == 0 else 1


def main(argv=None) -> int:
    from .chat import DEFAULT_KEY_ENV, DEFAULT_MODEL
    from .llm import DEFAULT_ENDPOINT
    ap = argparse.ArgumentParser(prog="navagent-doctor", description="Check what navagent-chat needs.")
    ap.add_argument("--endpoint", default=os.environ.get("NAVAGENT_LLM_ENDPOINT", DEFAULT_ENDPOINT))
    ap.add_argument("--model", default=os.environ.get("NAVAGENT_LLM_MODEL", DEFAULT_MODEL))
    ap.add_argument("--api-key-env", default=DEFAULT_KEY_ENV)
    ap.add_argument("--skip-endpoint", action="store_true", help="do not contact the model endpoint")
    ap.add_argument("--ros", action="store_true", help="also check ROS 2 Jazzy and Nav2 (optional)")
    ap.add_argument("--log-dir", default=None)
    ap.add_argument("--lang", choices=tuple(T), default="zh")
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
