"""Build every logo file the app uses from the master logo (assets/brand/sib_logo_master.png).

Run from the project folder:   .venv\\Scripts\\python.exe assets\\make_brand.py

Writes
  assets/brand/logo_wide.png    tight crop of the full logo (SIB + STUDIO MIXER) on black - splash, About
  assets/brand/logo_mark.png    just the SIB mark (square, on black)                    - welcome card
  assets/brand/sheen_mask.png   the steel parts as a mask, so the splash can run a light sweep over them
  assets/logo.png               same as logo_wide (README banner)
  assets/logo_square.png        same as logo_mark (kept for older code paths)
  assets/sib.png                256 px app icon
  assets/sib.ico                Windows icon: 16-48 px use the mark only (text would be unreadable),
                                64-256 px use the full logo
"""
from __future__ import annotations

import os
import struct
import sys

import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath

HERE = os.path.dirname(os.path.abspath(__file__))
BRAND = os.path.join(HERE, "brand")
MASTER = os.path.join(BRAND, "sib_logo_master.png")
BG = QColor("#07080b")


def to_np(im: QImage) -> np.ndarray:
    im = im.convertToFormat(QImage.Format_RGB888)
    a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())
    return a[:, : im.width() * 3].reshape(im.height(), im.width(), 3).copy()


def bbox(mask):
    ys, xs = np.nonzero(mask)
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def find_parts(img: QImage):
    """-> (full logo rect, SIB mark rect) in master pixels, found from where the bright pixels are."""
    a = to_np(img).astype(np.int32)
    lum = a.mean(axis=2)
    sat = a.max(axis=2) - a.min(axis=2)
    ink = (lum > 70) | (sat > 90)                      # steel letters, white text, red/blue squares
    x0, y0, x1, y1 = bbox(ink)
    rows = ink[:, x0:x1].sum(axis=1)
    # the widest empty band inside the logo separates the SIB mark from "STUDIO MIXER"
    best, gap = None, 0
    y = y0
    while y < y1:
        if rows[y] == 0:
            s = y
            while y < y1 and rows[y] == 0:
                y += 1
            if y - s > gap:
                best, gap = (s, y), y - s
        y += 1
    mark_bottom = best[0] if best else y1
    mx0, my0, mx1, my1 = bbox(ink[y0:mark_bottom])
    return (x0, y0, x1, y1), (mx0, my0 + y0, mx1, my1 + y0)


def crop(img, r, pad_frac=0.06, square=False):
    x0, y0, x1, y1 = r
    w, h = x1 - x0, y1 - y0
    p = int(max(w, h) * pad_frac)
    if square:
        side = max(w, h) + 2 * p
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        out = QImage(side, side, QImage.Format_RGB32)
        out.fill(BG)
        pt = QPainter(out)
        pt.setRenderHint(QPainter.SmoothPixmapTransform)
        pt.drawImage(QRectF(side / 2 - w / 2, side / 2 - h / 2, w, h), img, QRectF(x0, y0, w, h))
        pt.end()
        return out
    return img.copy(max(0, x0 - p), max(0, y0 - p), w + 2 * p, h + 2 * p)


def rounded_icon(src: QImage, size: int, radius_frac=0.2, inset_frac=0.10) -> QImage:
    """App-icon tile: dark rounded square with the art centred inside."""
    out = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), size * radius_frac, size * radius_frac)
    p.fillPath(path, BG)
    inset = size * inset_frac
    box = size - 2 * inset
    sc = min(box / src.width(), box / src.height())
    w, h = src.width() * sc, src.height() * sc
    # scale in steps for clean small sizes
    s = src
    while s.width() * 0.5 > w * 1.2:
        s = s.scaled(s.width() // 2, s.height() // 2, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    p.setClipPath(path)
    p.drawImage(QRectF((size - w) / 2, (size - h) / 2, w, h), s)
    p.end()
    return out


def punch(img: QImage, lo=35, hi=200) -> QImage:
    """Stretch the steel's contrast so small icon sizes stay readable."""
    a = to_np(img).astype(np.float32)
    a = np.clip((a - lo) * 255.0 / (hi - lo), 0, 255).astype(np.uint8)
    a = np.ascontiguousarray(a)
    return QImage(a.data, a.shape[1], a.shape[0], a.shape[1] * 3, QImage.Format_RGB888).copy()


def sheen_mask(img: QImage) -> QImage:
    """White where the logo is grey steel (not the black background or the red/blue squares)."""
    a = to_np(img).astype(np.float32)
    lum = a.mean(axis=2)
    sat = a.max(axis=2) - a.min(axis=2)
    m = np.clip((lum - 60) / 90, 0, 1) * (sat < 40)
    m8 = (m * 255).astype(np.uint8)
    out = QImage(m8.data, m8.shape[1], m8.shape[0], m8.shape[1], QImage.Format_Grayscale8).copy()
    return out


def png_bytes(im: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    im.save(buf, "PNG")
    return bytes(ba)


def write_ico(path, images):
    """Multi-size .ico with PNG-compressed entries (supported since Windows Vista)."""
    blobs = [(im.width(), png_bytes(im)) for im in images]
    head = struct.pack("<HHH", 0, 1, len(blobs))
    off = 6 + 16 * len(blobs)
    dirs, data = b"", b""
    for size, blob in blobs:
        dirs += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(blob), off + len(data))
        data += blob
    with open(path, "wb") as f:
        f.write(head + dirs + data)


def main():
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    img = QImage(MASTER)
    if img.isNull():
        sys.exit(f"Can't read {MASTER}")
    full_r, mark_r = find_parts(img)
    wide = crop(img, full_r, 0.07)
    mark = crop(img, mark_r, 0.08, square=True)
    wide.save(os.path.join(BRAND, "logo_wide.png"))
    wide.save(os.path.join(HERE, "logo.png"))          # README banner
    mark.save(os.path.join(BRAND, "logo_mark.png"))
    sheen_mask(wide).save(os.path.join(BRAND, "sheen_mask.png"))
    mark.scaled(512, 512, Qt.KeepAspectRatio, Qt.SmoothTransformation).save(os.path.join(HERE, "logo_square.png"))
    full_sq = crop(img, full_r, 0.04, square=True)
    tight = punch(crop(img, mark_r, 0.02, square=True))
    icons = []
    for s in (16, 20, 24, 32, 40, 48, 64, 96, 128, 256):
        if s >= 64:
            icons.append(rounded_icon(full_sq, s, inset_frac=0.06))
        else:                                 # tiny sizes: mark only, filling the tile, extra contrast
            icons.append(rounded_icon(tight, s, radius_frac=0.16, inset_frac=0.0))
    write_ico(os.path.join(HERE, "sib.ico"), icons)
    icons[-1].save(os.path.join(HERE, "sib.png"))
    print("logo rect", full_r, "mark rect", mark_r)
    print("wrote logo_wide.png", wide.size().toTuple(), "logo_mark.png", mark.size().toTuple(), "sib.ico (10 sizes)")


if __name__ == "__main__":
    main()
