"""Teleprompter: big lyrics that move with the beat while you record.

Shows the previous line (dim), the current line with a karaoke wipe that fills as the bar
plays, and the next lines. During the count-in it shows a countdown. Drag it to a second
monitor or a tablet screen in the booth; F11 = full screen, +/- = text size, M = mirror
(for a teleprompter glass), Esc = close.
"""
from __future__ import annotations

from math import ceil
import re

from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QPainter, QColor, QFont, QFontMetrics, QPen, QLinearGradient, QBrush, QTransform
from PySide6.QtWidgets import QWidget

from . import theme
from ..core import analysis, lyrics as L

_ADLIB_RE = re.compile(r"\(([^()]{1,40})\)")


def split_adlib_cues(line: str) -> tuple[str, list[str]]:
    """Separate main lyric text from inline ad-lib cues written in (parentheses)."""
    cues = [m.group(1).strip() for m in _ADLIB_RE.finditer(line or "") if m.group(1).strip()]
    main = re.sub(r"\s{2,}", " ", _ADLIB_RE.sub("", line or "")).strip()
    return main or (line or ""), cues


class Teleprompter(QWidget):
    def __init__(self, state, parent=None):
        super().__init__(parent, Qt.Window)
        self.state = state
        self.setWindowTitle("SIB Teleprompter")
        self.resize(1100, 560)
        self.setStyleSheet("background: #050507;")
        self.times = []          # [(start, end, LyricLine)]
        self.cues = self.times
        self.loop = None
        self.pos = 0
        self.countdown = None    # seconds left in count-in
        self.recording = False
        self.mirror = False
        self.on_top = False
        self.font_size = 34
        self.show_next = 2
        self.show_adlibs = True
        self.key_handler = None   # main window hook for Space / R / T while this window has focus
        self.setFocusPolicy(Qt.StrongFocus)

    def set_lyrics(self, times, font_size=None):
        self.times = times
        self._refresh_cues()
        if font_size:
            self.font_size = int(font_size)
        self.update()

    def _refresh_cues(self):
        if self.loop is None:
            self.cues = self.times
        else:
            start, end = self.loop
            self.cues = [cue for cue in self.times if cue[0] < end and start < cue[1]]

    def set_position(self, pos, recording=False, countdown=None, loop=None):
        if (pos, recording, countdown, loop) == (self.pos, self.recording, self.countdown, self.loop):
            return
        if loop != self.loop:
            self.loop = loop
            self._refresh_cues()
        self.pos = pos
        self.recording = recording
        self.countdown = countdown
        self.update()

    def current_index(self):
        return L.cue_position(self.cues, self.pos)[0]

    def _resize_text(self, delta):
        size = max(14, min(120, self.font_size + delta))
        if size != self.font_size:
            self.font_size = size
            if self.state.project:
                self.state.project.lyrics["font_size"] = size
                self.state.project.dirty = True
            self.update()

    # ------------------------------------------------------------ input
    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key_Plus, Qt.Key_Equal):
            self._resize_text(4)
        elif k == Qt.Key_Minus:
            self._resize_text(-4)
        elif k == Qt.Key_F11:
            self.showNormal() if self.isFullScreen() else self.showFullScreen()
        elif k == Qt.Key_M:
            self.mirror = not self.mirror
        elif k == Qt.Key_A:
            self.show_adlibs = not self.show_adlibs
        elif k == Qt.Key_Escape:
            if self.isFullScreen():
                self.showNormal()
            else:
                self.close()
        else:
            # transport keys (Space, R, T) go back to the studio
            if self.key_handler is not None and self.key_handler(e):
                return
            super().keyPressEvent(e)
            return
        self.update()

    def mouseDoubleClickEvent(self, e):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def wheelEvent(self, e):
        if delta := e.angleDelta().y():
            self._resize_text(2 if delta > 0 else -2)

    # ------------------------------------------------------------ paint
    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor("#050507"))
        if self.mirror:
            p.setTransform(QTransform(-1, 0, 0, 1, w, 0))
        proj = self.state.project
        # status strip
        p.setFont(QFont("Segoe UI", 11, QFont.Bold))
        if self.recording:
            p.setPen(QColor(theme.RED))
            p.drawText(QRectF(16, 8, 300, 24), Qt.AlignLeft | Qt.AlignVCenter, "● REC")
        if proj:
            bar, beat = proj.bar_beat(max(0, self.pos))
            key_txt = analysis.key_name(proj.key_root, proj.key_scale) if getattr(proj, "key_scale", "") else ""
            p.setPen(QColor(theme.MUTED))
            hdr_r = f"bar {bar}.{int(beat)}   ·   {proj.bpm:.0f} BPM" + (f"   ·   {key_txt}" if key_txt else "")
            p.drawText(QRectF(w - 420, 8, 404, 24), Qt.AlignRight | Qt.AlignVCenter, hdr_r)
            # beat flashes
            for i in range(proj.time_sig):
                on = int(beat) - 1 == i
                p.setBrush(QColor(theme.BLUE if on and i else (theme.RED if on else "#22222b")))
                p.setPen(Qt.NoPen)
                p.drawEllipse(QPointF(w / 2 - (proj.time_sig - 1) * 14 + i * 28, 20), 7, 7)
        if self.countdown is not None and self.countdown > 0:
            p.setFont(QFont("Segoe UI", max(60, self.font_size * 3), QFont.Black))
            p.setPen(QColor(theme.RED))
            p.drawText(self.rect(), Qt.AlignCenter, str(ceil(self.countdown)))
            p.end()
            return
        if not self.times:
            p.setFont(QFont("Segoe UI", 18))
            p.setPen(QColor(theme.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "Write lyrics in the Lyrics tab\n(one line per bar)")
            p.end()
            return
        cues = self.cues
        current, upcoming = L.cue_position(cues, self.pos)
        wraps = current < 0 and upcoming == len(cues) and bool(cues and self.loop)
        if not cues or (current < 0 and upcoming == len(cues) and not wraps):
            p.setFont(QFont("Segoe UI", 18))
            p.setPen(QColor(theme.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "End of lyrics" if cues else "No lyrics in this loop")
            p.end()
            return
        idx = current if current >= 0 else (0 if wraps else upcoming)
        big = QFont("Segoe UI", self.font_size, QFont.Bold)
        small = QFont("Segoe UI", max(12, int(self.font_size * 0.62)), QFont.DemiBold)
        fm_big = QFontMetrics(big)
        fm_small = QFontMetrics(small)
        cy = h * 0.42
        margin = 40
        # section label
        s, e, cur = cues[idx]
        if cur.section:
            p.setFont(QFont("Segoe UI", 12, QFont.Bold))
            p.setPen(QColor(theme.BLUE))
            p.drawText(QRectF(0, 40, w, 24), Qt.AlignHCenter, cur.section.upper())
        # previous line
        if current >= 1:
            p.setFont(small)
            p.setPen(QColor(90, 90, 104))
            p.drawText(QRectF(margin, cy - fm_big.height() * 1.25 - fm_small.height(), w - 2 * margin, fm_small.height() * 1.2),
                       Qt.AlignHCenter | Qt.TextWordWrap, cues[idx - 1][2].text)
        # current (or upcoming first) line with karaoke wipe
        if current >= 0:
            frac = min(1.0, max(0.0, (self.pos - s) / max(e - s, 1)))
        else:
            frac = 0.0
            if proj:
                wait = (self.loop[1] - self.pos + max(0, s - self.loop[0])) if wraps else s - self.pos
                secs = max(0, wait) / proj.sr
                p.setFont(QFont("Segoe UI", 13))
                p.setPen(QColor(theme.MUTED))
                p.drawText(QRectF(0, cy - fm_big.height() * 1.6, w, 24), Qt.AlignHCenter, f"Next line in {secs:.1f} s")
        text, adlib_cues = split_adlib_cues(cur.text) if self.show_adlibs else (cur.text, [])
        rect = QRectF(margin, cy - fm_big.height() * 0.6, w - 2 * margin, fm_big.height() * 2.6)
        p.setFont(big)
        p.setPen(QColor(235, 235, 242))
        p.drawText(rect, Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, text)
        # wipe: draw the same text again in colour, clipped to the progress
        br = p.boundingRect(rect, Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, text)
        if frac > 0:
            p.save()
            p.setClipRect(QRectF(br.left(), br.top(), br.width() * frac, br.height()))
            g = QLinearGradient(br.left(), 0, br.right(), 0)
            g.setColorAt(0, QColor(theme.RED))
            g.setColorAt(1, QColor(theme.BLUE))
            p.setPen(QPen(QBrush(g), 1))
            p.drawText(rect, Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, text)
            p.restore()
        # bar progress under the line
        bar_y = br.bottom() + 10
        p.fillRect(QRectF(w * 0.2, bar_y, w * 0.6, 4), QColor("#1c1c24"))
        p.fillRect(QRectF(w * 0.2, bar_y, w * 0.6 * frac, 4), QColor(theme.BLUE))
        next_y = bar_y + 20
        if adlib_cues:
            cue_font = QFont("Segoe UI", max(14, int(self.font_size * 0.56)), QFont.Bold)
            p.setFont(cue_font)
            p.setPen(QColor(theme.TEAL))
            cue_txt = "AD-LIB:  " + "  ·  ".join(f"({c})" for c in adlib_cues)
            p.drawText(QRectF(margin, next_y, w - 2 * margin, QFontMetrics(cue_font).height() + 6),
                       Qt.AlignHCenter | Qt.AlignVCenter, cue_txt)
            next_y += QFontMetrics(cue_font).height() + 14
        # next lines
        y = next_y
        p.setFont(small)
        for k in range(1, min(self.show_next, len(cues) - 1) + 1):
            j = idx + k
            if self.loop is not None:
                j %= len(cues)
            elif j >= len(cues):
                break
            p.setPen(QColor(170, 170, 184) if k == 1 else QColor(100, 100, 112))
            r2 = QRectF(margin, y, w - 2 * margin, fm_small.height() * 2.4)
            b2 = p.boundingRect(r2, Qt.AlignHCenter | Qt.TextWordWrap, cues[j][2].text)
            p.drawText(r2, Qt.AlignHCenter | Qt.TextWordWrap, cues[j][2].text)
            y = b2.bottom() + 8
        p.setFont(QFont("Segoe UI", 9))
        p.setPen(QColor(70, 70, 80))
        p.drawText(QRectF(10, h - 22, w - 20, 18), Qt.AlignLeft,
                   "Space play · R rec · T tap-sync · A ad-lib cues · F11 full screen · +/- size · M mirror · Esc close")
        p.end()
