"""Cửa sổ Cài đặt (tiến trình con). Lưu config.json; tiến trình chính tự nạp lại."""
from __future__ import annotations

import os
import subprocess
import sys
import time
import tkinter as tk
from datetime import datetime
from tkinter import font as tkfont

import numpy as np
from PIL import Image, ImageOps, ImageTk

import camlock
import config as config_mod
import owner as owner_mod
import paths
import strangers
import vision
import winapi
from schedule import DAY_NAMES
from theme import ACCENT, BG, DANGER, ELEVATED, HOVER, MUTED, PANEL, SIDEBAR, TEXT, WARNING
from ui_common import CameraFeed, preview_width, to_photo, video_label
from ui_kit import (FONT_BOLD, FONT_HEADING, FONT_SMALL, FONT_TITLE, Card, Chip, Pill, ScrollFrame, Toggle,
                    choice, confirm, enable_dpi_awareness, entry, info, label, multi_choice, px, set_app_id,
                    setup_window, stepper)

MODE_LABELS = {"": "Tự chọn", "on_demand": "Khi cần", "continuous": "Liên tục"}
RESCAN_SECONDS = 6.0
PHOTOS_PER_PAGE = 12
# (khóa, tên trang, ký hiệu trong Segoe Fluent Icons / MDL2 Assets)
PAGES = [("lock", "Khóa máy", "\ue72e"), ("camera", "Camera", "\ue722"), ("schedule", "Lịch hoạt động", "\ue787"),
         ("owner", "Khuôn mặt", "\ue77b"), ("strangers", "Người lạ", "\ueb9f")]


