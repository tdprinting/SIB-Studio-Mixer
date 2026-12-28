"""Beat Sources: free-to-use instrumentals + helpers for beats bought from Jee Juh. No Qt in here.

Free beat sources (all open, documented, no API key needed):
  * Openverse audio API      https://api.openverse.org/v1/audio/        (Jamendo, Freesound, Wikimedia...)
  * ccMixter query API       https://ccmixter.org/api/query?f=json
  * Free Music Archive       Internet Archive collection:freemusicarchive (CC / Public Domain)
  * Internet Archive         https://archive.org/advancedsearch.php     (CC / Public Domain audio)
  * Audius public API        https://api.audius.co/v1/tracks/search     (artist-enabled free downloads)
  * Incompetech catalog      https://incompetech.com/music/royalty-free/pieces.json  (CC-BY 4.0)
  * Wikimedia Commons API    https://commons.wikimedia.org/w/api.php    (CC / Public Domain audio)

Licence policy (rapping over a beat is a derivative work, so ND is out):
  CC0 / PDM / CC-BY / CC-BY-SA  -> "free for profit"  (credit needed for BY / BY-SA)
  anything with NC / free-dl    -> "non-profit only"
  anything with ND, or unknown  -> "not allowed"      (hidden)
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

USER_AGENT = "SIB-Studio-Mixer/1.3 (+https://sibstudio.local)"
SEARCH_TIMEOUT_S = 10    # keep parallel multi-source searches snappy if one host is down
TIMEOUT_S = 15           # audio file downloads get a longer timeout
MIN_BEAT_S = 30          # shorter results are sound clips, not beats you can rap over
CACHE_TTL_S = 600
FREE = "free for profit"
NONPROFIT = "non-profit only"
BLOCKED = "not allowed"

JEEJUH_LICENSE = ("Jee Juh license (MP3/WAV/Tracked Out tier per your purchase). "
                  "Credit required: 'Prod. by Jee Juh'.")
SOUNDCLOUD_LICENSE = ("Downloaded from SoundCloud where the artist enabled downloads. "
                      "Check the track description for terms; credit Jee Juh.")
AUDIO_EXTS = (".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aif", ".aiff")

QUICK_SEARCHES = [
    ("Trap", "trap beat"),
    ("Boom Bap", "boom bap"),
    ("Lo-Fi", "lo-fi hip hop"),
    ("Drill", "drill beat"),
    ("R&B", "r&b instrumental"),
    ("West Coast", "west coast hip hop"),
    ("Afrobeats", "afrobeat instrumental"),
    ("Dark Piano", "dark piano beat"),
    ("Chill Guitar", "chill guitar beat"),
    ("Hip-Hop", "hip hop instrumental"),
]

# Extra free-beat websites users can browse inside the built-in browser tab
WEB_BEAT_SITES = [
    ("Jee Juh Store", "https://www.jeejuh.com", JEEJUH_LICENSE,
     "Browse, buy and download beats from Jee Juh — files drop straight into your Beat Library."),
    ("SoundCloud (Jee Juh)", "https://soundcloud.com/jeejuh/tracks", SOUNDCLOUD_LICENSE,
     "Only tracks where the artist enabled a Download button can be saved."),
    ("Free Music Archive", "https://freemusicarchive.org/genre/Instrumental",
     "Creative Commons beat from Free Music Archive. Check the track page for BY / NC / SA terms.",
     "Browse Free Music Archive instrumentals — click Download on any CC track to import it."),
    ("Looperman (Free Loops)", "https://www.looperman.com/loops",
     "Royalty-free loop from Looperman. Check Looperman terms for commercial use.",
     "Browse royalty-free loops and drum breaks on Looperman (free account required to download)."),
]


class SourceError(Exception):
    """Friendly, user-showable error."""


# --------------------------------------------------------------------------- licences
def normalize_license(code: str = "", url: str = "") -> str:
    """Return a canonical lowercase code like 'by-sa', 'cc0', 'pdm', 'by-nc-nd', 'audius-free' ('' if unknown)."""
    raw = (code or "").strip().lower()
    u = (url or "").lower()
    if "publicdomain/zero" in u or "cc0" in raw or "cc-0" in raw or "cc 0" in raw:
        return "cc0"
    if "publicdomain/mark" in u or "public domain" in raw or raw in ("pdm", "pd", "publicdomain", "public-domain"):
        return "pdm"
    m = re.search(r"/licenses/([a-z\-+]+)/", u)
    if m:
        return m.group(1)
    if raw == "audius-free":
        return "audius-free"
    if "all rights reserved" in raw or raw in ("copyright", "c", "proprietary"):
        return ""
    # Handle human-readable CC strings like "CC BY-SA 4.0", "Creative Commons Attribution-NonCommercial 3.0"
    cleaned = re.sub(r"\b\d+(?:\.\d+)*\b", "", raw)
    cleaned = cleaned.replace("creative commons", "").replace("unported", "").replace("international", "")
    cleaned = cleaned.replace("generic", "").replace("attribution", "by").replace("noncommercial", "nc")
    cleaned = cleaned.replace("non-commercial", "nc").replace("sharealike", "sa").replace("share-alike", "sa")
    cleaned = cleaned.replace("noderivs", "nd").replace("no-derivs", "nd").replace("noderivatives", "nd")
    cleaned = re.sub(r"[_\s]+", "-", cleaned).strip("-")
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    if cleaned.startswith("cc-"):
        cleaned = cleaned[3:]
    if cleaned in ("zero", "0"):
        return "cc0"
    if cleaned in ("by", "by-sa", "by-nc", "by-nc-sa", "by-nd", "by-nc-nd"):
        return cleaned
    if cleaned.startswith("sampling"):
        return cleaned
    # Fallback for already-short codes
    simple = raw.replace("_", "-").replace("cc-", "").strip("-")
    return simple if simple in ("by", "by-sa", "by-nc", "by-nc-sa", "by-nd", "by-nc-nd", "cc0", "pdm") else (
        simple if simple.startswith("sampling") else ""
    )


def use_for_license(code: str) -> str:
    c = (code or "").lower()
    if c in ("cc0", "pdm"):
        return FREE
    if c == "audius-free":
        return NONPROFIT
    if not c or "nd" in c.split("-") or c.startswith("sampling"):
        return BLOCKED
    if "nc" in c.split("-"):
        return NONPROFIT
    if c in ("by", "by-sa"):
        return FREE
    return BLOCKED


def needs_credit(code: str) -> bool:
    return (code or "").lower() not in ("cc0", "pdm", "")


def license_label(code: str) -> str:
    c = (code or "").lower()
    return {
        "cc0": "CC0",
        "pdm": "Public domain",
        "audius-free": "Free Download (check terms)",
    }.get(c, "CC " + c.upper() if c else "?")


# --------------------------------------------------------------------------- data
@dataclass
class FreeBeat:
    source: str
    id: str
    title: str
    artist: str
    page_url: str
    audio_url: str
    duration_s: float = 0.0
    bpm: float = 0.0
    key: str = ""
    tags: list = field(default_factory=list)
    license: str = ""
    license_version: str = ""
    license_url: str = ""
    attribution: str = ""
    use: str = BLOCKED

    def credit_line(self) -> str:
        if self.attribution:
            return self.attribution
        if not needs_credit(self.license):
            return "No credit required (but it's nice to give it)."
        return f'"{self.title}" by {self.artist or "unknown"} ({license_label(self.license)}) {self.page_url}'


def _fill_use(b: FreeBeat) -> FreeBeat:
    b.use = use_for_license(b.license)
    return b


def _strip_html(s: str) -> str:
    if not s:
        return ""
    txt = re.sub(r"<[^>]+>", " ", str(s))
    return re.sub(r"\s+", " ", html.unescape(txt)).strip()


def _mmss_to_s(s: str) -> float:
    if s is None or s == "":
        return 0.0
    if isinstance(s, (int, float)):
        return float(s)
    st = str(s).strip()
    try:
        return float(st)
    except ValueError:
        pass
    try:
        parts = [float(p) for p in st.split(":")]
    except ValueError:
        return 0.0
    out = 0.0
    for p in parts:
        out = out * 60.0 + p
    return round(out, 1)


def normalize_openverse(item: dict) -> FreeBeat | None:
    audio = item.get("url") or ""
    if not audio:
        return None
    lic = normalize_license(item.get("license", ""), item.get("license_url", ""))
    tags = [t.get("name", "") if isinstance(t, dict) else str(t) for t in (item.get("tags") or [])]
    tags += list(item.get("genres") or [])
    dur = (item.get("duration") or 0) / 1000.0          # Openverse gives milliseconds
    ver = str(item.get("license_version") or "")
    lurl = item.get("license_url") or ""
    title = item.get("title") or "Untitled"
    artist = item.get("creator") or ""
    attr = item.get("attribution") or ""
    b = FreeBeat(source=(item.get("source") or item.get("provider") or "openverse"),
                 id=str(item.get("id", "")), title=title, artist=artist,
                 page_url=item.get("foreign_landing_url") or "", audio_url=audio,
                 duration_s=round(dur, 1), tags=[t for t in tags if t][:12], license=lic,
                 license_version=ver, license_url=lurl, attribution=attr)
    return _fill_use(b)


def normalize_ccmixter(item: dict) -> FreeBeat | None:
    files = item.get("files") or []
    chosen = None
    for f in files:
        if (f.get("file_format_info") or {}).get("media-type") == "audio" and f.get("download_url", "").lower().endswith(".mp3"):
            chosen = f
            break
    if chosen is None:
        for f in files:
            if f.get("download_url", "").lower().endswith(AUDIO_EXTS):
                chosen = f
                break
    if chosen is None:
        return None
    extra = item.get("upload_extra") or {}
    lurl = item.get("license_url") or ""
    lic = normalize_license("", lurl)
    ver = ""
    m = re.search(r"/licenses/[a-z\-]+/([\d.]+)/", lurl)
    if m:
        ver = m.group(1)
    tags = [t.strip() for t in (extra.get("usertags") or "").split(",") if t.strip()]
    try:
        bpm = float(extra.get("bpm") or 0)
    except (TypeError, ValueError):
        bpm = 0.0
    title = item.get("upload_name") or "Untitled"
    artist = item.get("user_real_name") or item.get("user_name") or ""
    page = item.get("file_page_url") or ""
    attr = f'"{title}" by {artist} is licensed {license_label(lic)} {ver}. Source: {page} License: {lurl}'.replace("  ", " ")
    b = FreeBeat(source="ccmixter", id=str(item.get("upload_id", "")), title=title, artist=artist,
                 page_url=page, audio_url=chosen["download_url"],
                 duration_s=_mmss_to_s((chosen.get("file_format_info") or {}).get("ps", "")),
                 bpm=bpm, tags=tags[:12], license=lic, license_version=ver, license_url=lurl,
                 attribution=attr)
    return _fill_use(b)


def _pick_archive_audio(files: list) -> dict | None:
    """Pick the best playable audio file from an Internet Archive item's files list."""
    cands = []
    pref = {".mp3": 0, ".wav": 1, ".ogg": 2, ".flac": 3, ".m4a": 4, ".aif": 5, ".aiff": 5}
    for f in (files or []):
        name = f.get("name") or ""
        ext = os.path.splitext(name)[1].lower()
        if ext not in pref:
            continue
        if "_64kb" in name.lower() or "sample" in name.lower():
            score = 10 + pref[ext]
        else:
            score = pref[ext]
        try:
            size = int(f.get("size") or 0)
        except (TypeError, ValueError):
            size = 0
        # Prefer full-length original/derivative audio over tiny clips
        cands.append((score, -size, f))
    if not cands:
        return None
    cands.sort(key=lambda x: (x[0], x[1]))
    return cands[0][2]


