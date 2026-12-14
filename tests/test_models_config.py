import tempfile
import unittest
from pathlib import Path

from uestc_energy.storage import config
from uestc_energy.storage.models import AppConfig, ChannelConfig, UserConfig, split_tags


class ModelsAndConfigTests(unittest.TestCase):
    def test_split_tags_handles_chinese_and_english_commas(self):
        self.assertEqual(split_tags("serverchan， qqmail, ,ops"), ["serverchan", "qqmail", "ops"])
        self.assertEqual(split_tags(["a", " b ", ""]), ["a", "b"])

    def test_app_config_roundtrip(self):
        raw = {
            "intervalMinutes": 15,
            "thresholdYuan": 12.5,
            "repeatNotifyHours": 6,
            "channelTags": ["serverchan"],
            "users": [
                {
                    "name": "宿舍 A",
                    "username": "20230001",
                    "password": "secret-pwd",
                    "thresholdYuan": 8.0,
                    "channelTags": ["qqmail"],
                    "fingerprint": "ABCDEF0123456789",
                }
            ],
            "channels": [
                {"tag": "serverchan", "type": "serverchan", "sendKey": "SCT1234567890", "enabled": True},
                {"tag": "qqmail", "type": "email", "username": "a@qq.com", "authCode": "code123", "enabled": False},
            ],
        }
        model = AppConfig.from_dict(raw)
        dumped = model.to_dict()
        self.assertEqual(dumped["intervalMinutes"], 15.0)
        self.assertEqual(dumped["scheduleUnit"], "minute")
        self.assertEqual(dumped["scheduleInterval"], 15)
        self.assertEqual(dumped["thresholdYuan"], 12.5)
        self.assertEqual(dumped["users"][0]["thresholdYuan"], 8.0)
        self.assertNotIn("password", dumped["users"][0])
        self.assertNotIn("fingerprint", dumped["users"][0])
        self.assertEqual(dumped["channels"][1]["smtpHost"], "smtp.qq.com")
        self.assertEqual(dumped["channels"][1]["smtpPort"], 465)

    def test_mask_config_hides_secrets(self):
        cfg = {
            "users": [{"name": "A", "username": "u1", "password": "my-password"}],
            "channels": [
                {"tag": "sc", "type": "serverchan", "sendKey": "SCT1234567890XYZ", "enabled": True},
                {"tag": "em", "type": "email", "username": "u@qq.com", "authCode": "auth-secret", "enabled": True},
            ],
        }
        masked = config.mask_config(cfg)
        self.assertNotIn("password", masked["users"][0])
        self.assertNotIn("sendKey", masked["channels"][0])
        self.assertTrue(masked["channels"][0]["hasSendKey"])
        self.assertEqual(masked["channels"][0]["targetPreview"], "SCT123…0XYZ")
        self.assertNotIn("authCode", masked["channels"][1])
        self.assertTrue(masked["channels"][1]["hasAuthCode"])
        self.assertEqual(masked["channels"][1]["targetPreview"], "u@qq.com")

    def test_state_store_atomic_save_and_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "state.json"
            store = config.StateStore(
                initial={
                    "lastCheckAt": 100,
                    "users": {"u1": {"balance": 12.3, "kwh": 20.0}},
                    "sessions": {"u1": {"cookies": "dpapi:encrypted"}},
                },
                path=state_file,
            )
            store.save()
            self.assertTrue(state_file.exists())

            snap = store.snapshot()
            self.assertNotIn("sessions", snap)
            self.assertTrue(snap["users"]["u1"]["hasSession"])
            self.assertEqual(snap["sessionUsers"], ["u1"])

    def test_user_and_channel_dataclasses_defaults(self):
        user = UserConfig.from_dict({"username": "2023"})
        self.assertEqual(user.name, "2023")
        self.assertTrue(user.enabled)
        ch = ChannelConfig.from_dict({"tag": "t1", "type": "email"})
        self.assertEqual(ch.smtp_host, "smtp.qq.com")
        self.assertEqual(ch.smtp_port, 465)
        self.assertEqual(len(config.DEFAULT["channels"]), 1)
        self.assertEqual(config.DEFAULT["channels"][0]["tag"], "qqmail")
        self.assertEqual(config.DEFAULT["channels"][0]["type"], "email")
        self.assertFalse(config.DEFAULT["channels"][0]["enabled"])

    def test_schedule_interval_separate_and_clamped(self):
        # 兼容旧字段 scheduleIntervalMinutes
        legacy = AppConfig.from_dict({"intervalMinutes": 15, "scheduleIntervalMinutes": 2000}).to_dict()
        self.assertEqual(legacy["intervalMinutes"], 15.0)
        self.assertEqual(legacy["scheduleUnit"], "minute")
        self.assertEqual(legacy["scheduleInterval"], 1439)

        # 小时与天单位裁剪
        hourly = AppConfig.from_dict({"scheduleUnit": "hour", "scheduleInterval": 48}).to_dict()
        self.assertEqual(hourly["scheduleUnit"], "hour")
        self.assertEqual(hourly["scheduleInterval"], 23)

        daily = AppConfig.from_dict({"scheduleUnit": "day", "scheduleInterval": 500}).to_dict()
        self.assertEqual(daily["scheduleUnit"], "day")
        self.assertEqual(daily["scheduleInterval"], 365)

    def test_state_store_reload_reads_latest_disk_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "state.json"
            store = config.StateStore(initial={"lastCheckAt": 100, "users": {"u1": {"balance": 10.0}}}, path=state_file)
            store.save()

            # 模拟外部定时任务进程更新了 state.json
            external = config.StateStore(initial={"lastCheckAt": 200, "users": {"u1": {"balance": 8.5}}}, path=state_file)
            external.save()

            self.assertTrue(store.reload())
            self.assertEqual(store.data["lastCheckAt"], 200)
            self.assertEqual(store.data["users"]["u1"]["balance"], 8.5)

    def test_secret_tighten_hides_console_window(self):
        import subprocess
        from unittest import mock
        from uestc_energy.storage import secret

        with (
            mock.patch.object(secret.sys, "platform", "win32"),
            mock.patch.dict(secret.os.environ, {"USERNAME": "tester"}),
            mock.patch.object(subprocess, "run") as mock_run,
        ):
            secret.tighten("dummy.json")
            mock_run.assert_called_once()
            kwargs = mock_run.call_args.kwargs
            self.assertEqual(kwargs.get("creationflags"), getattr(subprocess, "CREATE_NO_WINDOW", 0))


if __name__ == "__main__":
    unittest.main()
