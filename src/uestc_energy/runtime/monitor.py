"""自倒计时轮询与告警编排：支持线程安全 StateStore 与事件广播。"""

from __future__ import annotations

import contextlib
import threading
import re
import time
from typing import Any, Callable

from ..core import notify
from ..core.client import Client, LoginRequired
from ..storage.config import StateStore
from ..storage.history import HistoryStore


def fmt_yuan(value: float | None) -> str:
    return "-" if value is None else ("%.2f" % value)


def pick_channels(cfg: dict[str, Any], user: dict[str, Any]) -> list[dict[str, Any]]:
    tags = user.get("channelTags") or cfg.get("channelTags") or []
    tags = [str(tag) for tag in tags if str(tag).strip()]
    channels = [ch for ch in cfg.get("channels") or [] if ch.get("enabled")]
    if not tags:
        return channels
    return [ch for ch in channels if str(ch.get("tag") or "") in tags]


def format_message(user: dict[str, Any], result: dict[str, Any], threshold: float) -> tuple[str, str]:
    name = user.get("name") or user.get("username", "")
    title = f"{name} 电费不足：剩余 {fmt_yuan(result['balance'])} 元"
    lines = [
        f"房间 {result.get('room') or '-'}（电表 {result.get('meter') or '-'}）",
        f"剩余金额：{fmt_yuan(result['balance'])} 元",
        f"剩余电量：{fmt_yuan(result['kwh']) + ' 度' if result.get('kwh') is not None else '未知'}",
        f"告警阈值：{fmt_yuan(threshold)} 元",
        "请尽快充值，欠费会自动断电。",
    ]
    return title, "\n".join(lines)


_AUTO_USER_KEY_RE = re.compile(r"^u_[0-9a-f]{8,}$")


def format_expired_message(user: dict[str, Any], reason: str) -> tuple[str, str]:
    name = user.get("name") or user.get("username", "")
    username = str(user.get("username") or "").strip()
    title = f"{name} 登录会话已过期，请重新登录"
    account_line = (
        f"账号：{name}"
        if (not username or username == name or _AUTO_USER_KEY_RE.match(username))
        else f"账号：{name}（{username}）"
    )
    lines = [
        account_line,
        f"原因：{reason}",
        "当前电费监控已暂停获取该账号余额，请打开控制面板点击「浏览器登录」（或运行 uestc-energy login）重新完成登录。",
    ]
    return title, "\n".join(lines)


def _repeat_window_seconds(cfg: dict[str, Any]) -> float:
    repeat_hours = cfg.get("repeatNotifyHours")
    return float(12 if repeat_hours is None else repeat_hours) * 3600


def _send_to_channels(
    cfg: dict[str, Any],
    user: dict[str, Any],
    title: str,
    body: str,
    log: Callable[[str], None],
) -> int:
    username = str(user.get("username") or "").strip()
    channels = pick_channels(cfg, user)
    if not channels:
        log(f"[{username}] 没有启用的通知渠道，只记录不推送")
        return 0
    sent = 0
    for channel in channels:
        ok, detail = notify.send(channel, title, body)
        log(
            f"[{username}] 推送 {channel.get('tag')}（{channel.get('type')}）："
            + ("成功" if ok else f"失败 {detail}")
        )
        if ok:
            sent += 1
    return sent


def _state_ctx(state: StateStore | dict[str, Any]):
    if isinstance(state, StateStore):
        return state.data, state.lock
    return state, contextlib.nullcontext()