def normalize_archive(doc: dict, meta: dict | None = None, source_name: str = "archive") -> FreeBeat | None:
    ident = doc.get("identifier") or ""
    if not ident:
        return None
    lurl = doc.get("licenseurl") or ""
    if isinstance(lurl, list):
        lurl = lurl[0] if lurl else ""
    lic = normalize_license("", lurl)
    if use_for_license(lic) == BLOCKED:
        return None
    chosen = _pick_archive_audio((meta or {}).get("files") or [])
    if not chosen:
        return None
    fname = chosen["name"]
    audio_url = f"https://archive.org/download/{urllib.parse.quote(ident)}/{urllib.parse.quote(fname)}"
    title = doc.get("title") or ident
    if isinstance(title, list):
        title = title[0] if title else ident
    artist = doc.get("creator") or ""
    if isinstance(artist, list):
        artist = ", ".join(str(a) for a in artist if a)
    subj = doc.get("subject") or []
    if isinstance(subj, str):
        tags = [t.strip() for t in re.split(r"[;,]", subj) if t.strip()]
    else:
        tags = [str(t).strip() for t in subj if str(t).strip()]
    dur = _mmss_to_s(chosen.get("length")) or _mmss_to_s(doc.get("runtime"))
    ver = ""
    m = re.search(r"/licenses/[a-z\-]+/([\d.]+)/", lurl)
    if m:
        ver = m.group(1)
    page = f"https://archive.org/details/{urllib.parse.quote(ident)}"
    attr = (f'"{title}" by {artist or "unknown"} ({license_label(lic)} {ver}). Source: {page}'
            .replace("  ", " "))
    b = FreeBeat(source=source_name, id=ident, title=str(title), artist=str(artist),
                 page_url=page, audio_url=audio_url, duration_s=dur,
                 tags=tags[:12], license=lic, license_version=ver, license_url=lurl,
                 attribution=attr)
    return _fill_use(b)


