"""Tạo file .ico cho AutoLock.exe từ icon khay (màu xanh lá)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tray import make_icon  # noqa: E402


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("build") / "autolock.ico"
    out.parent.mkdir(parents=True, exist_ok=True)
    sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
    images = [make_icon("present", s) for s in sizes]   # vẽ riêng từng cỡ
    images[-1].save(out, sizes=[(s, s) for s in sizes], append_images=images[:-1])
    print(out)


if __name__ == "__main__":
    main()
