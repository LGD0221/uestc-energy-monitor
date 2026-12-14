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
    password: str = ""
    enabled: bool = True
    threshold_yuan: float | None = None
    channel_tags: list[str] = field(default_factory=list)
    fingerprint: str = ""

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> UserConfig:
        username = str(raw.get("username") or "").strip()
        name = str(raw.get("name") or username).strip()
        return cls(
            username=username,
            name=name,
            password=str(raw.get("password") or ""),
            enabled=bool(raw.get("enabled", True)),
            threshold_yuan=_opt_float(raw.get("thresholdYuan")),
            channel_tags=split_tags(raw.get("channelTags")),
            fingerprint=str(raw.get("fingerprint") or "").strip(),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": self.name or self.username,
            "username": self.username,
            "password": self.password,
            "enabled": self.enabled,
        }
        if self.threshold_yuan is not None:
            out["thresholdYuan"] = self.threshold_yuan
        if self.channel_tags:
            out["channelTags"] = list(self.channel_tags)
        if self.fingerprint:
            out["fingerprint"] = self.fingerprint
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

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> ChannelConfig:
        ch_type = str(raw.get("type") or "serverchan").strip()
        port_raw = raw.get("smtpPort")
        try:
            smtp_port = int(port_raw) if port_raw not in (None, "") else 465
        except (TypeError, ValueError):
            smtp_port = 465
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
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "tag": self.tag,
            "type": self.type,
            "enabled": self.enabled,
        }
        if self.type == "serverchan":
            out["sendKey"] = self.send_key
        else:
            out["smtpHost"] = self.smtp_host or "smtp.qq.com"
            out["smtpPort"] = self.smtp_port or 465
            out["username"] = self.username
            out["authCode"] = self.auth_code
            out["to"] = self.to
        return out


@dataclass
class AppConfig:
    interval_minutes: float = 30.0
    threshold_yuan: float = 10.0
    repeat_notify_hours: float = 12.0
    channel_tags: list[str] = field(default_factory=list)
    channels: list[ChannelConfig] = field(default_factory=list)
    users: list[UserConfig] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> AppConfig:
        return cls(
            interval_minutes=max(1.0, float(raw.get("intervalMinutes") or 30.0)),
            threshold_yuan=float(raw.get("thresholdYuan") if raw.get("thresholdYuan") is not None else 10.0),
            repeat_notify_hours=max(0.0, float(raw.get("repeatNotifyHours") if raw.get("repeatNotifyHours") is not None else 12.0)),
            channel_tags=split_tags(raw.get("channelTags")),
            channels=[ChannelConfig.from_dict(ch) for ch in raw.get("channels") or [] if isinstance(ch, dict)],
            users=[UserConfig.from_dict(u) for u in raw.get("users") or [] if isinstance(u, dict)],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "intervalMinutes": self.interval_minutes,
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
    needs_mfa: bool = False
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
            needs_mfa=bool(raw.get("needsMfa", False)),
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
            "needsMfa": self.needs_mfa,
            "error": self.error,
        }
