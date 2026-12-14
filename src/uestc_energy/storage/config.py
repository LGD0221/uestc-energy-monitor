"""配置与状态读写：config.json 留根目录，其余运行时文件统一收纳到 data/。"""

from __future__ import annotations

import copy
import json
import os
import shutil
import sys
import threading
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from . import secret
from .models import AppConfig

APP_DIR_NAME = "uestc-energy"

DEFAULT: dict[str, Any] = {
    "intervalMinutes": 30,
    "scheduleUnit": "minute",
    "scheduleInterval": 30,
    "thresholdYuan": 10.0,
    "repeatNotifyHours": 12,
    "channelTags": [],
    "channels": [
        {
            "tag": "qqmail",
            "type": "email",
            "smtpHost": "smtp.qq.com",
            "smtpPort": 465,
            "username": "",
            "authCode": "",
            "to": "",
            "enabled": False,
        },
    ],
    "users": [],
}

SECRET_FIELDS = {
    "channels": ("sendKey", "authCode", "token", "webhookUrl", "headers"),
}


def app_dir() -> Path:
    """应用根目录：便携版/打包版为启动器所在目录，源码运行时为仓库根目录。"""
    env_root = os.environ.get("UESTC_ENERGY_ROOT", "").strip()
    if env_root:
        return Path(env_root).resolve()
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    here = Path(__file__).resolve()
    # src/uestc_energy/storage/config.py -> parents[2] == src -> parents[3] == app/ or repo root
    if len(here.parents) >= 4 and here.parents[2].name == "src":
        root = here.parents[3]
        if root.name == "app" and (root.parent / "runtime").is_dir():
            return root.parent
        return root
    return here.parents[2]


def config_path() -> Path:
    return app_dir() / "config.json"


def data_dir() -> Path:
    return app_dir() / "data"


def logs_dir() -> Path:
    return data_dir() / "logs"


def state_path() -> Path:
    return data_dir() / "state.json"


def history_path() -> Path:
    return data_dir() / "history.db"


def migrate_legacy_files(root: Path | None = None) -> list[str]:
    """将旧版本留在根目录的 state.json / app.log / startup.log 自动迁移到 data/。"""
    base = root or app_dir()
    target_data = base / "data"
    target_logs = target_data / "logs"
    moves = [
        (base / "state.json", target_data / "state.json"),
        (base / "app.log", target_logs / "app.log"),
        (base / "startup.log", target_logs / "startup.log"),
    ]
    migrated: list[str] = []
    for src, dst in moves:
        if not src.exists() or dst.exists():
            continue
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            migrated.append(src.name)
        except Exception:
            continue
    return migrated


