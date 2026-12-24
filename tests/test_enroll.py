from types import SimpleNamespace

import numpy as np
import pytest

import enroll
import owner
import paths
import vision
from conftest import near, unit


def face(width=120.0, score=0.95):
    lm = np.array([[40, 40], [80, 40], [60, 60], [45, 80], [75, 80]], np.float32)
    return vision.Face(box=(10.0, 10.0, width, width), landmarks=lm, score=score, row=np.zeros(15))


class Widget:
    def __init__(self):
        self.text = ""

    def configure(self, **kw):
        self.text = kw.get("text", self.text)


@pytest.fixture
def window(monkeypatch):
    """EnrollWindow không có Tk/camera, đồng hồ giả."""
    clock = SimpleNamespace(now=1000.0)
    monkeypatch.setattr(enroll.time, "time", lambda: clock.now)
    monkeypatch.setattr(enroll.camlock, "release", lambda: None)
    w = object.__new__(enroll.EnrollWindow)
    w.clock = clock
    w.instruction, w.progress, w.start_btn = Widget(), Widget(), Widget()
    w.root = SimpleNamespace(after=lambda *a: None)
    w.feed = SimpleNamespace(stop=lambda: None)
    w.camera_paused, w.done, w.samples = False, False, []
    w.last_sample = w.idle_since = 0.0
    w.start_scan()
    return w


def scan(w, features):
    """Chạy hết 6 bước; bước không đúng tư thế thì tự qua sau STEP_TIMEOUT."""
    it = iter(features)
    w.engine = SimpleNamespace(describe=lambda img, f: next(it))
    for _ in range(1000):
        if not w.scanning:
            return
        w.clock.now += 0.3
        w.process(None, face())
    raise AssertionError("quét không kết thúc")


def test_pick_face():
    big, small = face(120), face(60)
    assert enroll.pick_face([]) == (None, False)
    assert enroll.pick_face([big]) == (big, False)
    assert enroll.pick_face([small, big]) == (big, True)
    assert enroll.pick_face([big, face(60, score=0.62)]) == (big, False)


def test_outliers(owner_vectors, rng):
    _, own = owner_vectors
    other = unit(rng.normal(size=128))
    others = np.stack([near(other, rng, 0.03) for _ in range(12)])
    assert owner.enroll_outliers(own) == []
    assert owner.enroll_outliers(np.vstack([own[:20], others[:4]])) == [20, 21, 22, 23]
    assert len(owner.enroll_outliers(np.vstack([own[:12], others]))) == 24
    assert owner.enroll_outliers(own[:1]) == []


def test_crowded_frame_takes_no_sample_and_holds_timer(window):
    window.engine = SimpleNamespace(describe=lambda *a: pytest.fail("không được lấy mẫu"))
    for _ in range(50):
        window.clock.now += 1.0
        window.process(None, face(), crowded=True)
    assert window.samples == [] and window.step_started == window.clock.now
    assert "một người" in window.instruction.text


def test_consistent_scan_is_saved(window, owner_vectors):
    _, own = owner_vectors
    scan(window, own)
    assert window.done
    assert owner.OwnerLibrary.load(paths.owner_path()).enrolled.shape == (24, 128)


def test_mixed_scan_rejected_keeps_old_profile_and_can_retry(window, owner_vectors, rng):
    _, own = owner_vectors
    owner.OwnerLibrary(own).save(paths.owner_path())
    before = paths.owner_path().read_bytes()
    other = unit(rng.normal(size=128))
    scan(window, np.vstack([own[:20], [near(other, rng, 0.03) for _ in range(4)]]))
    assert not window.done and "4/24" in window.scan_error
    assert window.start_btn.text == "Quét lại"
    assert window.idle_since == window.clock.now
    assert paths.owner_path().read_bytes() == before

    window.start_scan()
    assert window.scan_error == "" and window.samples == []
    scan(window, own)
    assert window.done


def test_camera_error_can_be_retried_with_new_camera(window, monkeypatch):
    released, opened = [], []
    monkeypatch.setattr(enroll.camlock, "release", lambda: released.append(1))
    monkeypatch.setattr(enroll.camlock, "acquire", lambda: None)

    class Feed:
        error = None

        def __init__(self, index):
            opened.append(index)

        def start(self):
            pass

        def latest(self):
            return None

    monkeypatch.setattr(enroll, "CameraFeed", Feed)
    window.step_bars, window.step_index = [], 3
    window.feed = SimpleNamespace(error="Camera bị ngắt.", stop=lambda: None)
    window.loop()
    assert released and not window.scanning and window.step_index == 0
    assert window.instruction.text == "Camera bị ngắt." and window.start_btn.text == "Thử lại"

    enroll.config_mod.save(enroll.config_mod.Config(camera_index=2), paths.config_path())
    window.retry_camera()
    assert opened == [2] and window.start_btn.text == "Bắt đầu quét"
    window.loop()
    assert not window.scanning
