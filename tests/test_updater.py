import io
import json
import subprocess
import tempfile
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import patch

from uestc_energy.runtime import updater
from uestc_energy.storage import config, log as log_mod
from uestc_energy.storage.history import HistoryStore
from uestc_energy.web.server import AppRuntime, WebServer


class _FakeHttpResponse:
    def __init__(self, status_code=200, json_data=None, chunks=None, url=None, headers=None):
        self.status_code = status_code
        self._json_data = json_data
        self._chunks = list(chunks or [])
        self.url = url or "https://objects.githubusercontent.com/release/pkg.zip"
        self.headers = headers or {}

    def json(self):
        return self._json_data

    def iter_content(self, chunk_size=65536):
        yield from self._chunks

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def _make_portable_zip_bytes(prefix: str = "", include_runtime: bool = True) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{prefix}uestc-energy.exe", b"MZ-fake-exe")
        zf.writestr(f"{prefix}app/main.py", "print('ok')\n")
        if include_runtime:
            zf.writestr(f"{prefix}runtime/pythonw.exe", b"MZ-fake-py")
    return buf.getvalue()


class UpdaterUnitTests(unittest.TestCase):
    def test_version_comparison(self):
        self.assertTrue(updater.is_newer_version("v0.3.2", "0.3.1"))
        self.assertTrue(updater.is_newer_version("0.4.0", "v0.3.9"))
        self.assertTrue(updater.is_newer_version("v0.3.2", "0.3.2-rc1"))
        self.assertFalse(updater.is_newer_version("v0.3.1", "0.3.1"))
        self.assertFalse(updater.is_newer_version("0.3.0", "0.3.1"))
        self.assertFalse(updater.is_newer_version("v0.3.2-beta1", "0.3.2"))

    def test_select_portable_asset_prefers_windows_portable_zip(self):
        assets = [
            {"name": "source.tar.gz", "browser_download_url": "https://github.com/a/source.tar.gz"},
            {"name": "other.zip", "browser_download_url": "https://github.com/a/other.zip"},
            {
                "name": "uestc-energy-v0.4.0-windows-portable.zip",
                "browser_download_url": "https://github.com/a/uestc-energy-v0.4.0-windows-portable.zip",
                "size": 123456,
            },
        ]
        selected = updater.select_portable_asset(assets)
        self.assertIsNotNone(selected)
        self.assertEqual(selected["name"], "uestc-energy-v0.4.0-windows-portable.zip")

    def test_allowed_download_url_checks_https_and_github_host(self):
        self.assertTrue(updater.is_allowed_download_url("https://github.com/LGD0221/uestc-energy-monitor/releases/download/v0.4.0/a.zip"))
        self.assertTrue(updater.is_allowed_download_url("https://objects.githubusercontent.com/foo/bar.zip"))
        self.assertFalse(updater.is_allowed_download_url("http://github.com/foo/bar.zip"))
        self.assertFalse(updater.is_allowed_download_url("https://evil.example.com/bar.zip"))

    def test_check_latest_release_parses_github_payload(self):
        payload = {
            "tag_name": "v0.4.0",
            "name": "UESTC 电费监控 v0.4.0",
            "body": "### 新功能\n- 支持应用内更新",
            "html_url": "https://github.com/LGD0221/uestc-energy-monitor/releases/tag/v0.4.0",
            "published_at": "2026-12-17T10:00:00Z",
            "assets": [
                {
                    "name": "uestc-energy-v0.4.0-windows-portable.zip",
                    "size": 10_485_760,
                    "browser_download_url": "https://github.com/LGD0221/uestc-energy-monitor/releases/download/v0.4.0/uestc-energy-v0.4.0-windows-portable.zip",
                }
            ],
        }
        with patch.object(updater.requests, "get", return_value=_FakeHttpResponse(200, json_data=payload)):
            info = updater.check_latest_release(current_version="0.3.1")
        self.assertTrue(info["hasUpdate"])
        self.assertEqual(info["latestVersion"], "0.4.0")
        self.assertEqual(info["latestTag"], "v0.4.0")
        self.assertEqual(info["assetName"], "uestc-energy-v0.4.0-windows-portable.zip")
        self.assertEqual(info["assetSize"], 10_485_760)
        self.assertIn("支持应用内更新", info["releaseNotes"])

    def test_download_and_stage_update_validates_payload_and_blocks_zip_slip(self):
        with tempfile.TemporaryDirectory() as td:
            updates_root = Path(td) / "updates"
            raw_zip = _make_portable_zip_bytes()
            fake_resp = _FakeHttpResponse(
                200,
                chunks=[raw_zip[:64], raw_zip[64:]],
                headers={"Content-Length": str(len(raw_zip))},
            )
            progress_events = []
            with patch.object(updater.requests, "get", return_value=fake_resp):
                payload_dir = updater.download_and_stage_update(
                    "https://github.com/LGD0221/uestc-energy-monitor/releases/download/v0.4.0/uestc-energy-v0.4.0-windows-portable.zip",
                    asset_name="uestc-energy-v0.4.0-windows-portable.zip",
                    updates_root=updates_root,
                    on_progress=lambda stage, d, t, p: progress_events.append((stage, p)),
                )
            self.assertTrue((payload_dir / "uestc-energy.exe").is_file())
            self.assertTrue((payload_dir / "app" / "main.py").is_file())
            self.assertTrue((payload_dir / "runtime" / "pythonw.exe").is_file())
            self.assertTrue(any(stage == "extracting" for stage, _ in progress_events))

            # Zip Slip 防护
            bad_buf = io.BytesIO()
            with zipfile.ZipFile(bad_buf, "w") as zf:
                zf.writestr("../escape.txt", "boom")
            bad_resp = _FakeHttpResponse(200, chunks=[bad_buf.getvalue()])
            with patch.object(updater.requests, "get", return_value=bad_resp):
                with self.assertRaises(ValueError):
                    updater.download_and_stage_update(
                        "https://github.com/LGD0221/uestc-energy-monitor/releases/download/v0.4.0/bad.zip",
                        updates_root=updates_root,
                    )

            # 缺失必需文件
            incomplete_zip = _make_portable_zip_bytes(include_runtime=False)
            inc_resp = _FakeHttpResponse(200, chunks=[incomplete_zip])
            with patch.object(updater.requests, "get", return_value=inc_resp):
                with self.assertRaises(ValueError):
                    updater.download_and_stage_update(
                        "https://github.com/LGD0221/uestc-energy-monitor/releases/download/v0.4.0/inc.zip",
                        updates_root=updates_root,
                    )

    def test_launch_portable_updater_hides_console_window(self):
        with tempfile.TemporaryDirectory() as td:
            install_dir = Path(td) / "install"
            payload_dir = Path(td) / "payload"
            install_dir.mkdir()
            payload_dir.mkdir()
            captured = {}

            def _fake_popen(cmd, **kwargs):
                captured["cmd"] = cmd
                captured["kwargs"] = kwargs
                return None

            with patch.object(updater.sys, "platform", "win32"), patch.object(updater.subprocess, "Popen", side_effect=_fake_popen):
                script_path = updater.launch_portable_updater(install_dir, payload_dir, old_pid=4321)
            try:
                self.assertTrue(script_path.is_file())
                script_text = script_path.read_text(encoding="utf-8-sig")
                self.assertIn("Start-Process", script_text)
                self.assertIn("uestc-energy.exe", script_text)
                flags = captured["kwargs"].get("creationflags", 0)
                expected_no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                if expected_no_window:
                    self.assertTrue(flags & expected_no_window)
            finally:
                script_path.unlink(missing_ok=True)


