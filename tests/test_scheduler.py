import subprocess
import unittest
from unittest.mock import patch

from uestc_energy.runtime import scheduler


class SchedulerTests(unittest.TestCase):
    def test_cron_expr_generation(self):
        self.assertEqual(scheduler._cron_expr(30), "*/30 * * * *")
        self.assertEqual(scheduler._cron_expr(60), "0 */1 * * *")
        self.assertEqual(scheduler._cron_expr(120), "0 */2 * * *")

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

    def test_linux_enable_and_disable_crontab(self):
        existing = "0 5 * * * /usr/bin/backup\n"
        captured = {}

        def fake_run(cmd, **kwargs):
            if cmd == ["crontab", "-l"]:
                return subprocess.CompletedProcess(cmd, 0, stdout=captured.get("text", existing), stderr="")
            if cmd == ["crontab", "-"]:
                captured["text"] = kwargs.get("input", "")
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
            raise AssertionError(f"Unexpected command: {cmd}")

        with patch("uestc_energy.runtime.scheduler.subprocess.run", side_effect=fake_run):
            enabled = scheduler._linux_enable(15)
            self.assertTrue(enabled["enabled"])
            self.assertIn("*/15 * * * *", captured["text"])
            self.assertIn(scheduler.CRON_MARKER, captured["text"])
            self.assertIn("/usr/bin/backup", captured["text"])

            disabled = scheduler._linux_disable()
            self.assertFalse(disabled["enabled"])
            self.assertNotIn(scheduler.CRON_MARKER, captured["text"])
            self.assertIn("/usr/bin/backup", captured["text"])


if __name__ == "__main__":
    unittest.main()