def check_user(
    cfg: dict[str, Any],
    state: StateStore | dict[str, Any],
    user: dict[str, Any],
    log: Callable[[str], None],
    history: HistoryStore | None = None,
) -> dict[str, Any]:
    """查一个用户并（必要时）推送。返回 {ok, balance, kwh, error, notified}。"""
    username = str(user.get("username") or "").strip()
    state_dict, lock = _state_ctx(state)
    threshold_raw = user.get("thresholdYuan")
    if threshold_raw is None:
        threshold_raw = cfg.get("thresholdYuan")
    threshold = float(0 if threshold_raw is None else threshold_raw)
    client = Client(user, state_dict, log)

    try:
        result = client.balance()
    except LoginRequired as exc:
        now = int(time.time())
        err = str(exc)
        with lock:
            record = state_dict.setdefault("users", {}).setdefault(username, {})
            record["sessionExpired"] = True
            record.pop("needsMfa", None)
            record["error"] = err
            record["lastCheckAt"] = now
            prev_expired_alerted = record.get("expiredAlertedAt") or 0
        log(f"[{username}] {err}")

        repeat_window = _repeat_window_seconds(cfg)
        sent = 0
        if prev_expired_alerted and now - prev_expired_alerted < repeat_window:
            log(f"[{username}] 仍在会话过期提醒窗口内，本轮不重复推送")
        else:
            title, body = format_expired_message(user, err)
            sent = _send_to_channels(cfg, user, title, body, log)
            if sent:
                with lock:
                    state_dict["users"][username]["expiredAlertedAt"] = now
        return {"ok": False, "error": err, "sessionExpired": True, "notified": sent}
    except Exception as exc:
        now = int(time.time())
        err = str(exc)
        with lock:
            record = state_dict.setdefault("users", {}).setdefault(username, {})
            record["error"] = err
            record["lastCheckAt"] = now
        log(f"[{username}] 查询失败：{err}")
        return {"ok": False, "error": err}

    now = int(time.time())
    with lock:
        record = state_dict.setdefault("users", {}).setdefault(username, {})
        record.pop("needsMfa", None)
        record.update({
            "balance": result["balance"],
            "kwh": result["kwh"],
            "room": result.get("room"),
            "meter": result.get("meter"),
            "lastCheckAt": now,
            "sessionExpired": False,
            "expiredAlertedAt": 0,
            "error": "",
        })
        state_dict["lastCheckAt"] = now
        prev_alerted = record.get("alertedAt") or 0

    if history is not None:
        try:
            history.record(
                username=username,
                balance=result["balance"],
                kwh=result["kwh"],
                room=result.get("room"),
                meter=result.get("meter"),
                ts=now,
            )
        except Exception as exc:
            log(f"[{username}] 写入历史记录失败：{exc}")

    log(
        f"[{username}] 余额 {fmt_yuan(result['balance'])} 元，"
        f"剩余 {fmt_yuan(result['kwh'])} 度，阈值 {fmt_yuan(threshold)}"
    )

    if result["balance"] >= threshold:
        with lock:
            state_dict["users"][username]["alertedAt"] = 0
        return {"ok": True, "balance": result["balance"], "kwh": result["kwh"], "notified": 0}

    repeat_window = _repeat_window_seconds(cfg)
    if prev_alerted and now - prev_alerted < repeat_window:
        log(f"[{username}] 仍在告警窗口内，本轮不重复推送")
        return {"ok": True, "balance": result["balance"], "kwh": result["kwh"], "notified": 0}

    title, body = format_message(user, result, threshold)
    sent = _send_to_channels(cfg, user, title, body, log)
    if sent:
        with lock:
            state_dict["users"][username]["alertedAt"] = now
    return {"ok": True, "balance": result["balance"], "kwh": result["kwh"], "notified": sent}


def check_all(
    cfg: dict[str, Any],
    state: StateStore | dict[str, Any],
    log: Callable[[str], None] | None = None,
    history: HistoryStore | None = None,
) -> list[dict[str, Any]]:
    log_fn = log or (lambda _msg: None)
    users = [u for u in cfg.get("users") or [] if u.get("enabled", True) and u.get("username")]
    if not users:
        log_fn("没有可检查的用户")
    return [check_user(cfg, state, user, log_fn, history=history) for user in users]


class Monitor(threading.Thread):
    """后台线程：立即查一次，然后按 intervalMinutes 倒计时。"""

    def __init__(
        self,
        cfg: dict[str, Any] | Callable[[], dict[str, Any]],
        state: StateStore | dict[str, Any],
        log: Callable[[str], None] | None = None,
        on_tick: Callable[[int], None] | None = None,
        save_state: Callable[[], None] | None = None,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
        history: HistoryStore | None = None,
    ) -> None:
        super().__init__(daemon=True, name="uestc-energy-monitor")
        self._cfg_source = cfg
        self.state = state
        self.history = history
        self.log = log or (lambda _msg: None)
        self.on_tick = on_tick or (lambda _sec: None)
        self.save_state = save_state or (lambda: None)
        self.on_event = on_event or (lambda _kind, _payload: None)
        self.stop_event = threading.Event()
        self.wake_event = threading.Event()
        self.remaining_seconds = 0

    def _current_cfg(self) -> dict[str, Any]:
        return self._cfg_source() if callable(self._cfg_source) else self._cfg_source

    def stop(self) -> None:
        self.stop_event.set()
        self.wake_event.set()

    def check_now(self) -> None:
        self.wake_event.set()

    def run(self) -> None:
        self.on_event("monitor", {"running": True, "seconds": 0})
        try:
            while not self.stop_event.is_set():
                cfg = self._current_cfg()
                try:
                    if isinstance(self.state, StateStore):
                        self.state.reload()
                    check_all(cfg, self.state, self.log, history=self.history)
                    self.save_state()
                    self.on_event("state", {})
                except Exception as exc:
                    self.log(f"轮询异常：{exc}")

                cfg = self._current_cfg()
                seconds = max(1, int(float(cfg.get("intervalMinutes") or 30) * 60))
                self.remaining_seconds = seconds
                self.on_tick(seconds)
                self.on_event("tick", {"seconds": seconds})
                while seconds > 0 and not self.stop_event.is_set():
                    if self.wake_event.wait(timeout=1.0):
                        self.wake_event.clear()
                        break
                    seconds -= 1
                    self.remaining_seconds = seconds
                    self.on_tick(seconds)
                    self.on_event("tick", {"seconds": seconds})
        finally:
            self.remaining_seconds = 0
            self.on_event("monitor", {"running": False, "seconds": 0})
