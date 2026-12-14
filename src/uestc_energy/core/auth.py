"""统一身份认证（CAS）会话与纯 Cookie 静默续期。

链路（门户前端 /common/actionCasLogin）：
携带已有 CAS Cookie（如 CASTGC）访问门户入口 → 若 CAS 会话仍有效则静默下发新的
cookie_vjuid_portal_login；若已彻底过期则返回 False，由调用方提示重新浏览器登录。
"""

from __future__ import annotations

from urllib.parse import quote

import requests

CAS_BASE = "https://idas.uestc.edu.cn"
PORTAL = "https://online.uestc.edu.cn"
PORTAL_HOME = PORTAL + "/page/"
CAS_ENTRY = PORTAL + "/common/actionCasLogin"
# 门户会话 Cookie（域 .uestc.edu.cn）
PORTAL_COOKIE = "cookie_vjuid_portal_login"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36 Edg/157.0.0.0"
)


def service_url(redirect: str = PORTAL_HOME) -> str:
    """门户给 CAS 的 service：回跳入口 + redirect_url。"""
    return CAS_ENTRY + "?redirect_url=" + quote(redirect, safe="")


SERVICE = service_url()


def new_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "User-Agent": UA,
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    })
    return session


def portal_ready(session: requests.Session) -> bool:
    return any(cookie.name == PORTAL_COOKIE and cookie.value for cookie in session.cookies)


def _clear_portal_cookie(session: requests.Session) -> None:
    """清除旧的门户会话 Cookie，保留 CAS 侧 Cookie（如 CASTGC）用于静默续期。"""
    stale = [
        (cookie.domain, cookie.path, cookie.name)
        for cookie in session.cookies
        if cookie.name == PORTAL_COOKIE
    ]
    for domain, path, name in stale:
        try:
            session.cookies.clear(domain=domain, path=path, name=name)
        except KeyError:
            continue


def refresh_portal(session: requests.Session) -> bool:
    """尝试仅凭现有 CAS Cookie 静默换取新的门户会话 Cookie。

    返回 True 表示静默续期成功；返回 False 表示 CAS 会话也已失效，需重新浏览器登录。
    网络异常会原样抛出，避免误判为会话过期。
    """
    _clear_portal_cookie(session)
    session.get(CAS_ENTRY, params={"redirect_url": PORTAL_HOME}, timeout=25)
    return portal_ready(session)
