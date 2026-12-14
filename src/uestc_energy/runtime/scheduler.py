"""跨平台系统定时任务管理：支持无需后台常驻的零内存定时检查模式。"""

from __future__ import annotations

import locale
import plistlib
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

from ..storage import config

TASK_NAME = "uestc-energy-monitor"
CRON_MARKER = "# uestc-energy-monitor"
MAC_LABEL = "com.uestc.energy-monitor"


def _win_creationflags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


def _decode(raw: bytes | str | None) -> str:
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw
    for enc in ("utf-8", locale.getpreferredencoding(False) or "gbk", "gbk"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors="replace")


def build_check_command(platform: str | None = None) -> list[str]:
    """构造系统定时任务要执行的单次检查命令。"""
    plat = platform or sys.platform
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).resolve()), "check"]

    main_py = config.app_dir() / "main.py"
    exe = Path(sys.executable).resolve()
    if plat == "win32":
        pythonw = exe.with_name("pythonw.exe")
        if pythonw.exists():
            exe = pythonw
    return [str(exe), str(main_py), "check"]


def _format_win_tr(cmd: list[str]) -> str:
    return " ".join(f'"{part}"' if " " in part else part for part in cmd)


def _cron_expr(interval_minutes: int) -> str:
    mins = max(1, int(interval_minutes))
    if mins < 60:
        return f"*/{mins} * * * *"
    hours = max(1, min(23, round(mins / 60)))
    return f"0 */{hours} * * *"


# ---------- Windows (schtasks) ----------

def _win_status() -> dict[str, Any]:
    cmd = build_check_command("win32")
    proc = subprocess.run(
        ["schtasks", "/Query", "/TN", TASK_NAME, "/FO", "LIST"],
        capture_output=True,
        creationflags=_win_creationflags(),
    )
    if proc.returncode != 0:
        return {
            "supported": True,
            "platform": "windows",
            "enabled": False,
            "detail": "未注册系统定时任务",
            "command": _format_win_tr(cmd),
        }
    next_run = ""
    for line in _decode(proc.stdout).splitlines():
        if ":" in line:
            key, _, val = line.partition(":")
            if any(token in key for token in ("下次运行时间", "Next Run Time")):
                next_run = val.strip()
                break
    detail = f"已注册 Windows 计划任务（下次：{next_run}）" if next_run else "已注册 Windows 计划任务"
    return {
        "supported": True,
        "platform": "windows",
        "enabled": True,
        "detail": detail,
        "command": _format_win_tr(cmd),
    }


def _win_enable(interval_minutes: int) -> dict[str, Any]:
    mins = max(1, min(1439, int(round(interval_minutes))))
    tr = _format_win_tr(build_check_command("win32"))
    proc = subprocess.run(
        ["schtasks", "/Create", "/SC", "MINUTE", "/MO", str(mins), "/TN", TASK_NAME, "/TR", tr, "/F"],
        capture_output=True,
        creationflags=_win_creationflags(),
    )
    if proc.returncode != 0:
        err = (_decode(proc.stderr) or _decode(proc.stdout) or "注册失败").strip()
        raise RuntimeError(f"注册 Windows 定时任务失败：{err}")
    status = _win_status()
    status["detail"] = f"已注册 Windows 计划任务（每 {mins} 分钟执行一次）"
    return status


def _win_disable() -> dict[str, Any]:
    proc = subprocess.run(
        ["schtasks", "/Delete", "/TN", TASK_NAME, "/F"],
        capture_output=True,
        creationflags=_win_creationflags(),
    )
    if proc.returncode != 0:
        err = (_decode(proc.stderr) or _decode(proc.stdout) or "").strip()
        if "cannot find" not in err.lower() and "找不到" not in err:
            raise RuntimeError(f"取消 Windows 定时任务失败：{err}")
    return _win_status()


# ---------- Linux (crontab) ----------

