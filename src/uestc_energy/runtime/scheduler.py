"""Windows 系统定时任务管理（schtasks）：支持无需后台常驻的零内存定时检查模式。"""

from __future__ import annotations

import locale
import subprocess
import sys
from pathlib import Path
from typing import Any

from ..storage import config

TASK_NAME = "uestc-energy-monitor"

# unit -> (schtasks /SC value, min, max, zh label)
SCHEDULE_SPECS: dict[str, tuple[str, int, int, str]] = {
    "minute": ("MINUTE", 1, 1439, "分钟"),
    "hour": ("HOURLY", 1, 23, "小时"),
    "day": ("DAILY", 1, 365, "天"),
}


def normalize_schedule(interval: float | int | None = 30, unit: str | None = "minute") -> tuple[int, str]:
    """规范化定时任务调度单位与间隔，确保符合 Windows schtasks 范围限制。"""
    norm_unit = str(unit or "minute").strip().lower()
    if norm_unit not in SCHEDULE_SPECS:
        raise ValueError(f"不支持的定时任务调度单位：{unit}（仅支持 minute / hour / day）")
    _, min_val, max_val, _ = SCHEDULE_SPECS[norm_unit]
    raw = 30 if interval in (None, "") else interval
    val = max(min_val, min(max_val, int(round(float(raw)))))
    return val, norm_unit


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


def build_check_command() -> list[str]:
    """构造 Windows 计划任务要执行的单次检查命令。"""
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).resolve()), "check"]

    root = config.app_dir()
    portable_pythonw = root / "runtime" / "pythonw.exe"
    portable_main = root / "app" / "main.py"
    if portable_pythonw.exists() and portable_main.exists():
        return [str(portable_pythonw), str(portable_main), "check"]

    main_py = root / "main.py"
    exe = Path(sys.executable).resolve()
    pythonw = exe.with_name("pythonw.exe")
    if pythonw.exists():
        exe = pythonw
    return [str(exe), str(main_py), "check"]


def _format_win_tr(cmd: list[str]) -> str:
    return " ".join(f'"{part}"' if " " in part else part for part in cmd)


def _win_status() -> dict[str, Any]:
    cmd = build_check_command()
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


def _win_enable(interval: int, unit: str = "minute") -> dict[str, Any]:
    val, norm_unit = normalize_schedule(interval, unit)
    sc, _, _, label = SCHEDULE_SPECS[norm_unit]
    tr = _format_win_tr(build_check_command())
    # 固定 TASK_NAME + /F 覆盖注册，保证系统内同时仅存在一个本应用计划任务
    proc = subprocess.run(
        ["schtasks", "/Create", "/SC", sc, "/MO", str(val), "/TN", TASK_NAME, "/TR", tr, "/F"],
        capture_output=True,
        creationflags=_win_creationflags(),
    )
    if proc.returncode != 0:
        err = (_decode(proc.stderr) or _decode(proc.stdout) or "注册失败").strip()
        raise RuntimeError(f"注册 Windows 定时任务失败：{err}")
    status = _win_status()
    status["detail"] = f"已注册 Windows 计划任务（每 {val} {label}执行一次）"
    status["unit"] = norm_unit
    status["interval"] = val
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


# ---------- Public API ----------

def get_status() -> dict[str, Any]:
    if sys.platform != "win32":
        return {
            "supported": False,
            "platform": sys.platform,
            "enabled": False,
            "detail": "仅支持 Windows 计划任务",
            "command": "",
        }
    try:
        return _win_status()
    except Exception as exc:
        return {
            "supported": False,
            "platform": "windows",
            "enabled": False,
            "detail": f"无法检测系统定时任务：{exc}",
            "command": "",
        }


def enable(interval: float | int = 30, unit: str = "minute") -> dict[str, Any]:
    if sys.platform != "win32":
        raise RuntimeError("系统定时任务仅支持 Windows 平台")
    val, norm_unit = normalize_schedule(interval, unit)
    return _win_enable(val, norm_unit)


def disable() -> dict[str, Any]:
    if sys.platform != "win32":
        raise RuntimeError("系统定时任务仅支持 Windows 平台")
    return _win_disable()
