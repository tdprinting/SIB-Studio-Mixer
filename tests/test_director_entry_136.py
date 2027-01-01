from types import SimpleNamespace

from sib_studio.core.beatgen import director_entry


def setup_row():
    p = dict(palette='session', design=dict(session_mix=1),
             director=dict(staging={'version': 1}, source='library', groove=True))
    row = [(0, 'kick', 96), (0, 'hat', 66), (2, 'hat', 64),
           (4, 'clap', 101), (4, 'hat', 58), (6, 'hat', 64),
           (8, 'hat', 72), (12, 'clap', 102), (12, 'hat', 66), (14, 'openhat', 86)]
    g = dict(hat=[.12]*16)
    g['hat'][4] = g['hat'][12] = .65
    g['hat'][6] = .43
    g['hat'][7] = .56
    g['hat'][9] = .50
    return p, row, g, (4, 12), SimpleNamespace(i=2, visit=0, last=False), (1., (7, 9))


def test_preserve_count_and_backbeat():
    args = setup_row()
    row = args[1][:]
    after = director_entry.move(*args)
    assert after == director_entry.move(*args)
    assert args[1] == row and len(row) == len(after)
    assert all(n in after for n in row if n[1] != 'hat')
    assert (7, 'snare', 72) in after and (9, 'hat', 66) in after
    assert len({t for t, k, v in after}) >= len({t for t, k, v in row})
    assert after == sorted(after, key=lambda n: n[0])
    assert director_entry.move(args[0], row, args[2], args[3], args[4], None)[5:] == [
        (6, 'hat', 64), (7, 'hat', 72), (12, 'clap', 102), (12, 'hat', 66), (14, 'openhat', 86)]


def test_dont_overwrite_custom_or_old_kit():
    for key, value in [('palette', 'classic'), ('kit_source', 'user'), ('humanize', 0),
                       ('treatment', {'enabled': False}), ('design', {}),
                       ('design', dict(session_mix=1, hand_mic='soft'))]:
        args = setup_row()
        args[0][key] = value
        assert director_entry.move(*args) == args[1]
    for key, value in [('source', 'generated'), ('staging', None), ('preserve', True),
                       ('mode', 'classic'), ('groove', None)]:
        args = setup_row()
        args[0]['director'][key] = value
        assert director_entry.move(*args) == args[1]


def test_quiet_and_occupied():
    args = setup_row()
    args[1].extend([(6.5, 'hat', 46), (9, 'perc', 70)])
    assert director_entry.move(*args) == args[1]
    args = setup_row()
    args[1].remove((4, 'clap', 101))
    assert director_entry.move(*args) == args[1]
    args = setup_row()
    args[2]['hat'][:] = [.12]*16
    assert director_entry.move(*args) == args[1]


def test_keep_last_bar_light_and_save_roll():
    args = setup_row()
    args[4].last = True
    args[1].append((8.5, 'hat', 56))
    new = director_entry.move(*args)
    assert (8, 'hat', 72) in new and (8.5, 'hat', 56) in new
    assert len(new) == len(args[1])
    assert sum(n not in args[1] for n in new) == 1
