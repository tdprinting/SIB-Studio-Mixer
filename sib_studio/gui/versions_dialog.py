"""File > Versions…: list saved versions of the song, restore or delete them."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QLabel,
                               QMessageBox)

from ..core import versions as VER
from ..core.paths import keys as _keys


class VersionsDialog(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Song versions")
        self.resize(520, 420)
        lay = QVBoxLayout(self)
        info = QLabel(_keys("Snapshots of this song. Restoring one is undoable (Ctrl+Z), and SIB saves an automatic "
                      "'before restore' version first, so you never lose where you were."))
        info.setWordWrap(True)
        info.setObjectName("muted")
        lay.addWidget(info)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda *_: self._restore())
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        save = QPushButton("Save current as version…")
        save.clicked.connect(self._save)
        self.rest = QPushButton("Restore")
        self.rest.setObjectName("primary")
        self.rest.clicked.connect(self._restore)
        self.dele = QPushButton("Delete")
        self.dele.clicked.connect(self._delete)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row.addWidget(save)
        row.addStretch(1)
        row.addWidget(self.dele)
        row.addWidget(self.rest)
        row.addWidget(close)
        lay.addLayout(row)
        self.list.currentRowChanged.connect(lambda r: (self.rest.setEnabled(r >= 0), self.dele.setEnabled(r >= 0)))
        self.fill()

    def fill(self):
        self.list.clear()
        for v in VER.list_versions(self.win.state.project):
            s = v["summary"]
            when = time.strftime("%b %d, %H:%M", time.localtime(v["created"]))
            it = QListWidgetItem(f"{v['name']}{'  (auto)' if v['auto'] else ''}\n   {when} · {s.get('tracks', '?')} tracks · "
                                 f"{s.get('clips', '?')} clips · {s.get('effects', '?')} effects")
            it.setData(Qt.UserRole, v["path"])
            self.list.addItem(it)
        if not self.list.count():
            it = QListWidgetItem(_keys("No versions yet. Save one before big changes (Ctrl+Alt+S)."))
            it.setFlags(Qt.NoItemFlags)
            self.list.addItem(it)
        self.rest.setEnabled(False)
        self.dele.setEnabled(False)

    def _path(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def _save(self):
        if self.win.save_version():
            self.fill()

    def _restore(self):
        path = self._path()
        if not path:
            return
        self.win.save_version("Before restore", auto=True)
        self.win.restore_version(path)
        self.accept()

    def _delete(self):
        path = self._path()
        if not path:
            return
        if QMessageBox.question(self, "Delete version", "Delete this version? This can't be undone.") \
                == QMessageBox.Yes:
            VER.delete(path)
            self.fill()
