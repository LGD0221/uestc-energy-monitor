"""配置与状态数据模型：用 dataclass 规范字段并保持与旧版 JSON 向下兼容。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def split_tags(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return [part.strip() for part in str(value or "").replace("，", ",").split(",") if part.strip()]


def _opt_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    return float(value)


@dataclass
class UserConfig:
    username: str
    name: str = ""
    enabled: bool = True
    threshold_yuan: float | None = None
    channel_tags: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> UserConfig:
        username = str(raw.get("username") or "").strip()
        name = str(raw.get("name") or username).strip()
        return cls(
            username=username,
            name=name,
            enabled=bool(raw.get("enabled", True)),
            threshold_yuan=_opt_float(raw.get("thresholdYuan")),
            channel_tags=split_tags(raw.get("channelTags")),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": self.name or self.username,
            "username": self.username,
            "enabled": self.enabled,
        }
        if self.threshold_yuan is not None:
            out["thresholdYuan"] = self.threshold_yuan
        if self.channel_tags:
            out["channelTags"] = list(self.channel_tags)
        return out


@dataclass
class ChannelConfig:
    tag: str
    type: str = "serverchan"
    enabled: bool = True
    send_key: str = ""
    smtp_host: str = "smtp.qq.com"
    smtp_port: int = 465
    username: str = ""
    auth_code: str = ""
    to: str = ""
    token: str = ""
    topic: str = ""
    webhook_url: str = ""
    method: str = "POST"
    headers: str = ""
    body_template: str = ""

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> ChannelConfig:
        ch_type = str(raw.get("type") or "serverchan").strip()
        port_raw = raw.get("smtpPort")
        try:
            smtp_port = int(port_raw) if port_raw not in (None, "") else 465
        except (TypeError, ValueError):
            smtp_port = 465
        method = str(raw.get("method") or "POST").strip().upper()
        if method not in {"POST", "PUT"}:
            method = "POST"
        return cls(
            tag=str(raw.get("tag") or "").strip(),
            type=ch_type,
            enabled=bool(raw.get("enabled", True)),
            send_key=str(raw.get("sendKey") or "").strip(),
            smtp_host=str(raw.get("smtpHost") or "smtp.qq.com").strip(),
            smtp_port=smtp_port,
            username=str(raw.get("username") or "").strip(),
            auth_code=str(raw.get("authCode") or "").strip(),
            to=str(raw.get("to") or "").strip(),
            token=str(raw.get("token") or "").strip(),
            topic=str(raw.get("topic") or "").strip(),
            webhook_url=str(raw.get("webhookUrl") or "").strip(),
            method=method,
            headers=str(raw.get("headers") or "").strip(),
            body_template=str(raw.get("bodyTemplate") or "").strip(),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "tag": self.tag,
            "type": self.type,
            "enabled": self.enabled,
        }
        if self.type == "serverchan":
            out["sendKey"] = self.send_key
        elif self.type == "pushplus":
            out["token"] = self.token
            if self.topic:
                out["topic"] = self.topic
        elif self.type == "wecom":
            out["webhookUrl"] = self.webhook_url
        elif self.type == "webhook":
            out["webhookUrl"] = self.webhook_url
            out["method"] = self.method or "POST"
            if self.headers:
                out["headers"] = self.headers
            if self.body_template:
                out["bodyTemplate"] = self.body_template
        else:
            out["smtpHost"] = self.smtp_host or "smtp.qq.com"
            out["smtpPort"] = self.smtp_port or 465
            out["username"] = self.username
            out["authCode"] = self.auth_code
            out["to"] = self.to
        return out


SCHEDULE_UNIT_LIMITS: dict[str, tuple[int, int]] = {
    "minute": (1, 1439),
    "hour": (1, 23),
    "day": (1, 365),
}


def normalize_schedule_config(
    interval: Any,
    unit: Any = "minute",
    fallback: float = 30.0,
) -> tuple[int, str]:
    norm_unit = str(unit or "minute").strip().lower()
    if norm_unit not in SCHEDULE_UNIT_LIMITS:
        norm_unit = "minute"
    min_val, max_val = SCHEDULE_UNIT_LIMITS[norm_unit]
    raw = fallback if interval in (None, "") else interval
    val = max(min_val, min(max_val, int(round(float(raw or 30)))))
    return val, norm_unit


@dataclass
class AppConfig:
    interval_minutes: float = 30.0
    schedule_unit: str = "minute"
    schedule_interval: int = 30
    threshold_yuan: float = 10.0
    repeat_notify_hours: float = 12.0
    channel_tags: list[str] = field(default_factory=list)
    channels: list[ChannelConfig] = field(default_factory=list)
    users: list[UserConfig] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> AppConfig:
        interval = max(1.0, float(raw.get("intervalMinutes") or 30.0))
        raw_sched_interval = raw.get("scheduleInterval")
        if raw_sched_interval in (None, ""):
            raw_sched_interval = raw.get("scheduleIntervalMinutes")
        schedule_interval, schedule_unit = normalize_schedule_config(
            raw_sched_interval,
            raw.get("scheduleUnit"),
            fallback=interval,
        )
        return cls(
            interval_minutes=interval,
            schedule_unit=schedule_unit,
            schedule_interval=schedule_interval,
            threshold_yuan=float(raw.get("thresholdYuan") if raw.get("thresholdYuan") is not None else 10.0),
            repeat_notify_hours=max(0.0, float(raw.get("repeatNotifyHours") if raw.get("repeatNotifyHours") is not None else 12.0)),
            channel_tags=split_tags(raw.get("channelTags")),
            channels=[ChannelConfig.from_dict(ch) for ch in raw.get("channels") or [] if isinstance(ch, dict)],
            users=[UserConfig.from_dict(u) for u in raw.get("users") or [] if isinstance(u, dict)],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "intervalMinutes": self.interval_minutes,
            "scheduleUnit": self.schedule_unit,
            "scheduleInterval": self.schedule_interval,
            "thresholdYuan": self.threshold_yuan,
            "repeatNotifyHours": self.repeat_notify_hours,
            "channelTags": list(self.channel_tags),
            "channels": [ch.to_dict() for ch in self.channels],
            "users": [u.to_dict() for u in self.users],
        }


@dataclass
class UserState:
    balance: float | None = None
    kwh: float | None = None
    room: str | None = None
    meter: str | None = None
    last_check_at: int = 0
    alerted_at: int = 0
    session_expired: bool = False
    expired_alerted_at: int = 0
    error: str = ""

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> UserState:
        return cls(
            balance=_opt_float(raw.get("balance")),
            kwh=_opt_float(raw.get("kwh")),
            room=raw.get("room"),
            meter=raw.get("meter"),
            last_check_at=int(raw.get("lastCheckAt") or 0),
            alerted_at=int(raw.get("alertedAt") or 0),
            session_expired=bool(raw.get("sessionExpired", False)),
            expired_alerted_at=int(raw.get("expiredAlertedAt") or 0),
            error=str(raw.get("error") or ""),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "balance": self.balance,
            "kwh": self.kwh,
            "room": self.room,
            "meter": self.meter,
            "lastCheckAt": self.last_check_at,
            "alertedAt": self.alerted_at,
            "sessionExpired": self.session_expired,
            "expiredAlertedAt": self.expired_alerted_at,
            "error": self.error,
        }
