"""Bộ thành phần giao diện tối dùng chung cho cửa sổ đăng ký và cài đặt (tkinter + Pillow)."""
from __future__ import annotations

import ctypes
import io
import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

from theme import (ACCENT, ACCENT_HOVER, BG, DANGER, ELEVATED, HOVER, MUTED, ON_ACCENT, OUTLINE, PANEL, TEXT)

FONT = ("Segoe UI", 10)
FONT_SMALL = ("Segoe UI", 9)
FONT_BOLD = ("Segoe UI", 10, "bold")
FONT_HEADING = ("Segoe UI", 12, "bold")
FONT_TITLE = ("Segoe UI", 20, "bold")
APP_ID = "AutoLock.AutoLock"
_SS = 4   # vẽ lớn gấp 4 rồi thu nhỏ cho mịn cạnh


def enable_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def set_app_id() -> None:
    """Gom cửa sổ dưới icon AutoLock trên taskbar (thay vì icon của python.exe)."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass


# ---------------- cửa sổ ----------------
def _cache(widget) -> dict:
    root = widget._root()
    if not hasattr(root, "_kit_cache"):
        root._kit_cache = {}
    return root._kit_cache


def px(widget, n: float) -> int:
    """Đổi pixel ở 96 DPI sang pixel thật của màn hình."""
    c = _cache(widget)
    if "scale" not in c:
        c["scale"] = max(1.0, widget.winfo_fpixels("1i") / 96.0)
    return round(n * c["scale"])


def _dark_title_bar(win) -> None:
    if sys.platform != "win32":
        return
    try:
        user32 = ctypes.windll.user32
        user32.GetParent.restype = ctypes.c_void_p
        user32.GetParent.argtypes = [ctypes.c_void_p]
        hwnd = ctypes.c_void_p(user32.GetParent(win.winfo_id()))
        r, g, b = (int(BG[i:i + 2], 16) for i in (1, 3, 5))
        # 20 = chế độ tối (Windows 10 2004+), 35 = màu thanh tiêu đề (Windows 11; bản cũ bỏ qua).
        for attr, value in ((20, 1), (35, r | g << 8 | b << 16)):
            v = ctypes.c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))
    except (AttributeError, OSError, tk.TclError):
        pass


_hicons: dict[int, int] = {}   # giữ suốt đời tiến trình, dùng chung cho mọi cửa sổ


def _sharp_icons(win) -> None:
    """Đặt icon đúng cỡ màn hình. iconphoto của Tk luôn chọn bản 16/32 px rồi để Windows kéo giãn, bị mờ ở 125–200%."""
    if sys.platform != "win32":
        return
    try:
        from tray import make_icon
        user32 = ctypes.WinDLL("user32")
        user32.GetParent.restype = ctypes.c_void_p
        user32.GetParent.argtypes = [ctypes.c_void_p]
        user32.CreateIconFromResourceEx.restype = ctypes.c_void_p
        user32.CreateIconFromResourceEx.argtypes = [ctypes.c_char_p, ctypes.c_uint, ctypes.c_int, ctypes.c_uint,
                                                    ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        user32.SendMessageW.restype = ctypes.c_void_p
        user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p]
        hwnd = user32.GetParent(win.winfo_id())
        for kind, metric in ((0, 49), (1, 11)):   # ICON_SMALL / SM_CXSMICON, ICON_BIG / SM_CXICON
            size = user32.GetSystemMetrics(metric)
            if size not in _hicons:
                buf = io.BytesIO()
                make_icon("present", size).save(buf, "PNG")
                png = buf.getvalue()
                _hicons[size] = user32.CreateIconFromResourceEx(png, len(png), 1, 0x00030000, size, size, 0)
            if _hicons[size]:
                user32.SendMessageW(hwnd, 0x0080, kind, _hicons[size])   # WM_SETICON
    except (AttributeError, OSError, tk.TclError):
        pass


def _on_map(win) -> None:
    _dark_title_bar(win)
    _sharp_icons(win)


def setup_window(win, title: str) -> None:
    """Nền tối, thanh tiêu đề tối, icon AutoLock. Dùng cho cả Tk lẫn Toplevel."""
    win.title(title)
    win.configure(bg=BG)
    c = _cache(win)
    if "icons" not in c:
        from tray import make_icon
        c["icons"] = [ImageTk.PhotoImage(make_icon("present", s), master=win._root()) for s in (64, 32, 16)]
        style = ttk.Style(win._root())
        style.theme_use("clam")
        style.configure("Kit.Vertical.TScrollbar", background=HOVER, troughcolor=BG, bordercolor=BG,
                        lightcolor=HOVER, darkcolor=HOVER, arrowcolor=BG, relief="flat", arrowsize=px(win, 10))
        style.map("Kit.Vertical.TScrollbar", background=[("disabled", BG), ("active", OUTLINE)],
                  lightcolor=[("disabled", BG)], darkcolor=[("disabled", BG)])
    win.iconphoto(False, *c["icons"])
    win.bind("<Map>", lambda e: _on_map(win) if e.widget is win else None, add="+")


def center(win, parent=None) -> None:
    win.update_idletasks()
    w, h = win.winfo_reqwidth(), win.winfo_reqheight()
    if parent is None:
        x, y = (win.winfo_screenwidth() - w) // 2, (win.winfo_screenheight() - h) // 3
    else:
        x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - h) // 3
    win.geometry(f"+{max(0, x)}+{max(0, y)}")


# ---------------- ảnh bo góc ----------------
def rounded(widget, w: int, h: int, radius: float, fill: str, bg: str, outline: str | None = None, knob=None):
    """PhotoImage chữ nhật bo góc. knob = (tâm x, bán kính, màu) để vẽ nút gạt."""
    key = (w, h, radius, fill, bg, outline, knob)
    c = _cache(widget)
    if key not in c:
        s = _SS
        img = Image.new("RGB", (w * s, h * s), bg)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((0, 0, w * s - 1, h * s - 1), radius=radius * s, fill=fill, outline=outline,
                            width=s + s // 2 if outline else 0)
        if knob:
            x, r, color = knob
            d.ellipse(((x - r) * s, (h / 2 - r) * s, (x + r) * s, (h / 2 + r) * s), fill=color)
        c[key] = ImageTk.PhotoImage(img.resize((w, h), Image.LANCZOS), master=widget._root())
    return c[key]


# ---------------- nút ----------------
KINDS = {   # (nền, nền khi rê chuột, chữ, viền)
    "primary": (ACCENT, ACCENT_HOVER, ON_ACCENT, None),
    "secondary": (None, HOVER, TEXT, OUTLINE),
    "danger": (None, HOVER, DANGER, DANGER),
    "chip": (ELEVATED, HOVER, TEXT, None),
}


class Pill(tk.Label):
    """Nút bo tròn; dùng được bằng bàn phím (Tab, Space, Enter)."""

    def __init__(self, parent, text: str, command=None, kind: str = "secondary", min_width: int = 0, height: int = 34):
        super().__init__(parent, bd=0, highlightthickness=0, padx=0, pady=0, bg=parent["bg"], font=FONT_BOLD,
                         compound="center", takefocus=1)
        self.command, self.kind, self.enabled = command, kind, True
        self._min, self._h = px(self, min_width), px(self, height)
        self._hover = self._focus = False
        for seq, hover in (("<Enter>", True), ("<Leave>", False)):
            self.bind(seq, lambda e, v=hover: self._flag("_hover", v))
        for seq, focus in (("<FocusIn>", True), ("<FocusOut>", False)):
            self.bind(seq, lambda e, v=focus: self._flag("_focus", v))
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<space>", lambda e: self.invoke())
        self.bind("<Return>", lambda e: self.invoke())
        self.configure(text=text)

    def _flag(self, name, value):
        setattr(self, name, value)
        self._draw()

    def _release(self, e):
        if 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height():
            self.invoke()

    def invoke(self):
        if self.enabled and self.command:
            self.command()

    def configure(self, cnf=None, **kw):
        # Không chuyển state xuống Label: Tk phủ chấm xám lên ảnh nền khi disabled.
        state, kind = kw.pop("state", None), kw.pop("kind", None)
        self.command = kw.pop("command", self.command)
        if state is not None:
            self.enabled = state != "disabled"
        self.kind = kind or self.kind
        result = super().configure(cnf, **kw) if cnf or kw else None
        if state is not None or kind or "text" in kw:
            self._draw()
        return result

    config = configure

    def _draw(self):
        fill, hover, fg, outline = KINDS[self.kind]
        bg = self["bg"]
        if not self.enabled:
            fill, fg, outline = ELEVATED, OUTLINE, None
        elif self._hover:
            fill = hover
        if self.enabled and self._focus:
            outline = TEXT
        w = max(self._min, tkfont.Font(font=self["font"]).measure(self["text"]) + px(self, 36))
        img = rounded(self, w, self._h, self._h / 2, fill or bg, bg, outline)
        super().configure(image=img, fg=fg, cursor="hand2" if self.enabled else "arrow")


class Toggle(tk.Label):
    """Công tắc gạt gắn với BooleanVar."""

    def __init__(self, parent, variable: tk.BooleanVar):
        super().__init__(parent, bd=0, highlightthickness=0, bg=parent["bg"], cursor="hand2", takefocus=1)
        self.var = variable
        self._focus = False
        for seq in ("<ButtonRelease-1>", "<space>", "<Return>"):
            self.bind(seq, lambda e: self.invoke())
        for seq, focus in (("<FocusIn>", True), ("<FocusOut>", False)):
            self.bind(seq, lambda e, v=focus: self._set_focus(v))
        trace = variable.trace_add("write", lambda *a: self._draw())
        self.bind("<Destroy>", lambda e: variable.trace_remove("write", trace))
        self._draw()

    def invoke(self):
        self.var.set(not self.var.get())

    def _set_focus(self, v):
        self._focus = v
        self._draw()

    def _draw(self):
        on = bool(self.var.get())
        w, h = px(self, 42), px(self, 24)
        self.configure(image=rounded(self, w, h, h / 2, ACCENT if on else OUTLINE, self["bg"],
                                     TEXT if self._focus else None,
                                     knob=(w - h / 2 if on else h / 2, h / 2 - px(self, 3), "#ffffff")))


class Chip(Pill):
    """Nút chọn: xanh khi đang chọn."""

    def __init__(self, parent, text, is_on, on_click):
        self._is_on = is_on
        super().__init__(parent, text, command=on_click, kind="primary" if is_on() else "chip", height=30)

    def refresh(self):
        self.configure(kind="primary" if self._is_on() else "chip")


def choice(parent, options: dict, variable) -> tk.Frame:
    """Hàng chip chọn một. options: {giá trị: nhãn}."""
    f = tk.Frame(parent, bg=parent["bg"])
    chips = []
    for value, label in options.items():
        chip = Chip(f, label, lambda v=value: variable.get() == v, lambda v=value: variable.set(v))
        chip.pack(side="left", padx=(0, px(f, 6)))
        chips.append(chip)
    variable.trace_add("write", lambda *a: [c.refresh() for c in chips])
    return f


def multi_choice(parent, labels, variables) -> tk.Frame:
    """Hàng chip bật/tắt độc lập, mỗi chip một BooleanVar."""
    f = tk.Frame(parent, bg=parent["bg"])
    for label, var in zip(labels, variables):
        chip = Chip(f, label, var.get, lambda v=var: v.set(not v.get()))
        var.trace_add("write", lambda *a, c=chip: c.refresh())
        chip.pack(side="left", padx=(0, px(f, 6)))
    return f


def entry(parent, variable, width: int = 6) -> tk.Entry:
    return tk.Entry(parent, textvariable=variable, width=width, justify="center", font=FONT, bg=ELEVATED, fg=TEXT,
                    insertbackground=TEXT, selectbackground=ACCENT, selectforeground=ON_ACCENT, relief="flat", bd=0,
                    highlightthickness=1, highlightbackground=ELEVATED, highlightcolor=TEXT)


def stepper(parent, variable, lo, hi, step=1) -> tk.Frame:
    """Ô số có nút − / +."""
    f = tk.Frame(parent, bg=parent["bg"])

    def bump(d):
        try:
            v = variable.get()
        except tk.TclError:
            v = lo
        variable.set(min(hi, max(lo, v + d)))

    box = entry(f, variable)
    box.bind("<Up>", lambda e: bump(step))
    box.bind("<Down>", lambda e: bump(-step))
    Pill(f, "−", lambda: bump(-step), kind="chip", height=28).pack(side="left")
    box.pack(side="left", padx=px(f, 6), ipady=px(f, 4))
    Pill(f, "+", lambda: bump(step), kind="chip", height=28).pack(side="left")
    return f


# ---------------- bố cục ----------------
class Card(tk.Frame):
    """Thẻ bo góc; nội dung đặt vào `.body`."""

    def __init__(self, parent, title: str | None = None):
        super().__init__(parent, bg=PANEL)
        r = px(self, 8)
        self._corners = []
        img = Image.new("RGB", (r * 2 * _SS, r * 2 * _SS), parent["bg"])
        ImageDraw.Draw(img).ellipse((0, 0, r * 2 * _SS - 1, r * 2 * _SS - 1), fill=PANEL)
        img = img.resize((r * 2, r * 2), Image.LANCZOS)
        for x, y, anchor in ((0, 0, "nw"), (1, 0, "ne"), (0, 1, "sw"), (1, 1, "se")):
            photo = ImageTk.PhotoImage(img.crop((x * r, y * r, x * r + r, y * r + r)), master=self._root())
            self._corners.append(photo)
            tk.Label(self, image=photo, bd=0, highlightthickness=0).place(relx=x, rely=y, anchor=anchor)
        self.body = tk.Frame(self, bg=PANEL)
        self.body.pack(fill="both", expand=True, padx=px(self, 18), pady=px(self, 12))
        if title:
            label(self.body, title, font=FONT_HEADING).pack(anchor="w", pady=(0, px(self, 6)))

    def row(self, title: str, hint: str = "", wrap: int = 360) -> tk.Frame:
        """Một dòng cài đặt; trả về khung bên phải để đặt điều khiển."""
        f = tk.Frame(self.body, bg=PANEL)
        f.pack(fill="x", pady=px(self, 7))
        left = tk.Frame(f, bg=PANEL)
        left.pack(side="left", fill="x", expand=True)
        label(left, title, wraplength=px(self, wrap)).pack(anchor="w")
        if hint:
            label(left, hint, font=FONT_SMALL, fg=MUTED, wraplength=px(self, wrap)).pack(anchor="w")
        right = tk.Frame(f, bg=PANEL)
        right.pack(side="right", padx=(px(self, 12), 0))
        return right


def label(parent, text="", font=FONT, fg=TEXT, **kw) -> tk.Label:
    return tk.Label(parent, text=text, font=font, fg=fg, bg=parent["bg"], justify=kw.pop("justify", "left"), bd=0,
                    **kw)


class ScrollFrame(tk.Frame):
    """Vùng cuộn dọc; nội dung đặt vào `.inner`."""

    def __init__(self, parent):
        super().__init__(parent, bg=parent["bg"])
        self.canvas = tk.Canvas(self, bg=parent["bg"], highlightthickness=0, bd=0)
        bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview, style="Kit.Vertical.TScrollbar")
        self.inner = tk.Frame(self.canvas, bg=parent["bg"])
        item = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(item, width=e.width))
        self.canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        root = self._root()
        if not _cache(self).get("wheel"):
            _cache(self)["wheel"] = True
            root.bind_all("<MouseWheel>", _on_wheel)

    def scroll(self, units: int) -> None:
        if self.inner.winfo_height() > self.canvas.winfo_height():
            self.canvas.yview_scroll(units, "units")


def _on_wheel(e) -> None:
    """Cuộn vùng nằm dưới con trỏ."""
    w = e.widget
    while w is not None and not isinstance(w, str):
        if isinstance(w, ScrollFrame):
            w.scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1))
            return
        w = getattr(w, "master", None)


# ---------------- hộp thoại ----------------
def dialog(parent, title: str, text: str, buttons) -> object:
    """Hộp thoại tối. buttons: [(nhãn, kiểu, giá trị)]; đóng / Esc trả về giá trị của nút đầu tiên."""
    top = tk.Toplevel(parent)
    top.withdraw()
    setup_window(top, "AutoLock")
    top.resizable(False, False)
    result = [buttons[0][2]]

    def pick(value):
        result[0] = value
        top.destroy()

    label(top, title, font=FONT_HEADING).pack(anchor="w", padx=px(top, 24), pady=(px(top, 20), px(top, 6)))
    label(top, text, fg=MUTED, wraplength=px(top, 360)).pack(anchor="w", padx=px(top, 24))
    bar = tk.Frame(top, bg=BG)
    bar.pack(anchor="e", padx=px(top, 24), pady=px(top, 20))
    last = None
    for text_, kind, value in buttons:
        last = Pill(bar, text_, lambda v=value: pick(v), kind=kind)
        last.pack(side="left", padx=(px(top, 8), 0))
    top.bind("<Escape>", lambda e: top.destroy())
    top.transient(parent)
    center(top, parent)
    top.deiconify()
    top.grab_set()
    last.focus_set()
    parent.wait_window(top)
    return result[0]


def info(parent, title: str, text: str = "") -> None:
    dialog(parent, title, text, [("OK", "primary", None)])


def confirm(parent, title: str, text: str, action: str) -> bool:
    return bool(dialog(parent, title, text, [("Hủy", "secondary", False), (action, "danger", True)]))