def normalize_audius(item: dict) -> FreeBeat | None:
    tid = str(item.get("id") or "")
    if not tid:
        return None
    dl = item.get("download") or {}
    is_dl = bool(item.get("is_downloadable") or dl.get("is_downloadable"))
    if not is_dl or dl.get("requires_follow"):
        return None
    raw_lic = item.get("license") or ""
    lic = normalize_license(raw_lic, "")
    if not lic:
        lic = "audius-free"
    user = item.get("user") or {}
    artist = user.get("name") or user.get("handle") or ""
    title = item.get("title") or "Untitled"
    perm = item.get("permalink") or ""
    page = ("https://audius.co" + perm) if perm.startswith("/") else (perm or f"https://audius.co/tracks/{tid}")
    audio_url = f"https://api.audius.co/v1/tracks/{urllib.parse.quote(tid)}/stream?app_name=SIBStudioMixer"
    tags = []
    for k in ("genre", "mood"):
        if item.get(k):
            tags.append(str(item[k]))
    if item.get("tags"):
        tags += [t.strip() for t in str(item["tags"]).split(",") if t.strip()]
    try:
        bpm = float(item.get("bpm") or 0)
    except (TypeError, ValueError):
        bpm = 0.0
    dur = float(item.get("duration") or 0)
    key = str(item.get("musical_key") or "")
    attr = f'"{title}" by {artist or "unknown"} via Audius ({license_label(lic)}). Source: {page}'
    b = FreeBeat(source="audius", id=tid, title=title, artist=artist,
                 page_url=page, audio_url=audio_url, duration_s=round(dur, 1),
                 bpm=round(bpm, 1) if bpm else 0.0, key=key, tags=tags[:12],
                 license=lic, attribution=attr)
    return _fill_use(b)


