import tkinter as tk

import pytest

import config
import enroll
import paths
import settings_ui
import strangers
import ui_kit
import winapi


@pytest.fixture
def root(monkeypatch):
    monkeypatch.setattr(winapi, "autostart_enabled", lambda: False)
    monkeypatch.setattr(winapi, "set_autostart", lambda on: pytest.fail("không được đổi tự khởi động"))
    try:
        r = tk.Tk()
    except tk.TclError:
        pytest.skip("không có màn hình")
    r.withdraw()
    yield r
    r.destroy()


def test_settings_save_roundtrip_and_validation(root):
    w = settings_ui.SettingsWindow(root)
    w.v_lock.set(20)
    w.v_mode.set("continuous")
    w.v_start.set("8:00")
    w.save()
    c = config.load(paths.config_path())
    assert (c.lock_seconds, c.camera_mode, c.schedule_start) == (20, "continuous", "08:00")

    w.v_lock.set(30)
    w.v_start.set("25:00")
    w.save()
    assert "Chưa lưu" in w.status["text"]
    w.v_start.set("08:00")
    w.v_sched.set(True)
    for v in w.v_days:
        v.set(False)
    w.save()
    assert "ít nhất một ngày" in w.status["text"]
    assert config.load(paths.config_path()).lock_seconds == 20


def test_save_failures_are_reported(root, monkeypatch):
    w = settings_ui.SettingsWindow(root)

    def denied(*a):
        raise PermissionError("bị từ chối")

    with monkeypatch.context() as m:
        m.setattr(config, "save", denied)
        w.save()
    assert "Chưa lưu" in w.status["text"]
    for set_autostart in (denied, lambda on: None):   # báo lỗi, hoặc im lặng mà không đổi
        monkeypatch.setattr(winapi, "set_autostart", set_autostart)
        w.v_autostart.set(True)
        w.save()
        assert "không cho đổi" in w.status["text"] and not w.v_autostart.get()
    w.save()
    assert w.status["text"] == "Đã lưu cài đặt."


def test_all_pages_open_with_broken_photo(root):
    d = paths.strangers_dir()
    d.mkdir(parents=True)
    (d / "hong.jpg").write_bytes(b"not a jpeg")
    w = settings_ui.SettingsWindow(root)
    for key, _, _ in settings_ui.PAGES:
        w.show_page(key)
        root.update()
    assert len(w._gallery_photos) == 1


def test_controls(root):
    ui_kit.setup_window(root, "test")
    v = tk.IntVar(root, 9)
    f = ui_kit.stepper(root, v, 0, 10, 2)
    minus, plus = [c for c in f.winfo_children() if isinstance(c, ui_kit.Pill)]
    plus.invoke()
    assert v.get() == 10
    minus.invoke()
    assert v.get() == 8
    b = tk.BooleanVar(root, False)
    ui_kit.Toggle(root, b).invoke()
    assert b.get()
    hits = []
    p = ui_kit.Pill(root, "x", lambda: hits.append(1))
    p.configure(state="disabled")
    p.invoke()
    p.configure(state="normal")
    p.invoke()
    assert hits == [1]


def test_guide_keeps_frame_untouched():
    import numpy as np
    img = np.full((480, 640, 3), 100, np.uint8)
    shown = enroll.draw_guide(img, "#ffffff")
    assert (img == 100).all() and (shown[240, 320] == 100).all() and (shown[5, 5] == 45).all()


def test_count_photos(tmp_path):
    assert strangers.count_photos(tmp_path / "khong-co") == 0
    for n in ("a.jpg", "b.JPG", "c.txt"):
        (tmp_path / n).write_bytes(b"")
    assert strangers.count_photos(tmp_path) == 2
