"""Cửa sổ đăng ký khuôn mặt chủ máy: 6 bước x 4 mẫu = 24 vector đặc trưng. Không lưu ảnh."""
from __future__ import annotations

import time
import tkinter as tk
from dataclasses import dataclass

import cv2
import numpy as np

import camlock
import config as config_mod
import owner as owner_mod
import paths
import vision
from theme import ACCENT, BG, DANGER, ELEVATED, MUTED, TEXT, WARNING, bgr
from ui_common import CameraFeed, preview_width, to_photo, video_label
from ui_kit import (FONT_TITLE, Pill, center, enable_dpi_awareness, info, label, px, set_app_id, setup_window)

SAMPLES_PER_STEP = owner_mod.ENROLL_SAMPLES // 6
SAMPLE_INTERVAL = 0.25
STEP_TIMEOUT = 5.0
YAW_TURN = 0.12
PITCH_TURN = 0.08
FRAME_INTERVAL_MS = 100         # xem trước ~10 khung hình/giây
PREVIEW_DETECT_INTERVAL = 0.3   # chưa quét: dò mặt mỗi 0.3s
OTHER_FACE_MIN_SCORE = 0.7      # khuôn mặt thứ hai từ điểm này trở lên = có người khác trong hình
CAPTURE_FLASH = 0.35            # khung chuyển xanh bấy lâu sau mỗi mẫu ghi được
IDLE_CAMERA_OFF = 120.0         # mở cửa sổ mà không quét quá 2 phút thì tắt camera


@dataclass
class Step:
    title: str
    kind: str   # base, left, right, up, down, front


STEPS = [
    Step("Nhìn thẳng vào camera", "base"),
    Step("Quay đầu sang trái", "left"),
    Step("Quay đầu sang phải", "right"),
    Step("Ngẩng đầu lên", "up"),
    Step("Cúi đầu xuống", "down"),
    Step("Nhìn thẳng vào camera", "front"),
]


def pick_face(faces) -> tuple[vision.Face | None, bool]:
    """(khuôn mặt lớn nhất, có người khác trong hình hay không). Bỏ qua phát hiện phụ điểm thấp (thường là nhầm)."""
    if not faces:
        return None, False
    face = max(faces, key=lambda f: f.width)
    return face, any(f is not face and f.score >= OTHER_FACE_MIN_SCORE for f in faces)


