import unittest
from unittest.mock import patch

from uestc_energy.core.client import UserNeedsMFA
from uestc_energy.runtime import monitor
from uestc_energy.storage import config


class MonitorTests(unittest.TestCase):
    def _base_cfg(self):
        return {
            "thresholdYuan": 10.0,
            "repeatNotifyHours": 12,
            "channelTags": [],
            "channels": [
                {"tag": "sc", "type": "serverchan", "sendKey": "SCT123", "enabled": True},
                {"tag": "em", "type": "email", "username": "a@qq.com", "authCode": "x", "enabled": True},
            ],
            "users": [
                {"name": "宿舍A", "username": "20230001", "password": "pwd", "enabled": True},
            ],
        }

    def test_low_balance_triggers_alert_and_respects_repeat_window(self):
        cfg = self._base_cfg()
        store = config.StateStore(initial={})
        logs = []

        with patch("uestc_energy.runtime.monitor.Client.balance", return_value={"balance": 5.5, "kwh": 10.0, "room": "A-1", "meter": "M1"}), \
             patch("uestc_energy.runtime.monitor.notify.send", return_value=(True, "ok")) as mock_send:
            res1 = monitor.check_user(cfg, store, cfg["users"][0], logs.append)
            self.assertTrue(res1["ok"])
            self.assertEqual(res1["notified"], 2)
            self.assertEqual(mock_send.call_count, 2)

            # 第二次检查仍在 12 小时冷却窗口内，不应重复推送
            res2 = monitor.check_user(cfg, store, cfg["users"][0], logs.append)
            self.assertTrue(res2["ok"])
            self.assertEqual(res2["notified"], 0)
            self.assertEqual(mock_send.call_count, 2)

    def test_channel_tag_filtering(self):
        cfg = self._base_cfg()
        cfg["users"][0]["channelTags"] = ["sc"]
        picked = monitor.pick_channels(cfg, cfg["users"][0])
        self.assertEqual([ch["tag"] for ch in picked], ["sc"])

    def test_mfa_required_sets_state_flag(self):
        cfg = self._base_cfg()
        store = config.StateStore(initial={})
        logs = []

        with patch("uestc_energy.runtime.monitor.Client.balance", side_effect=UserNeedsMFA({"reAuthType": "3"})):
            res = monitor.check_user(cfg, store, cfg["users"][0], logs.append)

        self.assertFalse(res["ok"])
        snap = store.snapshot()
        self.assertTrue(snap["users"]["20230001"]["needsMfa"])
        self.assertIn("二次认证", snap["users"]["20230001"]["error"])

    def test_healthy_balance_resets_alerted_at(self):
        cfg = self._base_cfg()
        store = config.StateStore(initial={"users": {"20230001": {"alertedAt": 999999}}})

        with patch("uestc_energy.runtime.monitor.Client.balance", return_value={"balance": 25.0, "kwh": 40.0, "room": "A-1", "meter": "M1"}):
            res = monitor.check_user(cfg, store, cfg["users"][0], lambda _: None)

        self.assertTrue(res["ok"])
        self.assertEqual(res["notified"], 0)
        self.assertEqual(store.snapshot()["users"]["20230001"]["alertedAt"], 0)

    def test_zero_threshold_and_zero_repeat_hours_are_respected(self):
        cfg = self._base_cfg()
        cfg["repeatNotifyHours"] = 0
        cfg["users"][0]["thresholdYuan"] = 0
        store = config.StateStore(initial={})

        with patch("uestc_energy.runtime.monitor.Client.balance", return_value={"balance": 5.0, "kwh": 9.0, "room": "A-1", "meter": "M1"}), \
             patch("uestc_energy.runtime.monitor.notify.send", return_value=(True, "ok")) as mock_send:
            res = monitor.check_user(cfg, store, cfg["users"][0], lambda _: None)
            self.assertTrue(res["ok"])
            self.assertEqual(res["notified"], 0)
            self.assertEqual(mock_send.call_count, 0)

        cfg["users"][0]["thresholdYuan"] = 10.0
        with patch("uestc_energy.runtime.monitor.Client.balance", return_value={"balance": 5.0, "kwh": 9.0, "room": "A-1", "meter": "M1"}), \
             patch("uestc_energy.runtime.monitor.notify.send", return_value=(True, "ok")) as mock_send:
            res1 = monitor.check_user(cfg, store, cfg["users"][0], lambda _: None)
            res2 = monitor.check_user(cfg, store, cfg["users"][0], lambda _: None)
            self.assertEqual(res1["notified"], 2)
            self.assertEqual(res2["notified"], 2)
            self.assertEqual(mock_send.call_count, 4)


if __name__ == "__main__":
    unittest.main()
