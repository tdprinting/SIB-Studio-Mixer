"""Checks for the C5 dynamics, electric guitar alternate picks and mobile map."""
from io import BytesIO
import json
from zipfile import ZipFile

import numpy as np
import soundfile as sf

from sib_studio.core.beatgen import session, studio_players
from tools import build_session_colors as builder


def test_color_pack_matches_pinned_sessions_and_notices():
    path = studio_players.COLORS
    assert path.stat().st_size < 15_000_000
    with ZipFile(path) as bank:
        index = json.loads(bank.read("index.json"))
        source = json.loads(bank.read("sources.json"))
        assert set(index) == {"c5grand", "bridgegtr"}
        assert len(index["c5grand"]) == 72
        assert len(index["bridgegtr"]) == 120
        assert b"Attribution 3.0" in bank.read("piano/LICENSE")
        assert b"CC0" in bank.read("guitar/LICENSE.txt")
        notes = bank.read("SESSION_COLORS.md").decode("utf8")
        assert "Alexander Holm" in notes and "FreePats" in notes
        assert "kinwie" in notes.lower()
        unique = set()
        for family, name in builder.GROUPS.items():
            repo, rev, digest = builder.PINS[family]
            info = source["recordings"][name]
            assert info["source"] == f"https://github.com/{repo}/tree/{rev}"
            assert source["revisions"][info["source"]] == digest
            assert rev in notes and len(info["preparation"]) == len(index[name])
            rows = list(builder.zones(family))
            assert info["takes"] == [[p, k, level] for k, level, p in rows]
            for (key, level, file), (want, layer, _) in zip(index[name], rows, strict=True):
                assert (key, level) == (want, layer)
                assert file.startswith(f"colors/{name}/") and file not in unique
                unique.add(file)
                raw = session._sample_bytes(file)
                assert raw == bank.read(file)
                y, sr = sf.read(BytesIO(raw))
                assert y.ndim == 1 and sr == 24000 and len(y) >= sr
                assert np.isfinite(y).all() and y[0] == y[-1] == 0
                peak = np.max(abs(y))
                assert .05 < peak <= .90
                assert np.argmax(abs(y) >= peak*.15) < .004*sr
        assert {f for f in bank.namelist() if f.endswith(".flac")} == unique


def test_color_dynamics_round_robin_and_audition():
    index = session._load_zones(studio_players.COLORS)
    assert set(index["c5grand"]) == set(range(30, 100, 3))
    for key, levels in index["c5grand"].items():
        for v, expected in [(63, 0), (64, 1), (93, 1), (94, 2)]:
            assert studio_players.take("c5grand", key, v, {}, index) == (key, levels[expected][0])
    for key, levels in index["bridgegtr"].items():
        assert set(levels) == ({0, 1} if key <= 64 else {0})
        for hard in (False, True):
            calls = {}
            files = [session._stroke("bridgegtr", key, hard, calls, index) for _ in range(5)]
            assert files[:4] == levels[int(hard and key <= 64)] and files[4] == files[0]
    for name in index:
        events = [(0., 61, 64, .16, None), (.28, 61, 95, .20, None)]
        pcm = session.play(name, events, 24000, 18000, expressive=True, natural=True)
        assert np.isfinite(pcm).all()
        assert min(np.std(pcm[:3000]), np.std(pcm[7000:10000])) > .001
