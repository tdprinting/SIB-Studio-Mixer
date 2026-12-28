"""Shared vocal treatment control for the lane and the insert rack."""
from __future__ import annotations

import math
from PySide6.QtCore import Qt, QVariantAnimation, QSize
from PySide6.QtGui import QPixmap, QPainter, QColor, QIcon
from PySide6.QtWidgets import QToolButton, QMenu

from . import glass, theme
from ..core import vocal_layers as layers


class VocalButton(QToolButton):
    def __init__(self, state, parent, track=None):
        super().__init__(parent)
        self.state = state
        self.track_id = None
        self.setObjectName("vocalEnhance")
        self.setAutoRaise(True)
        self.setFixedHeight(23)
        self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.setPopupMode(QToolButton.InstantPopup)
        self.setIconSize(QSize(16,16))
        self._menu = QMenu(self)
        self._menu.setToolTipsVisible(True)
        self._menu.aboutToShow.connect(self._populate)
        self.setMenu(self._menu)
        self.motion = QVariantAnimation(self)
        self.motion.setDuration(430)
        self.motion.setStartValue(0.)
        self.motion.setEndValue(1.)
        self.motion.valueChanged.connect(self._draw)
        state.vocal_layer_changed.connect(self._changed)
        state.track_modified.connect(self._sync)
        self.set_track(track)

    def track(self):
        p=self.state.project
        return p.track(self.track_id) if p and self.track_id else None

    def set_track(self,track):
        self.track_id=track.id if track and track.kind=="vocal" else None
        self.setVisible(self.track_id is not None)
        if self.track_id:
            self._sync(self.track_id)

    def _sync(self,tid):
        if tid!=self.track_id:
            return
        t=self.track()
        if t is None:
            return
        active=layers.current_layer(t.fx)
        self.setEnabled(not t.frozen)
        self.setText("Enhance" if not active else "Vocal FX")
        self.setAccessibleName("Enhance "+t.role+" vocal on "+t.name)
        tip="Unfreeze this track to edit it." if t.frozen else (
            "Choose a sound for this "+t.role.lower()+" vocal. Manual inserts stay in your rack.")
        if active:
            tip+=f" Current treatment at {active[1]}%. Reapplying replaces its inserts, including edits."
        self.setToolTip(tip)
        self._draw(0.)

    def _changed(self,tid):
        if tid==self.track_id:
            self._sync(tid)
            if self.isVisible() and not glass.reduced_motion():
                self.motion.stop()
                self.motion.start()

    def _draw(self,phase):
        image=QPixmap(32,32)
        image.fill(Qt.transparent)
        p=QPainter(image)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        for i,h in enumerate((8,17,24,14,8)):
            swing=math.sin(math.pi*phase)*math.sin(phase*12+i*1.6)
            size=max(5,min(30,round(h+10*swing)))
            p.setBrush(QColor(theme.BLUE if i%2 else theme.TEXT))
            p.drawRoundedRect(2+i*6,(32-size)//2,4,size,2,2)
        p.end()
        image.setDevicePixelRatio(2.)
        self.setIcon(QIcon(image))

    def _populate(self):
        m=self._menu
        m.clear()
        t=self.track()
        if t is None or t.frozen:
            return
        self._bound=(self.state.project,t)
        prior=layers.current_layer(t.fx)
        amount=prior[1] if prior else 65
        m.addSection(t.role+" vocal")
        for opt in layers.options_for_role(t.role):
            a=m.addAction(opt.title)
            a.setToolTip(opt.description)
            a.setCheckable(True)
            a.setChecked(bool(prior and prior[0]==opt.id))
            a.triggered.connect(lambda checked=False,key=opt.id:self._apply(key,amount))
        if prior:
            m.addSeparator()
            strength=m.addMenu("Amount · "+str(amount)+"%")
            for value,title in ((35,"Light"),(65,"Balanced"),(95,"Bold")):
                a=strength.addAction(f"{title}   {value}%")
                a.setCheckable(True)
                a.setChecked(value==amount)
                a.triggered.connect(lambda checked=False,n=value:self._apply(prior[0],n))
            off=any(inst.get("_layer_off") for inst in t.fx)
            m.addAction("Hear treatment" if off else "Bypass treatment",self._compare)
            m.addAction("Remove treatment",lambda:self._apply(None))
        if t.fx_bypass:
            m.addSeparator()
            m.addAction("Track FX are bypassed").setEnabled(False)

    def _commit(self,label,fx):
        project,t=self._bound
        if self.state.project is not project or project.track(t.id) is not t or t.frozen:
            return
        self.state.set_current_track(t.id)
        self.state.push_undo(label)
        t.fx=fx
        self.state.fx_live.emit(t.id)
        self.state.modified([t.id])
        self.state.vocal_layer_changed.emit(t.id)
        self.state.status.emit(t.name+" · "+label+(" · Track FX bypassed" if t.fx_bypass else ""))

    def _apply(self,key,amount=65):
        _,t=self._bound
        label="Remove vocal treatment" if key is None else f"Enhance {t.role} · {amount}%"
        self._commit(label,layers.apply_layer(t.fx,key,amount))

    def _compare(self):
        _,t=self._bound
        restore=any(e.get("_layer_off") for e in t.fx)
        fx=[]
        for e in t.fx:
            if e.get("vocal_layer"):
                e=e.copy()
                if restore:
                    if e.pop("_layer_off",False):
                        e["enabled"]=True
                elif e.get("enabled",True):
                    e.update(enabled=False,_layer_off=True)
            fx.append(e)
        self._commit("Hear treatment" if restore else "Bypass treatment",fx)
