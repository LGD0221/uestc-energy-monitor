"""浏览器手动登录并自动捕获凭证：复用本机 Edge/Chrome + 本地 CDP，零额外重型依赖。"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse
from urllib.request import ProxyHandler, build_opener

from . import auth

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def find_browser() -> str | None:
    """查找本机可用的 Chromium 系浏览器（Edge / Chrome / Chromium）。"""
    candidates: list[str] = []
    roots = [
        os.environ.get("PROGRAMFILES(X86)", ""),
        os.environ.get("PROGRAMFILES", ""),
        os.environ.get("LOCALAPPDATA", ""),
    ]
    rel_paths = [
        r"Microsoft\Edge\Application\msedge.exe",
        r"Google\Chrome\Application\chrome.exe",
    ]
    for root in roots:
        if not root:
            continue
        for rel in rel_paths:
            candidates.append(str(Path(root) / rel))
    for name in ("msedge", "chrome", "chromium"):
        found = shutil.which(name)
        if found:
            candidates.append(found)

    for path in candidates:
        if path and Path(path).exists():
            return path
    return None


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _ws_encode_client_frame(payload: bytes, opcode: int = 0x1) -> bytes:
    """编码 RFC6455 客户端->服务端帧（必须带 4 字节掩码）。"""
    mask = os.urandom(4)
    length = len(payload)
    header = bytearray([0x80 | opcode])
    if length < 126:
        header.append(0x80 | length)
    elif length < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", length))
    header.extend(mask)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return bytes(header) + masked


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("WebSocket 连接已关闭")
        buf.extend(chunk)
    return bytes(buf)


def _ws_read_frame(sock: socket.socket) -> tuple[bool, int, bytes]:
    b1, b2 = _recv_exact(sock, 2)
    fin = bool(b1 & 0x80)
    opcode = b1 & 0x0F
    masked = bool(b2 & 0x80)
    length = b2 & 0x7F
    if length == 126:
        length = struct.unpack("!H", _recv_exact(sock, 2))[0]
    elif length == 127:
        length = struct.unpack("!Q", _recv_exact(sock, 8))[0]
    mask = _recv_exact(sock, 4) if masked else b""
    data = _recv_exact(sock, length) if length else b""
    if masked:
        data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
    return fin, opcode, data


class _CdpClient:
    """极简纯标准库本地 CDP WebSocket 客户端。"""

    def __init__(self, ws_url: str, timeout: float = 10.0) -> None:
        parsed = urlparse(ws_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        self._sock = socket.create_connection((host, port), timeout=timeout)
        self._sock.settimeout(timeout)
        self._id = 0

        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        ).encode("ascii")
        self._sock.sendall(req)

        resp = bytearray()
        while b"\r\n\r\n" not in resp:
            chunk = self._sock.recv(1024)
            if not chunk:
                raise ConnectionError("CDP WebSocket 握手失败")
            resp.extend(chunk)
        header_text = resp.split(b"\r\n\r\n", 1)[0].decode("latin1")
        if " 101 " not in header_text.splitlines()[0]:
            raise ConnectionError("CDP WebSocket 握手被拒绝：" + header_text.splitlines()[0])
        expected = base64.b64encode(hashlib.sha1((key + _WS_GUID).encode("ascii")).digest()).decode("ascii")
        if expected not in header_text:
            raise ConnectionError("CDP WebSocket 握手校验失败")

    def _read_message(self) -> str:
        parts = bytearray()
        while True:
            fin, opcode, data = _ws_read_frame(self._sock)
            if opcode == 0x8:  # Close
                raise ConnectionError("CDP 连接已关闭")
            if opcode == 0x9:  # Ping -> Pong
                self._sock.sendall(_ws_encode_client_frame(data, opcode=0xA))
                continue
            if opcode in (0x1, 0x2, 0x0):
                parts.extend(data)
                if fin:
                    return parts.decode("utf-8", errors="replace")

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._id += 1
        req_id = self._id
        body = json.dumps({"id": req_id, "method": method, "params": params or {}}).encode("utf-8")
        self._sock.sendall(_ws_encode_client_frame(body, opcode=0x1))
        while True:
            msg = json.loads(self._read_message())
            if msg.get("id") == req_id:
                if "error" in msg:
                    raise RuntimeError(str(msg["error"]))
                return msg.get("result") or {}

    def close(self) -> None:
        try:
            self._sock.close()
        except Exception:
            pass


def extract_uestc_cookies(raw_cookies: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """从 CDP 返回的 Cookie 列表中提取 uestc.edu.cn 相关会话 Cookie。"""
    cookies: list[dict[str, Any]] = []
    for item in raw_cookies or []:
        domain = str(item.get("domain") or "")
        name = str(item.get("name") or "")
        value = str(item.get("value") or "")
        if not name or not value:
            continue
        if domain.endswith("uestc.edu.cn"):
            cookies.append({
                "name": name,
                "value": value,
                "domain": domain,
                "path": str(item.get("path") or "/"),
            })
    return cookies


def _has_portal_cookie(cookies: list[dict[str, Any]]) -> bool:
    return any(c.get("name") == auth.PORTAL_COOKIE and c.get("value") for c in cookies)


_LOCAL_HTTP_OPENER = build_opener(ProxyHandler({}))


def _wait_cdp_ws_url(port: int, proc: subprocess.Popen, timeout: float = 15.0) -> str:
    deadline = time.time() + timeout
    url = f"http://127.0.0.1:{port}/json/version"
    # Windows 下 Edge 启动器进程常在移交窗口后立刻退出，因此即使 proc.poll() 非 None 也继续短等 CDP 端口就绪
    exited_at: float | None = None
    while time.time() < deadline:
        try:
            with _LOCAL_HTTP_OPENER.open(url, timeout=1.5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                ws_url = data.get("webSocketDebuggerUrl")
                if ws_url:
                    return str(ws_url)
        except Exception:
            if proc.poll() is not None:
                if exited_at is None:
                    exited_at = time.time()
                elif time.time() - exited_at >= 5.0:
                    raise RuntimeError("浏览器启动后提前退出")
            time.sleep(0.25)
    raise RuntimeError("等待浏览器调试端口就绪超时")


def _has_open_page(cdp: _CdpClient) -> bool:
    res = cdp.call("Target.getTargets")
    targets = res.get("targetInfos") or []
    return any(str(t.get("type") or "") == "page" for t in targets)


def login_via_browser(
    timeout: float = 180.0,
    log: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """启动独立浏览器窗口让用户手动登录并过验证码，登录成功后自动捕获 Cookie。"""
    log_fn = log or (lambda _msg: None)
    browser_path = find_browser()
    if not browser_path:
        raise RuntimeError("未找到本机 Edge 或 Chrome 浏览器，无法启动浏览器登录")

    port = _pick_free_port()
    tmp_dir = tempfile.mkdtemp(prefix="uestc-login-")
    login_url = auth.SERVICE

    cmd = [
        browser_path,
        f"--user-data-dir={tmp_dir}",
        f"--remote-debugging-port={port}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-background-mode",
        "--new-window",
        login_url,
    ]
    log_fn(f"正在打开浏览器（{Path(browser_path).name}），请在弹出窗口中完成登录与验证码…")
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    cdp: _CdpClient | None = None
    try:
        ws_url = _wait_cdp_ws_url(port, proc, timeout=15.0)
        cdp = _CdpClient(ws_url, timeout=10.0)

        deadline = time.time() + max(15.0, float(timeout))
        started_at = time.time()
        saw_page = False
        while time.time() < deadline:
            if cancel_event and cancel_event.is_set():
                raise RuntimeError("已取消浏览器登录")
            try:
                res = cdp.call("Storage.getCookies")
                cookies = extract_uestc_cookies(res.get("cookies") or [])
                if _has_portal_cookie(cookies):
                    # 稍等 0.5 秒让门户落地其余 Cookie
                    time.sleep(0.5)
                    res2 = cdp.call("Storage.getCookies")
                    cookies = extract_uestc_cookies(res2.get("cookies") or [])
                    log_fn(f"已捕获门户会话凭证（共 {len(cookies)} 条 Cookie）")
                    try:
                        cdp.call("Browser.close")
                    except Exception:
                        pass
                    return {"cookies": cookies}
                if _has_open_page(cdp):
                    saw_page = True
                elif saw_page or (time.time() - started_at >= 3.0):
                    raise RuntimeError("浏览器窗口已关闭，未完成登录")
            except (ConnectionError, OSError):
                raise RuntimeError("浏览器窗口已关闭，未完成登录")
            time.sleep(1.0)
        raise RuntimeError("浏览器登录超时，请重试")
    finally:
        if cdp:
            try:
                cdp.call("Browser.close")
            except Exception:
                pass
            cdp.close()
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        # 清理临时 Profile 目录（Windows 上进程释放文件可能略慢，重试几次）
        for _ in range(5):
            try:
                shutil.rmtree(tmp_dir, ignore_errors=False)
                break
            except Exception:
                time.sleep(0.3)
        else:
            shutil.rmtree(tmp_dir, ignore_errors=True)
