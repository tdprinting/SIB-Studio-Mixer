"""Choose a reference and switch the playback monitor between it and the mix."""
from __future__ import annotations

from PySide6.QtWidgets import QMenu, QToolButton

from ..core import reference
from .dialogs import settings
from .widgets import fmt_time
from .workers import run_task


TIP = "Switch between your mix and the selected reference at the same timeline position."


def _source_key(track):
    if track is None:
        return None
    return track.id, tuple((c.file_id, c.start, c.length, c.src_in, c.gain_db, c.fade_in, c.fade_out, c.muted)
                           for c in track.clips)


class ReferenceController:
    def __init__(self, studio):
        self.studio = studio
        self.chosen_id = None
        self._revision = 0
        self._task = self._media = self._ready = self._active_key = None
        self.action = studio._act("Hear reference track (A/B)", self.switch, checkable=True, tip=TIP)
        self.action.setIconText("REF")
        self.match = studio._act("Match loudness", self._match_changed, checkable=True,
                                 tip="Use the time selection, loop, or a short excerpt near the playhead.")
        self.match.setChecked(settings().value("audio/reference_match", True, bool))
        self.refresh = studio._act("Recalculate level match", self._recalculate)
        self.jump = studio._act("Go to reference start", self._go_to_start)
        self.menu = QMenu("Reference A/B", studio)
        self.menu.addAction(self.action)
        self.sources = self.menu.addMenu("Reference source")
        self.menu.addAction(self.jump)
        self.menu.addSeparator()
        self.menu.addAction(self.match)
        self.menu.addAction(self.refresh)
        self.menu.aboutToShow.connect(self._update_menu)

    def bind_button(self, button):
        button.setMenu(self.menu)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)

    def tracks(self):
        project = self.studio.state.project
        if project is None:
            return []
        return [t for t in project.reference_tracks() if any(not c.muted and c.length > 0 for c in t.clips)]

    def selected_track(self):
        tracks = self.tracks()
        return next((track for track in tracks if track.id == self.chosen_id), tracks[0] if tracks else None)

    def _update_menu(self):
        self.sources.clear()
        track = self.selected_track()
        idle = not self.studio.engine.recording
        if track is None:
            self.sources.addAction("No reference audio").setEnabled(False)
        for candidate in self.tracks():
            item = self.sources.addAction(candidate.name.replace("&", "&&"))
            item.setCheckable(True)
            item.setChecked(candidate is track)
            item.triggered.connect(lambda _checked=False, tid=candidate.id: self.choose(tid))
        self.sources.setEnabled(idle)
        self.jump.setEnabled(idle and track is not None)
        self.refresh.setEnabled(idle and track is not None and self.match.isChecked())

    def choose(self, tid):
        if self.chosen_id == tid:
            return
        self.chosen_id = tid
        if self.action.isChecked():
            self.switch(True)

    def _go_to_start(self):
        track = self.selected_track()
        if track is not None and not self.studio.engine.recording:
            self.studio._seek(max(0, min(c.start for c in track.clips if not c.muted and c.length > 0)))

    def _recalculate(self):
        self._ready = None
        self.action.setChecked(True)
        self.switch(True)

    def _match_changed(self, on):
        settings().setValue("audio/reference_match", on)
        if self.action.isChecked():
            self.switch(True)

    def reset(self):
        self.chosen_id = None
        self._media = self._ready = None
        self.clear()

    def _cancel(self):
        if self._task is not None:
            self._task.cancelled = True
            self._task = None

    def clear(self, message=None):
        self._cancel()
        self._active_key = None
        self.studio.engine.set_reference_monitor(None)
        self.action.setChecked(False)
        self.action.setIconText("REF")
        self.action.setToolTip(TIP)
        if message:
            self.studio.state.status.emit(message)

    def audio_changed(self, tid=None):
        project = self.studio.state.project
        if project is None:
            return
        track = project.track(tid) if tid else None
        if self._active_key is not None and _source_key(self.selected_track()) != self._active_key:
            self.clear("Reference audio changed · Hearing your mix.")
        if track is None or track.kind != "reference":
            self._revision += 1
            if self._task is not None and self.match.isChecked():
                self.clear("Mix changed while matching · Use REF to measure again.")

    def _span(self):
        state = self.studio.state
        return state.range() if state.has_range else self.studio.engine.active_loop

    def _mode(self):
        if not self.match.isChecked():
            return "original"
        if self.studio.ab_dry:
            return "dry"
        engine = self.studio.engine
        if engine.playing:
            return "master" if engine.master_buffer is not None else "mix"
        return "master" if self.studio.a_master_prev.isChecked() else "mix"

    def switch(self, on):
        studio, engine = self.studio, self.studio.engine
        if not on:
            self.clear("Hearing your mix.")
            return
        if engine.recording or studio._rehearsal is not None:
            self.clear("Reference A/B is available during mix playback.")
            return
        if studio._busy:
            self.clear("Wait for the transport to finish preparing before comparing a reference.")
            return
        track = self.selected_track()
        if track is None:
            self.clear("Import a finished song with Mix > Import reference track.")
            return
        self._cancel()
        project = studio.state.project
        source = self._active_key = _source_key(track)
        mode, span = self._mode(), self._span()
        position = engine.pos if engine.playing else studio.state.playhead
        # Keep the same calibration on repeated A/B presses as playback advances.
        key = (source, mode, span, self._revision) if mode != "original" else (source, mode)
        if self._ready is not None and self._ready[0] == key:
            self._activate(track, mode, self._ready[1])
            return

        engine.set_reference_monitor(None)
        self.action.setIconText("REF…")
        self.action.setToolTip("Preparing the selected reference. Press again to cancel.")
        studio.state.status.emit("Preparing reference…")
        cached = self._media[1] if self._media is not None and self._media[0] == source else None
        master = engine.master_buffer if engine.playing and mode == "master" else None
        view = reference.snapshot(project)
        source_track = view.track(track.id)

        def job(task):
            cancel = lambda: task.cancelled
            media = cached if cached is not None else reference.render_audio(view, source_track, cancel)
            return reference.prepare_monitor(view, media, span, position, mode, master_buffer=master, cancel=cancel)

        def done(monitor):
            if self._task is task and studio.state.project is project and self.action.isChecked():
                self._task = None
                self._media = (source, monitor.audio)
                self._ready = (key, monitor)
                self._activate(track, mode, monitor)

        def failed(trace):
            if self._task is task:
                line = trace.strip().splitlines()[-1]
                detail = line.partition(": ")[2] or line
                self.clear(f"Couldn’t prepare the reference. {detail}")

        task = self._task = run_task(job, done, failed)

    def _activate(self, track, mode, monitor):
        engine = self.studio.engine
        media = monitor.audio
        if engine.playing and not media.offset <= engine.pos < media.end:
            self.clear(f"Reference audio starts at {fmt_time(media.offset, engine.sr)} and ends at "
                       f"{fmt_time(media.end, engine.sr)}. Move the playhead into that range to compare.")
            return
        engine.set_reference_monitor(monitor)
        self.action.setIconText("REF")
        label = "Hearing" if engine.playing else "Selected"
        message = f"{label} {track.name} · {monitor.gain_db:+.1f} dB monitor trim"
        if monitor.mix_lufs is not None:
            message += f" · Mix {monitor.mix_lufs:.1f} LUFS / Ref {monitor.reference_lufs:.1f} LUFS"
        elif mode != "original":
            message += " · Choose an overlap with audio in both sources to match levels"
        self.action.setToolTip(f"{message}. Press REF to hear your mix.")
        self.studio.state.status.emit(message)

    def play_position(self, position):
        engine = self.studio.engine
        monitor = engine.reference_monitor
        if monitor is None:
            return position
        low, high = max(0, monitor.audio.offset), monitor.audio.end
        if engine.active_loop is not None:
            first, end = engine.active_loop
            if end <= low or high <= first:
                self.clear("The reference is outside the loop · Hearing your mix.")
                return position
            low, high = max(low, first), min(high, end)
        return position if low <= position < high else low