def normalize_incompetech(item: dict) -> FreeBeat | None:
    fname = (item.get("filename") or "").strip()
    if not fname:
        return None
    title = item.get("title") or os.path.splitext(fname)[0]
    dur = _mmss_to_s(item.get("length", ""))
    try:
        bpm = float(item.get("bpm") or 0)
    except (TypeError, ValueError):
        bpm = 0.0
    tags = []
    if item.get("genre"):
        tags.append(str(item["genre"]))
    feel = item.get("feel") or ""
    if isinstance(feel, list):
        tags += [str(x).strip() for x in feel if x]
    elif feel:
        tags += [t.strip() for t in str(feel).split(",") if t.strip()]
    if item.get("instruments"):
        tags += [t.strip() for t in str(item["instruments"]).split(",")[:4] if t.strip()]
    lurl = "https://creativecommons.org/licenses/by/4.0/"
    audio_url = "https://incompetech.com/music/royalty-free/mp3-royaltyfree/" + urllib.parse.quote(fname)
    page = "https://incompetech.com/music/royalty-free/music.html"
    attr = (f'"{title}" Kevin MacLeod (incompetech.com) — Licensed under Creative Commons: '
            f'By Attribution 4.0 License {lurl}')
    b = FreeBeat(source="incompetech", id=str(item.get("uuid") or fname), title=title,
                 artist="Kevin MacLeod", page_url=page, audio_url=audio_url,
                 duration_s=dur, bpm=bpm, tags=tags[:12], license="by",
                 license_version="4.0", license_url=lurl, attribution=attr)
    return _fill_use(b)


