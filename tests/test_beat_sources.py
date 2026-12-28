"""Beat Sources: normalization, 7 free sources, licence policy, sidecars, library import, zip handling. No network."""
import io
import json
import os
import zipfile

import numpy as np
import pytest
import soundfile as sf

from sib_studio.core import beat_sources as bs

OV = {"id": "abc", "title": "Chill beat", "foreign_landing_url": "https://freesound.org/x",
      "url": "https://cdn.freesound.org/previews/1.mp3", "creator": "klaudux", "license": "cc0",
      "license_version": "1.0", "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
      "source": "freesound", "genres": None, "tags": [{"name": "hip"}, {"name": "beat"}],
      "duration": 133303, "attribution": "\"Chill beat\" by klaudux is marked with CC0 1.0."}

CCM = {"upload_id": 71277, "upload_name": "Dirt", "user_name": "Robbero", "user_real_name": "Robbero",
       "file_page_url": "https://ccmixter.org/files/Robbero/71277",
       "license_url": "https://creativecommons.org/licenses/by/4.0/",
       "upload_extra": {"usertags": "hip_hop,instrumental", "bpm": 90},
       "files": [{"download_url": "https://ccmixter.org/content/Robbero/d.mp3",
                  "file_format_info": {"media-type": "audio", "ps": "3:12"}}]}

IA_DOC = {"identifier": "fma-hiphop-1", "title": "Dusty Boom Bap", "creator": "DJ Sample",
          "licenseurl": "https://creativecommons.org/licenses/by/4.0/",
          "subject": ["Hip-Hop", "Instrumental"], "runtime": "2:40"}
IA_META = {"files": [{"name": "dusty_64kb.mp3", "size": "200000", "length": "160"},
                     {"name": "dusty_full.mp3", "size": "4500000", "length": "2:40"}]}

AUDIUS_CC = {"id": "tr1", "title": "Night Trap", "duration": 145, "bpm": 140, "genre": "Hip-Hop/Rap",
             "mood": "Dark", "is_downloadable": True, "download": {"is_downloadable": True, "requires_follow": False},
             "license": "CC BY 4.0", "permalink": "/prod/night-trap",
             "user": {"name": "ProdX", "handle": "prodx"}}
AUDIUS_FREE_ONLY = {"id": "tr2", "title": "Freebie Bounce", "duration": 120, "bpm": 130, "genre": "Trap",
                    "is_downloadable": True, "download": {"is_downloadable": True, "requires_follow": False},
                    "license": "", "permalink": "/prod/freebie", "user": {"name": "ProdY"}}
AUDIUS_LOCKED = {"id": "tr3", "title": "Locked", "duration": 120, "is_downloadable": True,
                 "download": {"is_downloadable": True, "requires_follow": True}, "user": {"name": "ProdZ"}}

INCOMPETECH_ITEM = {"uuid": "u1", "title": "Urban Groove", "filename": "Urban_Groove.mp3",
                    "length": "2:30", "bpm": 92, "genre": "Hip Hop", "feel": "Grooving, Dark",
                    "instruments": "Drums, Bass, Keys", "description": "Boom bap hip hop beat"}

WIKI_PAGE = {
    "pageid": 999,
    "title": "File:Dark_Trap_Loop.ogg",
    "imageinfo": [{
        "url": "https://upload.wikimedia.org/wikipedia/commons/a/ab/Dark_Trap_Loop.ogg?utm_source=commons.wikimedia.org&utm_campaign=imageinfo",
        "descriptionurl": "https://commons.wikimedia.org/wiki/File:Dark_Trap_Loop.ogg",
        "duration": 64.5,
        "extmetadata": {
            "LicenseShortName": {"value": "CC BY-SA 4.0"},
            "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/4.0"},
            "Artist": {"value": "<a href='https://example.com'>WikiProducer</a>"},
            "Categories": {"value": "Hip hop|Instrumentals"},
        },
    }],
}


def test_openverse_normalize():
    b = bs.normalize_openverse(OV)
    assert (b.source, b.title, b.artist, b.license, b.use) == ("freesound", "Chill beat", "klaudux", "cc0", bs.FREE)
    assert b.duration_s == 133.3 and "hip" in b.tags and b.audio_url.endswith("1.mp3")
    assert bs.normalize_openverse({"title": "x"}) is None          # no audio url


def test_ccmixter_normalize():
    b = bs.normalize_ccmixter(CCM)
    assert b.source == "ccmixter" and b.license == "by" and b.use == bs.FREE
    assert b.bpm == 90 and b.duration_s == 192 and b.audio_url.endswith("d.mp3")
    assert "Robbero" in b.attribution and b.license_url
    assert bs.normalize_ccmixter({"files": []}) is None


