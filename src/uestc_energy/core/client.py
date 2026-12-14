"""按用户维护登录会话：浏览器 Cookie 缓存 + 纯 Cookie 静默续期。"""

from __future__ import annotations

import json
import time

import requests

from . import api, auth
from ..storage import secret


class LoginRequired(Exception):
    """未登录或会话已彻底过期，需要通过浏览器重新登录。"""


def _dump_cookies(session) -> str:
    return json.dumps([
        {"name": c.name, "value": c.value, "domain": c.domain, "path": c.path or "/"}
        for c in session.cookies
    ])


def _guess_domain(name: str) -> str:
    if name == auth.PORTAL_COOKIE:
        return ".uestc.edu.cn"
    if name.startswith("Bk8UVSeWhgi3"):
        return "online.uestc.edu.cn"
    return "idas.uestc.edu.cn"


def _load_cookies(session, blob: str) -> None:
    data = json.loads(blob)
    if isinstance(data, dict):  # 旧格式：只存了 name: value，按用途补域
        data = [{"name": k, "value": v, "domain": _guess_domain(k)} for k, v in data.items()]
    for item in data:
        try:
            session.cookies.set(
                item["name"],
                item["value"],
                domain=item.get("domain") or None,
                path=item.get("path") or "/",
            )
        except Exception:
            continue


class Client:
    def __init__(self, user: dict, state: dict, log=None):
        self.username = str(user.get("username") or "").strip()
        self.state = state
        self.log = log or (lambda message: None)
        self.session: requests.Session | None = None

    # ---- 会话持久化 ----
    def _saved(self):
        return (self.state.get("sessions") or {}).get(self.username)

    def _persist(self) -> None:
        if not self.session:
            return
        self.state.setdefault("sessions", {})[self.username] = {
            "cookies": secret.protect(_dump_cookies(self.session)),
            "savedAt": int(time.time()),
        }

    def _drop(self) -> None:
        self.session = None
        (self.state.get("sessions") or {}).pop(self.username, None)

    def _restore(self) -> bool:
        saved = self._saved()
        if not saved:
            return False
        try:
            blob = secret.unprotect(saved["cookies"])
        except Exception:
            return False
        session = auth.new_session()
        try:
            _load_cookies(session, blob)
        except Exception:
            return False
        self.session = session
        return True

    def import_cookies(self, cookies: list) -> None:
        """从浏览器登录导入捕获到的 Cookie 并加密持久化。"""
        session = auth.new_session()
        for item in cookies:
            try:
                session.cookies.set(
                    item["name"],
                    item["value"],
                    domain=item.get("domain") or None,
                    path=item.get("path") or "/",
                )
            except Exception:
                continue
        if not auth.portal_ready(session):
            raise RuntimeError("导入的凭证中缺少门户会话 Cookie")
        self.session = session
        self._persist()
        self.log("已导入浏览器会话：" + self.username)

    # ---- 查询与纯 Cookie 静默续期 ----
    def _silent_renew(self, session: requests.Session) -> requests.Session:
        if auth.refresh_portal(session):
            self.session = session
            self._persist()
            self.log("已通过 CAS Cookie 静默续期：" + self.username)
            return session
        self._drop()
        raise LoginRequired("登录会话已过期，请在面板点击「浏览器登录」重新登录")

    def ensure(self) -> requests.Session:
        if self.session:
            return self.session
        if not self._restore():
            raise LoginRequired("尚未登录，请在面板点击「浏览器登录」")
        assert self.session is not None
        if not auth.portal_ready(self.session):
            self.log("缺少门户会话 Cookie，尝试纯 Cookie 静默续期：" + self.username)
            return self._silent_renew(self.session)
        return self.session

    def balance(self) -> dict:
        session = self.ensure()
        try:
            return api.query(session)
        except api.SessionExpired:
            self.log("门户会话已失效，尝试纯 Cookie 静默续期：" + self.username)
            renewed = self._silent_renew(session)
            try:
                return api.query(renewed)
            except api.SessionExpired as exc:
                self._drop()
                raise LoginRequired("登录会话已过期，请在面板点击「浏览器登录」重新登录") from exc
