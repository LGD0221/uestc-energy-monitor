"""系统托盘图标与菜单：依赖 pystray + Pillow，无桌面环境自动降级。"""

from __future__ import annotations

from pathlib import Path
import webbrowser
from typing import Any, Callable

_ICON_PNG_PATH = Path(__file__).resolve().parent.parent / "web" / "static" / "icon.png"


def _create_icon_image():
    from PIL import Image, ImageDraw

    if _ICON_PNG_PATH.is_file():
        with Image.open(_ICON_PNG_PATH) as src:
            return src.convert("RGBA").copy()

    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # 兜底：圆角成电蓝底 (#00379B) + 成电橙闪电 (#F08300)
    draw.rounded_rectangle((4, 4, size - 4, size - 4), radius=14, fill=(0, 55, 155, 255))
    bolt = [(36, 12), (18, 35), (31, 35), (27, 52), (46, 28), (33, 28)]
    draw.polygon(bolt, fill=(240, 131, 0, 255))
    return img


def run_tray(
    runtime: Any,
    server: Any,
    open_browser: bool = True,
    on_icon_ready: Callable[[Any], None] | None = None,
) -> bool:
    """运行系统托盘事件循环；若当前环境不支持托盘则返回 False。"""
    try:
        import pystray
        from pystray import MenuItem as Item
    except Exception:
        return False

    try:
        image = _create_icon_image()
    except Exception:
        return False

    def _open_panel(_icon=None, _item=None) -> None:
        webbrowser.open(server.url)

    def _check_now(_icon=None, _item=None) -> None:
        runtime.check_now()

    def _toggle_monitor(_icon=None, _item=None) -> None:
        try:
            if runtime.is_monitoring():
                runtime.stop_monitor()
            else:
                runtime.start_monitor()
        except Exception as exc:
            runtime.log(f"切换监控失败：{exc}")

    def _open_dir(_icon=None, _item=None) -> None:
        runtime.open_dir()

    def _check_update(_icon=None, _item=None) -> None:
        def _work() -> None:
            try:
                res = runtime.check_update()
                if (res.get("latest") or {}).get("hasUpdate"):
                    webbrowser.open(server.url)
            except Exception as exc:
                runtime.log(f"检查更新失败：{exc}")

        import threading
        threading.Thread(target=_work, daemon=True, name="tray-check-update").start()

    def _quit(icon, _item=None) -> None:
        runtime.stop_monitor(silent=True)
        icon.stop()

    menu = pystray.Menu(
        Item("打开控制面板", _open_panel, default=True),
        Item("立即检查", _check_now),
        Item(
            lambda _item: "停止监控" if runtime.is_monitoring() else "开始监控",
            _toggle_monitor,
        ),
        pystray.Menu.SEPARATOR,
        Item("检查更新", _check_update),
        Item("打开配置目录", _open_dir),
        Item("退出", _quit),
    )

    icon = pystray.Icon("uestc-energy", image, "UESTC 电费监控", menu)

    def _setup(ic) -> None:
        ic.visible = True
        if on_icon_ready:
            on_icon_ready(ic)
        if open_browser:
            webbrowser.open(server.url)

    try:
        icon.run(_setup)
        return True
    except Exception:
        return False