def test_new_sources_normalize():
    ia = bs.normalize_archive(IA_DOC, IA_META, source_name="fma")
    assert ia is not None and ia.source == "fma" and ia.use == bs.FREE
    assert ia.audio_url.endswith("/fma-hiphop-1/dusty_full.mp3") and ia.duration_s == 160.0

    a1 = bs.normalize_audius(AUDIUS_CC)
    assert a1 is not None and a1.use == bs.FREE and a1.bpm == 140 and "/tr1/stream" in a1.audio_url
    a2 = bs.normalize_audius(AUDIUS_FREE_ONLY)
    assert a2 is not None and a2.use == bs.NONPROFIT and a2.license == "audius-free"
    assert bs.normalize_audius(AUDIUS_LOCKED) is None

    inc = bs.normalize_incompetech(INCOMPETECH_ITEM)
    assert inc is not None and inc.use == bs.FREE and inc.bpm == 92 and inc.duration_s == 150.0
    assert inc.audio_url.endswith("Urban_Groove.mp3")

    wk = bs.normalize_wikimedia(WIKI_PAGE)
    assert wk is not None and wk.use == bs.FREE and wk.artist == "WikiProducer"
    assert wk.title == "Dark Trap Loop" and wk.duration_s == 64.5


@pytest.mark.parametrize("code,use", [("cc0", bs.FREE), ("pdm", bs.FREE), ("by", bs.FREE), ("by-sa", bs.FREE),
                                      ("by-nc", bs.NONPROFIT), ("by-nc-sa", bs.NONPROFIT),
                                      ("audius-free", bs.NONPROFIT),
                                      ("by-nd", bs.BLOCKED), ("by-nc-nd", bs.BLOCKED), ("", bs.BLOCKED),
                                      ("sampling+", bs.BLOCKED)])
def test_license_policy(code, use):
    assert bs.use_for_license(code) == use


def test_credit_and_url_parsing():
    assert bs.needs_credit("by") and bs.needs_credit("by-sa")
    assert not bs.needs_credit("cc0") and not bs.needs_credit("pdm")
    assert bs.normalize_license("", "http://creativecommons.org/licenses/by-nc-nd/3.0/") == "by-nc-nd"
    assert bs.normalize_license("", "https://creativecommons.org/publicdomain/mark/1.0/") == "pdm"
    assert bs.normalize_license("CC BY-SA 4.0") == "by-sa"
    assert bs.normalize_license("Creative Commons Attribution 4.0") == "by"
    assert bs.normalize_license("All Rights Reserved") == ""


def test_filter_hides_nd_and_nc_when_free_only():
    mk = lambda code: bs.FreeBeat("s", code, code, "a", "", "u", license=code, use=bs.use_for_license(code))
    allb = [mk(c) for c in ("cc0", "by", "by-nc", "audius-free", "by-nd")]
    assert [b.license for b in bs.filter_beats(allb, True)] == ["cc0", "by"]
    assert [b.license for b in bs.filter_beats(allb, False)] == ["cc0", "by", "by-nc", "audius-free"]   # ND never shown


def test_search_uses_mocked_network(monkeypatch):
    bs.clear_cache()
    calls = []

    def fake(url):
        calls.append(url)
        if "openverse" in url:
            return {"results": [OV, dict(OV, id="nd", title="ND one", license="by-nd", license_url="")]}
        if "ccmixter" in url:
            return [CCM]
        if "archive.org/advancedsearch.php" in url:
            if "freemusicarchive" in url:
                return {"response": {"docs": [IA_DOC]}}
            return {"response": {"docs": []}}
        if "archive.org/metadata/" in url:
            return IA_META
        if "api.audius.co" in url:
            return {"data": [AUDIUS_CC, AUDIUS_FREE_ONLY, AUDIUS_LOCKED]}
        if "incompetech.com" in url:
            return [INCOMPETECH_ITEM]
        if "wikimedia.org" in url:
            return {"query": {"pages": [WIKI_PAGE]}}
        return {}

    monkeypatch.setattr(bs, "_get_json", fake)
    beats, errs = bs.search("boom bap", "all", True)
    assert not errs
    titles = {b.title for b in beats}
    assert {"Chill beat", "Dirt", "Dusty Boom Bap", "Night Trap", "Urban Groove", "Dark Trap Loop"} <= titles
    assert "Freebie Bounce" not in titles      # filtered out when free_only=True
    assert any("lic=open" in c for c in calls)

    # Turning off free_only reveals Audius artist free downloads too
    bs.clear_cache()
    beats_all, _ = bs.search("boom bap", "audius", False)
    assert {b.title for b in beats_all} == {"Night Trap", "Freebie Bounce"}


