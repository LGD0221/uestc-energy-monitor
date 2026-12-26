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
        captured_xml = []

        def fake_run(cmd, **kwargs):
            if cmd[:2] == ["schtasks", "/Create"]:
                xml_idx = cmd.index("/XML") + 1
                captured_xml.append(Path(cmd[xml_idx]).read_text(encoding="utf-16"))
                return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="SUCCESS", stderr="")
            return subprocess.CompletedProcess(
                args=cmd,
                returncode=0,
                stdout="TaskName: \\uestc-energy-monitor\nNext Run Time: 2026/12/14 19:00:00\n",
                stderr="",
            )

        with patch("uestc_energy.runtime.scheduler.subprocess.run", side_effect=fake_run) as mock_run:
            info = scheduler._win_enable(30)

        self.assertTrue(info["enabled"])
        self.assertEqual(mock_run.call_count, 2)
        create_cmd = mock_run.call_args_list[0].args[0]
        self.assertEqual(create_cmd[:4], ["schtasks", "/Create", "/TN", scheduler.TASK_NAME])
        self.assertIn("/XML", create_cmd)
        self.assertIn("/F", create_cmd)
        # 临时 XML 文件应在注册完成后自动清理
        xml_path = Path(create_cmd[create_cmd.index("/XML") + 1])
        self.assertFalse(xml_path.exists())
        self.assertEqual(len(captured_xml), 1)
        xml = captured_xml[0]
        self.assertIn("<Interval>PT30M</Interval>", xml)
        self.assertIn("<StartWhenAvailable>true</StartWhenAvailable>", xml)
        self.assertIn("<RunOnlyIfNetworkAvailable>true</RunOnlyIfNetworkAvailable>", xml)
        self.assertIn("<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>", xml)
        self.assertIn("<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>", xml)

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
        captured_xml = []

        def fake_run(cmd, **kwargs):
            if cmd[:2] == ["schtasks", "/Create"]:
                xml_idx = cmd.index("/XML") + 1
                captured_xml.append(Path(cmd[xml_idx]).read_text(encoding="utf-16"))
                return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="SUCCESS", stderr="")
            return subprocess.CompletedProcess(
                args=cmd,
                returncode=0,
                stdout="TaskName: \\uestc-energy-monitor\nNext Run Time: 2026/12/14 19:00:00\n",
                stderr="",
            )

        with patch("uestc_energy.runtime.scheduler.subprocess.run", side_effect=fake_run) as mock_run:
            info = scheduler._win_enable(6, "hour")
        self.assertTrue(info["enabled"])
        self.assertEqual(info["unit"], "hour")
        self.assertEqual(info["interval"], 6)
        create_cmd = mock_run.call_args_list[0].args[0]
        self.assertEqual(create_cmd[:4], ["schtasks", "/Create", "/TN", scheduler.TASK_NAME])
        self.assertIn("/XML", create_cmd)
        self.assertIn("/F", create_cmd)
        self.assertIn("<Interval>PT6H</Interval>", captured_xml[-1])

        with patch("uestc_energy.runtime.scheduler.subprocess.run", side_effect=fake_run) as mock_run:
            info = scheduler._win_enable(2, "day")
        self.assertEqual(info["unit"], "day")
        self.assertEqual(info["interval"], 2)
        create_cmd = mock_run.call_args_list[0].args[0]
        self.assertEqual(create_cmd[:4], ["schtasks", "/Create", "/TN", scheduler.TASK_NAME])
        self.assertIn("/XML", create_cmd)
        self.assertIn("/F", create_cmd)
        self.assertIn("<DaysInterval>2</DaysInterval>", captured_xml[-1])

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

    def test_win_status_detects_path_mismatch_and_failed_last_result(self):
        verbose_out = (
            "TaskName: \\uestc-energy-monitor\n"
            "Next Run Time: 2026/12/26 22:03:32\n"
            "Last Run Time: 2026/12/26 21:23:33\n"
            "Last Result: -2147024629\n"
            "Task To Run: E:\\Miniconda\\pythonw.exe C:\\Users\\LGD\\AppData\\Local\\Temp\\tmp123\\main.py check\n"
            "Start In: C:\\Users\\LGD\\AppData\\Local\\Temp\\tmp123\n"
        )
        expected_cmd = [r"E:\Miniconda\pythonw.exe", r"E:\Repo\main.py", "check"]
        query_res = subprocess.CompletedProcess(args=[], returncode=0, stdout=verbose_out, stderr="")
        with (
            patch("uestc_energy.runtime.scheduler.build_check_command", return_value=expected_cmd),
            patch("uestc_energy.runtime.scheduler.config.app_dir", return_value=Path(r"E:\Repo")),
            patch("uestc_energy.runtime.scheduler.subprocess.run", return_value=query_res) as mock_run,
        ):
            info = scheduler._win_status()

        self.assertIn("/V", mock_run.call_args.args[0])
        self.assertTrue(info["enabled"])
        self.assertFalse(info["healthy"])
        self.assertTrue(info["pathMismatch"])
        self.assertEqual(info["lastResult"], -2147024629)
        self.assertIn("路径与当前应用目录不一致", info["warning"])
        self.assertIn("0x8007010B", info["warning"])
        self.assertIn("tmp123", info["command"])
        self.assertEqual(info["expectedCommand"], r"E:\Miniconda\pythonw.exe E:\Repo\main.py check")

    def test_win_status_accepts_matching_paths_and_healthy_codes_zh(self):
        verbose_out = (
            "任务名: \\uestc-energy-monitor\n"
            "下次运行时间: 2026/12/26 22:30:00\n"
            "上次运行时间: N/A\n"
            "上次结果: 267011\n"
            '要运行的任务: "C:\\My App\\runtime\\pythonw.exe" "C:\\My App\\app\\main.py" check\n'
            "起始于: C:\\My App\n"
        )
        expected_cmd = [r"C:\My App\runtime\pythonw.exe", r"C:\My App\app\main.py", "check"]
        query_res = subprocess.CompletedProcess(args=[], returncode=0, stdout=verbose_out, stderr="")
        with (
            patch("uestc_energy.runtime.scheduler.build_check_command", return_value=expected_cmd),
            patch("uestc_energy.runtime.scheduler.config.app_dir", return_value=Path(r"C:\My App")),
            patch("uestc_energy.runtime.scheduler.subprocess.run", return_value=query_res),
        ):
            info = scheduler._win_status()

        self.assertTrue(info["enabled"])
        self.assertTrue(info["healthy"])
        self.assertFalse(info["pathMismatch"])
        self.assertEqual(info["lastResult"], 267011)
        self.assertEqual(info["warning"], "")

    def test_win_status_ignores_stale_failure_from_before_reregistration(self):
        verbose_out = (
            "TaskName: \\uestc-energy-monitor\n"
            "Next Run Time: 2026/12/27 02:44:28\n"
            "Last Run Time: 2026/12/26 21:23:33\n"
            "Last Result: -2147024629\n"
            "Start Date: 2026/12/26\n"
            "Start Time: 21:44:28\n"
            "Task To Run: E:\\Miniconda\\pythonw.exe E:\\Repo\\main.py check\n"
            "Start In: E:\\Repo\n"
        )
        expected_cmd = [r"E:\Miniconda\pythonw.exe", r"E:\Repo\main.py", "check"]
        query_res = subprocess.CompletedProcess(args=[], returncode=0, stdout=verbose_out, stderr="")
        with (
            patch("uestc_energy.runtime.scheduler.build_check_command", return_value=expected_cmd),
            patch("uestc_energy.runtime.scheduler.config.app_dir", return_value=Path(r"E:\Repo")),
            patch("uestc_energy.runtime.scheduler.subprocess.run", return_value=query_res),
        ):
            info = scheduler._win_status()

        self.assertTrue(info["enabled"])
        self.assertTrue(info["healthy"])
        self.assertFalse(info["pathMismatch"])
        self.assertEqual(info["warning"], "")


if __name__ == "__main__":
    unittest.main()
