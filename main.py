"""程序入口：带子命令时走命令行，否则启动系统托盘 + 本地 Web 面板。"""

import os
import sys
import traceback

CLI_COMMANDS = {"check", "run", "login", "notify", "web", "dev", "schedule", "help", "-h", "--help"}


def _base_dir() -> str:
    env_root = os.environ.get("UESTC_ENERGY_ROOT", "").strip()
    if env_root:
        return os.path.abspath(env_root)
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    here = os.path.dirname(os.path.abspath(__file__))
    parent = os.path.dirname(here)
    if os.path.basename(here) == "app" and os.path.isdir(os.path.join(parent, "runtime")):
        return parent
    return here


def _ensure_src_path() -> None:
    if getattr(sys, "frozen", False):
        return
    here = os.path.dirname(os.path.abspath(__file__))
    src_dir = os.path.join(here, "src")
    if os.path.isdir(src_dir) and src_dir not in sys.path:
        sys.path.insert(0, src_dir)


def _startup_log(text: str) -> None:
    """启动痕迹与崩溃信息落盘到 data/logs/startup.log，避免根目录杂乱。"""
    candidates = [
        os.path.join(_base_dir(), "data", "logs"),
        os.environ.get("TEMP") or "",
    ]
    for folder in candidates:
        if not folder:
            continue
        try:
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, "startup.log"), "a", encoding="utf-8") as fh:
                fh.write(text + "\n")
            return
        except Exception:
            continue


def _report(text: str) -> None:
    _startup_log(text)
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, text, "uestc-energy 启动失败", 0x10)
            return
        except Exception:
            pass
    try:
        print(text, file=sys.stderr)
    except Exception:
        pass


def _hide_console() -> None:
    """双击启动时把附带的控制台窗口藏起来（命令行模式仍保留输出）。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        handle = ctypes.windll.kernel32.GetConsoleWindow()
        if handle:
            ctypes.windll.user32.ShowWindow(handle, 0)
    except Exception:
        pass


def _configure_stdio() -> None:
    """Ensure stdout/stderr never fail with UnicodeEncodeError on non-UTF-8 Windows consoles."""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def main() -> int:
    _configure_stdio()
    _ensure_src_path()
    argv = sys.argv[1:]
    if argv and argv[0] in {"version", "--version", "-V"}:
        from uestc_energy import __version__

        print("uestc-energy " + __version__)
        return 0

    if argv and argv[0] in CLI_COMMANDS:
        from uestc_energy.runtime.cli import main as cli_main

        return cli_main(["uestc-energy"] + argv)

    _startup_log("--- 启动 " + sys.executable + " | frozen=" + str(getattr(sys, "frozen", False)))
    try:
        from uestc_energy.runtime.app import main as app_main
    except Exception:
        _report("导入程序失败：\n" + traceback.format_exc())
        return 2
    _hide_console()
    try:
        return int(app_main() or 0)
    except Exception:
        _report("启动失败：\n" + traceback.format_exc())
        return 3


if __name__ == "__main__":
    sys.exit(main())