def test_search_offline_is_friendly(monkeypatch):
    bs.clear_cache()
    def boom(url):
        raise bs.SourceError("Couldn't reach the internet.")
    monkeypatch.setattr(bs, "_get_json", boom)
    beats, errs = bs.search("x")
    assert beats == [] and len(errs) == len(bs.SOURCES)


def test_sidecar_and_free_download(tmp_path, monkeypatch):
    class R(io.BytesIO):
        headers = {"Content-Length": "5"}
        def __enter__(self): return self
        def __exit__(self, *a): pass
    monkeypatch.setattr(bs.urllib.request, "urlopen", lambda req, timeout=0: R(b"audio"))
    b = bs.normalize_ccmixter(CCM)
    p = bs.download_free_beat(b, root=str(tmp_path))
    assert p.startswith(str(tmp_path / "Free beats" / "ccmixter")) and open(p, "rb").read() == b"audio"
    side = json.load(open(p + ".license.json", encoding="utf-8"))
    assert side["license_code"] == "by" and side["credit_required"] and "Robbero" in side["attribution"]
    nd = bs.FreeBeat("s", "1", "t", "a", "", "http://x/a.mp3", license="by-nd", use=bs.BLOCKED)
    with pytest.raises(bs.SourceError):
        bs.download_free_beat(nd, root=str(tmp_path))


def test_download_to_library(tmp_path, monkeypatch):
    from sib_studio.core import beats as lib
    monkeypatch.setattr(lib, "library_dir", lambda: str(tmp_path))
    buf = io.BytesIO()
    sf.write(buf, np.zeros((22050, 2), np.float32), 22050, format="WAV")
    wav_bytes = buf.getvalue()

    class R(io.BytesIO):
        headers = {"Content-Length": str(len(wav_bytes))}
        def __enter__(self): return self
        def __exit__(self, *a): pass

    monkeypatch.setattr(bs.urllib.request, "urlopen", lambda req, timeout=0: R(wav_bytes))
    b = bs.FreeBeat("incompetech", "u1", "Urban Groove", "Kevin MacLeod", "https://incompetech.com",
                    "https://incompetech.com/Urban_Groove.wav", duration_s=150.0, bpm=92.0,
                    tags=["Hip Hop"], license="by", use=bs.FREE)
    path, meta = bs.download_to_library(b, root=str(tmp_path), analyse=False)
    assert os.path.exists(path) and os.path.exists(path + ".license.json")
    assert meta["name"] == "Urban Groove" and meta["producer"] == "Kevin MacLeod" and meta["bpm"] == 92.0


def _zip(path, names):
    with zipfile.ZipFile(path, "w") as z:
        for n in names:
            z.writestr(n, b"x")


def test_zip_extraction_and_sidecars(tmp_path):
    z = tmp_path / "beat.zip"
    _zip(z, ["Beat/mix.wav", "Beat/stems/drums.wav", "Beat/readme.txt", "../evil.wav"])
    out = bs.process_store_download(str(z), str(tmp_path / "Jee Juh"), "Jee Juh store",
                                    "https://www.jeejuh.com/x", bs.JEEJUH_LICENSE)
    names = sorted(os.path.basename(p) for p in out)
    assert names == ["drums.wav", "mix.wav"]
    assert not (tmp_path / "evil.wav").exists() and not (tmp_path / "Jee Juh" / "evil.wav").exists()
    side = json.load(open(out[0] + ".license.json", encoding="utf-8"))
    assert side["source"] == "Jee Juh store" and "Prod. by Jee Juh" in side["license"]
    assert side["page_url"] == "https://www.jeejuh.com/x" and side["date"]


def test_plain_file_moved_and_non_audio_rejected(tmp_path):
    f = tmp_path / "song.mp3"
    f.write_bytes(b"x")
    out = bs.process_store_download(str(f), str(tmp_path / "d"), "SoundCloud", "u", bs.SOUNDCLOUD_LICENSE)
    assert os.path.exists(out[0]) and not f.exists() and os.path.exists(out[0] + ".license.json")
    t = tmp_path / "a.exe"
    t.write_bytes(b"x")
    with pytest.raises(bs.SourceError):
        bs.process_store_download(str(t), str(tmp_path / "d"), "s", "u", "n")