def draw_guide(img: np.ndarray, color: str) -> np.ndarray:
    """Làm tối phần ngoài khung bầu dục hướng dẫn và viền khung bằng `color`."""
    h, w = img.shape[:2]
    oval = ((w // 2, h // 2), (int(h * 0.31), int(h * 0.41)), 0, 0, 360)
    mask = np.zeros((h, w), np.uint8)
    cv2.ellipse(mask, *oval, 255, -1)
    shown = cv2.convertScaleAbs(img, alpha=0.45)
    cv2.copyTo(img, mask, shown)
    cv2.ellipse(shown, *oval, bgr(color), 3, cv2.LINE_AA)
    return shown


class PoseChecker:
    """Kiểm tra tư thế so với tư thế gốc ghi ở bước đầu.

    Trái/phải không phụ thuộc camera có lật ảnh hay không: bước "phải" chỉ cần quay ngược hướng bước "trái".
    """

    def __init__(self):
        self.base: tuple[float, float] | None = None
        self.left_sign: float | None = None
        self._base_samples: list[tuple[float, float]] = []

    def add_base(self, pose) -> None:
        self._base_samples.append(pose)
        arr = np.array(self._base_samples)
        self.base = (float(arr[:, 0].mean()), float(arr[:, 1].mean()))

    def matches(self, kind: str, pose) -> bool:
        if kind == "base":
            return abs(pose[0]) < 0.35
        if self.base is None:
            return True
        dy, dp = pose[0] - self.base[0], pose[1] - self.base[1]
        if kind == "left":
            return abs(dy) >= YAW_TURN
        if kind == "right":
            if abs(dy) < YAW_TURN:
                return False
            return self.left_sign is None or np.sign(dy) != self.left_sign
        if kind == "up":
            return dp <= -PITCH_TURN
        if kind == "down":
            return dp >= PITCH_TURN
        if kind == "front":
            return abs(dy) < YAW_TURN * 0.6 and abs(dp) < PITCH_TURN * 0.75
        return True

    def note(self, kind: str, pose) -> None:
        if kind == "base":
            self.add_base(pose)
        elif kind == "left" and self.base is not None and self.left_sign is None:
            self.left_sign = float(np.sign(pose[0] - self.base[0])) or None


class EnrollWindow:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.cfg = config_mod.load(paths.config_path())
        setup_window(root, "AutoLock - Đăng ký khuôn mặt")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        pad = px(root, 28)

        label(root, "Đăng ký khuôn mặt", font=FONT_TITLE).pack(anchor="w", padx=pad, pady=(px(root, 18), 0))
        self.preview_w = preview_width(root)
        label(root, "Ngồi một mình ở vị trí làm việc quen thuộc, đủ sáng, rồi làm theo 6 bước. AutoLock chỉ lưu đặc "
                    "trưng số của khuôn mặt, không lưu ảnh của bạn.", fg=MUTED, wraplength=self.preview_w
              ).pack(anchor="w", padx=pad, pady=(px(root, 2), px(root, 10)))
        self.video = video_label(root, self.preview_w)
        self.video.pack(padx=pad)
        steps = tk.Frame(root, bg=BG)
        steps.pack(fill="x", padx=pad, pady=(px(root, 12), 0))
        self.step_bars = []
        for i in range(len(STEPS)):
            bar = tk.Frame(steps, bg=ELEVATED, height=px(root, 4))
            bar.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else px(root, 6), 0))
            steps.columnconfigure(i, weight=1, uniform="step")
            self.step_bars.append(bar)
        self.instruction = label(root, "Đang mở camera...", font=("Segoe UI", 15, "bold"),
                                 wraplength=self.preview_w)
        self.instruction.pack(anchor="w", padx=pad, pady=(px(root, 10), 0))
        self.progress = label(root, "", fg=MUTED, wraplength=self.preview_w)
        self.progress.pack(anchor="w", padx=pad)
        buttons = tk.Frame(root, bg=BG)
        buttons.pack(anchor="e", padx=pad, pady=(px(root, 6), px(root, 20)))
        Pill(buttons, "Để sau", self.close).pack(side="left", padx=(0, px(root, 10)))
        self.start_btn = Pill(buttons, "Bắt đầu quét", self.start_scan, kind="primary", min_width=150)
        self.start_btn.configure(state="disabled")
        self.start_btn.pack(side="left")
        center(root)

        self.engine = vision.FaceEngine()
        camlock.acquire()
        self.feed = CameraFeed(self.cfg.camera_index)
        # Chờ tiến trình chính nhả camera.
        self.root.after(800, self.feed.start)
        self.scanning = False
        self.done = False
        self.step_index = 0
        self.step_started = 0.0
        self.last_sample = 0.0
        self.samples: list[np.ndarray] = []
        self.step_samples = 0
        self.pose = PoseChecker()
        self._photo = None
        self._faces: list = []
        self._last_detect = 0.0
        self.idle_since = time.time()
        self.camera_paused = False
        self.scan_error = ""   # lý do lần quét trước bị từ chối
        self._after = self.root.after(50, self.loop)

    def _reopen_camera(self) -> None:
        camlock.acquire()
        self.feed = CameraFeed(self.cfg.camera_index)
        self.root.after(800, self.feed.start)   # chờ tiến trình chính nhả camera
        self.camera_paused = False
        self._after = self.root.after(FRAME_INTERVAL_MS, self.loop)

    def _camera_failed(self) -> None:
        """Dừng quét, trả camera cho tiến trình chính và cho thử lại ngay trong cửa sổ này."""
        self.instruction.configure(text=self.feed.error, fg=DANGER)
        self.progress.configure(text="")
        self.feed.stop()
        camlock.release()
        self.scanning = False
        self.step_index = 0
        self._draw_steps()
        self.start_btn.configure(state="normal", text="Thử lại", command=self.retry_camera)

    def retry_camera(self) -> None:
        self.cfg = config_mod.load(paths.config_path())   # có thể vừa đổi "Camera số" trong Cài đặt
        self.scan_error = ""
        self.idle_since = time.time()
        self.instruction.configure(text="Đang mở camera...", fg=TEXT)
        self.start_btn.configure(state="disabled", text="Bắt đầu quét", command=self.start_scan)
        self._reopen_camera()

    def start_scan(self) -> None:
        if self.camera_paused:
            self._reopen_camera()
        self.scanning = True
        self.scan_error = ""
        self.samples.clear()
        self.step_index = 0
        self.step_samples = 0
        self.pose = PoseChecker()
        self.step_started = time.time()
        self.start_btn.configure(state="disabled", text="Đang quét...")

    def loop(self) -> None:
        if self.done:
            return
        if self.feed.error:
            self._camera_failed()
            return
        now = time.time()
        if self.camera_paused:
            return
        if not self.scanning and now - self.idle_since > IDLE_CAMERA_OFF:
            # Cửa sổ bị bỏ mặc: tắt camera cho đỡ tốn CPU/pin, bấm "Bắt đầu quét" để bật lại.
            self.feed.stop()
            camlock.release()
            self.camera_paused = True
            self.instruction.configure(text=f"Camera đã tạm tắt. Bấm \"{self.start_btn['text']}\" để tiếp tục.", fg=TEXT)
            self.start_btn.configure(state="normal")
            return
        frame = self.feed.latest()
        if frame is not None:
            img = vision.enhance(frame)
            # Chưa quét thì chỉ cần khung mặt để xem trước: dò thưa hơn (YuNet ~18 ms/lần).
            if self.scanning or now - self._last_detect >= PREVIEW_DETECT_INTERVAL:
                self._faces = self.engine.detect(img)
                self._last_detect = now
            faces = self._faces
            face, crowded = pick_face(faces)
            if not self.scanning:
                self.start_btn.configure(state="normal")
                if self.scan_error:
                    self.instruction.configure(text="Chưa đạt, hãy quét lại", fg=DANGER)
                    self.progress.configure(text=self.scan_error)
                else:
                    self.instruction.configure(
                        text="Sẵn sàng. Bấm \"Bắt đầu quét\"." if face else "Chưa thấy khuôn mặt...", fg=TEXT)
            else:
                self.process(img, face, crowded)
            flash = self.scanning and now - self.last_sample < CAPTURE_FLASH
            shown = draw_guide(img, WARNING if crowded else ACCENT if flash or self.done else TEXT)
            if crowded:
                for f in faces:
                    x, y, w, h = [int(v) for v in f.box]
                    cv2.rectangle(shown, (x, y), (x + w, y + h), bgr(WARNING), 2)
            self._draw_steps()
            self._photo = to_photo(shown, max_width=self.preview_w)
            self.video.configure(image=self._photo)
        self._after = self.root.after(FRAME_INTERVAL_MS, self.loop)

    def _draw_steps(self) -> None:
        for i, bar in enumerate(self.step_bars):
            bar.configure(bg=ACCENT if i < self.step_index else TEXT if self.scanning and i == self.step_index
                          else ELEVATED)

    def process(self, img, face, crowded: bool = False) -> None:
        now = time.time()
        step = STEPS[self.step_index]
        if crowded:
            # Không lấy mẫu và không tính giờ tự qua bước: mặt lớn nhất chưa chắc là chủ máy.
            self.step_started = now
            self.instruction.configure(text="Chỉ để một người trong khung hình", fg=DANGER)
            self.progress.configure(text=f"Tạm dừng ở bước {self.step_index + 1}/6 · tổng "
                                         f"{len(self.samples)}/{owner_mod.ENROLL_SAMPLES}")
            return
        elapsed = now - self.step_started
        remaining = max(0.0, STEP_TIMEOUT - elapsed)
        self.instruction.configure(text=f"Bước {self.step_index + 1}/6: {step.title}", fg=TEXT)
        self.progress.configure(
            text=f"Mẫu {self.step_samples}/{SAMPLES_PER_STEP} · tổng {len(self.samples)}/{owner_mod.ENROLL_SAMPLES}"
                 + ("" if face is not None else " · không thấy khuôn mặt")
                 + (f" · tự qua sau {remaining:.0f}s" if step.kind != "base" else ""))
        if face is None or now - self.last_sample < SAMPLE_INTERVAL:
            return
        pose = vision.head_pose(face.landmarks)
        timed_out = elapsed >= STEP_TIMEOUT and step.kind != "base"
        if not (self.pose.matches(step.kind, pose) or timed_out):
            return
        feat = self.engine.describe(img, face)
        self.pose.note(step.kind, pose)
        self.samples.append(feat)
        self.step_samples += 1
        self.last_sample = now
        if self.step_samples >= SAMPLES_PER_STEP:
            self.step_index += 1
            self.step_samples = 0
            self.step_started = now
            if self.step_index >= len(STEPS):
                self.finish()

    def finish(self) -> None:
        self.scanning = False
        outliers = owner_mod.enroll_outliers(self.samples)
        if outliers:
            # Không lưu gì: hồ sơ cũ (nếu có) giữ nguyên, người dùng quét lại từ đầu.
            self.step_index = 0
            self.scan_error = (f"{len(outliers)}/{len(self.samples)} ảnh quét không khớp nhau. Có thể có người khác "
                               "lọt vào khung hình hoặc thiếu sáng.")
            self.idle_since = time.time()
            self.start_btn.configure(state="normal", text="Quét lại")
            return
        self.done = True
        lib = owner_mod.OwnerLibrary(np.array(self.samples))
        try:
            lib.save(paths.owner_path())  # đăng ký lại = xóa mẫu tự học
            owner_mod.delete_thumbnails(paths.learned_dir())
        except OSError as e:
            info(self.root, "Không lưu được", str(e))
            self.close()
            return
        self.instruction.configure(text="Hoàn tất! AutoLock đã nhận diện được bạn.", fg=ACCENT)
        self.progress.configure(text=f"Đã lưu {len(self.samples)} vector đặc trưng.")
        self.start_btn.configure(text="Xong")
        self.feed.stop()
        camlock.release()
        self.root.after(1800, self.close)

    def close(self) -> None:
        self.done = True
        try:
            self.root.after_cancel(self._after)
        except (tk.TclError, AttributeError):
            pass
        try:
            self.feed.stop()
        finally:
            camlock.release()
            self.root.destroy()


def run() -> int:
    enable_dpi_awareness()
    set_app_id()
    vision.configure_cv()
    root = tk.Tk()
    EnrollWindow(root)
    root.mainloop()
    return 0
