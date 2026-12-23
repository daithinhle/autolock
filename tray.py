"""Icon + menu ở khay hệ thống (pystray)."""
from __future__ import annotations

import logging
import sys
import threading
from functools import lru_cache

from PIL import Image, ImageDraw

import theme

log = logging.getLogger(__name__)

COLORS = {
    "present": theme.rgb("#1db954"),     # đậm hơn ACCENT để hình ổ khóa trắng nổi rõ; xanh lá: có mặt
    "warning": theme.rgb(theme.WARNING),  # vàng: sắp khóa
    "locked": theme.rgb("#e5484d"),      # đỏ: đã khóa
    "paused": theme.rgb(theme.NEUTRAL),  # xám: tạm dừng / không có camera / ngoài lịch
    "busy": theme.rgb(theme.INFO),       # xanh dương: app khác đang dùng camera
}


@lru_cache(maxsize=None)
def make_icon(state: str, size: int = 64) -> Image.Image:
    """Ổ khóa trắng trên nền tròn màu trạng thái. Vẽ lớn gấp 8 rồi thu nhỏ cho mịn cạnh."""
    color = COLORS.get(state, COLORS["paused"]) + (255,)
    white = (255, 255, 255, 255)
    big = size * 8
    s = big / 64.0
    # Nền trong suốt cùng màu với hình tròn để viền không bị sẫm khi thu nhỏ.
    img = Image.new("RGBA", (big, big), color[:3] + (0,))
    d = ImageDraw.Draw(img)
    d.ellipse((s, s, 63 * s, 63 * s), fill=color)
    # Quai khóa: nửa vòng tròn + hai chân cắm vào thân.
    d.arc((21 * s, 12 * s, 43 * s, 34 * s), 180, 360, fill=white, width=round(5 * s))
    d.rectangle((21 * s, 23 * s, 26 * s, 31 * s), fill=white)
    d.rectangle((38 * s, 23 * s, 43 * s, 31 * s), fill=white)
    d.rounded_rectangle((16 * s, 28 * s, 48 * s, 50 * s), radius=4 * s, fill=white)
    if size >= 20:   # nhỏ hơn thì lỗ khóa chỉ còn là vệt mờ
        d.ellipse((28 * s, 33 * s, 36 * s, 41 * s), fill=color)
        d.rounded_rectangle((30.25 * s, 38 * s, 33.75 * s, 46 * s), radius=1.5 * s, fill=color)
    return img.resize((size, size), Image.LANCZOS)


def _dark_menus() -> None:
    """Menu khay nền tối. Hàm của uxtheme không có tài liệu chính thức (Windows 10 1903+): lỗi thì giữ menu sáng."""
    try:
        import ctypes
        if sys.getwindowsversion().build < 18362:
            return
        ux = ctypes.WinDLL("uxtheme")
        ux[135](2)   # SetPreferredAppMode(ForceDark)
        ux[136]()    # FlushMenuThemes
    except (AttributeError, OSError):
        pass


class Tray:
    """Bọc pystray. `app` cung cấp các thuộc tính/hàm được menu gọi."""

    def __init__(self, app):
        import pystray
        _dark_menus()
        self._pystray = pystray
        self.app = app
        self.state = "paused"
        self.icon = pystray.Icon("AutoLock", make_icon(self.state), "AutoLock", menu=self._menu())
        self._thread: threading.Thread | None = None

    # ---------- menu ----------
    def _menu(self):
        ps = self._pystray
        Item, Menu = ps.MenuItem, ps.Menu
        app = self.app

        def pause(minutes):
            return lambda icon, item: app.pause(minutes)

        def mode(m):
            return Item({"on_demand": "Khi cần", "continuous": "Liên tục"}[m],
                        lambda icon, item: app.set_camera_mode(m),
                        checked=lambda item: app.camera_mode == m, radio=True)

        def idle(minutes):
            label = "Tắt" if minutes == 0 else f"{minutes} phút"
            return Item(label, lambda icon, item: app.set_idle_lock(minutes),
                        checked=lambda item: app.cfg.idle_lock_minutes == minutes, radio=True)

        from config import IDLE_LOCK_PRESETS
        idle_items = [idle(m) for m in IDLE_LOCK_PRESETS]
        idle_items.append(Item(lambda item: "Tùy chỉnh..." if app.cfg.idle_lock_minutes in IDLE_LOCK_PRESETS
                               else f"Tùy chỉnh ({app.cfg.idle_lock_minutes} phút)...",
                               lambda icon, item: app.open_settings(),
                               checked=lambda item: app.cfg.idle_lock_minutes not in IDLE_LOCK_PRESETS,
                               radio=True))

        return Menu(
            Item(lambda item: app.status_text(), None, enabled=False),
            Menu.SEPARATOR,
            Item("Tạm dừng 15 phút", pause(15)),
            Item("Tạm dừng 30 phút", pause(30)),
            Item("Tạm dừng 60 phút", pause(60)),
            Item("Tiếp tục", lambda icon, item: app.resume(), visible=lambda item: app.is_paused()),
            Menu.SEPARATOR,
            Item("Chế độ camera", Menu(mode("on_demand"), mode("continuous"))),
            Item("Tự khóa khi không thao tác", Menu(*idle_items)),
            Item(lambda item: f"Chỉ chạy theo lịch ({app.schedule_text()})",
                 lambda icon, item: app.toggle_schedule(),
                 checked=lambda item: app.cfg.schedule_enabled),
            Item(lambda item: f"Ảnh người lạ ({app.stranger_photo_count()})",
                 lambda icon, item: app.open_strangers()),
            Menu.SEPARATOR,
            Item("Đăng ký lại khuôn mặt", lambda icon, item: app.open_enroll()),
            Item("Cài đặt...", lambda icon, item: app.open_settings()),
            Item("Chạy cùng Windows", lambda icon, item: app.toggle_autostart(),
                 checked=lambda item: app.autostart_enabled()),
            Menu.SEPARATOR,
            Item("Thoát", lambda icon, item: app.quit()),
        )

    # ---------- vòng đời ----------
    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="tray", daemon=True)
        self._thread.start()

    def _run(self):
        try:
            self.icon.run()
        except Exception:
            log.exception("Tray lỗi")

    def stop(self) -> None:
        try:
            self.icon.stop()
        except Exception:
            pass

    def set_state(self, state: str, tooltip: str) -> None:
        if state != self.state:
            self.state = state
            self.icon.icon = make_icon(state)
        tooltip = tooltip[:120]
        if self.icon.title != tooltip:
            self.icon.title = tooltip

    def refresh(self) -> None:
        try:
            self.icon.update_menu()
        except Exception:
            pass

    def notify(self, message: str, title: str = "AutoLock") -> None:
        try:
            self.icon.notify(message, title)
        except Exception as e:
            log.debug("Không hiện được thông báo: %s", e)