def _atomic_write_json(path: Path, data: dict[str, Any], tighten_perm: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    if tighten_perm:
        secret.tighten(str(path))


def _encrypt_collection(items: list[dict[str, Any]] | None, fields: tuple[str, ...]) -> list[dict[str, Any]]:
    out = []
    for item in items or []:
        item = dict(item)
        for field in fields:
            if item.get(field):
                item[field] = secret.protect(str(item[field]))
        out.append(item)
    return out


def _decrypt_collection(items: list[dict[str, Any]] | None, fields: tuple[str, ...]) -> list[dict[str, Any]]:
    out = []
    for item in items or []:
        item = dict(item)
        for field in fields:
            if item.get(field):
                try:
                    item[field] = secret.unprotect(str(item[field]))
                except ValueError:
                    item[field] = ""
        out.append(item)
    return out


def load() -> dict[str, Any]:
    """读配置；缺文件就按默认值创建，并自动迁移旧版运行时文件。"""
    migrate_legacy_files()
    path = config_path()
    if not path.exists():
        cfg = copy.deepcopy(DEFAULT)
        save(cfg, plain=True)
        return cfg
    with open(path, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    cfg = copy.deepcopy(DEFAULT)
    cfg.update(raw)
    if "scheduleInterval" not in raw:
        if "scheduleIntervalMinutes" in raw:
            cfg["scheduleInterval"] = raw["scheduleIntervalMinutes"]
        elif "intervalMinutes" in raw:
            cfg["scheduleInterval"] = raw["intervalMinutes"]
    for key, fields in SECRET_FIELDS.items():
        cfg[key] = _decrypt_collection(cfg.get(key), fields)
    return AppConfig.from_dict(cfg).to_dict()


def save(cfg: dict[str, Any], plain: bool = False) -> None:
    normalized = AppConfig.from_dict(cfg).to_dict()
    out = copy.deepcopy(normalized)
    if not plain:
        for key, fields in SECRET_FIELDS.items():
            out[key] = _encrypt_collection(out.get(key), fields)
    _atomic_write_json(config_path(), out, tighten_perm=True)


def load_state(path: Path | None = None) -> dict[str, Any]:
    if path is None:
        migrate_legacy_files()
    target = path or state_path()
    try:
        with open(target, "r", encoding="utf-8") as fh:
            data = json.load(fh)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_state(state: dict[str, Any]) -> None:
    try:
        _atomic_write_json(state_path(), state, tighten_perm=True)
    except Exception:
        pass


def mask_secret(value: str, preview_ends: bool = False) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if preview_ends and len(text) > 10:
        return text[:6] + "…" + text[-4:]
    return "••••••"


def _mask_url(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    parsed = urlparse(text)
    if parsed.scheme and parsed.netloc:
        tail = text[-4:] if len(text) > 12 else ""
        return f"{parsed.scheme}://{parsed.netloc}/…{tail}"
    return mask_secret(text, preview_ends=True)


def mask_config(cfg: dict[str, Any]) -> dict[str, Any]:
    """生成可供 Web UI 展示的脱敏配置（绝不把明文密码/密钥发给浏览器）。"""
    normalized = AppConfig.from_dict(cfg).to_dict()
    users = [dict(u) for u in normalized.get("users") or []]

    channels = []
    for ch in normalized.get("channels") or []:
        item = dict(ch)
        send_key = str(item.pop("sendKey", "") or "")
        auth_code = str(item.pop("authCode", "") or "")
        token = str(item.pop("token", "") or "")
        webhook_url = str(item.pop("webhookUrl", "") or "")
        headers = str(item.pop("headers", "") or "")
        item["hasSendKey"] = bool(send_key)
        item["hasAuthCode"] = bool(auth_code)
        item["hasToken"] = bool(token)
        item["hasWebhookUrl"] = bool(webhook_url)
        item["hasHeaders"] = bool(headers)
        ch_type = item.get("type")
        if ch_type == "serverchan":
            item["targetPreview"] = mask_secret(send_key, preview_ends=True)
        elif ch_type == "pushplus":
            preview = mask_secret(token, preview_ends=True)
            topic = str(item.get("topic") or "").strip()
            item["targetPreview"] = f"{preview}（群组 {topic}）" if (preview and topic) else preview
        elif ch_type in {"wecom", "webhook"}:
            item["targetPreview"] = _mask_url(webhook_url)
        else:
            item["targetPreview"] = item.get("username") or ""
        channels.append(item)

    return {
        "intervalMinutes": normalized["intervalMinutes"],
        "scheduleUnit": normalized["scheduleUnit"],
        "scheduleInterval": normalized["scheduleInterval"],
        "thresholdYuan": normalized["thresholdYuan"],
        "repeatNotifyHours": normalized["repeatNotifyHours"],
        "channelTags": normalized["channelTags"],
        "users": users,
        "channels": channels,
    }


class StateStore:
    """线程安全的运行状态容器：提供统一加锁、脱敏快照与原子持久化。"""

    def __init__(self, initial: dict[str, Any] | None = None, path: Path | None = None) -> None:
        self._lock = threading.RLock()
        self._path = path
        self._data: dict[str, Any] = copy.deepcopy(initial) if initial is not None else load_state(path=path)

    @property
    def lock(self) -> threading.RLock:
        return self._lock

    @property
    def data(self) -> dict[str, Any]:
        return self._data

    def snapshot(self) -> dict[str, Any]:
        """返回不含加密会话 Cookie 的状态快照，供 UI 展示。"""
        with self._lock:
            sessions = self._data.get("sessions") or {}
            users_state = copy.deepcopy(self._data.get("users") or {})
            for username, record in users_state.items():
                if isinstance(record, dict):
                    record["hasSession"] = bool(sessions.get(username))
            return {
                "lastCheckAt": self._data.get("lastCheckAt", 0),
                "users": users_state,
                "sessionUsers": sorted(sessions.keys()),
            }

    def has_session(self, username: str) -> bool:
        with self._lock:
            return bool((self._data.get("sessions") or {}).get(username))

    def reload(self) -> bool:
        """从磁盘重新加载最新状态（若文件存在），避免旧内存覆盖其他进程写入。"""
        target = self._path or state_path()
        if not target.exists():
            return False
        fresh = load_state(path=target)
        if not fresh:
            return False
        with self._lock:
            self._data.clear()
            self._data.update(fresh)
        return True

    def save(self) -> None:
        with self._lock:
            snap = copy.deepcopy(self._data)
        target = self._path or state_path()
        try:
            _atomic_write_json(target, snap, tighten_perm=True)
        except Exception:
            pass
