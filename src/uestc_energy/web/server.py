"""基于标准库 ThreadingHTTPServer 的本地 REST + SSE + 静态资源服务。"""

from __future__ import annotations

import copy
import json
import logging
import os
import queue
import secrets
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from .. import __version__
from ..core import browser_login, notify
from ..core.client import Client
from ..runtime import monitor as monitor_mod, scheduler, updater
from ..storage import config, log as log_mod, migration
from ..storage.history import HistoryStore
from ..storage.models import split_tags

STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".json": "application/json; charset=utf-8",
}


class EventHub:
    """SSE 事件广播中心：将状态、倒计时与日志推送到所有已连接的浏览器标签页。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: list[queue.Queue[tuple[str, dict[str, Any]]]] = []
        self._closed = False

    def publish(self, event_type: str, payload: dict[str, Any]) -> None:
        with self._lock:
            if self._closed:
                return
            subs = list(self._subscribers)
        for sub in subs:
            try:
                sub.put_nowait((event_type, payload))
            except queue.Full:
                try:
                    sub.get_nowait()
                    sub.put_nowait((event_type, payload))
                except Exception:
                    pass

    def subscribe(self) -> queue.Queue[tuple[str, dict[str, Any]]]:
        sub: queue.Queue[tuple[str, dict[str, Any]]] = queue.Queue(maxsize=200)
        with self._lock:
            self._subscribers.append(sub)
        return sub

    def unsubscribe(self, sub: queue.Queue[tuple[str, dict[str, Any]]]) -> None:
        with self._lock:
            if sub in self._subscribers:
                self._subscribers.remove(sub)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            subs = list(self._subscribers)
        for sub in subs:
            try:
                sub.put_nowait(("__close__", {}))
            except Exception:
                pass


class _EventLogHandler(logging.Handler):
    def __init__(self, hub: EventHub) -> None:
        super().__init__()
        self.hub = hub

    def emit(self, record: logging.LogRecord) -> None:
        try:
            ts = time.strftime("%H:%M:%S", time.localtime(record.created))
            msg = record.getMessage()
            self.hub.publish("log", {
                "ts": ts,
                "level": record.levelname,
                "message": msg,
                "line": f"{ts} {msg}",
            })
        except Exception:
            pass


class AppRuntime:
    """应用核心运行时：统一协调配置、状态、历史统计、后台监控、登录与定时任务。"""

    def __init__(
        self,
        cfg: dict[str, Any] | None = None,
        state_store: config.StateStore | None = None,
        history_store: HistoryStore | None = None,
        on_quit: Callable[[], None] | None = None,
    ) -> None:
        config.migrate_legacy_files()
        log_mod.setup_logging(config.logs_dir())
        self._cfg_lock = threading.RLock()
        self._cfg: dict[str, Any] = copy.deepcopy(cfg) if cfg is not None else config.load()
        self.state_store = state_store if state_store is not None else config.StateStore()
        self.history_store = history_store if history_store is not None else HistoryStore()
        self.event_hub = EventHub()
        self._log_handler = _EventLogHandler(self.event_hub)
        log_mod.get_logger().addHandler(self._log_handler)

        self._monitor_lock = threading.Lock()
        self._monitor: monitor_mod.Monitor | None = None
        self._browser_login_lock = threading.Lock()
        self._browser_login_cancel: threading.Event | None = None
        self._update_lock = threading.Lock()
        self._update_cancel: threading.Event | None = None
        self._update_state: dict[str, Any] = {
            "status": "idle",
            "progress": 0,
            "downloadedBytes": 0,
            "totalBytes": 0,
            "message": "",
            "error": "",
            "latest": None,
        }
        self._on_quit = on_quit

    def close(self) -> None:
        self.cancel_browser_login()
        with self._update_lock:
            if self._update_cancel:
                self._update_cancel.set()
        self.stop_monitor(silent=True)
        log_mod.get_logger().removeHandler(self._log_handler)
        self.event_hub.close()

    def log(self, message: str) -> None:
        log_mod.emit(message)

    def _reload_cfg_locked(self) -> None:
        """在修改或读取前从磁盘重新加载配置（若配置文件已存在）。"""
        if config.config_path().exists():
            try:
                self._cfg = config.load()
            except Exception:
                pass

    def get_cfg(self) -> dict[str, Any]:
        with self._cfg_lock:
            self._reload_cfg_locked()
            return copy.deepcopy(self._cfg)

    def is_monitoring(self) -> bool:
        with self._monitor_lock:
            return bool(self._monitor and self._monitor.is_alive())

    def monitor_info(self) -> dict[str, Any]:
        with self._monitor_lock:
            running = bool(self._monitor and self._monitor.is_alive())
            seconds = self._monitor.remaining_seconds if running and self._monitor else 0
            return {"running": running, "seconds": seconds}

    def bootstrap(self) -> dict[str, Any]:
        self.state_store.reload()
        return {
            "version": __version__,
            "configDir": str(config.app_dir()),
            "dataDir": str(config.data_dir()),
            "config": config.mask_config(self.get_cfg()),
            "state": self.state_store.snapshot(),
            "monitor": self.monitor_info(),
            "scheduler": scheduler.get_status(),
            "update": self.get_update_status(),
            "logs": log_mod.get_hub().recent(200),
        }

    # ---------- 历史统计 ----------
    def _threshold_for(self, username: str) -> float:
        cfg = self.get_cfg()
        for u in cfg.get("users") or []:
            if str(u.get("username") or "").strip() == username:
                if u.get("thresholdYuan") is not None:
                    return float(u["thresholdYuan"])
                break
        return float(cfg.get("thresholdYuan") or 10.0)

    def get_history(self, username: str, range_key: str = "7d") -> dict[str, Any]:
        uname = str(username or "").strip()
        if not uname:
            users = self.get_cfg().get("users") or []
            uname = str(users[0].get("username") or "").strip() if users else ""
        if not uname:
            return {
                "username": "",
                "range": range_key,
                "thresholdYuan": float(self.get_cfg().get("thresholdYuan") or 10.0),
                "points": [],
                "recharges": [],
                "daily": [],
                "summary": {
                    "currentBalance": None,
                    "currentKwh": None,
                    "lastCheckAt": 0,
                    "room": None,
                    "meter": None,
                    "avgDailyYuan": None,
                    "avgDailyKwh": None,
                    "estimatedDaysLeft": None,
                    "daysToThreshold": None,
                    "totalPoints": 0,
                    "rechargeCount": 0,
                },
            }
        return self.history_store.analyze(
            username=uname,
            threshold_yuan=self._threshold_for(uname),
            range_key=range_key,
        )

    def export_history_csv(self, username: str, range_key: str = "all") -> tuple[str, str]:
        uname = str(username or "").strip()
        if not uname:
            raise ValueError("请先选择要导出的用户")
        csv_text = self.history_store.export_csv(uname, range_key=range_key)
        safe_name = "".join(ch for ch in uname if ch.isalnum() or ch in ("-", "_")) or "user"
        filename = f"uestc-energy-{safe_name}-{range_key}.csv"
        return filename, csv_text

    def export_data_archive(self, mode: str = "dpapi") -> tuple[str, bytes]:
        with self._cfg_lock:
            self._reload_cfg_locked()
            cfg = copy.deepcopy(self._cfg)
        self.state_store.reload()
        filename, payload = migration.export_archive(
            cfg,
            self.history_store,
            self.state_store,
            mode=mode,
        )
        self.log(f"已导出数据迁移包：{filename}（模式：{mode}）")
        return filename, payload

    def import_data_archive(self, archive_bytes: bytes) -> dict[str, Any]:
        with self._cfg_lock:
            self._reload_cfg_locked()
            summary = migration.import_archive(
                archive_bytes,
                self._cfg,
                self.history_store,
                self.state_store,
            )
            self._cfg = config.load()
            masked = config.mask_config(self._cfg)
        state_snap = self.state_store.snapshot()
        self.log(
            f"已导入迁移包：用户 {summary['users']} 个、渠道 {summary['channels']} 个、"
            f"新增历史记录 {summary['historyImported']} 条"
        )
        self.event_hub.publish("config", masked)
        self.event_hub.publish("state", state_snap)
        return {
            **summary,
            "config": masked,
            "state": state_snap,
        }

    # ---------- 设置 ----------
    def _sync_scheduler_if_enabled(self, interval: int, unit: str = "minute") -> dict[str, Any] | None:
        status = scheduler.get_status()
        if not (status.get("supported") and status.get("enabled")):
            return None
        try:
            updated = scheduler.enable(interval, unit=unit)
            _, _, _, label = scheduler.SCHEDULE_SPECS[unit]
            self.log(f"已自动同步系统定时任务（每 {interval} {label}执行一次）")
            self.event_hub.publish("scheduler", updated)
            return updated
        except Exception as exc:
            self.log(f"自动同步系统定时任务失败：{exc}")
            return None

    def update_settings(self, payload: dict[str, Any]) -> dict[str, Any]:
        masked, _ = self.update_settings_with_sync(payload)
        return masked

    def update_settings_with_sync(self, payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
        try:
            interval = max(1.0, float(payload.get("intervalMinutes", 30)))
            threshold = float(payload.get("thresholdYuan", 10))
            repeat_hours = max(0.0, float(payload.get("repeatNotifyHours", 12)))
            raw_sched_unit = payload.get("scheduleUnit")
            raw_sched_interval = payload.get("scheduleInterval")
            if raw_sched_interval in (None, ""):
                raw_sched_interval = payload.get("scheduleIntervalMinutes")
            has_sched_update = raw_sched_unit not in (None, "") or raw_sched_interval not in (None, "")
        except (TypeError, ValueError) as exc:
            raise ValueError("间隔、阈值与重复提醒间隔必须是数字") from exc
        tags = split_tags(payload.get("channelTags"))
        with self._cfg_lock:
            self._reload_cfg_locked()
            prev_unit = str(self._cfg.get("scheduleUnit") or "minute").strip().lower()
            if prev_unit not in scheduler.SCHEDULE_SPECS:
                prev_unit = "minute"
            prev_interval = int(
                round(float(self._cfg.get("scheduleInterval") or self._cfg.get("intervalMinutes") or 30))
            )
            if has_sched_update:
                target_unit = raw_sched_unit if raw_sched_unit not in (None, "") else prev_unit
                target_interval = raw_sched_interval if raw_sched_interval not in (None, "") else prev_interval
                try:
                    effective_interval, effective_unit = scheduler.normalize_schedule(target_interval, target_unit)
                except (TypeError, ValueError) as exc:
                    raise ValueError(str(exc)) from exc
            else:
                effective_interval, effective_unit = prev_interval, prev_unit
            self._cfg["intervalMinutes"] = interval
            self._cfg["scheduleUnit"] = effective_unit
            self._cfg["scheduleInterval"] = effective_interval
            self._cfg["thresholdYuan"] = threshold
            self._cfg["repeatNotifyHours"] = repeat_hours
            self._cfg["channelTags"] = tags
            config.save(self._cfg)
            masked = config.mask_config(self._cfg)
        self.log(f"配置已保存到 {config.config_path()}")
        self.event_hub.publish("config", masked)

        synced_scheduler = None
        if has_sched_update and (effective_interval != prev_interval or effective_unit != prev_unit):
            synced_scheduler = self._sync_scheduler_if_enabled(effective_interval, effective_unit)
        return masked, synced_scheduler

    # ---------- 用户 ----------
    @staticmethod
    def _generate_user_key(existing_users: list[dict[str, Any]]) -> str:
        taken = {str(u.get("username") or "").strip() for u in existing_users}
        for _ in range(32):
            candidate = f"u_{secrets.token_hex(4)}"
            if candidate not in taken:
                return candidate
        return f"u_{secrets.token_hex(6)}"

    def add_user(self, payload: dict[str, Any]) -> dict[str, Any]:
        name = str(payload.get("name") or "").strip()
        username = str(payload.get("username") or "").strip()
        if not name and not username:
            raise ValueError("备注名不能为空")
        with self._cfg_lock:
            self._reload_cfg_locked()
            users = self._cfg.setdefault("users", [])
            if not username:
                username = self._generate_user_key(users)
            user: dict[str, Any] = {
                "name": name or username,
                "username": username,
                "enabled": bool(payload.get("enabled", True)),
            }
            if payload.get("thresholdYuan") not in (None, ""):
                user["thresholdYuan"] = float(payload["thresholdYuan"])
            tags = split_tags(payload.get("channelTags"))
            if tags:
                user["channelTags"] = tags
            users.append(user)
            config.save(self._cfg)
            masked = config.mask_config(self._cfg)
        self.log(f"已添加用户：{user['name']}")
        self.event_hub.publish("config", masked)
        return masked

    def update_user(self, index: int, payload: dict[str, Any]) -> dict[str, Any]:
        with self._cfg_lock:
            self._reload_cfg_locked()
            users = self._cfg.get("users") or []
            if index < 0 or index >= len(users):
                raise IndexError("用户不存在")
            existing = users[index]
            name = str(payload.get("name") or "").strip()
            username = str(payload.get("username") or existing.get("username") or "").strip()
            if not name and not username:
                raise ValueError("备注名不能为空")
            if not username:
                username = self._generate_user_key(users)
            updated: dict[str, Any] = {
                "name": name or str(existing.get("name") or username).strip(),
                "username": username,
                "enabled": bool(payload.get("enabled", existing.get("enabled", True))),
            }
            if payload.get("thresholdYuan") not in (None, ""):
                updated["thresholdYuan"] = float(payload["thresholdYuan"])
            tags = split_tags(payload.get("channelTags"))
            if tags:
                updated["channelTags"] = tags
            users[index] = updated
            config.save(self._cfg)
            masked = config.mask_config(self._cfg)
        self.log(f"已更新用户：{updated['name']}")
        self.event_hub.publish("config", masked)
        return masked

    def delete_user(self, index: int) -> dict[str, Any]:
        with self._cfg_lock:
            self._reload_cfg_locked()
            users = self._cfg.get("users") or []
            if index < 0 or index >= len(users):
                raise IndexError("用户不存在")
            removed = users.pop(index)
            config.save(self._cfg)
            masked = config.mask_config(self._cfg)
        username = str(removed.get("username") or "")
        self.log(f"已删除用户：{username}")
        self.event_hub.publish("config", masked)
        return masked

    # ---------- 浏览器手动登录 ----------
    def _get_user(self, index: int) -> dict[str, Any]:
        with self._cfg_lock:
            self._reload_cfg_locked()
            users = self._cfg.get("users") or []
            if index < 0 or index >= len(users):
                raise IndexError("用户不存在")
            return copy.deepcopy(users[index])

    def start_browser_login(self, index: int) -> dict[str, Any]:
        user = self._get_user(index)
        username = str(user.get("username") or "")
        browser_path = browser_login.find_browser()
        if not browser_path:
            raise ValueError("未检测到本机 Edge 或 Chrome 浏览器")

        with self._browser_login_lock:
            if self._browser_login_cancel and not self._browser_login_cancel.is_set():
                raise ValueError("已有浏览器登录窗口正在进行中，请先完成或关闭它")
            cancel_event = threading.Event()
            self._browser_login_cancel = cancel_event

        def _work() -> None:
            try:
                result = browser_login.login_via_browser(
                    timeout=180.0,
                    log=self.log,
                    cancel_event=cancel_event,
                )
                self.state_store.reload()
                client = Client(user, self.state_store.data, self.log)
                with self.state_store.lock:
                    client.import_cookies(result["cookies"])
                    rec = self.state_store.data.setdefault("users", {}).setdefault(username, {})
                    rec["sessionExpired"] = False
                    rec["expiredAlertedAt"] = 0
                    rec.pop("needsMfa", None)
                    rec["error"] = ""
                self.state_store.save()

                monitor_mod.check_user(
                    self.get_cfg(),
                    self.state_store,
                    self._get_user(index),
                    self.log,
                    history=self.history_store,
                )
                self.state_store.save()
                self.event_hub.publish("state", self.state_store.snapshot())
                self.event_hub.publish(
                    "browser_login",
                    {"ok": True, "username": username, "message": "浏览器登录成功，已自动获取凭证并查询电费"},
                )
            except Exception as exc:
                self.log(f"[{username}] 浏览器登录未完成：{exc}")
                self.event_hub.publish("browser_login", {"ok": False, "username": username, "message": str(exc)})
            finally:
                with self._browser_login_lock:
                    if self._browser_login_cancel is cancel_event:
                        self._browser_login_cancel = None

        threading.Thread(target=_work, daemon=True, name="browser-login").start()
        return {"ok": True, "message": "已启动浏览器，请在弹出的窗口中手动完成登录与验证码"}

    def cancel_browser_login(self) -> dict[str, Any]:
        with self._browser_login_lock:
            if self._browser_login_cancel:
                self._browser_login_cancel.set()
        return {"ok": True}

    # ---------- 通知渠道 ----------
    @staticmethod
    def _build_channel_dict(
        ch_type: str,
        tag: str,
        enabled: bool,
        payload: dict[str, Any],
        existing: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if ch_type not in notify.SENDERS:
            raise ValueError(f"不支持的通知渠道类型：{ch_type}")
        prev = existing or {}
        channel: dict[str, Any] = {"tag": tag, "type": ch_type, "enabled": enabled}
        if ch_type == "serverchan":
            new_key = str(payload.get("sendKey") or "").strip()
            channel["sendKey"] = new_key if new_key else str(prev.get("sendKey") or "")
        elif ch_type == "pushplus":
            new_token = str(payload.get("token") or "").strip()
            channel["token"] = new_token if new_token else str(prev.get("token") or "")
            topic = str(payload["topic"] if "topic" in payload else (prev.get("topic") or "")).strip()
            if topic:
                channel["topic"] = topic
        elif ch_type == "wecom":
            new_url = str(payload.get("webhookUrl") or "").strip()
            channel["webhookUrl"] = new_url if new_url else str(prev.get("webhookUrl") or "")
        elif ch_type == "webhook":
            new_url = str(payload.get("webhookUrl") or "").strip()
            channel["webhookUrl"] = new_url if new_url else str(prev.get("webhookUrl") or "")
            method = str(payload.get("method") or prev.get("method") or "POST").strip().upper()
            if method not in {"POST", "PUT"}:
                raise ValueError("Webhook 请求方法仅支持 POST 或 PUT")
            channel["method"] = method
            new_headers = str(payload.get("headers") or "").strip()
            headers_val = new_headers if new_headers else str(prev.get("headers") or "")
            if headers_val:
                try:
                    parsed = json.loads(headers_val)
                except ValueError as exc:
                    raise ValueError(f"Webhook 请求头 JSON 格式错误：{exc}")
                if not isinstance(parsed, dict):
                    raise ValueError("Webhook 请求头必须为 JSON 对象")
                channel["headers"] = headers_val
            tpl_val = str(
                payload["bodyTemplate"] if "bodyTemplate" in payload else (prev.get("bodyTemplate") or "")
            ).strip()
            if tpl_val:
                try:
                    json.loads(tpl_val)
                except ValueError as exc:
                    raise ValueError(f"Webhook 请求体模板 JSON 格式错误：{exc}")
                channel["bodyTemplate"] = tpl_val
        else:
            channel["smtpHost"] = str(payload.get("smtpHost") or prev.get("smtpHost") or "smtp.qq.com").strip()
            channel["smtpPort"] = int(payload.get("smtpPort") or prev.get("smtpPort") or 465)
            channel["username"] = str(
                payload["username"] if "username" in payload else (prev.get("username") or "")
            ).strip()
            new_auth = str(payload.get("authCode") or "").strip()
            channel["authCode"] = new_auth if new_auth else str(prev.get("authCode") or "")
            channel["to"] = str(payload["to"] if "to" in payload else (prev.get("to") or "")).strip()
        return channel

    def add_channel(self, payload: dict[str, Any]) -> dict[str, Any]:
        tag = str(payload.get("tag") or "").strip()
        if not tag:
            raise ValueError("渠道标签不能为空")
        ch_type = str(payload.get("type") or "serverchan").strip()
        channel = self._build_channel_dict(ch_type, tag, bool(payload.get("enabled", True)), payload)
        with self._cfg_lock:
            self._reload_cfg_locked()
            self._cfg.setdefault("channels", []).append(channel)
            config.save(self._cfg)
            masked = config.mask_config(self._cfg)
        self.log(f"已添加通知渠道：{tag}（{ch_type}）")
        self.event_hub.publish("config", masked)
        return masked

    def update_channel(self, index: int, payload: dict[str, Any]) -> dict[str, Any]:
        with self._cfg_lock:
            self._reload_cfg_locked()
            channels = self._cfg.get("channels") or []
            if index < 0 or index >= len(channels):
                raise IndexError("渠道不存在")
            existing = channels[index]
            tag = str(payload.get("tag") or existing.get("tag") or "").strip()
            if not tag:
                raise ValueError("渠道标签不能为空")
            ch_type = str(payload.get("type") or existing.get("type") or "serverchan").strip()
            updated = self._build_channel_dict(
                ch_type,
                tag,
                bool(payload.get("enabled", existing.get("enabled", True))),
                payload,
                existing=existing,
            )
            channels[index] = updated
            config.save(self._cfg)
            masked = config.mask_config(self._cfg)
        self.log(f"已更新通知渠道：{tag}")
        self.event_hub.publish("config", masked)
        return masked

    def delete_channel(self, index: int) -> dict[str, Any]:
        with self._cfg_lock:
            self._reload_cfg_locked()
            channels = self._cfg.get("channels") or []
            if index < 0 or index >= len(channels):
                raise IndexError("渠道不存在")
            removed = channels.pop(index)
            config.save(self._cfg)
            masked = config.mask_config(self._cfg)
        self.log(f"已删除通知渠道：{removed.get('tag')}")
        self.event_hub.publish("config", masked)
        return masked

    def test_channels(self) -> dict[str, Any]:
        cfg = self.get_cfg()
        channels = [ch for ch in cfg.get("channels") or [] if ch.get("enabled")]
        if not channels:
            raise ValueError("没有启用的通知渠道")

        def _work() -> None:
            for ch in channels:
                ok, detail = notify.send(ch, "电费监控：渠道自检", "收到这条说明通知渠道可用。")
                self.log(f"测试 {ch.get('tag')}：" + ("成功" if ok else f"失败 {detail}"))

        threading.Thread(target=_work, daemon=True, name="test-notify").start()
        return {"ok": True, "count": len(channels)}

    # ---------- 监控 ----------
    def _on_monitor_event(self, kind: str, payload: dict[str, Any]) -> None:
        if kind == "state":
            self.event_hub.publish("state", self.state_store.snapshot())
        else:
            self.event_hub.publish(kind, payload)

    def check_now(self) -> dict[str, Any]:
        def _work() -> None:
            self.state_store.reload()
            monitor_mod.check_all(self.get_cfg(), self.state_store, self.log, history=self.history_store)
            self.state_store.save()
            self.event_hub.publish("state", self.state_store.snapshot())

        threading.Thread(target=_work, daemon=True, name="check-now").start()
        return {"ok": True}

    def start_monitor(self) -> dict[str, Any]:
        with self._monitor_lock:
            if self._monitor and self._monitor.is_alive():
                return self.monitor_info()
            cfg = self.get_cfg()
            users = [u for u in cfg.get("users") or [] if u.get("enabled", True) and u.get("username")]
            if not users:
                raise ValueError("请先添加至少一个启用的用户")
            mon = monitor_mod.Monitor(
                cfg=self.get_cfg,
                state=self.state_store,
                log=self.log,
                save_state=self.state_store.save,
                on_event=self._on_monitor_event,
                history=self.history_store,
            )
            self._monitor = mon
            mon.start()
        self.log(f"已开始监控，间隔 {cfg.get('intervalMinutes')} 分钟")
        return {"running": True, "seconds": 0}

    def stop_monitor(self, silent: bool = False) -> dict[str, Any]:
        with self._monitor_lock:
            mon = self._monitor
            self._monitor = None
        if mon:
            mon.stop()
        if not silent:
            self.log("已停止监控")
        info = {"running": False, "seconds": 0}
        self.event_hub.publish("monitor", info)
        return info

    # ---------- 系统定时任务 ----------
    def enable_scheduler(
        self,
        interval: int | float | None = None,
        unit: str | None = None,
    ) -> dict[str, Any]:
        has_override = interval not in (None, "") or unit not in (None, "")
        with self._cfg_lock:
            self._reload_cfg_locked()
            cur_unit = str(self._cfg.get("scheduleUnit") or "minute")
            cur_interval = self._cfg.get("scheduleInterval") or self._cfg.get("intervalMinutes") or 30
            target_unit = unit if unit not in (None, "") else cur_unit
            target_interval = interval if interval not in (None, "") else cur_interval
            try:
                norm_interval, norm_unit = scheduler.normalize_schedule(target_interval, target_unit)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"定时任务调度配置无效：{exc}") from exc
            masked = None
            if has_override:
                self._cfg["scheduleUnit"] = norm_unit
                self._cfg["scheduleInterval"] = norm_interval
                config.save(self._cfg)
                masked = config.mask_config(self._cfg)
        if masked is not None:
            self.event_hub.publish("config", masked)
        status = scheduler.enable(norm_interval, unit=norm_unit)
        self.log(status.get("detail") or "已注册系统定时任务")
        self.event_hub.publish("scheduler", status)
        return status

    def disable_scheduler(self) -> dict[str, Any]:
        status = scheduler.disable()
        self.log("已取消系统定时任务")
        self.event_hub.publish("scheduler", status)
        return status

    # ---------- 应用内 GitHub 更新 ----------
    def get_update_status(self) -> dict[str, Any]:
        can_self, reason = updater.self_update_capability()
        with self._update_lock:
            snap = copy.deepcopy(self._update_state)
        snap["currentVersion"] = __version__
        snap["canSelfUpdate"] = can_self
        snap["selfUpdateReason"] = reason
        snap["releasesUrl"] = updater.RELEASES_PAGE_URL
        return snap

    def _publish_update_state(self, **fields: Any) -> dict[str, Any]:
        with self._update_lock:
            self._update_state.update(fields)
        snap = self.get_update_status()
        self.event_hub.publish("update", snap)
        return snap

    def check_update(self) -> dict[str, Any]:
        with self._update_lock:
            if self._update_state.get("status") in ("downloading", "extracting", "applying"):
                raise ValueError("当前正在下载或应用更新，请稍候")
        self._publish_update_state(status="checking", message="正在连接 GitHub 检查最新版本…", error="")
        try:
            info = updater.check_latest_release(current_version=__version__)
        except Exception as exc:
            self.log(f"检查更新失败：{exc}")
            self._publish_update_state(status="error", message="", error=str(exc))
            raise ValueError(str(exc)) from exc

        if info["hasUpdate"]:
            msg = f"发现新版本 {info['latestTag']}（当前 v{__version__}）"
        else:
            msg = f"当前已是最新版本（v{__version__}）"
        self.log(msg)
        return self._publish_update_state(
            status="idle",
            progress=0,
            downloadedBytes=0,
            totalBytes=0,
            message=msg,
            error="",
            latest=info,
        )

    def apply_update(self) -> dict[str, Any]:
        can_self, reason = updater.self_update_capability()
        if not can_self:
            raise ValueError(reason or "当前运行方式不支持一键原地更新")

        with self._update_lock:
            if self._update_state.get("status") in ("downloading", "extracting", "applying"):
                raise ValueError("更新任务已在进行中，请勿重复操作")
            latest = copy.deepcopy(self._update_state.get("latest"))
            if not latest:
                raise ValueError("请先检查更新")
            if not latest.get("hasUpdate"):
                raise ValueError("当前已是最新版本，无需更新")
            download_url = str(latest.get("downloadUrl") or "").strip()
            if not download_url:
                raise ValueError("该版本未附带 Windows 便携版 .zip 资产，请前往 GitHub Releases 手动下载")
            asset_name = str(latest.get("assetName") or "")
            target_tag = str(latest.get("latestTag") or "")
            cancel_event = threading.Event()
            self._update_cancel = cancel_event
            self._update_state.update({
                "status": "downloading",
                "progress": 0,
                "downloadedBytes": 0,
                "totalBytes": int(latest.get("assetSize") or 0),
                "message": f"正在从 GitHub 下载 {asset_name or target_tag}…",
                "error": "",
            })

        snap = self.get_update_status()
        self.event_hub.publish("update", snap)
        self.log(f"开始从 GitHub 下载更新：{asset_name or target_tag}")

        def _on_progress(stage: str, downloaded: int, total: int, pct: int) -> None:
            if stage == "extracting":
                msg = "下载完成，正在校验并解压更新包…"
            elif total > 0:
                mb_done = downloaded / (1024 * 1024)
                mb_total = total / (1024 * 1024)
                msg = f"正在下载更新包：{mb_done:.1f} / {mb_total:.1f} MB（{pct}%）"
            else:
                mb_done = downloaded / (1024 * 1024)
                msg = f"正在下载更新包：{mb_done:.1f} MB"
            self._publish_update_state(
                status=stage,
                progress=pct,
                downloadedBytes=downloaded,
                totalBytes=total,
                message=msg,
                error="",
            )

        def _work() -> None:
            try:
                payload_dir = updater.download_and_stage_update(
                    download_url=download_url,
                    asset_name=asset_name,
                    on_progress=_on_progress,
                    cancel_event=cancel_event,
                )
                stage_root = payload_dir.parent.parent if payload_dir.parent.name == "extracted" else payload_dir.parent
                updater.launch_portable_updater(
                    install_dir=config.app_dir(),
                    payload_dir=payload_dir,
                    old_pid=os.getpid(),
                    stage_root=stage_root,
                )
                self.log(f"更新包 {target_tag} 已就绪，正在退出旧进程并替换重启…")
                self._publish_update_state(
                    status="applying",
                    progress=100,
                    message=f"正在应用 {target_tag} 并自动重启，请稍候…",
                    error="",
                )
                if self._on_quit:
                    threading.Timer(0.6, self._on_quit).start()
            except Exception as exc:
                self.log(f"应用更新失败：{exc}")
                self._publish_update_state(
                    status="error",
                    message="",
                    error=str(exc),
                )
            finally:
                with self._update_lock:
                    if self._update_cancel is cancel_event:
                        self._update_cancel = None

        threading.Thread(target=_work, daemon=True, name="github-updater").start()
        return snap

    # ---------- 系统操作 ----------
    def open_dir(self) -> dict[str, Any]:
        path = str(config.app_dir())
        os.startfile(path)  # type: ignore[attr-defined]
        return {"ok": True, "path": path}

    def clear_logs(self) -> dict[str, Any]:
        log_mod.get_hub().clear()
        return {"ok": True}

    def request_quit(self) -> dict[str, Any]:
        if self._on_quit:
            threading.Timer(0.15, self._on_quit).start()
        return {"ok": True}


def _load_index_html() -> str:
    return (STATIC_DIR / "index.html").read_text(encoding="utf-8")


def _snapshot_static_dir() -> dict[str, int]:
    snap: dict[str, int] = {}
    if STATIC_DIR.exists():
        for path in STATIC_DIR.rglob("*"):
            try:
                if path.is_file():
                    snap[str(path)] = path.stat().st_mtime_ns
            except OSError:
                continue
    return snap


class WebServer:
    """本地 ThreadingHTTPServer 包装器（仅绑定 127.0.0.1 + 会话 Token 校验）。"""

    def __init__(
        self,
        runtime: AppRuntime,
        host: str = "127.0.0.1",
        port: int = 0,
        token: str | None = None,
        dev_mode: bool = False,
    ) -> None:
        self.runtime = runtime
        self.host = host
        self.token = token or os.environ.get("UESTC_DEV_TOKEN") or secrets.token_urlsafe(24)
        self.dev_mode = bool(dev_mode or os.environ.get("UESTC_DEV_MODE") == "1")
        self.boot_id = secrets.token_hex(6)
        self._html_template = _load_index_html()
        self._httpd = self._create_server(host, port)
        self.port: int = int(self._httpd.server_address[1])
        self._thread: threading.Thread | None = None
        self._watch_stop = threading.Event()
        self._watch_thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}/?token={self.token}"

    def _current_html(self) -> str:
        if self.dev_mode:
            return _load_index_html()
        return self._html_template

    def _watch_frontend(self) -> None:
        last_snap = _snapshot_static_dir()
        while not self._watch_stop.wait(timeout=0.3):
            snap = _snapshot_static_dir()
            if snap != last_snap:
                last_snap = snap
                self.runtime.event_hub.publish("reload", {"dir": "static"})

    def _create_server(self, host: str, port: int) -> ThreadingHTTPServer:
        parent = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _valid_host(self) -> bool:
                host_header = (self.headers.get("Host") or "").split(":")[0].lower()
                return host_header in ("127.0.0.1", "localhost", "")

            def _valid_token(self, query: dict[str, list[str]]) -> bool:
                provided = self.headers.get("X-Session-Token") or (query.get("token") or [""])[0]
                return bool(provided) and secrets.compare_digest(provided, parent.token)

            def _send_bytes(self, raw: bytes, content_type: str, status: int = HTTPStatus.OK, extra_headers: dict[str, str] | None = None) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                if extra_headers:
                    for k, v in extra_headers.items():
                        self.send_header(k, v)
                self.end_headers()
                self.wfile.write(raw)

            def _send_json(self, data: Any, status: int = HTTPStatus.OK) -> None:
                raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self._send_bytes(raw, "application/json; charset=utf-8", status=status)

            def _read_json(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length") or 0)
                if length <= 0:
                    return {}
                raw = self.rfile.read(min(length, 1_048_576))
                data = json.loads(raw.decode("utf-8"))
                return data if isinstance(data, dict) else {}

            def _serve_static(self, rel_path: str) -> None:
                base = STATIC_DIR.resolve()
                target = (base / rel_path.lstrip("/")).resolve()
                if base not in target.parents or not target.is_file():
                    self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
                    return
                mime = STATIC_MIME.get(target.suffix.lower(), "application/octet-stream")
                self._send_bytes(target.read_bytes(), mime)

            def _handle_sse(self) -> None:
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.end_headers()

                sub = parent.runtime.event_hub.subscribe()
                try:
                    hello = json.dumps({"bootId": parent.boot_id, "dev": parent.dev_mode})
                    self.wfile.write(f"event: hello\ndata: {hello}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    while True:
                        try:
                            event_type, payload = sub.get(timeout=15.0)
                        except queue.Empty:
                            self.wfile.write(b": ping\n\n")
                            self.wfile.flush()
                            continue
                        if event_type == "__close__":
                            break
                        body = json.dumps(payload, ensure_ascii=False)
                        chunk = f"event: {event_type}\ndata: {body}\n\n".encode("utf-8")
                        self.wfile.write(chunk)
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    pass
                finally:
                    parent.runtime.event_hub.unsubscribe(sub)

            def _dispatch(self, method: str) -> None:
                if not self._valid_host():
                    self._send_json({"error": "Forbidden host"}, HTTPStatus.FORBIDDEN)
                    return

                parsed = urlparse(self.path)
                path = parsed.path
                query = parse_qs(parsed.query)

                if method == "GET" and path.startswith("/static/"):
                    self._serve_static(path[len("/static/"):])
                    return

                if method == "GET" and path in ("/", "/index.html"):
                    if not self._valid_token(query):
                        msg = (
                            "<!doctype html><meta charset='utf-8'>"
                            "<body style='font-family:sans-serif;padding:40px'>"
                            "<h3>访问受限</h3><p>请通过系统托盘图标「打开面板」或终端输出链接访问。</p></body>"
                        ).encode("utf-8")
                        self._send_bytes(msg, "text/html; charset=utf-8", status=HTTPStatus.FORBIDDEN)
                        return
                    html = parent._current_html().replace("__SESSION_TOKEN__", parent.token).encode("utf-8")
                    self._send_bytes(html, "text/html; charset=utf-8")
                    return

                if not path.startswith("/api/"):
                    self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
                    return

                if not self._valid_token(query):
                    self._send_json({"error": "Unauthorized"}, HTTPStatus.FORBIDDEN)
                    return

                if method == "GET" and path == "/api/events":
                    self._handle_sse()
                    return

                rt = parent.runtime
                try:
                    if method == "GET" and path == "/api/bootstrap":
                        self._send_json(rt.bootstrap())
                        return

                    if method == "GET" and path == "/api/update/status":
                        self._send_json(rt.get_update_status())
                        return

                    if method == "GET" and path == "/api/history":
                        uname = (query.get("username") or [""])[0]
                        rng = (query.get("range") or ["7d"])[0]
                        self._send_json(rt.get_history(uname, rng))
                        return

                    if method == "GET" and path == "/api/history/export":
                        uname = (query.get("username") or [""])[0]
                        rng = (query.get("range") or ["all"])[0]
                        filename, csv_text = rt.export_history_csv(uname, rng)
                        self._send_bytes(
                            csv_text.encode("utf-8"),
                            "text/csv; charset=utf-8",
                            extra_headers={"Content-Disposition": f'attachment; filename="{filename}"'},
                        )
                        return

                    if method == "GET" and path == "/api/data/export":
                        mode = (query.get("mode") or ["dpapi"])[0]
                        filename, zip_bytes = rt.export_data_archive(mode=mode)
                        self._send_bytes(
                            zip_bytes,
                            "application/zip",
                            extra_headers={"Content-Disposition": f'attachment; filename="{filename}"'},
                        )
                        return

                    if method == "POST" and path == "/api/data/import":
                        length = int(self.headers.get("Content-Length") or "0")
                        if length <= 0:
                            raise ValueError("请选择要导入的 .zip 迁移包")
                        if length > migration.MAX_IMPORT_BYTES:
                            raise ValueError("迁移包体积不能超过 50 MB")
                        raw_zip = self.rfile.read(length)
                        self._send_json(rt.import_data_archive(raw_zip))
                        return

                    body = self._read_json() if method in ("POST", "PUT") else {}

                    if method == "PUT" and path == "/api/settings":
                        cfg_masked, synced_scheduler = rt.update_settings_with_sync(body)
                        resp: dict[str, Any] = {"config": cfg_masked}
                        if synced_scheduler is not None:
                            resp["scheduler"] = synced_scheduler
                        self._send_json(resp)
                    elif method == "POST" and path == "/api/users":
                        self._send_json({"config": rt.add_user(body)})
                    elif path.startswith("/api/users/"):
                        parts = [p for p in path.split("/") if p]
                        idx = int(parts[2])
                        if len(parts) == 3 and method == "PUT":
                            self._send_json({"config": rt.update_user(idx, body)})
                        elif len(parts) == 3 and method == "DELETE":
                            self._send_json({"config": rt.delete_user(idx)})
                        elif len(parts) == 4 and parts[3] == "browser-login" and method == "POST":
                            self._send_json(rt.start_browser_login(idx))
                        elif len(parts) == 5 and parts[3] == "browser-login" and parts[4] == "cancel" and method == "POST":
                            self._send_json(rt.cancel_browser_login())
                        else:
                            self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
                    elif method == "POST" and path == "/api/channels":
                        self._send_json({"config": rt.add_channel(body)})
                    elif method == "POST" and path == "/api/channels/test":
                        self._send_json(rt.test_channels())
                    elif path.startswith("/api/channels/"):
                        parts = [p for p in path.split("/") if p]
                        idx = int(parts[2])
                        if len(parts) == 3 and method == "PUT":
                            self._send_json({"config": rt.update_channel(idx, body)})
                        elif len(parts) == 3 and method == "DELETE":
                            self._send_json({"config": rt.delete_channel(idx)})
                        else:
                            self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
                    elif method == "POST" and path == "/api/monitor/check-now":
                        self._send_json(rt.check_now())
                    elif method == "POST" and path == "/api/monitor/start":
                        self._send_json(rt.start_monitor())
                    elif method == "POST" and path == "/api/monitor/stop":
                        self._send_json(rt.stop_monitor())
                    elif method == "POST" and path == "/api/scheduler/enable":
                        raw_interval = body.get("scheduleInterval")
                        if raw_interval in (None, ""):
                            raw_interval = body.get("scheduleIntervalMinutes")
                        self._send_json(rt.enable_scheduler(raw_interval, body.get("scheduleUnit")))
                    elif method == "POST" and path == "/api/scheduler/disable":
                        self._send_json(rt.disable_scheduler())
                    elif method == "POST" and path == "/api/update/check":
                        self._send_json(rt.check_update())
                    elif method == "POST" and path == "/api/update/apply":
                        self._send_json(rt.apply_update())
                    elif method == "POST" and path == "/api/logs/clear":
                        self._send_json(rt.clear_logs())
                    elif method == "POST" and path == "/api/app/open-dir":
                        self._send_json(rt.open_dir())
                    elif method == "POST" and path == "/api/app/quit":
                        self._send_json(rt.request_quit())
                    else:
                        self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
                except (ValueError, IndexError) as exc:
                    self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                except Exception as exc:
                    self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

            def do_GET(self) -> None:
                self._dispatch("GET")

            def do_POST(self) -> None:
                self._dispatch("POST")

            def do_PUT(self) -> None:
                self._dispatch("PUT")

            def do_DELETE(self) -> None:
                self._dispatch("DELETE")

        server = ThreadingHTTPServer((host, port), Handler)
        server.daemon_threads = True
        return server

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True, name="web-server")
        self._thread.start()
        if self.dev_mode:
            self._watch_stop.clear()
            self._watch_thread = threading.Thread(target=self._watch_frontend, daemon=True, name="web-hot-reload")
            self._watch_thread.start()

    def stop(self) -> None:
        self._watch_stop.set()
        self.runtime.event_hub.close()
        try:
            self._httpd.shutdown()
            self._httpd.server_close()
        except Exception:
            pass
