"""数据迁移包（.zip）导出与导入：全程零明文密钥，支持同机 DPAPI 复用与跨机安全迁移。"""

from __future__ import annotations

import copy
import io
import json
import os
import tempfile
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from .. import __version__
from . import config, secret
from .history import HistoryStore
from .models import AppConfig

SCHEMA_VERSION = 1
MAX_IMPORT_BYTES = 50 * 1024 * 1024  # 50 MB
EXPORT_MODES = {"dpapi", "redacted"}


def _strip_channel_secrets(cfg: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(cfg)
    secret_fields = config.SECRET_FIELDS.get("channels", ())
    for ch in out.get("channels") or []:
        if isinstance(ch, dict):
            for field in secret_fields:
                if field in ch:
                    ch[field] = ""
    return out


def _encrypt_config_for_archive(cfg: dict[str, Any]) -> dict[str, Any]:
    normalized = AppConfig.from_dict(cfg).to_dict()
    out = copy.deepcopy(normalized)
    for key, fields in config.SECRET_FIELDS.items():
        out[key] = config._encrypt_collection(out.get(key), fields)
    return out


def export_archive(
    cfg: dict[str, Any],
    history_store: HistoryStore,
    state_store: config.StateStore,
    mode: str = "dpapi",
) -> tuple[str, bytes]:
    """打包 config.json、data/state.json 与 data/history.db 快照为 .zip（绝不含明文密钥）。"""
    norm_mode = str(mode or "dpapi").strip().lower()
    if norm_mode not in EXPORT_MODES:
        raise ValueError(f"不支持的导出模式：{mode}")

    normalized_cfg = AppConfig.from_dict(cfg).to_dict()
    if norm_mode == "redacted":
        export_cfg = _strip_channel_secrets(normalized_cfg)
    else:
        export_cfg = _encrypt_config_for_archive(normalized_cfg)

    with state_store.lock:
        export_state = copy.deepcopy(state_store.data)
    if norm_mode == "redacted":
        export_state.pop("sessions", None)

    tmp_db_path = ""
    history_rows = 0
    try:
        with tempfile.NamedTemporaryFile(suffix=".db", prefix="uestc-energy-export-", delete=False) as fh:
            tmp_db_path = fh.name
        history_rows = history_store.backup_to(Path(tmp_db_path))
        db_bytes = Path(tmp_db_path).read_bytes()
    finally:
        if tmp_db_path:
            try:
                os.unlink(tmp_db_path)
            except OSError:
                pass

    now = int(time.time())
    manifest = {
        "schemaVersion": SCHEMA_VERSION,
        "appVersion": __version__,
        "exportedAt": now,
        "mode": norm_mode,
        "historyRows": history_rows,
        "files": ["config.json", "data/state.json", "data/history.db"],
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
        zf.writestr("config.json", json.dumps(export_cfg, ensure_ascii=False, indent=2).encode("utf-8"))
        zf.writestr("data/state.json", json.dumps(export_state, ensure_ascii=False, indent=2).encode("utf-8"))
        zf.writestr("data/history.db", db_bytes)

    stamp = datetime.fromtimestamp(now).strftime("%Y%m%d-%H%M%S")
    suffix = "-redacted" if norm_mode == "redacted" else ""
    filename = f"uestc-energy-backup-{stamp}{suffix}.zip"
    return filename, buf.getvalue()


def _safe_zip_members(zf: zipfile.ZipFile) -> dict[str, zipfile.ZipInfo]:
    members: dict[str, zipfile.ZipInfo] = {}
    total_size = 0
    for info in zf.infolist():
        if info.is_dir():
            continue
        norm = info.filename.replace("\\", "/").lstrip("./")
        if not norm or norm.startswith("/") or ".." in norm.split("/"):
            raise ValueError(f"迁移包包含非法路径：{info.filename}")
        total_size += info.file_size
        if total_size > MAX_IMPORT_BYTES * 4:
            raise ValueError("迁移包解压后体积超出限制")
        members[norm] = info
    return members


def _merge_imported_config(raw_cfg: dict[str, Any], current_cfg: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """解析导入的 config.json，尝试解密本机 DPAPI 密文；无法解密时提示补填并保留同标签本地密钥。"""
    secret_fields = config.SECRET_FIELDS.get("channels", ())
    had_undecryptable = False
    has_missing_secret = False

    # 建立当前本地渠道密钥索引（仅同 tag + type 才复用，避免错配）
    local_channels: dict[tuple[str, str], dict[str, Any]] = {}
    for ch in current_cfg.get("channels") or []:
        if isinstance(ch, dict):
            key = (str(ch.get("tag") or "").strip(), str(ch.get("type") or "").strip())
            if key[0]:
                local_channels[key] = ch

    merged = copy.deepcopy(config.DEFAULT)
    merged.update(raw_cfg)
    channels_out = []
    for ch in merged.get("channels") or []:
        if not isinstance(ch, dict):
            continue
        item = dict(ch)
        local_match = local_channels.get((str(item.get("tag") or "").strip(), str(item.get("type") or "").strip()))
        for field in secret_fields:
            raw_val = str(item.get(field) or "")
            if raw_val.startswith(secret.PREFIX):
                try:
                    item[field] = secret.unprotect(raw_val)
                except ValueError:
                    had_undecryptable = True
                    item[field] = str((local_match or {}).get(field) or "")
            elif not raw_val and local_match and local_match.get(field):
                item[field] = str(local_match.get(field) or "")
        if item.get("enabled"):
            ch_type = str(item.get("type") or "")
            if (
                (ch_type == "serverchan" and not item.get("sendKey"))
                or (ch_type == "pushplus" and not item.get("token"))
                or (ch_type in {"wecom", "webhook"} and not item.get("webhookUrl"))
                or (ch_type == "email" and not item.get("authCode"))
            ):
                has_missing_secret = True
        channels_out.append(item)
    merged["channels"] = channels_out
    return AppConfig.from_dict(merged).to_dict(), (had_undecryptable or has_missing_secret)


def _merge_imported_state(raw_state: dict[str, Any], state_store: config.StateStore) -> int:
    """合入余额状态与可在本机解密的会话 Cookie，返回成功复用的会话数。"""
    restored_sessions = 0
    with state_store.lock:
        if isinstance(raw_state.get("lastCheckAt"), (int, float)):
            state_store.data["lastCheckAt"] = max(
                int(state_store.data.get("lastCheckAt") or 0),
                int(raw_state["lastCheckAt"]),
            )
        imported_users = raw_state.get("users")
        if isinstance(imported_users, dict):
            users_map = state_store.data.setdefault("users", {})
            for uname, ustate in imported_users.items():
                if isinstance(ustate, dict):
                    users_map[str(uname)] = copy.deepcopy(ustate)

        imported_sessions = raw_state.get("sessions")
        if isinstance(imported_sessions, dict):
            sessions_map = state_store.data.setdefault("sessions", {})
            for uname, blob in imported_sessions.items():
                if not isinstance(blob, str) or not blob:
                    continue
                if blob.startswith(secret.PREFIX):
                    try:
                        secret.unprotect(blob)
                    except ValueError:
                        # 跨机迁移时本机无法解密旧电脑 DPAPI 会话，安全跳过
                        continue
                sessions_map[str(uname)] = blob
                restored_sessions += 1
        state_store.save()
    return restored_sessions


def import_archive(
    archive_bytes: bytes,
    current_cfg: dict[str, Any],
    history_store: HistoryStore,
    state_store: config.StateStore,
) -> dict[str, Any]:
    """从 .zip 迁移包导入配置、状态与历史记录；敏感字段自动用本机 DPAPI 重新加密。"""
    if not archive_bytes:
        raise ValueError("上传的迁移包为空")
    if len(archive_bytes) > MAX_IMPORT_BYTES:
        raise ValueError("迁移包体积不能超过 50 MB")

    try:
        zf = zipfile.ZipFile(io.BytesIO(archive_bytes), "r")
    except zipfile.BadZipFile as exc:
        raise ValueError("无效的 ZIP 迁移包文件") from exc

    with zf:
        members = _safe_zip_members(zf)
        cfg_member = members.get("config.json")
        state_member = members.get("data/state.json") or members.get("state.json")
        db_member = members.get("data/history.db") or members.get("history.db")
        if not (cfg_member or state_member or db_member):
            raise ValueError("迁移包内未找到 config.json、state.json 或 history.db")

        parsed_cfg: dict[str, Any] | None = None
        if cfg_member is not None:
            try:
                raw_cfg = json.loads(zf.read(cfg_member).decode("utf-8"))
            except Exception as exc:
                raise ValueError(f"config.json 解析失败：{exc}") from exc
            if not isinstance(raw_cfg, dict):
                raise ValueError("config.json 格式无效")
            parsed_cfg = raw_cfg

        parsed_state: dict[str, Any] | None = None
        if state_member is not None:
            try:
                raw_state = json.loads(zf.read(state_member).decode("utf-8"))
            except Exception as exc:
                raise ValueError(f"state.json 解析失败：{exc}") from exc
            if not isinstance(raw_state, dict):
                raise ValueError("state.json 格式无效")
            parsed_state = raw_state

        db_bytes: bytes | None = zf.read(db_member) if db_member is not None else None

    # 先验证并合入 SQLite 历史库（避免配置改了一半才发现数据库损坏）
    history_imported = 0
    if db_bytes is not None:
        tmp_db_path = ""
        try:
            with tempfile.NamedTemporaryFile(suffix=".db", prefix="uestc-energy-import-", delete=False) as fh:
                fh.write(db_bytes)
                tmp_db_path = fh.name
            history_imported = history_store.import_from(Path(tmp_db_path))
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"history.db 无效或已损坏：{exc}") from exc
        finally:
            if tmp_db_path:
                try:
                    os.unlink(tmp_db_path)
                except OSError:
                    pass

    reenter_secrets = False
    final_cfg = current_cfg
    if parsed_cfg is not None:
        final_cfg, reenter_secrets = _merge_imported_config(parsed_cfg, current_cfg)
        config.save(final_cfg)

    sessions_restored = 0
    if parsed_state is not None:
        sessions_restored = _merge_imported_state(parsed_state, state_store)

    return {
        "ok": True,
        "configImported": parsed_cfg is not None,
        "users": len(final_cfg.get("users") or []),
        "channels": len(final_cfg.get("channels") or []),
        "historyImported": history_imported,
        "sessionsRestored": sessions_restored,
        "reenterSecretsHint": reenter_secrets,
    }