def normalize_wikimedia(page: dict) -> FreeBeat | None:
    infos = page.get("imageinfo") or []
    if not infos:
        return None
    ii = infos[0]
    audio_url = ii.get("url") or ""
    url_path = urllib.parse.urlparse(audio_url).path.lower()
    if not audio_url or not url_path.endswith(AUDIO_EXTS):
        return None
    extmeta = ii.get("extmetadata") or {}
    lic_raw = (extmeta.get("LicenseShortName") or {}).get("value", "")
    lic_url = (extmeta.get("LicenseUrl") or {}).get("value", "")
    lic = normalize_license(lic_raw, lic_url)
    if use_for_license(lic) == BLOCKED:
        return None
    raw_title = (extmeta.get("ObjectName") or {}).get("value") or page.get("title") or "Untitled"
    title = _strip_html(raw_title)
    if title.lower().startswith("file:"):
        title = title[5:]
    title = os.path.splitext(title)[0].replace("_", " ").strip() or "Untitled"
    artist = _strip_html((extmeta.get("Artist") or {}).get("value", ""))
    dur = float(ii.get("duration") or 0)
    desc_url = ii.get("descriptionurl") or ""
    cats = _strip_html((extmeta.get("Categories") or {}).get("value", ""))
    tags = [c.strip() for c in cats.split("|") if c.strip()][:8]
    attr = f'"{title}" by {artist or "Wikimedia contributor"} ({license_label(lic)}). Source: {desc_url}'
    b = FreeBeat(source="wikimedia", id=str(page.get("pageid") or title), title=title,
                 artist=artist, page_url=desc_url, audio_url=audio_url,
                 duration_s=round(dur, 1), tags=tags, license=lic,
                 license_url=lic_url, attribution=attr)
    return _fill_use(b)


def filter_beats(beats, free_only=True):
    """Hide ND/unknown always; hide non-profit-only when free_only."""
    out = []
    for b in beats:
        if b is None or b.use == BLOCKED:
            continue
        if free_only and b.use != FREE:
            continue
        out.append(b)
    return out


# --------------------------------------------------------------------------- network
_cache: dict = {}


def _get_json(url: str):
    hit = _cache.get(url)
    if hit and time.time() - hit[0] < CACHE_TTL_S:
        return hit[1]
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=SEARCH_TIMEOUT_S) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise SourceError("The free-beat service is busy right now. Wait a minute and try again.")
        raise SourceError(f"The free-beat service had a problem (error {e.code}). Try again later.")
    except (urllib.error.URLError, TimeoutError, OSError):
        host = urllib.parse.urlparse(url).hostname or "the site"
        raise SourceError(f"{host} didn't answer. The site may be down, or check your internet connection.")
    except ValueError:
        raise SourceError("The free-beat service sent something unexpected. Try again later.")
    _cache[url] = (time.time(), data)
    return data


def clear_cache():
    _cache.clear()


def _beat_query(query: str, default="hip hop beat", suffix="instrumental") -> str:
    q = (query or "").strip() or default
    if suffix and not re.search(r"beat|instrumental|hip[\s\-]?hop|rap|trap|drill|lo[\s\-]?fi|boom\s?bap", q, re.I):
        q += f" {suffix}"
    return q


def openverse_url(query: str, free_only=True, page=1, page_size=20) -> str:   # 20 = max without API key
    q = (query or "").strip() or "hip hop beat"
    if not re.search(r"beat|instrumental", q, re.I):
        q += " instrumental"
    lt = "commercial,modification" if free_only else "modification"
    return ("https://api.openverse.org/v1/audio/?" +
            urllib.parse.urlencode({"q": q, "license_type": lt, "page_size": page_size, "page": page}, safe=","))


def ccmixter_url(query: str, free_only=True, limit=20, offset=0) -> str:
    p = {"f": "json", "tags": "instrumental", "limit": limit, "offset": offset, "sort": "rank"}
    q = (query or "").strip()
    if q:
        p["search"] = q
    else:
        p["tags"] = "instrumental,hip_hop"
    if free_only:
        p["lic"] = "open"
    return "https://ccmixter.org/api/query?" + urllib.parse.urlencode(p, safe=",")


