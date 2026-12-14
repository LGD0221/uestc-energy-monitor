import io
import json
import sys
import tempfile
import unittest
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import patch

from uestc_energy.storage import config, log as log_mod, migration, secret
from uestc_energy.storage.history import HistoryStore
from uestc_energy.web.server import AppRuntime, WebServer


class MigrationTests(unittest.TestCase):
    def test_export_dpapi_and_same_machine_import_roundtrip(self):
        with tempfile.TemporaryDirectory() as src_tmp, tempfile.TemporaryDirectory() as dst_tmp:
            src_root = Path(src_tmp)
            dst_root = Path(dst_tmp)
            cfg = {
                "intervalMinutes": 20,
                "scheduleUnit": "hour",
                "scheduleInterval": 2,
                "thresholdYuan": 15.0,
                "repeatNotifyHours": 6.0,
                "channelTags": ["pp"],
                "users": [{"name": "宿舍101", "username": "20230001", "enabled": True}],
                "channels": [
                    {"tag": "pp", "type": "pushplus", "token": "plain_secret_token_xyz", "topic": "g1", "enabled": True},
                ],
            }
            src_history = HistoryStore(path=src_root / "data" / "history.db")
            src_history.record("20230001", 42.5, 85.0, room="101", meter="M1", ts=1700000100)
            src_history.record("20230001", 40.0, 80.0, room="101", meter="M1", ts=1700003700)

            protected_session = secret.protect(json.dumps({"cookie_vjuid_portal_login": "sid123"}))
            src_state = config.StateStore(
                initial={
                    "lastCheckAt": 1700003700,
                    "users": {"20230001": {"balance": 40.0, "kwh": 80.0}},
                    "sessions": {"20230001": protected_session},
                },
                path=src_root / "data" / "state.json",
            )

            filename, zip_bytes = migration.export_archive(cfg, src_history, src_state, mode="dpapi")
            self.assertTrue(filename.endswith(".zip"))

            with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
                names = set(zf.namelist())
                self.assertTrue({"manifest.json", "config.json", "data/state.json", "data/history.db"} <= names)
                exported_cfg_text = zf.read("config.json").decode("utf-8")
                if sys.platform == "win32":
                    # Windows 下绝不能以明文落入迁移包
                    self.assertNotIn("plain_secret_token_xyz", exported_cfg_text)
                    self.assertIn(secret.PREFIX, exported_cfg_text)

            # 导入到另一个目录（模拟同机换目录/升级），预置一条重复历史与一条新历史验证去重合入
            dst_history = HistoryStore(path=dst_root / "data" / "history.db")
            dst_history.record("20230001", 40.0, 80.0, room="101", meter="M1", ts=1700003700)
            dst_state = config.StateStore(initial={}, path=dst_root / "data" / "state.json")

            with patch("uestc_energy.storage.config.app_dir", return_value=dst_root):
                summary = migration.import_archive(zip_bytes, config.DEFAULT, dst_history, dst_state)
                loaded_cfg = config.load()

            self.assertTrue(summary["ok"])
            self.assertEqual(summary["users"], 1)
            self.assertEqual(summary["channels"], 1)
            self.assertEqual(summary["historyImported"], 1)  # 仅新增未重复的 1 条
            self.assertEqual(summary["sessionsRestored"], 1)
            self.assertFalse(summary["reenterSecretsHint"])
            self.assertEqual(loaded_cfg["channels"][0]["token"], "plain_secret_token_xyz")
            self.assertEqual(len(dst_history.query("20230001", range_key="all")), 2)
            self.assertIn("20230001", dst_state.data.get("sessions") or {})

    def test_export_redacted_strips_secrets_and_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = {
                "channels": [
                    {"tag": "wh", "type": "webhook", "webhookUrl": "https://example.com/secret", "headers": '{"k":"v"}', "enabled": True},
                ],
                "users": [],
            }
            hist = HistoryStore(path=root / "history.db")
            st = config.StateStore(
                initial={"users": {"u1": {"balance": 12.0}}, "sessions": {"u1": "dpapi:abc"}},
                path=root / "state.json",
            )
            filename, zip_bytes = migration.export_archive(cfg, hist, st, mode="redacted")
            self.assertIn("-redacted.zip", filename)
            with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
                exported_cfg = json.loads(zf.read("config.json").decode("utf-8"))
                exported_state = json.loads(zf.read("data/state.json").decode("utf-8"))
            self.assertEqual(exported_cfg["channels"][0]["webhookUrl"], "")
            self.assertEqual(exported_cfg["channels"][0].get("headers", ""), "")
            self.assertNotIn("sessions", exported_state)

    def test_cross_machine_import_skips_undecryptable_dpapi_gracefully(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as zf:
                zf.writestr(
                    "config.json",
                    json.dumps({
                        "users": [{"name": "A", "username": "20230002", "enabled": True}],
                        "channels": [{"tag": "sc", "type": "serverchan", "sendKey": "dpapi:FOREIGN", "enabled": True}],
                    }),
                )
                zf.writestr(
                    "data/state.json",
                    json.dumps({
                        "lastCheckAt": 123,
                        "users": {"20230002": {"balance": 9.5}},
                        "sessions": {"20230002": "dpapi:FOREIGN_SESSION"},
                    }),
                )

            hist = HistoryStore(path=root / "history.db")
            st = config.StateStore(initial={}, path=root / "state.json")
            with (
                patch("uestc_energy.storage.config.app_dir", return_value=root),
                patch("uestc_energy.storage.migration.secret.unprotect", side_effect=ValueError("other machine")),
            ):
                summary = migration.import_archive(buf.getvalue(), config.DEFAULT, hist, st)
                loaded = config.load()

            self.assertTrue(summary["ok"])
            self.assertTrue(summary["reenterSecretsHint"])
            self.assertEqual(summary["sessionsRestored"], 0)
            self.assertEqual(loaded["users"][0]["username"], "20230002")
            self.assertEqual(loaded["channels"][0]["sendKey"], "")
            self.assertEqual(st.data["users"]["20230002"]["balance"], 9.5)
            self.assertNotIn("20230002", st.data.get("sessions") or {})

    def test_import_rejects_bad_zip_and_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            hist = HistoryStore(path=root / "history.db")
            st = config.StateStore(initial={}, path=root / "state.json")

            with self.assertRaises(ValueError):
                migration.import_archive(b"not a zip", config.DEFAULT, hist, st)

            bad = io.BytesIO()
            with zipfile.ZipFile(bad, "w") as zf:
                zf.writestr("../evil.json", "{}")
            with self.assertRaises(ValueError):
                migration.import_archive(bad.getvalue(), config.DEFAULT, hist, st)

    def test_web_api_export_and_import_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            try:
                with patch("uestc_energy.storage.config.app_dir", return_value=root):
                    rt = AppRuntime()
                    rt.add_user({"name": "寝室", "username": "20239999", "enabled": True})
                    rt.history_store.record("20239999", 25.0, 50.0, ts=1700010000)
                    srv = WebServer(rt, port=0)
                    srv.start()
                    try:
                        export_url = f"http://127.0.0.1:{srv.port}/api/data/export?mode=redacted&token={srv.token}"
                        with urllib.request.urlopen(export_url, timeout=5) as resp:
                            self.assertEqual(resp.status, 200)
                            self.assertIn("application/zip", resp.headers.get("Content-Type", ""))
                            zip_bytes = resp.read()

                        req = urllib.request.Request(
                            f"http://127.0.0.1:{srv.port}/api/data/import",
                            data=zip_bytes,
                            method="POST",
                            headers={
                                "X-Session-Token": srv.token,
                                "Content-Type": "application/zip",
                            },
                        )
                        with urllib.request.urlopen(req, timeout=5) as resp:
                            self.assertEqual(resp.status, 200)
                            body = json.loads(resp.read().decode("utf-8"))
                        self.assertTrue(body["ok"])
                        self.assertEqual(body["users"], 1)
                        self.assertEqual(body["historyImported"], 0)  # 同机已存在，自动去重
                    finally:
                        srv.stop()
            finally:
                log_mod.reset_logging()


if __name__ == "__main__":
    unittest.main()
