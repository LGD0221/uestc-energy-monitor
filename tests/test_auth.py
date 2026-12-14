import unittest

import requests

from uestc_energy.core import auth


class AuthTests(unittest.TestCase):
    def test_refresh_portal_clears_stale_cookie_and_accepts_fresh_cookie(self):
        session = auth.new_session()
        session.cookies.set(auth.PORTAL_COOKIE, "stale-token", domain=".uestc.edu.cn", path="/")
        session.cookies.set("CASTGC", "TGT-valid", domain="idas.uestc.edu.cn", path="/authserver")

        def fake_get(url, **kwargs):
            # 在请求前应已清除旧门户 Cookie，且保留 CASTGC
            self.assertFalse(auth.portal_ready(session))
            self.assertEqual(session.cookies.get("CASTGC"), "TGT-valid")
            session.cookies.set(auth.PORTAL_COOKIE, "fresh-token", domain=".uestc.edu.cn", path="/")
            return requests.Response()

        session.get = fake_get  # type: ignore[method-assign]
        self.assertTrue(auth.refresh_portal(session))
        self.assertEqual(session.cookies.get(auth.PORTAL_COOKIE), "fresh-token")

    def test_refresh_portal_returns_false_when_cas_expired(self):
        session = auth.new_session()
        session.cookies.set(auth.PORTAL_COOKIE, "stale-token", domain=".uestc.edu.cn", path="/")

        def fake_get(url, **kwargs):
            # 模拟 CAS 跳回登录页，未下发新门户 Cookie
            return requests.Response()

        session.get = fake_get  # type: ignore[method-assign]
        self.assertFalse(auth.refresh_portal(session))
        self.assertFalse(auth.portal_ready(session))


if __name__ == "__main__":
    unittest.main()
