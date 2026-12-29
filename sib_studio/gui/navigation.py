"""Workspace tool picker and animated inspector, the welcome card and the
Ctrl+K command palette.

`Navigator` keeps the small part of the QTabWidget API the rest of the app uses
(addTab, insertTab, widget, indexOf, setCurrentWidget, currentChanged ...), so code that
looks panels up "by tab" keeps working.
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal, QEasingCurve, QPropertyAnimation, QTimer, QSize
from PySide6.QtGui import QKeySequence, QAction
from PySide6.QtWidgets import (QWidget, QFrame, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton, QStackedWidget,
                               QDialog, QLineEdit, QListWidget, QListWidgetItem, QSizePolicy, QGraphicsOpacityEffect,
                               QMenu, QScrollArea, QToolButton)

from . import theme, glass
from .workspace import SessionWave

GROUPS = [("write", "WRITE"), ("library", "LIBRARY"), ("record", "RECORD & EDIT"), ("mix", "MIX")]

# label -> (group, icon, subtitle); rail order follows this dict
PAGES = {
    "Lyrics": ("write", "lyrics", "Write bars, count syllables, sync lines to the beat"),
    "Beat Maker": ("write", "spark", "Describe a sound or pick a preset. Compare three takes."),
    "Beats": ("library", "beats", "Preview, filter by key/BPM and drop beats into the song"),
    "Ad-libs": ("library", "adlibs", "Your saved ad-libs: audition and insert at the playhead"),
    "Take Coach": ("record", "coach", "Compare overlapping takes, comp phrases, and get performance notes."),
    "Breaths": ("record", "breaths", "Find breaths and turn them down without moving timing"),
    "Pitch / Key": ("record", "pitch", "Auto-Tune styles and note-by-note pitch editing"),
    "Spectral": ("record", "spectral", "Paint out noises in the spectrogram"),
    "Markers": ("record", "markers", "Song sections and cue points"),
    "Studio Coach": ("mix", "coach", "Full-song producer & mix coach: writing, beat pocket, vocals, ad-libs & master"),
    "Vocal Check": ("mix", "analyzer", "Listen to a vocal and get studio tips with one-click fixes"),
    "Auto-Match": ("mix", "spark", "Listen to the beat and match the vocals to it"),
    "FX Rack": ("mix", "fx", "Every effect on the selected track"),
    "Analyzer": ("mix", "analyzer", "Spectrum, loudness and masking while you play"),
    "Rehearsal": ("record", "loop", "Loop a section with a count-in and synced lyrics."),
}
ORDER = list(PAGES)

# Workflow stages: each shows only the pages you need for that part of making a song.
STAGES = [("write", "Write", "lyrics"), ("record", "Record", "rec"), ("edit", "Edit & Tune", "pitch"),
          ("mix", "Mix & Finish", "spark")]
STAGE_PAGES = {
    "write": ["Lyrics", "Beat Maker", "Studio Coach", "Beats", "Ad-libs", "Rehearsal"],
    "record": ["Auto-Match", "Rehearsal", "Take Coach", "Studio Coach", "Lyrics", "Ad-libs", "Markers"],
    "edit": ["Pitch / Key", "Breaths", "Studio Coach", "Take Coach", "Spectral", "Vocal Check"],
    "mix": ["Studio Coach", "Vocal Check", "Auto-Match", "FX Rack", "Analyzer", "Beats"],
}
STAGE_HOME = {"write": "Lyrics", "record": "Auto-Match", "edit": "Pitch / Key", "mix": "Studio Coach"}


def register_page(label, group, icon="info", subtitle=""):
    """Describe a new inspector page before it is added with addTab (group: write/library/record/mix)."""
    PAGES[label] = (group, icon, subtitle)
    if label not in ORDER:
        ORDER.append(label)


def _guess(label):
    l = label.lower()
    for keys, group in ((("lyric", "write", "rhyme", "idea"), "write"), (("beat", "library", "ad-lib", "sample"), "library"),
                        (("pitch", "take", "breath", "edit", "record", "comp", "marker"), "record")):
        if any(k in l for k in keys):
            return group
    return "mix"


class Navigator(QWidget):
    """Stage shortcuts above the active tool, with all tools in a grouped picker."""

    currentChanged = Signal(int)
    collapsedChanged = Signal(bool)
    RAIL_W = 50

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pages = []
        self._current = -1
        self._collapsed = False
        self.stage = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)

        self.rail = QFrame()
        self.rail.setObjectName("navRail")
        nav = QVBoxLayout(self.rail)
        nav.setContentsMargins(9, 8, 9, 8)
        nav.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(5)
        self.tools_label = QLabel("Tools")
        self.tools_label.setObjectName("workspaceLabel")
        head.addWidget(self.tools_label, 1)
        self.browse = QToolButton()
        self.browse.setText("Browse tools  ▾")
        self.browse.setPopupMode(QToolButton.InstantPopup)
        self.browse.setAccessibleName("Browse tools")
        self.browse.setObjectName("quietButton")
        self.menu = QMenu(self.browse)
        self.browse.setMenu(self.menu)
        head.addWidget(self.browse)
        self.collapse_btn = QToolButton()
        self.collapse_btn.setObjectName("quietButton")
        self.collapse_btn.setFixedWidth(30)
        self.collapse_btn.clicked.connect(lambda: self.set_collapsed(not self._collapsed))
        head.addWidget(self.collapse_btn)
        nav.addLayout(head)

        self.shortcuts = QWidget()
        self.grid = QGridLayout(self.shortcuts)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(4)
        for column in range(3):
            self.grid.setColumnStretch(column, 1)
        nav.addWidget(self.shortcuts)
        lay.addWidget(self.rail)
        self.indicator = QFrame(self.shortcuts)
        self.indicator.setObjectName("navIndicator")
        self.indicator.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.indicator.hide()
        self._ind_anim = QPropertyAnimation(self.indicator, b"geometry", self)
        self._ind_anim.setEasingCurve(QEasingCurve.OutCubic)

        self.body = QFrame()
        self.body.setObjectName("glassCard")
        bl = QVBoxLayout(self.body)
        bl.setContentsMargins(13, 12, 11, 9)
        bl.setSpacing(9)
        title_row = QHBoxLayout()
        title_row.setSpacing(10)
        self.page_icon = QLabel()
        self.page_icon.setObjectName("pageIcon")
        self.page_icon.setFixedSize(40, 40)
        self.page_icon.setAlignment(Qt.AlignCenter)
        title_row.addWidget(self.page_icon)
        titles = QVBoxLayout()
        titles.setSpacing(1)
        self.page_title = QLabel()
        self.page_title.setObjectName("pageTitle")
        self.page_sub = QLabel()
        self.page_sub.setObjectName("pageSub")
        self.page_sub.setWordWrap(True)
        titles.addWidget(self.page_title)
        titles.addWidget(self.page_sub)
        title_row.addLayout(titles, 1)
        bl.addLayout(title_row)
        self.stack = QStackedWidget()
        self.stack.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        bl.addWidget(self.stack, 1)
        lay.addWidget(self.body, 1)
        self._update_collapse()

    def _allowed(self, label):
        from . import levels
        return levels.page_visible(label, levels.level())

    def _quick_labels(self):
        if self.stage is None:
            return ["Lyrics", "Studio Coach", "Rehearsal", "Take Coach", "Pitch / Key", "FX Rack"]
        return STAGE_PAGES[self.stage]

    def _build_rail(self):
        labels = [name for name in self._quick_labels() if self._allowed(name)]
        limit = 6 if self.stage is None else 3
        labels = labels[:limit]
        current = self.tabText(self._current) if self._current >= 0 else None
        if current and current not in labels:
            labels = labels[:limit - 1] + [current]
        by_label = {pg["label"]: pg for pg in self.pages}
        while self.grid.count():
            self.grid.takeAt(0)
        for pg in self.pages:
            pg["btn"].hide()
        for index, label in enumerate(name for name in labels if name in by_label):
            button = by_label[label]["btn"]
            self.grid.addWidget(button, index // 3, index % 3)
            button.show()

        self.menu.clear()
        ordered = self.ordered_pages()
        for group, title in GROUPS:
            pages = [pg for pg in ordered if PAGES[pg["label"]][0] == group and self._allowed(pg["label"])]
            if pages:
                self.menu.addSection(title.title())
            for pg in pages:
                name = pg["label"]
                action = self.menu.addAction(name.replace("&", "&&"), lambda _=False, w=pg["w"]: self.open_page(w))
                action.setCheckable(True)
                action.setChecked(name == current)

    def open_page(self, w):
        self.set_collapsed(False)
        self.setCurrentWidget(w)

    def set_stage(self, stage, go_home=True):
        self.stage = stage
        current = self.tabText(self._current) if self._current >= 0 else None
        target = STAGE_HOME.get(stage) if go_home else None
        if current and not self._allowed(current):
            target = STAGE_HOME.get(stage, "Lyrics")
        if target:
            i = next((i for i, pg in enumerate(self.pages) if pg["label"] == target), -1)
            self.setCurrentIndex(i)
        self._build_rail()
        self._move_indicator()

    def _make_btn(self, label):
        meta = PAGES[label]
        b = QPushButton(label)
        b.setObjectName("navBtn")
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        b.setIcon(glass.glyph_icon(meta[1], theme.MUTED, 14, active_color=theme.TEXT))
        b.setIconSize(QSize(14, 14))
        b.setMinimumHeight(32)
        b.setToolTip(meta[2] or label)
        b.clicked.connect(lambda _=False: self.setCurrentIndex(next(i for i, pg in enumerate(self.pages) if pg["btn"] is b)))
        return b

    def ordered_pages(self):
        """Stable order for the panel shortcuts and command palette."""
        idx = {pg["label"]: pg for pg in self.pages}
        return [idx[l] for gkey, _ in GROUPS for l in ORDER if l in idx and PAGES[l][0] == gkey]

    def addTab(self, w, label):
        return self.insertTab(len(self.pages), w, label)

    def insertTab(self, i, w, label):
        i = max(0, min(i, len(self.pages)))
        if label not in PAGES:
            register_page(label, _guess(label))
        box = QScrollArea()
        box.setWidgetResizable(True)
        box.setFrameShape(QFrame.NoFrame)
        box.setWidget(w)
        pg = {"w": w, "box": box, "label": label, "btn": self._make_btn(label)}
        self.pages.insert(i, pg)
        self.stack.addWidget(box)
        if self._current >= i:
            self._current += 1
        if self._current < 0:
            self.setCurrentIndex(0, animate=False)
        else:
            self._build_rail()
        return i

    def count(self):
        return len(self.pages)

    def widget(self, i):
        return self.pages[i]["w"] if 0 <= i < len(self.pages) else None

    def indexOf(self, w):
        return next((i for i, pg in enumerate(self.pages) if pg["w"] is w), -1)

    def tabText(self, i):
        return self.pages[i]["label"]

    def currentIndex(self):
        return self._current

    def currentWidget(self):
        return self.widget(self._current)

    def setUsesScrollButtons(self, _on):
        pass

    def setCurrentWidget(self, w):
        self.setCurrentIndex(self.indexOf(w))

    def setCurrentIndex(self, i, animate=True):
        if not 0 <= i < len(self.pages):
            return
        for index, pg in enumerate(self.pages):
            pg["btn"].setChecked(index == i)
        if self._current == i:
            return
        previous = self._current
        self._current = i
        pg = self.pages[i]
        _, icon, subtitle = PAGES[pg["label"]]
        self.page_title.setText(pg["label"])
        self.page_sub.setText(subtitle)
        self.page_icon.setPixmap(glass.glyph_icon(icon, theme.LIME, 20).pixmap(20, 20))
        self._build_rail()
        self.stack.setCurrentWidget(pg["box"])
        self._move_indicator(animate)
        if animate and previous != -1 and not self._collapsed:
            glass.fade_in(pg["box"], 165)
        self.currentChanged.emit(i)

    def _move_indicator(self, animate=False):
        self.grid.activate()
        self._ind_anim.stop()
        if self._current < 0 or self._collapsed:
            self.indicator.hide()
            return
        btn = self.pages[self._current]["btn"]
        if not btn.isVisible():
            return
        target = btn.geometry().adjusted(2, 2, -2, -2)
        duration = glass.dur(200) if animate and self.indicator.isVisible() else 0
        self.indicator.show()
        self.indicator.lower()
        if duration:
            self._ind_anim.setDuration(duration)
            self._ind_anim.setStartValue(self.indicator.geometry())
            self._ind_anim.setEndValue(target)
            self._ind_anim.start()
        else:
            self.indicator.setGeometry(target)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self._move_indicator)

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._move_indicator)

    def is_collapsed(self):
        return self._collapsed

    def _update_collapse(self):
        on = self._collapsed
        icon = "expand" if on else "collapse"
        self.collapse_btn.setIcon(glass.glyph_icon(icon, theme.MUTED, 14))
        label = "Show tools" if on else "Collapse tools"
        self.collapse_btn.setAccessibleName(label)
        self.collapse_btn.setToolTip(label)
        for widget in (self.tools_label, self.browse, self.shortcuts):
            widget.setVisible(not on)

    def refresh_theme(self):
        """Re-tint navigation rail icons, active page badge, and collapse chevron for a new theme."""
        for pg in self.pages:
            meta = PAGES.get(pg["label"], ("", "fx", ""))
            pg["btn"].setIcon(glass.glyph_icon(meta[1], theme.MUTED, 14, active_color=theme.TEXT))
        if 0 <= self._current < len(self.pages):
            pg = self.pages[self._current]
            _, icon, _ = PAGES.get(pg["label"], ("", "fx", ""))
            self.page_icon.setPixmap(glass.glyph_icon(icon, theme.LIME, 20).pixmap(20, 20))
        self._update_collapse()
        self.update()

    def set_collapsed(self, on):
        if on == self._collapsed:
            return
        self._collapsed = bool(on)
        self._update_collapse()
        if on:
            self.body.hide()
            self.collapsedChanged.emit(True)
        else:
            self.collapsedChanged.emit(False)
            glass.fade_in(self.body, 180)
            QTimer.singleShot(0, self._move_indicator)


# ====================================================================== welcome card
class WelcomeCard(QFrame):
    """Shown over the empty timeline: start a song, open one, or pick a recent one."""

    def __init__(self, win, parent):
        super().__init__(parent)
        self.win = win
        self.setObjectName("welcome")
        self.setFixedWidth(572)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(22)
        left = QVBoxLayout()
        left.setSpacing(8)
        t = QLabel("Start a session")
        t.setObjectName("welcomeTitle")
        left.addWidget(t)
        left.addSpacing(2)

        self._action_btns = []

        def big(text, icon, slot, primary=False):
            b = QPushButton("  " + text)
            b.setIcon(glass.glyph_icon(icon, theme.primary_text() if primary else theme.TEXT, 16))
            b.setMinimumHeight(36)
            b.setCursor(Qt.PointingHandCursor)
            if primary:
                b.setObjectName("primary")
            b.clicked.connect(slot)
            left.addWidget(b)
            self._action_btns.append((b, icon, primary))
            return b
        big("Make a beat", "spark", lambda: (self.dismiss(), win._show_tab(win.beatmaker)), True)
        big("Record vocals", "mic", lambda: (self.dismiss(), win.stagebar.set_stage("record"), win._show_tab(win.auto)))
        big("Import a beat…", "beats", win.import_beat)
        big("Start from template…", "new", win.new_project)
        big("Open a song…", "open", lambda: win.open_project())
        left.addStretch(1)
        lay.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(2)
        self.cover = SessionWave()
        self.cover.setFixedHeight(96)
        right.addWidget(self.cover)
        right.addSpacing(6)
        hdr = QHBoxLayout()
        rl = QLabel("Recent songs")
        rl.setObjectName("workspaceLabel")
        hdr.addWidget(rl, 1)
        close = QPushButton("Skip")
        close.setObjectName("link")
        close.setToolTip("Hide this card and start with the empty song")
        close.clicked.connect(self.dismiss)
        hdr.addWidget(close)
        right.addLayout(hdr)
        self.recent_box = QVBoxLayout()
        self.recent_box.setSpacing(0)
        right.addLayout(self.recent_box)
        right.addStretch(1)
        lay.addLayout(right, 1)
        self.dismissed = False
        self.hide()

    def refresh_theme(self):
        for b, icon, primary in getattr(self, "_action_btns", []):
            b.setIcon(glass.glyph_icon(icon, theme.primary_text() if primary else theme.TEXT, 16))
        self.cover.sync_animation()
        self.update()

    def refresh_recent(self, files):
        while self.recent_box.count():
            it = self.recent_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        files = [f for f in files if f and os.path.exists(f)][:6]
        names = [os.path.splitext(os.path.basename(f))[0] for f in files]
        if not files:
            l = QLabel("No recent songs")
            l.setObjectName("muted")
            l.setWordWrap(True)
            self.recent_box.addWidget(l)
        for f, name in zip(files, names):
            if names.count(name) > 1:      # same file name in two folders: show the folder too
                name = f"{name}  ·  {os.path.basename(os.path.dirname(f))}"
            if f.lower().endswith(".sesx"):
                name += "  ·  Audition"
            b = QPushButton(name)
            b.setIcon(glass.media_icon("tape"))
            b.setIconSize(QSize(26, 18))
            b.setObjectName("link")
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            b.setToolTip(f)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, f=f: self.win.open_project(f))
            self.recent_box.addWidget(b)

    def dismiss(self):
        self.dismissed = True
        glass.fade_out(self, 160)

    def place(self):
        from .timeline import HEADER_W, RULER_H
        host = self.parentWidget()
        glass.stop_slide(self)
        self.setFixedWidth(max(260, min(572, host.width() - 28)))
        self.cover.setFixedHeight(64 if host.height() < 377 else 96)
        self.cover.setVisible(host.height() > 320 and self.width() > 412)
        self.adjustSize()
        free = host.width() - HEADER_W
        if free >= self.width() + 20:      # centre over the lanes, leaving the track headers visible
            x = HEADER_W + (free - self.width()) // 2
        else:
            x = max(10, (host.width() - self.width()) // 2)
        y = max(2, min(max(RULER_H + 8, (host.height() - self.height()) // 2),
                       host.height() - self.height() - 8))
        self.move(x, y)


# ====================================================================== command palette
def _plain(text):
    """Menu text as people read it: '&Save' -> 'Save', 'People && headphones' -> 'People & headphones'."""
    return text.replace("&&", "\x00").replace("&", "").replace("\x00", "&")


class CommandPalette(QDialog):
    """Ctrl+K: type to find any menu command or panel, Enter to run it."""

    def __init__(self, win):
        super().__init__(win, Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.win = win
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QFrame()
        card.setObjectName("palette")
        outer.addWidget(card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("What do you want to do? Try ‘make a beat’ or ‘fix pitch’")
        self.edit.setAccessibleName("Find a studio tool")
        self.edit.setMinimumHeight(34)
        lay.addWidget(self.edit)
        self.list = QListWidget()
        self.list.setMinimumHeight(340)
        self.list.setAccessibleName("Matching tools")
        lay.addWidget(self.list)
        self.guide = QLabel()
        self.guide.setObjectName("muted")
        lay.addWidget(self.guide)
        self.resize(560, 420)
        self.items = self._collect()
        self.edit.textChanged.connect(self._filter)
        self.edit.returnPressed.connect(self._run)
        self.list.itemActivated.connect(lambda _: self._run())
        self.list.itemClicked.connect(lambda _: self._run())
        self._ran = False
        self._filter("")

    def _collect(self):
        out = []
        nav = getattr(self.win, "tabs", None)
        if isinstance(nav, Navigator):
            for pg in nav.ordered_pages():
                if nav._allowed(pg["label"]):
                    out.append((f"Go to {pg['label']}", "Panel", lambda w=pg["w"]: self.win._show_tab(w)))
                    if pg["label"]=="Beat Maker" and hasattr(pg["w"],"apply_preset"):
                        from ..core.beatgen.engine import BEAT_PRESETS
                        def choose(spec,w=pg["w"]):
                            self.win._show_tab(w)
                            w.apply_preset(spec)
                        for spec in BEAT_PRESETS:
                            out.append((spec["name"],"Beat preset",lambda s=spec:choose(s)))

        def walk(menu, path):
            for a in menu.actions():
                if a.isSeparator() or not a.isVisible():
                    continue
                if a.menu():
                    walk(a.menu(), path + [_plain(a.text())])
                elif a.isEnabled() and a.text():
                    sc = a.shortcut().toString(QKeySequence.NativeText)
                    out.append((_plain(a.text()), " › ".join(path) + (f"   {sc}" if sc else ""), a.trigger))
        for top in self.win.menuBar().actions():
            if top.isVisible() and top.menu():
                walk(top.menu(), [_plain(top.text())])
        return out

    def _filter(self, text):
        self.list.clear()
        shortcuts = {
            "Beat Maker":"make generate producer beat rap trap song music guitar drums bass",
            "FX Rack":"effects enhance lead vocal adlibs melody layer echo reverb compressor delay",
            "Pitch / Key":"fix tune singing vocals correction autotune",
            "Auto-Match":"fit voice beat clear vocal",
            "Vocal Check":"fix improve vocal sound",
            "Take Coach":"best vocal take compare comp",
            "Lyrics":"write words song",
            "Rehearsal":"practice loop record",
        }
        def tokens(s):
            return [x for x in s.casefold().replace("-"," ").split() if x not in {"a","the","my","to"}]
        words=tokens(text)
        results=[]
        for i,(title,where,fn) in enumerate(self.items):
            if where=="Beat preset" and not words:
                continue
            page=title.removeprefix("Go to ") if where=="Panel" else ""
            label=" ".join(tokens(title))
            hay=" ".join(tokens(" ".join([title,where,shortcuts.get(page,""),PAGES.get(page,("","",""))[2]])))
            if not all(w in hay for w in words):
                continue
            if words:
                rank=0 if label==" ".join(words) else 1 if all(w in label for w in words) else 2 if page else 3
            else:
                rank=list(shortcuts).index(page) if page in shortcuts else len(shortcuts)
            results.append((rank,i,title,where,fn,page))
        for _,_,title,where,fn,page in sorted(results):
            it = QListWidgetItem(f"{title}      ·  {where}")
            if page in PAGES:
                it.setIcon(glass.glyph_icon(PAGES[page][1],theme.BLUE,16))
                it.setToolTip(PAGES[page][2])
            it.setData(Qt.UserRole,fn)
            self.list.addItem(it)
        self.guide.setText("↑ ↓  Choose     Enter  Open     Esc  Close" if results else
                           "No match. Try a shorter search or check your experience level.")
        if self.list.count():
            self.list.setCurrentRow(0)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Down, Qt.Key_Up) and self.list.count():
            r = self.list.currentRow() + (1 if e.key() == Qt.Key_Down else -1)
            self.list.setCurrentRow(max(0, min(self.list.count() - 1, r)))
            return
        super().keyPressEvent(e)

    def _run(self):
        it = self.list.currentItem()
        if it is None or self._ran:
            return
        self._ran=True
        fn = it.data(Qt.UserRole)
        self.accept()
        QTimer.singleShot(0, fn)

    def popup(self):
        g = self.win.geometry()
        self.move(g.x() + (g.width() - self.width()) // 2, g.y() + 90)
        self.show()
        self.edit.setFocus()
        if not glass.reduced_motion():
            glass.fade_in(self.list,ms=145)
