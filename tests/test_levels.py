"""Experience levels: help coverage, quick controls (macros) and what each level shows."""
import numpy as np

from sib_studio.core.effects import REGISTRY, process_chain, new_instance
from sib_studio.core import levels as L
from sib_studio.core.param_help import EFFECTS as HELP


def test_help_covers_every_effect_and_setting():
    for eid, d in REGISTRY.items():
        assert eid in HELP, eid
        for p in d.params:
            if p.kind != "hidden":
                assert p.key in HELP[eid]["params"], (eid, p.key)
                assert p.tip and len(p.tip) > 20, (eid, p.key)
                assert p.level in (0, 1, 2)


def test_macros_drive_real_settings_in_range_and_read_back():
    for eid, macros in L.MACROS.items():
        d = REGISTRY[eid]
        keys = {p.key: p for p in d.params}
        for m in macros:
            assert set(m.covers) <= set(keys), (eid, m.key)
            values = m.choices if m.kind == "choice" else [0.0, 25.0, 50.0, 75.0, 100.0]
            for v in values:
                params = d.defaults()
                upd = L.apply_macro(d, params, m, v)
                assert upd, (eid, m.key, v)
                for k, val in upd.items():
                    p = keys[k]
                    if p.kind == "int":
                        assert isinstance(val, int)
                    if p.kind in ("int", "float"):
                        assert p.min <= val <= p.max, (eid, k, val)
                params.update(upd)
                back = m.get(params)
                if m.kind == "choice":
                    assert back == v, (eid, m.key, v, back)
                else:
                    assert abs(back - v) <= 2, (eid, m.key, v, back)


def test_levels_scale_the_controls():
    total = {lv: 0 for lv in (0, 1, 2)}
    for eid, d in REGISTRY.items():
        shown = [len(L.macros_for(eid, lv)) + len(L.visible_params(d, lv)) for lv in (0, 1, 2)]
        assert shown[0] <= shown[1] <= shown[2] or eid in L.MACROS, (eid, shown)
        covered = {k for m in L.macros_for(eid, 0) for k in m.covers}
        assert not covered & {p.key for p in L.visible_params(d, 0)}, eid   # never both a knob and its parts
        assert len(L.visible_params(d, 0, show_all=True)) == len([p for p in d.params if p.kind != "hidden"])
        for lv in (0, 1, 2):
            total[lv] += shown[lv]
    assert total[0] < total[1] * 0.6 < total[2]
    assert all(L.effect_visible(d, 2) for d in REGISTRY.values())
    assert sum(L.effect_visible(d, 0) for d in REGISTRY.values()) < len(REGISTRY) / 2


def test_beginner_quick_controls_change_the_sound():
    sr = 44100
    x = (np.random.default_rng(0).standard_normal((sr, 2)) * 0.2).astype(np.float32)
    d = REGISTRY["compressor"]
    soft, hard = new_instance("compressor"), new_instance("compressor")
    amount = next(m for m in L.MACROS["compressor"] if m.key == "m_amount")
    soft["params"].update(L.apply_macro(d, soft["params"], amount, 0.0))
    hard["params"].update(L.apply_macro(d, hard["params"], amount, 100.0))
    for inst in (soft, hard):
        inst["params"]["auto_makeup"] = False
    ys, yh = process_chain(x, sr, [soft]), process_chain(x, sr, [hard])
    assert np.sqrt(np.mean(yh ** 2)) < np.sqrt(np.mean(ys ** 2)) * 0.8
