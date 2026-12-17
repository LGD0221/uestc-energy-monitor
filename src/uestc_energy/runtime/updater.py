"""应用内 GitHub 更新：检查最新 Release、下载校验便携包并拉起外部替换脚本重启。"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import requests

from .. import __version__
from ..storage import config

GITHUB_REPO = "LGD0221/uestc-energy-monitor"
RELEASES_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE_URL = f"https://github.com/{GITHUB_REPO}/releases"
MAX_ARCHIVE_BYTES = 120 * 1024 * 1024  # 120 MB
_ALLOWED_DOWNLOAD_HOSTS = (
    "github.com",
    "api.github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
    "github-releases.githubusercontent.com",
)
_REQUIRED_PORTABLE_ITEMS = ("uestc-energy.exe", "app", "runtime")


def _headers() -> dict[str, str]:
    return {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"uestc-energy-monitor/{__version__}",
    }


def parse_version(raw: str) -> tuple[tuple[int, ...], int, str]:
    """解析版本号为可比较元组：(主版本数字元组, 正式版标记[1=正式/0=预发布], 预发布后缀)。"""
    cleaned = str(raw or "").strip()
    if cleaned.lower().startswith("v"):
        cleaned = cleaned[1:]
    if not cleaned:
        return ((0,), 0, "")
    main_part, _, pre_part = cleaned.partition("-")
    nums: list[int] = []
    for seg in main_part.split("."):
        m = re.match(r"^(\d+)", seg.strip())
        if not m:
            break
        nums.append(int(m.group(1)))
    if not nums:
        nums = [0]
    while len(nums) > 1 and nums[-1] == 0:
        nums.pop()
    is_release = 0 if pre_part else 1
    return (tuple(nums), is_release, pre_part.lower())


def is_newer_version(latest: str, current: str) -> bool:
    """判断 latest 是否严格高于 current。"""
    return parse_version(latest) > parse_version(current)


def is_allowed_download_url(url: str) -> bool:
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme != "https":
        return False
    host = (parsed.hostname or "").lower()
    return host in _ALLOWED_DOWNLOAD_HOSTS or host.endswith(".githubusercontent.com")


def is_portable_install(root: Path | None = None) -> bool:
    """判断当前是否为 Windows 便携版安装目录（支持原地自动替换更新）。"""
    if sys.platform != "win32":
        return False
    base = (root or config.app_dir()).resolve()
    return (
        (base / "uestc-energy.exe").is_file()
        and (base / "app" / "main.py").is_file()
        and (base / "runtime").is_dir()
    )


def self_update_capability(root: Path | None = None) -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "当前平台非 Windows，不支持便携版原地更新"
    if is_portable_install(root):
        return True, ""
    return False, "当前为源码运行模式，仅 Windows 便携版支持一键原地更新（可前往 GitHub Releases 手动下载或通过 git pull 更新）"


def select_portable_asset(assets: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    """从 GitHub Release assets 中优先挑选 Windows 便携版 .zip 资产。"""
    candidates = [a for a in (assets or []) if isinstance(a, dict)]
    zip_assets = [
        a for a in candidates
        if str(a.get("name") or "").lower().endswith(".zip")
        and str(a.get("browser_download_url") or "").strip()
    ]
    for asset in zip_assets:
        name = str(asset.get("name") or "").lower()
        if "windows-portable" in name or "portable" in name:
            return asset
    return zip_assets[0] if zip_assets else None


def check_latest_release(
    current_version: str = __version__,
    timeout: float = 15.0,
    root: Path | None = None,
) -> dict[str, Any]:
    """查询 GitHub 最新 Release 信息并与当前版本对比。"""
    try:
        resp = requests.get(RELEASES_API_URL, headers=_headers(), timeout=timeout)
    except requests.RequestException as exc:
        raise RuntimeError(f"无法连接 GitHub 检查更新：{exc}") from exc

    if resp.status_code == 404:
        raise RuntimeError("尚未在 GitHub 检测到已发布的 Release")
    if resp.status_code == 403:
        raise RuntimeError("GitHub API 请求受限（可能触发频率限制），请稍后再试或直接访问 Releases 页面")
    if resp.status_code >= 400:
        raise RuntimeError(f"检查更新失败：GitHub 返回 HTTP {resp.status_code}")

    try:
        payload = resp.json()
    except ValueError as exc:
        raise RuntimeError("GitHub 返回数据格式异常") from exc

    if not isinstance(payload, dict):
        raise RuntimeError("GitHub 返回数据格式异常")

    latest_tag = str(payload.get("tag_name") or "").strip()
    if not latest_tag:
        raise RuntimeError("未能从 GitHub Release 中解析版本号")

    latest_version = latest_tag[1:] if latest_tag.lower().startswith("v") else latest_tag
    asset = select_portable_asset(payload.get("assets"))
    download_url = str((asset or {}).get("browser_download_url") or "").strip()
    if download_url and not is_allowed_download_url(download_url):
        download_url = ""

    can_self_update, reason = self_update_capability(root)
    return {
        "currentVersion": current_version,
        "latestVersion": latest_version,
        "latestTag": latest_tag,
        "hasUpdate": is_newer_version(latest_tag, current_version),
        "releaseName": str(payload.get("name") or latest_tag).strip(),
        "releaseNotes": str(payload.get("body") or "").strip(),
        "releaseUrl": str(payload.get("html_url") or RELEASES_PAGE_URL).strip(),
        "publishedAt": str(payload.get("published_at") or "").strip(),
        "assetName": str((asset or {}).get("name") or "").strip(),
        "assetSize": int((asset or {}).get("size") or 0),
        "downloadUrl": download_url,
        "canSelfUpdate": can_self_update,
        "selfUpdateReason": reason,
    }


def _safe_extract_zip(archive_path: Path, dest_dir: Path) -> None:
    dest_resolved = dest_dir.resolve()
    dest_resolved.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path, "r") as zf:
        for info in zf.infolist():
            member_path = Path(info.filename)
            if member_path.is_absolute() or ".." in member_path.parts:
                raise ValueError(f"更新包包含非法路径：{info.filename}")
            target = (dest_resolved / member_path).resolve()
            if target != dest_resolved and dest_resolved not in target.parents:
                raise ValueError(f"更新包包含越界路径：{info.filename}")
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)


def _locate_portable_payload(extracted_dir: Path) -> Path:
    def _valid(candidate: Path) -> bool:
        return (
            (candidate / "uestc-energy.exe").is_file()
            and (candidate / "app" / "main.py").is_file()
            and (candidate / "runtime").is_dir()
            and (
                (candidate / "runtime" / "pythonw.exe").is_file()
                or (candidate / "runtime" / "python.exe").is_file()
            )
        )

    if _valid(extracted_dir):
        return extracted_dir
    subdirs = [p for p in extracted_dir.iterdir() if p.is_dir()]
    if len(subdirs) == 1 and _valid(subdirs[0]):
        return subdirs[0]
    raise ValueError("更新包缺少必要文件（uestc-energy.exe、app/main.py 或 runtime/），已中止更新")


def cleanup_old_staging(updates_root: Path) -> None:
    if not updates_root.is_dir():
        return
    for child in list(updates_root.iterdir()):
        try:
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)
        except OSError:
            continue


def download_and_stage_update(
    download_url: str,
    asset_name: str = "",
    updates_root: Path | None = None,
    timeout: float = 60.0,
    on_progress: Callable[[str, int, int, int], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> Path:
    """下载便携版 .zip 并解压校验到暂存目录，返回可直接替换的 payload 根目录。"""
    if not is_allowed_download_url(download_url):
        raise ValueError("下载地址不在受信任的 GitHub 域名范围内")

    base_updates = (updates_root or (config.data_dir() / "updates")).resolve()
    base_updates.mkdir(parents=True, exist_ok=True)
    cleanup_old_staging(base_updates)

    stage_root = base_updates / f"stage-{int(time.time())}"
    extract_dir = stage_root / "extracted"
    stage_root.mkdir(parents=True, exist_ok=True)
    archive_name = Path(asset_name or "update.zip").name
    if not archive_name.lower().endswith(".zip"):
        archive_name = "update.zip"
    archive_path = stage_root / archive_name

    downloaded = 0
    total = 0
    try:
        with requests.get(
            download_url,
            headers=_headers(),
            stream=True,
            timeout=timeout,
            allow_redirects=True,
        ) as resp:
            if resp.status_code >= 400:
                raise RuntimeError(f"下载更新包失败：HTTP {resp.status_code}")
            if not is_allowed_download_url(resp.url):
                raise ValueError("下载重定向目标不在受信任的 GitHub 域名范围内")
            try:
                total = int(resp.headers.get("Content-Length") or 0)
            except ValueError:
                total = 0
            if total > MAX_ARCHIVE_BYTES:
                raise ValueError("更新包体积超出安全上限（120 MB）")

            last_report = 0.0
            with open(archive_path, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=131072):
                    if cancel_event and cancel_event.is_set():
                        raise RuntimeError("已取消更新")
                    if not chunk:
                        continue
                    downloaded += len(chunk)
                    if downloaded > MAX_ARCHIVE_BYTES:
                        raise ValueError("更新包体积超出安全上限（120 MB）")
                    fh.write(chunk)
                    now = time.monotonic()
                    if on_progress and (now - last_report >= 0.15 or (total and downloaded >= total)):
                        pct = min(99, int(downloaded * 100 / total)) if total > 0 else 0
                        on_progress("downloading", downloaded, total, pct)
                        last_report = now

        if on_progress:
            on_progress("extracting", downloaded, total or downloaded, 100)

        try:
            _safe_extract_zip(archive_path, extract_dir)
        except zipfile.BadZipFile as exc:
            raise ValueError("下载的更新包已损坏，请重试") from exc

        payload_dir = _locate_portable_payload(extract_dir)
        archive_path.unlink(missing_ok=True)
        return payload_dir
    except Exception:
        shutil.rmtree(stage_root, ignore_errors=True)
        raise


_PS_UPDATE_SCRIPT = r"""param(
    [Parameter(Mandatory=$true)][string]$InstallDir,
    [Parameter(Mandatory=$true)][string]$PayloadDir,
    [Parameter(Mandatory=$true)][int]$OldPid,
    [string]$StageRoot = ""
)