def _spawn_self(flag: str) -> None:
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, flag]
    else:
        exe = sys.executable
        pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
        cmd = [pyw if os.path.exists(pyw) else exe,
               os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py"), flag]
    subprocess.Popen(cmd, close_fds=True)


class SettingsWindow:
    def __init__(self, root: tk.Tk, page: str = "lock"):
        self.root = root
        self.cfg = config_mod.load(paths.config_path())
        setup_window(root, "AutoLock - Cài đặt")
        w = min(px(root, 900), root.winfo_screenwidth() - 40)
        h = min(px(root, 620), root.winfo_screenheight() - 100)
        root.geometry(f"{w}x{h}+{(root.winfo_screenwidth() - w) // 2}+{(root.winfo_screenheight() - h) // 3}")
        root.minsize(min(w, px(root, 820)), min(h, px(root, 480)))

        self._status_job = None
        self._build_footer()
        self._build_sidebar()
        self.main = tk.Frame(root, bg=BG)
        self.main.pack(side="left", fill="both", expand=True)
        self.pages: dict[str, ScrollFrame] = {}
        for key, title, _ in PAGES:
            page_frame = ScrollFrame(self.main)
            label(page_frame.inner, title, font=FONT_TITLE).pack(anchor="w", padx=px(root, 24),
                                                                 pady=(px(root, 18), px(root, 10)))
            self.pages[key] = page_frame
        self._build_lock(self.pages["lock"].inner)
        self._build_camera(self.pages["camera"].inner)
        self._build_schedule(self.pages["schedule"].inner)
        self._build_owner(self.pages["owner"].inner)
        self._build_strangers(self.pages["strangers"].inner)
        self.show_page(page)
        root.bind("<Control-s>", lambda e: self.save())
        # Quay lại từ cửa sổ đăng ký: số mẫu có thể đã đổi.
        root.bind("<FocusIn>", lambda e: self._update_owner_info() if e.widget is root else None, add="+")

    # ---------- khung ----------
    def _build_sidebar(self):
        root = self.root
        side = tk.Frame(root, bg=SIDEBAR, width=px(root, 210))
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        from tray import make_icon
        self._logo = ImageTk.PhotoImage(make_icon("present", px(root, 30)), master=root)
        brand = tk.Label(side, image=self._logo, text="  AutoLock", compound="left", font=("Segoe UI", 14, "bold"),
                         bg=SIDEBAR, fg=TEXT)
        brand.pack(anchor="w", padx=px(root, 18), pady=(px(root, 20), px(root, 18)))
        families = set(tkfont.families(root))
        glyphs = next((f for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets") if f in families), None)
        self.nav: dict[str, tuple] = {}
        for key, title, glyph in PAGES:
            row = tk.Frame(side, bg=SIDEBAR, cursor="hand2", takefocus=1, highlightthickness=1,
                           highlightbackground=SIDEBAR, highlightcolor=MUTED)
            row.pack(fill="x", padx=px(root, 8), pady=px(root, 1))
            mark = tk.Frame(row, bg=SIDEBAR, width=px(root, 3))
            mark.pack(side="left", fill="y")
            icon = tk.Label(row, text=glyph if glyphs else "•", font=(glyphs or "Segoe UI", 13), bg=SIDEBAR, fg=MUTED)
            icon.pack(side="left", padx=(px(root, 10), px(root, 12)), pady=px(root, 9))
            text = tk.Label(row, text=title, font=FONT_BOLD, bg=SIDEBAR, fg=MUTED)
            text.pack(side="left")
            for part in (row, mark, icon, text):
                part.bind("<ButtonRelease-1>", lambda e, k=key: self.show_page(k))
            row.bind("<Return>", lambda e, k=key: self.show_page(k))
            row.bind("<space>", lambda e, k=key: self.show_page(k))
            row.bind("<Enter>", lambda e, k=key: self._paint_nav(k, hover=True))
            row.bind("<Leave>", lambda e, k=key: self._paint_nav(k))
            self.nav[key] = (row, mark, icon, text)

    def _paint_nav(self, key, hover=False):
        active = key == self.current
        bg = ELEVATED if active else SIDEBAR
        row, mark, icon, text = self.nav[key]
        for part in (row, icon, text):
            part.configure(bg=bg)
        row.configure(highlightbackground=bg)
        mark.configure(bg=ACCENT if active else bg)
        for part in (icon, text):
            part.configure(fg=TEXT if active or hover else MUTED)

    def show_page(self, key: str):
        self.current = key
        for k, page in self.pages.items():
            page.pack_forget()
            self._paint_nav(k)
        self.pages[key].pack(fill="both", expand=True)
        if key == "strangers":
            self._load_gallery()

    def _build_footer(self):
        root = self.root
        bar = tk.Frame(root, bg=PANEL)
        bar.pack(side="bottom", fill="x")
        tk.Frame(bar, bg=ELEVATED, height=1).pack(fill="x")
        inner = tk.Frame(bar, bg=PANEL)
        inner.pack(fill="x", padx=px(root, 18), pady=px(root, 11))
        Pill(inner, "Lưu thay đổi", self.save, kind="primary").pack(side="right")
        Pill(inner, "Đóng", root.destroy).pack(side="right", padx=px(root, 10))
        self.status = label(inner, "", font=FONT_SMALL, fg=MUTED, wraplength=px(root, 560))
        self.status.pack(side="left", fill="x")
        self._say()

    def _say(self, text: str | None = None, color: str = MUTED):
        """Thông báo ở thanh dưới; None = trở về dòng mặc định."""
        if self._status_job:
            self.root.after_cancel(self._status_job)
            self._status_job = None
        self.status.configure(text=text or f"Dữ liệu: {paths.data_dir()}", fg=color)
        if text:
            self._status_job = self.root.after(6000, self._say)

    def _card(self, parent, title=None) -> Card:
        card = Card(parent, title)
        card.pack(fill="x", padx=px(self.root, 24), pady=(0, px(self.root, 12)))
        return card

    # ---------- các trang ----------
    def _build_lock(self, f):
        c = self.cfg
        self.v_lock = tk.IntVar(value=c.lock_seconds)
        self.v_idle_lock = tk.IntVar(value=c.idle_lock_minutes)
        self.v_autostart = tk.BooleanVar(value=winapi.autostart_enabled())
        card = self._card(f, "Khi bạn rời máy")
        stepper(card.row("Khóa sau (giây)", "Tính từ lúc camera không còn thấy bạn, hoặc chỉ thấy người lạ."),
                self.v_lock, 5, 600).pack()
        card = self._card(f, "Khi không thao tác")
        stepper(card.row("Khóa sau (phút, 0 = tắt)",
                         "Khóa dù camera vẫn thấy bạn. Xem phim hay đọc lâu không chạm chuột cũng bị khóa."),
                self.v_idle_lock, 0, 1440).pack()
        card = self._card(f, "Khởi động")
        Toggle(card.row("Chạy cùng Windows", "AutoLock chạy ẩn ở khay hệ thống sau khi bạn đăng nhập."),
               self.v_autostart).pack()

    def _build_camera(self, f):
        c = self.cfg
        self.v_camera = tk.IntVar(value=c.camera_index)
        self.v_mode = tk.StringVar(value=c.camera_mode)
        self.v_ondemand = tk.IntVar(value=c.on_demand_idle_seconds)
        self.v_periodic = tk.DoubleVar(value=c.periodic_check_minutes)
        self.v_person = tk.BooleanVar(value=c.use_person)
        card = self._card(f, "Chế độ camera")
        choice(card.body, MODE_LABELS, self.v_mode).pack(anchor="w", pady=px(self.root, 4))
        label(card.body, "Khi cần: camera tắt lúc bạn đang gõ phím hay di chuột, tiết kiệm pin.\n"
                         "Liên tục: camera luôn bật, phát hiện người lạ nhanh hơn.\n"
                         "Tự chọn: Khi cần trên laptop, Liên tục trên máy bàn.",
              font=FONT_SMALL, fg=MUTED).pack(anchor="w", pady=(px(self.root, 4), 0))
        card = self._card(f, "Chế độ Khi cần")
        stepper(card.row("Bật camera sau khi ngừng thao tác (giây)"), self.v_ondemand, 3, 120).pack()
        stepper(card.row("Kiểm tra người lạ định kỳ (phút, 0 = tắt)"), self.v_periodic, 0, 60, 0.5).pack()
        card = self._card(f, "Thiết bị và nhận diện")
        stepper(card.row("Camera số", "0 là camera đầu tiên. Đổi số nếu máy có nhiều camera."),
                self.v_camera, 0, 9).pack()
        Toggle(card.row("Phát hiện người khi không thấy mặt", "Tránh khóa nhầm khi bạn quay đi hoặc cúi xuống."),
               self.v_person).pack()

    def _build_schedule(self, f):
        c = self.cfg
        self.v_sched = tk.BooleanVar(value=c.schedule_enabled)
        self.v_days = [tk.BooleanVar(value=i in c.schedule_days) for i in range(len(DAY_NAMES))]
        self.v_start = tk.StringVar(value=c.schedule_start)
        self.v_end = tk.StringVar(value=c.schedule_end)
        card = self._card(f)
        Toggle(card.row("Chỉ hoạt động theo lịch", "Ngoài lịch: camera tắt, máy không tự khóa, icon khay màu xám."),
               self.v_sched).pack()
        card = self._card(f, "Ngày trong tuần")
        multi_choice(card.body, DAY_NAMES, self.v_days).pack(anchor="w", pady=px(self.root, 4))
        card = self._card(f, "Khung giờ")
        times = card.row("Từ – đến", "00:00–24:00 là cả ngày. Giờ kết thúc nhỏ hơn giờ bắt đầu là qua đêm, tính cho "
                                     "ngày bắt đầu.")
        entry(times, self.v_start, 7).pack(side="left", ipady=px(self.root, 5))
        label(times, "–", fg=MUTED).pack(side="left", padx=px(self.root, 8))
        entry(times, self.v_end, 7).pack(side="left", ipady=px(self.root, 5))

    def _build_owner(self, f):
        c = self.cfg
        self.v_learn = tk.BooleanVar(value=c.learn_enabled)
        self.v_thumbs = tk.BooleanVar(value=c.learn_thumbnails)
        card = self._card(f, "Hồ sơ chủ máy")
        self.owner_info = label(card.body, "", fg=MUTED)
        self.owner_info.pack(anchor="w")
        bar = tk.Frame(card.body, bg=PANEL)
        bar.pack(anchor="w", pady=(px(self.root, 12), px(self.root, 4)))
        self.enroll_btn = Pill(bar, "Đăng ký lại khuôn mặt", lambda: _spawn_self("--enroll"), kind="primary")
        self.enroll_btn.pack(side="left")
        Pill(bar, "Kiểm tra mẫu", self.review_samples).pack(side="left", padx=px(self.root, 8))
        Pill(bar, "Xóa mẫu tự học", self.clear_learned, kind="danger").pack(side="left")
        card = self._card(f, "Tự học")
        Toggle(card.row("Tự học góc mặt mới", "Nhận ra bạn tốt hơn khi quay đầu, cúi xuống hay đổi ánh sáng."),
               self.v_learn).pack()
        Toggle(card.row("Lưu ảnh mặt thu nhỏ", "Kèm một ảnh nhỏ cho mỗi mẫu tự học để bạn xem lại. Chỉ lưu trên "
                                               "máy này."), self.v_thumbs).pack()
        self._update_owner_info()

    def _build_strangers(self, f):
        c = self.cfg
        self.v_strangers = tk.BooleanVar(value=c.strangers_enabled)
        self.v_retention = tk.IntVar(value=c.strangers_retention_days)
        card = self._card(f)
        Toggle(card.row("Chụp ảnh người lạ", "Khi chỉ có người lạ trước máy, chụp tối đa 3 ảnh mỗi lần và lưu trên "
                                             "máy này."), self.v_strangers).pack()
        stepper(card.row("Giữ ảnh (ngày)"), self.v_retention, 1, 30).pack()
        head = tk.Frame(f, bg=BG)
        head.pack(fill="x", padx=px(self.root, 24), pady=(px(self.root, 6), px(self.root, 8)))
        self.gallery_title = label(head, "", font=FONT_HEADING)
        self.gallery_title.pack(side="left")
        Pill(head, "Mở thư mục", self.open_strangers, height=30).pack(side="right")
        self.gallery = tk.Frame(f, bg=BG)
        self.gallery.pack(fill="x", padx=px(self.root, 18), pady=(0, px(self.root, 16)))
        for col in range(3):
            self.gallery.columnconfigure(col, weight=1, uniform="photo")
        self._gallery_photos: list = []
        self._gallery_job = None

    # ---------- ảnh người lạ ----------
    def _load_gallery(self):
        if self._gallery_job:
            self.root.after_cancel(self._gallery_job)
            self._gallery_job = None
        for w in self.gallery.winfo_children():
            w.destroy()
        self._gallery_photos.clear()
        self._photo_paths = strangers.list_photos(paths.strangers_dir())
        n = len(self._photo_paths)
        self.gallery_title.configure(text=f"{n} ảnh gần đây" if n else "Chưa có ảnh nào")
        self._gallery_limit = 0
        self._more_photos()

    def _more_photos(self):
        self._gallery_limit += PHOTOS_PER_PAGE
        for w in self.gallery.grid_slaves(column=0):
            if isinstance(w, Pill):
                w.destroy()
        self._add_photo()

    def _add_photo(self):
        """Nạp từng ảnh một để cửa sổ không khựng khi có nhiều ảnh."""
        self._gallery_job = None
        i = len(self._gallery_photos)
        if i >= min(self._gallery_limit, len(self._photo_paths)):
            if i < len(self._photo_paths):
                Pill(self.gallery, f"Xem thêm ({len(self._photo_paths) - i})", self._more_photos).grid(
                    row=i // 3 + 1, column=0, columnspan=3, pady=px(self.root, 12))
            return
        path = self._photo_paths[i]
        size = (px(self.root, 188), px(self.root, 141))
        try:
            with Image.open(path) as img:
                img.draft("RGB", size)
                photo = ImageTk.PhotoImage(ImageOps.fit(img.convert("RGB"), size), master=self.root)
            when = datetime.fromtimestamp(path.stat().st_mtime).strftime("%d/%m/%Y  %H:%M")
        except OSError:   # ảnh hỏng hoặc vừa bị dọn
            photo, when = ImageTk.PhotoImage(Image.new("RGB", size, ELEVATED), master=self.root), "Không đọc được ảnh"
        self._gallery_photos.append(photo)
        cell = tk.Frame(self.gallery, bg=PANEL, cursor="hand2")
        cell.grid(row=i // 3, column=i % 3, padx=px(self.root, 6), pady=px(self.root, 6))
        pic = tk.Label(cell, image=photo, bd=0, bg=PANEL)
        pic.pack(padx=px(self.root, 6), pady=(px(self.root, 6), px(self.root, 4)))
        text = label(cell, when, font=FONT_SMALL, fg=MUTED)
        text.pack(anchor="w", padx=px(self.root, 8), pady=(0, px(self.root, 6)))

        def paint(color):
            for w in (cell, pic, text):
                w.configure(bg=color)
        cell.bind("<Enter>", lambda e: paint(HOVER))
        cell.bind("<Leave>", lambda e: paint(PANEL))
        for w in (cell, pic, text):
            w.bind("<ButtonRelease-1>", lambda e: self._open(path))
        self._gallery_job = self.root.after(1, self._add_photo)

    def _open(self, path):
        try:
            os.startfile(str(path))
        except OSError as e:
            self._say(f"Không mở được: {e}", DANGER)

    # ---------- hành động ----------
    def _load_library(self):
        return owner_mod.OwnerLibrary.load(paths.owner_path())

    def _update_owner_info(self):
        lib = self._load_library()
        self.enroll_btn.configure(text="Đăng ký khuôn mặt" if lib is None else "Đăng ký lại khuôn mặt")
        if lib is None:
            self.owner_info.configure(text="Chưa đăng ký khuôn mặt.", fg=WARNING)
        else:
            self.owner_info.configure(text=f"{len(lib.enrolled)} mẫu đăng ký + {len(lib.learned)} mẫu tự học "
                                           f"(tối đa {owner_mod.LEARN_MAX}).", fg=MUTED)

    def clear_learned(self):
        lib = self._load_library()
        if lib is None or not len(lib.learned):
            self._say("Không có mẫu tự học.")
            return
        if not confirm(self.root, "Xóa mẫu tự học?", f"{len(lib.learned)} mẫu tự học sẽ bị xóa. Mẫu đăng ký gốc vẫn "
                                                     "được giữ.", "Xóa"):
            return
        lib.clear_learned()
        lib.save()
        owner_mod.delete_thumbnails(paths.learned_dir())
        self._update_owner_info()
        self._say("Đã xóa mẫu tự học.", ACCENT)

    def review_samples(self):
        lib = self._load_library()
        if lib is None:
            self._say("Chưa đăng ký khuôn mặt.", WARNING)
            return
        ReviewDialog(self.root, self.cfg, on_change=self._update_owner_info)

    def open_strangers(self):
        d = paths.strangers_dir()
        d.mkdir(parents=True, exist_ok=True)
        self._open(d)

    def save(self):
        try:
            start, end = self.v_start.get().strip(), self.v_end.get().strip()
            if config_mod.parse_time(start) is None or config_mod.parse_time(end) is None:
                raise ValueError("Giờ phải có dạng HH:MM (00:00–24:00).")
            c = config_mod.load(paths.config_path())  # giữ các khóa không có trên giao diện
            c.camera_index = int(self.v_camera.get())
            c.camera_mode = self.v_mode.get()
            c.lock_seconds = int(self.v_lock.get())
            c.on_demand_idle_seconds = int(self.v_ondemand.get())
            c.periodic_check_minutes = float(self.v_periodic.get())
            c.idle_lock_minutes = int(self.v_idle_lock.get())
            c.use_person = bool(self.v_person.get())
            c.schedule_enabled = bool(self.v_sched.get())
            c.schedule_days = [i for i, v in enumerate(self.v_days) if v.get()]
            c.schedule_start, c.schedule_end = start, end
            c.learn_enabled = bool(self.v_learn.get())
            c.learn_thumbnails = bool(self.v_thumbs.get())
            c.strangers_enabled = bool(self.v_strangers.get())
            c.strangers_retention_days = int(self.v_retention.get())
        except (tk.TclError, ValueError) as e:
            self._say(f"Chưa lưu. Giá trị không hợp lệ: {e}", DANGER)
            return
        if c.schedule_enabled and not c.schedule_days:
            self._say("Chưa lưu. Chọn ít nhất một ngày cho lịch hoạt động.", DANGER)
            return
        try:
            config_mod.save(c, paths.config_path())
        except OSError as e:
            self._say(f"Chưa lưu. Không ghi được cấu hình: {e}", DANGER)
            return
        self.cfg = c.normalized()
        if not c.learn_thumbnails:
            owner_mod.delete_thumbnails(paths.learned_dir())
        if not self._apply_autostart():
            self._say("Đã lưu cài đặt, nhưng Windows không cho đổi mục \"Chạy cùng Windows\".", WARNING)
            return
        self._say("Đã lưu cài đặt.", ACCENT)

    def _apply_autostart(self) -> bool:
        """False nếu không đổi được; công tắc trở về trạng thái thật."""
        wanted = bool(self.v_autostart.get())
        if wanted == winapi.autostart_enabled():
            return True
        try:
            winapi.set_autostart(wanted)
            ok = winapi.autostart_enabled() == wanted   # set_autostart(False) không báo lỗi khi xóa thất bại
        except OSError:
            ok = False
        if not ok:
            self.v_autostart.set(winapi.autostart_enabled())
        return ok


def score_color(score: float) -> str:
    if score >= 0.45:
        return ACCENT
    if score >= owner_mod.ANCHOR_MIN + 0.05:
        return WARNING
    return DANGER


class ReviewDialog:
    """Xem từng mẫu tự học kèm % giống bộ gốc; tích để xóa; quét lại & tự lọc."""

    THUMB = 56

    def __init__(self, parent, cfg, on_change=None):
        self.cfg = cfg
        self.on_change = on_change
        self.top = top = tk.Toplevel(parent)
        setup_window(top, "AutoLock - Kiểm tra mẫu tự học")
        top.geometry(f"{px(top, 560)}x{px(top, 580)}")
        top.transient(parent)
        label(top, "Mẫu tự học", font=FONT_TITLE).pack(anchor="w", padx=px(top, 20), pady=(px(top, 14), 0))
        self.summary = label(top, "", fg=MUTED, wraplength=px(top, 510))
        self.summary.pack(anchor="w", padx=px(top, 20), pady=(0, px(top, 8)))
        bar = tk.Frame(top, bg=BG)
        bar.pack(side="bottom", fill="x", padx=px(top, 20), pady=px(top, 14))
        Pill(bar, "Quét lại & tự lọc", self.rescan, kind="primary").pack(side="left")
        Pill(bar, "Xóa mẫu đã chọn", self.delete_selected, kind="danger").pack(side="left", padx=px(top, 8))
        Pill(bar, "Đóng", top.destroy).pack(side="right")
        scroll = ScrollFrame(top)
        scroll.pack(fill="both", expand=True, padx=(px(top, 20), px(top, 6)))
        self.inner = scroll.inner
        self.inner.columnconfigure(1, weight=1)
        self._photos = []
        self.populate()

    def populate(self):
        for w in self.inner.winfo_children():
            w.destroy()
        self._photos.clear()
        self.lib = owner_mod.OwnerLibrary.load(paths.owner_path())
        self.checks: dict[str, tk.BooleanVar] = {}
        if self.lib is None:
            self.summary.configure(text="Chưa đăng ký khuôn mặt.")
            return
        scores = self.lib.learned_base_scores()
        self.summary.configure(text=f"{len(self.lib.learned)} mẫu tự học. % = độ giống với bộ đăng ký gốc "
                                    f"(xanh ≥ 45%, vàng ≥ {int((owner_mod.ANCHOR_MIN + 0.05) * 100)}%, đỏ thấp hơn).")
        order = np.argsort(scores)  # mẫu đáng ngờ nhất lên đầu
        for row, i in enumerate(order):
            sid = self.lib.learned_ids[i]
            score = float(scores[i])
            thumb = owner_mod.thumbnail_path(paths.learned_dir(), sid)
            img = vision.imread(thumb) if thumb.exists() else None
            if img is not None:
                import cv2
                rgb = cv2.cvtColor(cv2.resize(img, (self.THUMB, self.THUMB)), cv2.COLOR_BGR2RGB)
                photo = ImageTk.PhotoImage(Image.fromarray(rgb))
                self._photos.append(photo)
                pic = tk.Label(self.inner, image=photo, bd=0)
            else:
                pic = label(self.inner, "không ảnh", font=FONT_SMALL, fg=MUTED)
            pic.grid(row=row, column=0, padx=(0, px(self.top, 12)), pady=px(self.top, 5))
            when = datetime.fromtimestamp(float(self.lib.learned_ts[i])).strftime("%d/%m %H:%M")
            label(self.inner, f"Mẫu {when}").grid(row=row, column=1, sticky="w")
            label(self.inner, f"{score * 100:.0f}%", font=FONT_BOLD, fg=score_color(score)).grid(
                row=row, column=2, padx=px(self.top, 14))
            v = tk.BooleanVar(value=False)
            self.checks[sid] = v
            chip = Chip(self.inner, "Xóa", v.get, lambda v=v: v.set(not v.get()))
            v.trace_add("write", lambda *a, c=chip: c.refresh())
            chip.grid(row=row, column=3, padx=(0, px(self.top, 10)), pady=px(self.top, 3))

    def _remove(self, ids) -> int:
        lib = owner_mod.OwnerLibrary.load(paths.owner_path())
        if lib is None:
            return 0
        n = lib.remove_learned(ids)
        if n:
            lib.save()
            owner_mod.delete_thumbnails(paths.learned_dir(), ids)
        return n

    def delete_selected(self):
        ids = [sid for sid, v in self.checks.items() if v.get()]
        if not ids:
            return
        n = self._remove(ids)
        self.populate()
        if self.on_change:
            self.on_change()
        info(self.top, f"Đã xóa {n} mẫu")

    def rescan(self):
        if self.lib is None:
            return
        RescanDialog(self.top, self.cfg, self.lib, on_done=self._after_rescan)

    def _after_rescan(self, fresh: list):
        if len(fresh) < 3:
            info(self.top, "Không nhận ra bạn đủ rõ", "Ngồi trước camera, đủ sáng rồi thử lại.")
            return
        lib = owner_mod.OwnerLibrary.load(paths.owner_path())
        if lib is None or not len(lib.learned):
            info(self.top, "Không có mẫu tự học để lọc")
            return
        bad = filter_learned(lib, np.array(fresh))
        n = self._remove(bad) if bad else 0
        self.populate()
        if self.on_change:
            self.on_change()
        info(self.top, f"Đã loại {n} mẫu không còn khớp bạn")


def filter_learned(lib: owner_mod.OwnerLibrary, fresh: np.ndarray, min_sim: float = owner_mod.ANCHOR_MIN) -> list[str]:
    """Id các mẫu tự học không còn khớp khuôn mặt vừa quét."""
    if not len(lib.learned) or not len(fresh):
        return []
    best = np.max(lib.learned @ fresh.T, axis=1)
    return [sid for sid, s in zip(lib.learned_ids, best) if s < min_sim]


class RescanDialog:
    def __init__(self, parent, cfg, lib, on_done):
        self.cfg, self.lib, self.on_done = cfg, lib, on_done
        self.top = tk.Toplevel(parent)
        setup_window(self.top, "AutoLock - Quét lại")
        self.top.resizable(False, False)
        self.top.transient(parent)
        self.top.grab_set()
        self.label = label(self.top, "Đang mở camera... Ngồi trước camera như bình thường.", font=FONT_BOLD)
        self.label.pack(padx=px(self.top, 16), pady=px(self.top, 12))
        self.preview_w = preview_width(self.top, 400)
        self.video = video_label(self.top, self.preview_w)
        self.video.pack(padx=px(self.top, 16), pady=(0, px(self.top, 16)))
        self.engine = vision.FaceEngine()
        camlock.acquire()
        self.feed = CameraFeed(cfg.camera_index)
        self.top.after(800, self.feed.start)
        self.fresh: list = []
        self.started_at: float | None = None
        self.top.protocol("WM_DELETE_WINDOW", self.finish)
        self._photo = None
        self.top.after(100, self.loop)

    def loop(self):
        if self.feed.error:
            self.label.configure(text=self.feed.error)
            self.top.after(2000, self.finish)
            return
        frame = self.feed.latest()
        if frame is not None:
            if self.started_at is None:
                self.started_at = time.time()
            img = vision.enhance(frame)
            faces = self.engine.detect(img)
            if len(faces) == 1:
                feat = self.engine.describe(img, faces[0])
                # So với bộ gốc (không dùng mẫu tự học, vì chính chúng đang được kiểm tra).
                if self.lib.base_similarity(feat) >= self.cfg.owner_threshold:
                    self.fresh.append(feat)
            left = RESCAN_SECONDS - (time.time() - self.started_at)
            self.label.configure(text=f"Đang quét... {max(0, left):.0f}s · {len(self.fresh)} mẫu nhận ra bạn")
            self._photo = to_photo(img, max_width=self.preview_w)
            self.video.configure(image=self._photo)
            if left <= 0:
                self.finish()
                return
        self.top.after(150, self.loop)

    def finish(self):
        if getattr(self, "_finished", False):
            return
        self._finished = True
        self.feed.stop()
        camlock.release()
        fresh = list(self.fresh)
        self.top.destroy()
        self.on_done(fresh)


def run() -> int:
    enable_dpi_awareness()
    set_app_id()
    vision.configure_cv()
    root = tk.Tk()
    SettingsWindow(root)
    root.mainloop()
    return 0
