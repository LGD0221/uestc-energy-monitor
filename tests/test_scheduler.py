import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from uestc_energy.runtime import scheduler


class SchedulerTests(unittest.TestCase):
    def test_build_check_command_prefers_portable_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "runtime").mkdir()
            (root / "app").mkdir()
            pythonw = root / "runtime" / "pythonw.exe"
            main_py = root / "app" / "main.py"
            pythonw.write_bytes(b"")
            main_py.write_text("", encoding="utf-8")

            with patch("uestc_energy.runtime.scheduler.config.app_dir", return_value=root):
                cmd = scheduler.build_check_command()

        self.assertEqual(cmd, [str(pythonw), str(main_py), "check"])

    def test_windows_enable_and_status(self):
        create_res = subprocess.CompletedProcess(args=[], returncode=0, stdout="SUCCESS", stderr="")
        query_res = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout="TaskName: \\uestc-energy-monitor\nNext Run Time: 2026/12/14 19:00:00\n",
            stderr="",
        )
        with patch("uestc_energy.runtime.scheduler.subprocess.run", side_effect=[create_res, query_res]) as mock_run:
            info = scheduler._win_enable(30)

        self.assertTrue(info["enabled"])
        self.assertEqual(mock_run.call_count, 2)
        create_cmd = mock_run.call_args_list[0].args[0]
        self.assertEqual(create_cmd[:6], ["schtasks", "/Create", "/SC", "MINUTE", "/MO", "30"])
        self.assertIn(scheduler.TASK_NAME, create_cmd)

    def test_windows_disable(self):
        delete_res = subprocess.CompletedProcess(args=[], returncode=0, stdout="SUCCESS", stderr="")
        query_res = subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr="ERROR: cannot find")
        with patch("uestc_energy.runtime.scheduler.subprocess.run", side_effect=[delete_res, query_res]) as mock_run:
            info = scheduler._win_disable()

        self.assertFalse(info["enabled"])
        self.assertEqual(mock_run.call_count, 2)
        delete_cmd = mock_run.call_args_list[0].args[0]
        self.assertEqual(delete_cmd[:4], ["schtasks", "/Delete", "/TN", scheduler.TASK_NAME])

    def test_cli_check_skips_disabled_users(self):
        from uestc_energy.runtime import cli

        cfg = {
            "intervalMinutes": 30,
            "scheduleIntervalMinutes": 60,
            "users": [
                {"name": "启用账号", "username": "u_enabled", "enabled": True},
                {"name": "禁用账号", "username": "u_disabled", "enabled": False},
            ],
            "channels": [],
        }
        checked_users = []

        def fake_check_user(_cfg, _state, user, _log, history=None):
            checked_users.append(user["username"])
            return {"ok": True}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            try:
                with (
                    patch("uestc_energy.storage.config.app_dir", return_value=root),
                    patch("uestc_energy.runtime.cli.config.load", return_value=cfg),
                    patch("uestc_energy.runtime.monitor.check_user", side_effect=fake_check_user),
                ):
                    rc = cli.main(["uestc-energy", "check"])
            finally:
                from uestc_energy.storage import log as log_mod

                log_mod.reset_logging()

        self.assertEqual(rc, 0)
        self.assertEqual(checked_users, ["u_enabled"])

    def test_windows_enable_hourly_and_daily_overwrite_same_task(self):
        create_res = subprocess.CompletedProcess(args=[], returncode=0, stdout="SUCCESS", stderr="")
        query_res = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout="TaskName: \\uestc-energy-monitor\nNext Run Time: 2026/12/14 19:00:00\n",
            stderr="",
        )
        with patch("uestc_energy.runtime.scheduler.subprocess.run", side_effect=[create_res, query_res]) as mock_run:
            info = scheduler._win_enable(6, "hour")
        self.assertTrue(info["enabled"])
        self.assertEqual(info["unit"], "hour")
        self.assertEqual(info["interval"], 6)
        create_cmd = mock_run.call_args_list[0].args[0]
        self.assertEqual(create_cmd[:6], ["schtasks", "/Create", "/SC", "HOURLY", "/MO", "6"])
        self.assertIn("/F", create_cmd)
        self.assertIn(scheduler.TASK_NAME, create_cmd)

        with patch("uestc_energy.runtime.scheduler.subprocess.run", side_effect=[create_res, query_res]) as mock_run:
            info = scheduler._win_enable(2, "day")
        self.assertEqual(info["unit"], "day")
        self.assertEqual(info["interval"], 2)
        create_cmd = mock_run.call_args_list[0].args[0]
        self.assertEqual(create_cmd[:6], ["schtasks", "/Create", "/SC", "DAILY", "/MO", "2"])
        self.assertIn("/F", create_cmd)
        self.assertIn(scheduler.TASK_NAME, create_cmd)

    def test_cli_schedule_enable_uses_schedule_interval(self):
        from uestc_energy.runtime import cli

        cfg = {
            "intervalMinutes": 15,
            "scheduleUnit": "hour",
            "scheduleInterval": 4,
            "users": [],
            "channels": [],
        }
        with patch("uestc_energy.runtime.cli.scheduler.enable", return_value={"detail": "ok"}) as mock_enable:
            rc = cli._handle_schedule(cfg, ["enable"])

        self.assertEqual(rc, 0)
        mock_enable.assert_called_once_with(4, unit="hour")


if __name__ == "__main__":
    unittest.main()