def archive_url(query: str, free_only=True, page=1, rows=12, collection: str | None = None) -> str:
    q = _beat_query(query, default="hip hop beat", suffix="instrumental")
    safe_q = re.sub(r'["()]+', " ", q).strip()
    clauses = [
        "mediatype:audio",
        f"({safe_q})",
        "(licenseurl:*creativecommons* OR licenseurl:*publicdomain*)",
        "-licenseurl:*nd*",
    ]
    if free_only:
        clauses.append("-licenseurl:*nc*")
    if collection:
        clauses.append(f"collection:{collection}")
    else:
        clauses.append("-collection:freemusicarchive")
    params = [
        ("q", " AND ".join(clauses)),
        ("fl[]", "identifier"),
        ("fl[]", "title"),
        ("fl[]", "creator"),
        ("fl[]", "licenseurl"),
        ("fl[]", "subject"),
        ("fl[]", "runtime"),
        ("sort[]", "downloads desc"),
        ("rows", str(rows)),
        ("page", str(page)),
        ("output", "json"),
    ]
    return "https://archive.org/advancedsearch.php?" + urllib.parse.urlencode(params)


def audius_url(query: str, page=1, limit=18) -> str:
    q = _beat_query(query, default="hip hop beat", suffix="beat")
    return ("https://api.audius.co/v1/tracks/search?" +
            urllib.parse.urlencode({
                "query": q,
                "only_downloadable": "true",
                "limit": limit,
                "offset": (page - 1) * limit,
                "app_name": "SIBStudioMixer",
            }))


def incompetech_url() -> str:
    return "https://incompetech.com/music/royalty-free/pieces.json"


def wikimedia_url(query: str, page=1, limit=15) -> str:
    q = _beat_query(query, default="hip hop beat", suffix="instrumental")
    return ("https://commons.wikimedia.org/w/api.php?" +
            urllib.parse.urlencode({
                "action": "query",
                "generator": "search",
                "gsrsearch": f"{q} filetype:audio",
                "gsrnamespace": 6,
                "gsrlimit": limit,
                "gsroffset": (page - 1) * limit,
                "prop": "imageinfo",
                "iiprop": "url|size|extmetadata",
                "format": "json",
                "formatversion": 2,
            }))


def search_openverse(query, free_only=True, page=1):
    data = _get_json(openverse_url(query, free_only, page))
    if not isinstance(data, dict):
        return []
    return [b for b in (normalize_openverse(i) for i in data.get("results", [])) if b]


def search_ccmixter(query, free_only=True, page=1):
    data = _get_json(ccmixter_url(query, free_only, offset=(page - 1) * 20))
    if not isinstance(data, list):
        raise SourceError("ccMixter sent something unexpected. Try again later.")
    return [b for b in (normalize_ccmixter(i) for i in data) if b]


def _search_archive_impl(query, free_only=True, page=1, collection=None, source_name="archive"):
    data = _get_json(archive_url(query, free_only, page=page, rows=10, collection=collection))
    if not isinstance(data, dict):
        return []
    docs = (data.get("response") or {}).get("docs") or []
    # Pre-filter by licence before fetching file listings
    cand_docs = []
    for doc in docs:
        lurl = doc.get("licenseurl") or ""
        if isinstance(lurl, list):
            lurl = lurl[0] if lurl else ""
        use = use_for_license(normalize_license("", lurl))
        if use == BLOCKED or (free_only and use != FREE):
            continue
        if doc.get("identifier"):
            cand_docs.append(doc)
    if not cand_docs:
        return []

    def resolve_one(doc):
        ident = doc["identifier"]
        try:
            meta = _get_json(f"https://archive.org/metadata/{urllib.parse.quote(ident)}")
        except SourceError:
            return None
        return normalize_archive(doc, meta if isinstance(meta, dict) else None, source_name=source_name)

    with ThreadPoolExecutor(max_workers=min(6, len(cand_docs))) as pool:
        results = list(pool.map(resolve_one, cand_docs))
    return [b for b in results if b]


def search_fma(query, free_only=True, page=1):
    return _search_archive_impl(query, free_only, page, collection="freemusicarchive", source_name="fma")


def search_archive(query, free_only=True, page=1):
    return _search_archive_impl(query, free_only, page, collection=None, source_name="archive")


def search_audius(query, free_only=True, page=1):
    data = _get_json(audius_url(query, page=page))
    if not isinstance(data, dict):
        return []
    items = data.get("data") or []
    return [b for b in (normalize_audius(i) for i in items) if b]


