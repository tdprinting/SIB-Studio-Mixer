"""Build assets/sib.icns (the Mac app icon) from the logo master, using only Qt (no Pillow, no Mac needed).

Same art as the Windows icon (make_brand.py), laid out on Apple's icon grid: the rounded tile fills about
80% of the canvas with a transparent margin, the way every macOS Big Sur+ app icon sits in the Dock.
Tiny sizes (16/32 px) use the mark only, like the Windows .ico.

An .icns file is a header ('icns' + total length) followed by entries: a 4-letter size code, the entry
length, and a PNG. macOS 10.7+ accepts PNG data for every code below.

    .venv/Scripts/python.exe assets/make_icns.py
"""
import os
import struct
import sys

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_brand as MB  # noqa: E402

HERE = MB.HERE
# code -> pixel size (the @2x codes share the next size up)
CODES = [("icp4", 16), ("icp5", 32), ("ic11", 32), ("ic12", 64), ("ic07", 128), ("ic13", 256),
         ("ic08", 256), ("ic14", 512), ("ic09", 512), ("ic10", 1024)]
TILE = 824 / 1024          # Apple's grid: 824 px tile on a 1024 px canvas
RADIUS = 185 / 824         # corner radius of that tile


def mac_icon(full_sq: QImage, tight: QImage, size: int) -> QImage:
    if size <= 32:          # Finder list view: the mark only, filling a slightly rounded tile
        return MB.rounded_icon(tight, size, radius_frac=0.18, inset_frac=0.0)
    tile = round(size * TILE)
    t = MB.rounded_icon(full_sq, tile, radius_frac=RADIUS, inset_frac=0.06)
    out = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    off = (size - tile) / 2
    p.drawImage(QRectF(off, off * 0.9, tile, tile), t)      # a hair above centre, like Apple's own icons
    p.end()
    return out


def main(out=os.path.join(HERE, "sib.icns")):
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])  # noqa: F841
    img = QImage(MB.MASTER)
    if img.isNull():
        raise SystemExit(f"can't read {MB.MASTER}")
    full_r, mark_r = MB.find_parts(img)
    full_sq = MB.crop(img, full_r, 0.04, square=True)
    tight = MB.punch(MB.crop(img, mark_r, 0.02, square=True))
    cache, body = {}, b""
    for code, px in CODES:
        if px not in cache:
            cache[px] = MB.png_bytes(mac_icon(full_sq, tight, px))
        data = cache[px]
        body += code.encode("ascii") + struct.pack(">I", len(data) + 8) + data
    with open(out, "wb") as f:
        f.write(b"icns" + struct.pack(">I", len(body) + 8) + body)
    mac_icon(full_sq, tight, 512).save(os.path.join(MB.BRAND, "mac_icon_preview.png"))
    print(f"wrote {out} ({len(body) + 8} bytes; master {img.width()}x{img.height()}, logo crop {full_sq.width()} px)")


if __name__ == "__main__":
    main()
