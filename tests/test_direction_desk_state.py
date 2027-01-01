"""Run the actual desktop handlers with inert controls and a deferred worker.

No Qt, audio engine, project, filesystem settings or worker threads are started.
"""
import ast
from pathlib import Path
from types import SimpleNamespace as NS
import sys
import unittest
from unittest.mock import MagicMock, patch


def load_handlers():
    path = Path(sys.argv.pop(1) if __name__ == "__main__" and len(sys.argv) == 2 and sys.argv[1].endswith(".py")
                else "sib_studio/gui/direction_desk.py")
    tree = ast.parse(path.read_text(encoding="utf-8"))
    tree.body = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "DirectionDesk"]
    context = dict(QWidget=object, __package__="desk_test.gui", _job=None, Qt=NS(ToolTipRole=0),
                   compare=NS(shared=lambda _: [], passages=lambda _: {}, runs=lambda _: {}))

    def enqueue(fn, done, fail, progress, generation, kind, *args):
        return NS(signals=object(), done=done, fail=fail, generation=generation, kind=kind, cancelled=False)

    context["run_task"] = enqueue
    exec(compile(tree, str(path), "exec"), context)
    return context["DirectionDesk"]


Desk = load_handlers()


class TestDirectionState(unittest.TestCase):
    def setUp(self):
        desk = self.desk = Desk.__new__(Desk)
        self.gain = 1.
        desk.host = NS(plan={"title": "Test"}, _take_ref=None, sr=24000, _busy_now=False,
                       _gains=lambda: {"bass": self.gain}, _mixer=lambda: {})
        desk._turn = 0
        desk._verified = desk._identity = desk._task = desk._ideas_task = None
        desk._playing = False
        desk.isHidden = lambda: False
        for key in ["edit", "result", "inspect", "preview", "apply", "dismiss", "undo",
                    "ideas", "chart", "passage", "monitor", "mix_check", "history", "observations"]:
            setattr(desk, key, MagicMock())
        desk.edit.text.return_value = "bring my melody forward"
        desk.passage.currentText.return_value = ""
        desk.passage.count.return_value = 0
        desk.ideas.count.return_value = 3
        package = NS(engine=NS(sections=lambda _: []))
        modules = patch.dict(sys.modules, {"desk_test.core.beatgen": package})
        modules.start()
        self.addCleanup(modules.stop)
        desk.refresh()
        self.ideas = desk._ideas_task or desk._task

    def finish(self, task):
        self.desk.sender = lambda: task.signals
        data = (dict(map={"levels": []}, observations=["A"], suggestions=[], history=["One"])
                if task.kind == "ideas" else dict(label="Lead", detail="2 dB"))
        task.done((task.generation, task.kind, data))

    def test_typing_does_not_lose_map_or_history(self):
        d = self.desk
        d._invalidate()
        self.finish(self.ideas)
        d.history.show.assert_called_once()
        d.chart.load.assert_called_with({"levels": []})
        d.apply.show.assert_not_called()

    def test_ideas_finishing_during_check_do_not_cancel_the_new_check(self):
        d = self.desk
        d.check()
        check = d._task
        self.finish(self.ideas)
        d.history.show.assert_called_once()
        self.assertIs(d._task, check)
        self.finish(check)
        self.assertTrue(d._ready())
        d.dismiss.show.assert_called_once()
        d._invalidate()
        self.assertFalse(d._ready())

    def test_old_ideas_cannot_overwrite_the_new_take(self):
        d = self.desk
        d.host.plan = {"title": "New"}
        d.refresh()
        replacement = d._ideas_task or d._task
        self.finish(self.ideas)
        d.history.show.assert_not_called()
        self.finish(replacement)
        d.history.show.assert_called_once()

    def test_mixer_change_keeps_request_and_invalidates_the_review(self):
        d = self.desk
        d.check()
        self.finish(d._task)
        self.gain = .7
        d.edit.clear.reset_mock()
        d.refresh(keep_request=True)
        self.assertFalse(d._ready())
        d.edit.clear.assert_not_called()
        d.result.setText.assert_called_with("The mix changed. Check this edit again.")
        d.apply.hide.assert_called()

    def test_stale_result_warns_visibly_and_does_not_commit(self):
        d = self.desk
        d.check()
        self.finish(d._task)
        self.gain = .7
        d.result.show.reset_mock()
        d.commit()
        d.result.show.assert_called_once()
        self.assertFalse(d._ready())

    def test_mixer_invalidation_beats_a_late_check(self):
        d = self.desk
        d.check()
        check = d._task
        self.gain = .6
        d.refresh(keep_request=True)
        self.finish(check)
        self.assertFalse(d._ready())
        d.apply.show.assert_not_called()


if __name__ == "__main__":
    unittest.main()
