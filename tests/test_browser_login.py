import socket
import unittest
from unittest.mock import patch

from uestc_energy.core import api, auth, browser_login
from uestc_energy.core.client import Client, LoginRequired


class BrowserLoginTests(unittest.TestCase):
    def test_extract_uestc_cookies(self):
        raw = [
            {"name": "other", "value": "x", "domain": ".example.com", "path": "/"},
            {"name": auth.PORTAL_COOKIE, "value": "portal-token-123", "domain": ".uestc.edu.cn", "path": "/"},
            {"name": "CASTGC", "value": "TGT-123", "domain": "idas.uestc.edu.cn", "path": "/authserver"},
        ]
        cookies = browser_login.extract_uestc_cookies(raw)
        self.assertEqual(len(cookies), 2)
        self.assertTrue(browser_login._has_portal_cookie(cookies))

    def test_ws_frame_roundtrip_over_socketpair(self):
        s1, s2 = socket.socketpair()
        try:
            payload = ("hello-cdp-" * 50).encode("utf-8")  # > 126 bytes to exercise 16-bit length
            s1.sendall(browser_login._ws_encode_client_frame(payload, opcode=0x1))
            fin, opcode, decoded = browser_login._ws_read_frame(s2)
            self.assertTrue(fin)
            self.assertEqual(opcode, 0x1)
            self.assertEqual(decoded, payload)
        finally:
            s1.close()
            s2.close()

    def test_client_import_cookies_and_ensure_restores_session(self):
        state = {}
        user = {"username": "20260001"}
        c1 = Client(user, state)
        c1.import_cookies([
            {"name": auth.PORTAL_COOKIE, "value": "valid-portal-cookie", "domain": ".uestc.edu.cn", "path": "/"},
        ])
        self.assertIn("20260001", state.get("sessions", {}))

        c2 = Client(user, state)
        session = c2.ensure()
        self.assertTrue(auth.portal_ready(session))

    def test_client_ensure_without_session_raises_login_required(self):
        c = Client({"username": "20260001"}, {})
        with self.assertRaises(LoginRequired):
            c.ensure()

    def test_client_balance_silent_renews_on_portal_expiry(self):
        state = {}
        user = {"username": "20260001"}
        c = Client(user, state)
        c.import_cookies([
            {"name": auth.PORTAL_COOKIE, "value": "old-cookie", "domain": ".uestc.edu.cn", "path": "/"},
            {"name": "CASTGC", "value": "TGT-valid", "domain": "idas.uestc.edu.cn", "path": "/authserver"},
        ])

        expected = {"balance": 32.5, "kwh": 50.0, "room": "A-1", "meter": "M1"}
        with patch("uestc_energy.core.api.query", side_effect=[api.SessionExpired("expired"), expected]) as mock_q, \
             patch("uestc_energy.core.auth.refresh_portal", return_value=True) as mock_refresh:
            res = c.balance()

        self.assertEqual(res, expected)
        self.assertEqual(mock_q.call_count, 2)
        mock_refresh.assert_called_once()
        self.assertIn("20260001", state.get("sessions", {}))

    def test_client_balance_drops_session_and_raises_when_silent_renew_fails(self):
        state = {}
        user = {"username": "20260001"}
        c = Client(user, state)
        c.import_cookies([
            {"name": auth.PORTAL_COOKIE, "value": "old-cookie", "domain": ".uestc.edu.cn", "path": "/"},
        ])

        with patch("uestc_energy.core.api.query", side_effect=api.SessionExpired("expired")), \
             patch("uestc_energy.core.auth.refresh_portal", return_value=False):
            with self.assertRaises(LoginRequired):
                c.balance()

        self.assertNotIn("20260001", state.get("sessions", {}))


if __name__ == "__main__":
    unittest.main()