class UpdateWebApiTests(unittest.TestCase):
    def _request(self, server: WebServer, path: str, method: str = "GET", body=None):
        url = f"http://127.0.0.1:{server.port}{path}"
        headers = {"X-Session-Token": server.token}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def test_update_endpoints_check_and_reject_non_portable_apply(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            try:
                with patch.object(config, "app_dir", return_value=root):
                    rt = AppRuntime(
                        cfg=dict(config.DEFAULT),
                        state_store=config.StateStore(root / "data" / "state.json"),
                        history_store=HistoryStore(root / "data" / "history.db"),
                    )
                    server = WebServer(rt, host="127.0.0.1", port=0, token="upd-tok")
                    server.start()
                    try:
                        code, status = self._request(server, "/api/update/status")
                        self.assertEqual(code, 200)
                        self.assertFalse(status["canSelfUpdate"])

                        fake_release = {
                            "currentVersion": "0.3.1",
                            "latestVersion": "0.4.0",
                            "latestTag": "v0.4.0",
                            "hasUpdate": True,
                            "releaseName": "v0.4.0",
                            "releaseNotes": "新版本说明",
                            "releaseUrl": "https://github.com/LGD0221/uestc-energy-monitor/releases/tag/v0.4.0",
                            "publishedAt": "2026-12-17T10:00:00Z",
                            "assetName": "uestc-energy-v0.4.0-windows-portable.zip",
                            "assetSize": 1000,
                            "downloadUrl": "https://github.com/LGD0221/uestc-energy-monitor/releases/download/v0.4.0/uestc-energy-v0.4.0-windows-portable.zip",
                            "canSelfUpdate": False,
                            "selfUpdateReason": "仅便携版支持",
                        }
                        with patch.object(updater, "check_latest_release", return_value=fake_release):
                            code, res = self._request(server, "/api/update/check", method="POST")
                        self.assertEqual(code, 200)
                        self.assertTrue(res["latest"]["hasUpdate"])

                        code, err = self._request(server, "/api/update/apply", method="POST")
                        self.assertEqual(code, 400)
                        self.assertIn("便携版", err["error"])
                    finally:
                        server.stop()
                        rt.close()
            finally:
                log_mod.reset_logging()


if __name__ == "__main__":
    unittest.main()