def search_incompetech(query, free_only=True, page=1):
    data = _get_json(incompetech_url())
    if not isinstance(data, list):
        return []
    q = (query or "").strip().lower()
    words = [w for w in re.split(r"[\s,]+", q) if w and w not in ("beat", "beats", "instrumental", "free")]
    if not words:
        words = ["hip", "hop", "funk", "groove", "electronic", "urban", "dark", "chill"]
        require_all = False
    else:
        require_all = len(words) <= 2

    scored = []
    for item in data:
        if not isinstance(item, dict) or not item.get("filename"):
            continue
        hay = " ".join(str(item.get(k) or "") for k in ("title", "genre", "feel", "instruments", "description", "collection")).lower()
        hits = sum(1 for w in words if w in hay)
        if require_all and hits < len(words):
            continue
        if not require_all and hits == 0:
            continue
        # Bonus if genre/title matches directly
        title_genre = (str(item.get("title") or "") + " " + str(item.get("genre") or "")).lower()
        bonus = sum(1 for w in words if w in title_genre)
        scored.append((hits + bonus, item))

    scored.sort(key=lambda x: (-x[0], str(x[1].get("title") or "").lower()))
    page_size = 15
    start = (page - 1) * page_size
    return [b for b in (normalize_incompetech(it) for _, it in scored[start:start + page_size]) if b]


def search_wikimedia(query, free_only=True, page=1):
    data = _get_json(wikimedia_url(query, page=page))
    if not isinstance(data, dict):
        return []
    pages = (data.get("query") or {}).get("pages") or []
    if isinstance(pages, dict):
        pages = list(pages.values())
    return [b for b in (normalize_wikimedia(p) for p in pages) if b]


SOURCES = {
    "openverse": ("Openverse (Jamendo · Freesound · Wikimedia)", search_openverse),
    "ccmixter": ("ccMixter (CC Beats & Remixes)", search_ccmixter),
    "fma": ("Free Music Archive (CC Instrumentals)", search_fma),
    "archive": ("Internet Archive (CC / Public Domain)", search_archive),
    "audius": ("Audius (Artist Free Downloads)", search_audius),
    "incompetech": ("Incompetech (CC-BY 4.0 Royalty-Free)", search_incompetech),
    "wikimedia": ("Wikimedia Commons (CC / PD Audio)", search_wikimedia),
}


def search(query: str, source="all", free_only=True, page=1):
    """Return (beats, errors). One source failing doesn't kill the rest."""
    names = list(SOURCES) if source == "all" else [source]
    beats, errors = [], []

    def one(n):
        if n not in SOURCES:
            return [], f"Unknown beat source: {n}"
        try:
            return SOURCES[n][1](query, free_only, page), None
        except SourceError as e:
            return [], f"{SOURCES[n][0].split(' (')[0]}: {e}"

    with ThreadPoolExecutor(max_workers=max(1, len(names))) as pool:  # ask every site at once
        for got, err in pool.map(one, names):
            beats += got
            if err:
                errors.append(err)
    seen, uniq = set(), []
    for b in filter_beats(beats, free_only):
        if b.duration_s and b.duration_s < MIN_BEAT_S:
            continue
        k = (b.title.lower().strip(), b.artist.lower().strip())
        if k not in seen:
            seen.add(k)
            uniq.append(b)
    return uniq, errors


# --------------------------------------------------------------------------- files
def _safe_name(s: str, default="beat") -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", s or "").strip(" .")
    return (s[:80] or default)


def beats_root() -> str:
    from . import beats       # lazy: keeps this module light for tests
    return beats.library_dir()


def write_sidecar(audio_path: str, **info) -> str:
    """Write <audio>.license.json next to the file. info: source, page_url, license, attribution..."""
    data = {"date": time.strftime("%Y-%m-%d %H:%M"), "file": os.path.basename(audio_path)}
    data.update(info)
    p = audio_path + ".license.json"
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
    return p


def unique_path(path: str) -> str:
    base, ext = os.path.splitext(path)
    n, p = 1, path
    while os.path.exists(p):
        n += 1
        p = f"{base} ({n}){ext}"
    return p