def _read_crontab() -> list[str]:
    proc = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
    if proc.returncode != 0:
        return []
    return [line for line in (proc.stdout or "").splitlines() if line.strip()]


def _write_crontab(lines: list[str]) -> None:
    content = ("\n".join(lines) + "\n") if lines else ""
    proc = subprocess.run(["crontab", "-"], input=content, capture_output=True, text=True)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "写入 crontab 失败").strip()
        raise RuntimeError(f"更新 crontab 失败：{err}")


def _linux_status() -> dict[str, Any]:
    cmd_str = shlex.join(build_check_command("linux"))
    try:
        lines = _read_crontab()
    except FileNotFoundError:
        return {
            "supported": False,
            "platform": "linux",
            "enabled": False,
            "detail": "系统未安装 crontab",
            "command": cmd_str,
        }
    matched = [line for line in lines if CRON_MARKER in line]
    return {
        "supported": True,
        "platform": "linux",
        "enabled": bool(matched),
        "detail": f"已注册 crontab：{matched[0]}" if matched else "未注册系统定时任务",
        "command": cmd_str,
    }


def _linux_enable(interval_minutes: int) -> dict[str, Any]:
    lines = [line for line in _read_crontab() if CRON_MARKER not in line]
    expr = _cron_expr(interval_minutes)
    cmd_str = shlex.join(build_check_command("linux"))
    lines.append(f"{expr} {cmd_str} {CRON_MARKER}")
    _write_crontab(lines)
    return _linux_status()


def _linux_disable() -> dict[str, Any]:
    lines = [line for line in _read_crontab() if CRON_MARKER not in line]
    _write_crontab(lines)
    return _linux_status()


# ---------- macOS (launchd) ----------

def _mac_plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{MAC_LABEL}.plist"


def _mac_status() -> dict[str, Any]:
    path = _mac_plist_path()
    cmd_str = shlex.join(build_check_command("darwin"))
    enabled = path.exists()
    return {
        "supported": True,
        "platform": "macos",
        "enabled": enabled,
        "detail": f"已注册 LaunchAgent（{path.name}）" if enabled else "未注册系统定时任务",
        "command": cmd_str,
    }


def _mac_enable(interval_minutes: int) -> dict[str, Any]:
    path = _mac_plist_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    plist = {
        "Label": MAC_LABEL,
        "ProgramArguments": build_check_command("darwin"),
        "StartInterval": max(60, int(round(interval_minutes)) * 60),
        "RunAtLoad": True,
    }
    with open(path, "wb") as fh:
        plistlib.dump(plist, fh)
    subprocess.run(["launchctl", "unload", str(path)], capture_output=True)
    proc = subprocess.run(["launchctl", "load", str(path)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"加载 LaunchAgent 失败：{(proc.stderr or proc.stdout).strip()}")
    return _mac_status()


def _mac_disable() -> dict[str, Any]:
    path = _mac_plist_path()
    if path.exists():
        subprocess.run(["launchctl", "unload", str(path)], capture_output=True)
        path.unlink(missing_ok=True)
    return _mac_status()


# ---------- Public API ----------

def get_status() -> dict[str, Any]:
    try:
        if sys.platform == "win32":
            return _win_status()
        if sys.platform == "darwin":
            return _mac_status()
        return _linux_status()
    except Exception as exc:
        return {
            "supported": False,
            "platform": sys.platform,
            "enabled": False,
            "detail": f"无法检测系统定时任务：{exc}",
            "command": "",
        }


def enable(interval_minutes: float | int = 30) -> dict[str, Any]:
    mins = max(1, int(round(float(interval_minutes or 30))))
    if sys.platform == "win32":
        return _win_enable(mins)
    if sys.platform == "darwin":
        return _mac_enable(mins)
    return _linux_enable(mins)


def disable() -> dict[str, Any]:
    if sys.platform == "win32":
        return _win_disable()
    if sys.platform == "darwin":
        return _mac_disable()
    return _linux_disable()