$ErrorActionPreference = "Stop"
$logDir = Join-Path $InstallDir "data\logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$logFile = Join-Path $logDir "update.log"

function Write-UpdateLog([string]$Msg) {
    $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Add-Content -Path $logFile -Value "[$ts] $Msg" -Encoding UTF8
}

function Move-WithRetry([string]$Src, [string]$Dst, [int]$Retries = 20) {
    for ($i = 1; $i -le $Retries; $i++) {
        try {
            Move-Item -LiteralPath $Src -Destination $Dst -Force
            return
        } catch {
            if ($i -eq $Retries) { throw }
            Start-Sleep -Milliseconds 300
        }
    }
}

Write-UpdateLog "开始应用便携版更新，等待旧进程 PID=$OldPid 退出..."
$deadline = (Get-Date).AddSeconds(30)
while ((Get-Date) -lt $deadline) {
    $proc = Get-Process -Id $OldPid -ErrorAction SilentlyContinue
    if (-not $proc) { break }
    Start-Sleep -Milliseconds 250
}
Start-Sleep -Milliseconds 500

$targets = @("uestc-energy.exe", "app", "runtime")
$backedUp = New-Object System.Collections.Generic.List[string]
$replaced = New-Object System.Collections.Generic.List[string]

try {
    foreach ($name in $targets) {
        $dst = Join-Path $InstallDir $name
        $bak = Join-Path $InstallDir ($name + ".old")
        if (Test-Path -LiteralPath $bak) {
            Remove-Item -LiteralPath $bak -Recurse -Force -ErrorAction SilentlyContinue
        }
        if (Test-Path -LiteralPath $dst) {
            Move-WithRetry $dst $bak
            $backedUp.Add($name)
        }
    }

    foreach ($name in $targets) {
        $src = Join-Path $PayloadDir $name
        $dst = Join-Path $InstallDir $name
        Move-WithRetry $src $dst
        $replaced.Add($name)
    }

    foreach ($name in $backedUp) {
        $bak = Join-Path $InstallDir ($name + ".old")
        Remove-Item -LiteralPath $bak -Recurse -Force -ErrorAction SilentlyContinue
    }
    if ($StageRoot -and (Test-Path -LiteralPath $StageRoot)) {
        Remove-Item -LiteralPath $StageRoot -Recurse -Force -ErrorAction SilentlyContinue
    }

    Write-UpdateLog "文件替换完成，正在启动新版本..."
    $exePath = Join-Path $InstallDir "uestc-energy.exe"
    Start-Process -FilePath $exePath -WorkingDirectory $InstallDir
} catch {
    Write-UpdateLog ("更新失败，开始回滚：" + $_.Exception.Message)
    foreach ($name in $replaced) {
        $dst = Join-Path $InstallDir $name
        Remove-Item -LiteralPath $dst -Recurse -Force -ErrorAction SilentlyContinue
    }
    foreach ($name in $backedUp) {
        $dst = Join-Path $InstallDir $name
        $bak = Join-Path $InstallDir ($name + ".old")
        if (Test-Path -LiteralPath $bak) {
            try { Move-WithRetry $bak $dst 5 } catch {}
        }
    }
    throw
} finally {
    try {
        Remove-Item -LiteralPath $MyInvocation.MyCommand.Path -Force -ErrorAction SilentlyContinue
    } catch {}
}
"""


def build_updater_script_path(pid: int | None = None) -> Path:
    use_pid = pid if pid is not None else os.getpid()
    return Path(tempfile.gettempdir()) / f"uestc-energy-update-{use_pid}-{int(time.time())}.ps1"


def launch_portable_updater(
    install_dir: Path,
    payload_dir: Path,
    old_pid: int | None = None,
    stage_root: Path | None = None,
) -> Path:
    """写出独立 PowerShell 更新脚本并静默拉起外部更新进程。"""
    if sys.platform != "win32":
        raise RuntimeError("仅支持 Windows 便携版原地更新")

    use_pid = old_pid if old_pid is not None else os.getpid()
    script_path = build_updater_script_path(use_pid)
    script_path.write_text(_PS_UPDATE_SCRIPT, encoding="utf-8-sig")

    cmd = [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-WindowStyle",
        "Hidden",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script_path),
        "-InstallDir",
        str(install_dir.resolve()),
        "-PayloadDir",
        str(payload_dir.resolve()),
        "-OldPid",
        str(use_pid),
    ]
    if stage_root is not None:
        cmd.extend(["-StageRoot", str(stage_root.resolve())])

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(
        cmd,
        cwd=str(tempfile.gettempdir()),
        close_fds=True,
        creationflags=flags,
    )
    return script_path
