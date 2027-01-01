"""A short, wrapping music brief. Programmatic loads preserve preset overrides."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QPlainTextEdit, QToolButton


class BeatRequest(QPlainTextEdit):
    returnPressed = Signal()
    edited = Signal(str, bool)

    def __init__(self):
        super().__init__()
        self.setTabChangesFocus(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFixedHeight(3*self.fontMetrics().lineSpacing()+28)
        self.document().setDocumentMargin(2)
        self.setViewportMargins(0, 0, 26, 0)
        self.reset = QToolButton(self)
        self.reset.setText("×")
        self.reset.setAccessibleName("Clear beat idea")
        self.reset.setToolTip("Clear beat idea")
        self.reset.setFixedSize(22, 22)
        self.reset.setStyleSheet("QToolButton { padding: 0px; border-radius: 10px; }")
        self.reset.clicked.connect(self._erase)
        self.reset.hide()
        self._loading = self._replacing = False
        self.document().contentsChange.connect(self._changed_range)
        self.textChanged.connect(self._changed)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "reset"):
            self.reset.move(self.viewport().geometry().right()+3, 5)

    def _erase(self):
        self.selectAll()
        self.insert("")
        self.setFocus()

    def _changed_range(self, at, removed, added):
        # QTextDocument positions count UTF-16 units, including a final
        # paragraph separator. Whole-line replacements release preset knobs.
        if not self._loading:
            self._replacing = bool(not at and removed and added >= self.document().characterCount()-1)

    def _changed(self):
        text = self.text()
        self.reset.setVisible(bool(text))
        replacing, self._replacing = self._replacing, False
        if not self._loading:
            self.edited.emit(text, replacing)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not event.modifiers() & Qt.ShiftModifier:
            event.accept()
            self.returnPressed.emit()
            return
        super().keyPressEvent(event)

    def text(self):
        return self.toPlainText().replace("\n", " ")

    def setText(self, text):
        self._loading = True
        try:
            self.setPlainText(text)
        finally:
            self._loading = False

    def insert(self, text):
        if text:
            self.insertPlainText(text)
        else:
            self.textCursor().removeSelectedText()

    def append_cue(self, cue):
        text = self.text()
        if cue.lower() not in text.lower():
            self.moveCursor(QTextCursor.End)
            separator = "" if not text.strip() else " " if text.rstrip()[-1] in ".,?!" else ". "
            self.insert(separator + cue + ".")
        self.setFocus()
