"""Bảng màu dùng chung cho cửa sổ, icon khay và khung video. Không import gì để tiến trình chính nạp được nhẹ."""

BG = "#121212"          # nền trang
SIDEBAR = "#000000"
PANEL = "#181818"       # thẻ
ELEVATED = "#2a2a2a"    # ô nhập, nút phụ
HOVER = "#3a3a3a"
OUTLINE = "#727272"
TEXT = "#ffffff"
MUTED = "#b3b3b3"
ACCENT = "#1ed760"
ACCENT_HOVER = "#3be477"
ON_ACCENT = "#000000"
WARNING = "#f0b429"
DANGER = "#ff6b6b"
INFO = "#4c9aff"
NEUTRAL = "#8a8a8a"


def rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def bgr(color: str) -> tuple[int, int, int]:
    """Thứ tự màu của OpenCV."""
    return rgb(color)[::-1]