def safe_extract_zip(zip_path: str, dest_dir: str) -> list:
    """Extract (blocking '..' and absolute paths). Returns extracted audio file paths."""
    os.makedirs(dest_dir, exist_ok=True)
    root = os.path.abspath(dest_dir)
    out = []
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if info.is_dir() or info.filename.startswith("__MACOSX") or os.path.basename(info.filename).startswith("."):
                continue
            target = os.path.abspath(os.path.join(root, info.filename))
            if os.path.commonpath([root, target]) != root:
                continue                                    # zip-slip attempt
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with z.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            if target.lower().endswith(AUDIO_EXTS):
                out.append(target)
    return sorted(out)


def process_store_download(file_path: str, dest_dir: str, source: str, page_url: str, license_note: str) -> list:
    """File the browser just saved: move into dest_dir, unzip zips (stems stay together in a folder),
    write sidecar JSON. Returns the audio paths to import (a tracked-out zip returns every stem)."""
    os.makedirs(dest_dir, exist_ok=True)
    ext = os.path.splitext(file_path)[1].lower()
    name = _safe_name(os.path.basename(file_path))
    info = dict(source=source, page_url=page_url, license=license_note)
    if ext == ".zip":
        folder = unique_path(os.path.join(dest_dir, os.path.splitext(name)[0]))
        files = safe_extract_zip(file_path, folder)
        with open(os.path.join(folder, "license.json"), "w", encoding="utf-8") as fh:
            json.dump(dict(date=time.strftime("%Y-%m-%d %H:%M"), **info), fh, indent=1)
        for f in files:
            write_sidecar(f, **info)
        return files
    if ext not in AUDIO_EXTS:
        raise SourceError(f"{name} isn't an audio file or zip, so it wasn't imported.")
    dst = unique_path(os.path.join(dest_dir, name))
    if os.path.abspath(file_path) != os.path.abspath(dst):
        shutil.move(file_path, dst)
    write_sidecar(dst, **info)
    return [dst]


def download_free_beat(b: FreeBeat, root: str | None = None, progress=None) -> str:
    """Download the audio for a free beat into <root>/Free beats/<source>/ and write its sidecar."""
    if b.use == BLOCKED:
        raise SourceError("That beat's licence doesn't allow rapping over it.")
    folder = os.path.join(root or beats_root(), "Free beats", _safe_name(b.source))
    os.makedirs(folder, exist_ok=True)
    ext = os.path.splitext(urllib.parse.urlparse(b.audio_url).path)[1].lower()
    if ext not in AUDIO_EXTS:
        ext = ".mp3"
    dst = unique_path(os.path.join(folder, _safe_name(f"{b.title} - {b.artist}") + ext))
    tmp = dst + ".part"
    req = urllib.request.Request(b.audio_url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r, open(tmp, "wb") as fh:
            total = int(r.headers.get("Content-Length") or 0)
            got = 0
            while True:
                chunk = r.read(64 * 1024)
                if not chunk:
                    break
                fh.write(chunk)
                got += len(chunk)
                if progress and total:
                    progress(got / total)
        os.replace(tmp, dst)
    except (urllib.error.URLError, TimeoutError, OSError):
        if os.path.exists(tmp):
            os.remove(tmp)
        raise SourceError("The download didn't finish. Check your internet and try again.")
    write_sidecar(dst, source=b.source, page_url=b.page_url, audio_url=b.audio_url, title=b.title,
                  artist=b.artist, license=license_label(b.license), license_code=b.license,
                  license_version=b.license_version, license_url=b.license_url, use=b.use,
                  credit_required=needs_credit(b.license), attribution=b.credit_line())
    return dst


def download_to_library(b: FreeBeat, root: str | None = None, progress=None, analyse: bool = True) -> tuple[str, dict]:
    """Download a free beat, write its licence sidecar, and register it in the Beat Library."""
    from . import beats as lib
    path = download_free_beat(b, root=root, progress=progress)
    tag_bits = [b.source, license_label(b.license)] + [str(t) for t in (b.tags or [])[:6]]
    tags = ", ".join(dict.fromkeys(t.strip() for t in tag_bits if t and t.strip()))
    meta = lib.add_beat(path, name=b.title, producer=b.artist, tags=tags, analyse=analyse)
    if b.bpm and not meta.get("bpm"):
        meta = lib.update_meta(meta["id"], bpm=round(float(b.bpm), 1))
    return path, meta
