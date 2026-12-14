import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from uestc_energy.core import notify
from uestc_energy.storage import config
from uestc_energy.storage.models import AppConfig


class NotifyChannelsTests(unittest.TestCase):
    def test_send_pushplus_with_topic(self):
        resp = MagicMock()
        resp.json.return_value = {"code": 200, "msg": "请求成功"}
        with patch("uestc_energy.core.notify.requests.post", return_value=resp) as mock_post:
            ok, detail = notify.send(
                {"type": "pushplus", "token": "tok_1234567890", "topic": "dorm101"},
                "余额告警",
                "余额 5.00 元",
            )
        self.assertTrue(ok)
        self.assertEqual(detail, "ok")
        args, kwargs = mock_post.call_args
        self.assertEqual(args[0], "https://www.pushplus.plus/send")
        self.assertEqual(
            kwargs["json"],
            {
                "token": "tok_1234567890",
                "title": "余额告警",
                "content": "余额 5.00 元",
                "template": "txt",
                "topic": "dorm101",
            },
        )

    def test_send_wecom_accepts_bare_key_and_full_url(self):
        resp = MagicMock()
        resp.json.return_value = {"errcode": 0, "errmsg": "ok"}
        with patch("uestc_energy.core.notify.requests.post", return_value=resp) as mock_post:
            ok, _ = notify.send({"type": "wecom", "webhookUrl": "abc-key-123"}, "标题", "正文")
        self.assertTrue(ok)
        self.assertEqual(
            mock_post.call_args.args[0],
            "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=abc-key-123",
        )
        self.assertEqual(
            mock_post.call_args.kwargs["json"],
            {"msgtype": "text", "text": {"content": "标题\n\n正文"}},
        )

        with patch("uestc_energy.core.notify.requests.post", return_value=resp) as mock_post:
            full_url = "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xyz"
            ok, _ = notify.send({"type": "wecom", "webhookUrl": full_url}, "标题", "正文")
        self.assertTrue(ok)
        self.assertEqual(mock_post.call_args.args[0], full_url)

    def test_send_webhook_default_and_custom_template(self):
        resp = MagicMock(status_code=200, text="ok")
        with patch("uestc_energy.core.notify.requests.request", return_value=resp) as mock_req:
            ok, _ = notify.send(
                {"type": "webhook", "webhookUrl": "https://hooks.example.com/notify"},
                "标题",
                "正文",
            )
        self.assertTrue(ok)
        self.assertEqual(mock_req.call_args.args, ("POST", "https://hooks.example.com/notify"))
        self.assertEqual(mock_req.call_args.kwargs["json"]["title"], "标题")
        self.assertEqual(mock_req.call_args.kwargs["json"]["body"], "正文")

        with patch("uestc_energy.core.notify.requests.request", return_value=resp) as mock_req:
            ok, _ = notify.send(
                {
                    "type": "webhook",
                    "webhookUrl": "https://hooks.example.com/custom",
                    "method": "PUT",
                    "headers": '{"Authorization": "Bearer secret"}',
                    "bodyTemplate": '{"msg": "{title}", "detail": {"text": "{body}"}}',
                },
                '标题 "测试"',
                "第一行\n第二行",
            )
        self.assertTrue(ok)
        self.assertEqual(mock_req.call_args.args, ("PUT", "https://hooks.example.com/custom"))
        self.assertEqual(mock_req.call_args.kwargs["headers"], {"Authorization": "Bearer secret"})
        self.assertEqual(
            mock_req.call_args.kwargs["json"],
            {"msg": '标题 "测试"', "detail": {"text": "第一行\n第二行"}},
        )

    def test_send_webhook_rejects_bad_status_and_invalid_json(self):
        resp = MagicMock(status_code=500, text="internal error")
        with patch("uestc_energy.core.notify.requests.request", return_value=resp):
            ok, detail = notify.send(
                {"type": "webhook", "webhookUrl": "https://hooks.example.com/fail"},
                "t",
                "b",
            )
        self.assertFalse(ok)
        self.assertIn("HTTP 500", detail)

        ok, detail = notify.send(
            {"type": "webhook", "webhookUrl": "https://hooks.example.com/x", "headers": "not-json"},
            "t",
            "b",
        )
        self.assertFalse(ok)
        self.assertIn("请求头", detail)

    def test_config_roundtrip_and_masking_for_new_channels(self):
        raw = {
            "channels": [
                {"tag": "pp", "type": "pushplus", "token": "pp_secret_token_9999", "topic": "dormA", "enabled": True},
                {
                    "tag": "wc",
                    "type": "wecom",
                    "webhookUrl": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=abcd1234",
                    "enabled": True,
                },
                {
                    "tag": "wh",
                    "type": "webhook",
                    "webhookUrl": "https://hooks.example.com/api/v1/notify?token=secret9999",
                    "method": "PUT",
                    "headers": '{"X-Api-Key": "topsecret"}',
                    "bodyTemplate": '{"text": "{title}: {body}"}',
                    "enabled": False,
                },
            ]
        }
        normalized = AppConfig.from_dict(raw).to_dict()
        self.assertEqual(len(normalized["channels"]), 3)
        self.assertEqual(normalized["channels"][0]["topic"], "dormA")
        self.assertEqual(normalized["channels"][2]["method"], "PUT")

        masked = config.mask_config(raw)
        pp, wc, wh = masked["channels"]
        self.assertNotIn("token", pp)
        self.assertTrue(pp["hasToken"])
        self.assertIn("dormA", pp["targetPreview"])
        self.assertNotIn("pp_secret_token_9999", pp["targetPreview"])

        self.assertNotIn("webhookUrl", wc)
        self.assertTrue(wc["hasWebhookUrl"])
        self.assertIn("qyapi.weixin.qq.com", wc["targetPreview"])
        self.assertNotIn("abcd1234", wc["targetPreview"])

        self.assertNotIn("webhookUrl", wh)
        self.assertNotIn("headers", wh)
        self.assertTrue(wh["hasWebhookUrl"])
        self.assertTrue(wh["hasHeaders"])
        self.assertIn("hooks.example.com", wh["targetPreview"])
        self.assertNotIn("secret9999", wh["targetPreview"])
        self.assertEqual(wh["bodyTemplate"], '{"text": "{title}: {body}"}')

    def test_web_runtime_channel_crud_preserves_secrets(self):
        from uestc_energy.storage import log as log_mod
        from uestc_energy.web.server import AppRuntime

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            try:
                with patch("uestc_energy.storage.config.app_dir", return_value=root):
                    rt = AppRuntime()
                    rt.add_channel({
                        "tag": "pp1",
                        "type": "pushplus",
                        "token": "tok_secret_123456",
                        "topic": "g1",
                        "enabled": True,
                    })
                    rt.add_channel({
                        "tag": "wh1",
                        "type": "webhook",
                        "webhookUrl": "https://hooks.example.com/h?k=secret",
                        "method": "POST",
                        "headers": '{"Authorization": "Bearer abc"}',
                        "bodyTemplate": '{"text": "{body}"}',
                        "enabled": True,
                    })
                    # 仅切换 enabled，不传敏感字段时必须保留原值
                    idx_pp = len(rt.get_cfg()["channels"]) - 2
                    idx_wh = len(rt.get_cfg()["channels"]) - 1
                    rt.update_channel(idx_pp, {"tag": "pp1", "type": "pushplus", "topic": "g1", "enabled": False})
                    rt.update_channel(
                        idx_wh,
                        {
                            "tag": "wh1",
                            "type": "webhook",
                            "method": "PUT",
                            "bodyTemplate": '{"text": "{title}"}',
                            "enabled": False,
                        },
                    )
                    loaded = config.load()
                    self.assertEqual(loaded["channels"][idx_pp]["token"], "tok_secret_123456")
                    self.assertEqual(loaded["channels"][idx_pp]["enabled"], False)
                    self.assertEqual(loaded["channels"][idx_wh]["webhookUrl"], "https://hooks.example.com/h?k=secret")
                    self.assertEqual(loaded["channels"][idx_wh]["headers"], '{"Authorization": "Bearer abc"}')
                    self.assertEqual(loaded["channels"][idx_wh]["method"], "PUT")
            finally:
                log_mod.reset_logging()


if __name__ == "__main__":
    unittest.main()
