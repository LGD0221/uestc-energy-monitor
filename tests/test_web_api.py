import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib import error, request

from uestc_energy.storage import config, log as log_mod
from uestc_energy.storage.history import HistoryStore
from uestc_energy.web.server import AppRuntime, WebServer


class WebApiTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp_dir = Path(self._tmp.name)
        self._app_dir_patch = patch("uestc_energy.storage.config.app_dir", return_value=tmp_dir)
        self._app_dir_patch.start()
        self._sched_status_patch = patch(
            "uestc_energy.web.server.scheduler.get_status",
            return_value={"supported": True, "enabled": False, "detail": "未注册系统定时任务", "command": ""},
        )
        self._sched_enable_patch = patch(
            "uestc_energy.web.server.scheduler.enable",
            side_effect=AssertionError("测试未 mock scheduler.enable，禁止修改宿主机计划任务"),
        )
        self._sched_disable_patch = patch(
            "uestc_energy.web.server.scheduler.disable",
            side_effect=AssertionError("测试未 mock scheduler.disable，禁止修改宿主机计划任务"),
        )
        self._sched_status_patch.start()
        self._sched_enable_patch.start()
        self._sched_disable_patch.start()

        self.history_store = HistoryStore(path=tmp_dir / "data" / "history.db")
        self.runtime = AppRuntime(
            cfg=config.DEFAULT,
            state_store=config.StateStore(initial={}, path=tmp_dir / "data" / "state.json"),
            history_store=self.history_store,
        )
        self.server = WebServer(self.runtime, host="127.0.0.1", port=0)
        self.server.start()
        self.base = f"http://127.0.0.1:{self.server.port}"

    def tearDown(self):
        self.server.stop()
        self.runtime.close()
        log_mod.reset_logging()
        self._sched_disable_patch.stop()
        self._sched_enable_patch.stop()
        self._sched_status_patch.stop()
        self._app_dir_patch.stop()
        self._tmp.cleanup()

    def _req(self, path, method="GET", body=None, with_token=True):
        headers = {}
        if with_token:
            headers["X-Session-Token"] = self.server.token
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode("utf-8")
        req = request.Request(self.base + path, data=data, headers=headers, method=method)
        with request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_rejects_requests_without_token(self):
        with self.assertRaises(error.HTTPError) as ctx:
            self._req("/api/bootstrap", with_token=False)
        self.assertEqual(ctx.exception.code, 403)
        ctx.exception.close()

    def test_index_html_requires_token_and_injects_session_token(self):
        with self.assertRaises(error.HTTPError) as ctx:
            request.urlopen(self.base + "/", timeout=5)
        self.assertEqual(ctx.exception.code, 403)
        ctx.exception.close()

        with request.urlopen(self.server.url, timeout=5) as resp:
            html = resp.read().decode("utf-8")
        self.assertIn(f'window.__APP_TOKEN__ = "{self.server.token}";', html)
        self.assertNotIn("__SESSION_TOKEN__", html)
        self.assertIn("UESTC 电费监控", html)

    def test_user_crud(self):
        status, data = self._req("/api/users", method="POST", body={
            "name": "测试宿舍",
            "username": "20230009",
            "thresholdYuan": "15",
        })
        self.assertEqual(status, 200)
        users = data["config"]["users"]
        self.assertEqual(len(users), 1)
        self.assertNotIn("password", users[0])
        self.assertEqual(users[0]["thresholdYuan"], 15.0)

        # 编辑用户
        status, data = self._req("/api/users/0", method="PUT", body={
            "name": "改名宿舍",
            "username": "20230009",
            "thresholdYuan": "20",
        })
        self.assertEqual(status, 200)
        self.assertEqual(data["config"]["users"][0]["name"], "改名宿舍")
        self.assertEqual(data["config"]["users"][0]["thresholdYuan"], 20.0)

        # 删除用户
        status, data = self._req("/api/users/0", method="DELETE")
        self.assertEqual(status, 200)
        self.assertEqual(data["config"]["users"], [])

    def test_settings_update_persists(self):
        status, data = self._req("/api/settings", method="PUT", body={
            "intervalMinutes": 45,
            "thresholdYuan": 12.5,
            "repeatNotifyHours": 8,
            "channelTags": "serverchan, qqmail",
        })
        self.assertEqual(status, 200)
        cfg = data["config"]
        self.assertEqual(cfg["intervalMinutes"], 45.0)
        self.assertEqual(cfg["thresholdYuan"], 12.5)
        self.assertEqual(cfg["channelTags"], ["serverchan", "qqmail"])

    def test_settings_auto_syncs_enabled_scheduler_only_on_schedule_interval_change(self):
        enabled_status = {"supported": True, "enabled": True, "detail": "已注册"}
        updated_status = {"supported": True, "enabled": True, "detail": "每 4 小时"}
        with (
            patch("uestc_energy.web.server.scheduler.get_status", return_value=enabled_status) as mock_status,
            patch("uestc_energy.web.server.scheduler.enable", return_value=updated_status) as mock_enable,
        ):
            # 仅修改应用内监控间隔，不应触发定时任务重注册
            status, data = self._req("/api/settings", method="PUT", body={
                "intervalMinutes": 15,
                "scheduleUnit": "minute",
                "scheduleInterval": 30,
                "thresholdYuan": 10,
                "repeatNotifyHours": 12,
                "channelTags": "",
            })
            self.assertEqual(status, 200)
            self.assertEqual(data["config"]["intervalMinutes"], 15.0)
            self.assertEqual(data["config"]["scheduleUnit"], "minute")
            self.assertEqual(data["config"]["scheduleInterval"], 30)
            mock_enable.assert_not_called()

            # 修改定时任务单位与间隔，应自动覆盖重新注册同一任务
            status, data = self._req("/api/settings", method="PUT", body={
                "intervalMinutes": 15,
                "scheduleUnit": "hour",
                "scheduleInterval": 4,
                "thresholdYuan": 10,
                "repeatNotifyHours": 12,
                "channelTags": "",
            })
            self.assertEqual(status, 200)
            self.assertEqual(data["config"]["scheduleUnit"], "hour")
            self.assertEqual(data["config"]["scheduleInterval"], 4)
            self.assertEqual(data["scheduler"], updated_status)
            mock_status.assert_called_once()
            mock_enable.assert_called_once_with(4, unit="hour")

    def test_config_reloaded_from_disk_before_modification(self):
        # 先写入初始配置到磁盘
        self._req("/api/settings", method="PUT", body={
            "intervalMinutes": 20,
            "scheduleUnit": "minute",
            "scheduleInterval": 40,
            "thresholdYuan": 10,
            "repeatNotifyHours": 12,
            "channelTags": "",
        })
        # 模拟外部进程/手工修改 config.json，新增一个用户
        disk_cfg = config.load()
        disk_cfg["users"].append({"name": "外部用户", "username": "20269999", "enabled": True})
        config.save(disk_cfg)

        # 通过 Web API 修改设置，修改前应先重新读取磁盘，保留外部新增的用户
        status, data = self._req("/api/settings", method="PUT", body={
            "intervalMinutes": 25,
            "scheduleUnit": "minute",
            "scheduleInterval": 40,
            "thresholdYuan": 15,
            "repeatNotifyHours": 12,
            "channelTags": "",
        })
        self.assertEqual(status, 200)
        self.assertEqual(data["config"]["intervalMinutes"], 25.0)
        self.assertEqual(len(data["config"]["users"]), 1)
        self.assertEqual(data["config"]["users"][0]["username"], "20269999")

    def test_enable_scheduler_saves_schedule_interval(self):
        with patch(
            "uestc_energy.web.server.scheduler.enable",
            return_value={"supported": True, "enabled": True, "detail": "每 2 天"},
        ) as mock_enable:
            status, data = self._req("/api/scheduler/enable", method="POST", body={
                "scheduleUnit": "day",
                "scheduleInterval": 2,
            })
        self.assertEqual(status, 200)
        self.assertTrue(data["enabled"])
        mock_enable.assert_called_once_with(2, unit="day")
        cfg = self.runtime.get_cfg()
        self.assertEqual(cfg["scheduleUnit"], "day")
        self.assertEqual(cfg["scheduleInterval"], 2)

    def test_static_assets_and_history_endpoints(self):
        with request.urlopen(self.base + "/static/styles.css", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("--primary", resp.read().decode("utf-8"))

        with request.urlopen(self.base + "/static/charts.js", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("renderTrendChart", resp.read().decode("utf-8"))

        self.history_store.record("20260001", 50.0, 100.0, "A-101", "M1", ts=1_700_000_000)
        self.history_store.record("20260001", 44.0, 88.0, "A-101", "M1", ts=1_700_086_400)

        status, hist = self._req("/api/history?username=20260001&range=all")
        self.assertEqual(status, 200)
        self.assertEqual(len(hist["points"]), 2)
        self.assertEqual(hist["summary"]["avgDailyYuan"], 6.0)

        req = request.Request(
            f"{self.base}/api/history/export?username=20260001&range=all&token={self.server.token}"
        )
        with request.urlopen(req, timeout=5) as resp:
            csv_text = resp.read().decode("utf-8-sig")
        self.assertIn("余额(元)", csv_text)
        self.assertIn("44.00", csv_text)

    def test_add_user_without_student_id_generates_stable_key(self):
        status, data = self._req("/api/users", method="POST", body={"name": "宿舍 A-101"})
        self.assertEqual(status, 200)
        users = data["config"]["users"]
        self.assertEqual(len(users), 1)
        self.assertEqual(users[0]["name"], "宿舍 A-101")
        auto_key = users[0]["username"]
        self.assertTrue(auto_key.startswith("u_"))

        # 编辑时学号继续留空，应保留原内部标识不断开历史与会话
        status, data = self._req("/api/users/0", method="PUT", body={"name": "宿舍 A-102", "username": ""})
        self.assertEqual(status, 200)
        self.assertEqual(data["config"]["users"][0]["name"], "宿舍 A-102")
        self.assertEqual(data["config"]["users"][0]["username"], auto_key)


if __name__ == "__main__":
    unittest.main()
