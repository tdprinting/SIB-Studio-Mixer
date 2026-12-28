"""Build the offline vocal phrase bank using selected VocalSet 1.2 recordings."""
import hashlib
import io
import json
from pathlib import Path
import struct
from urllib.request import Request, urlopen
from zipfile import ZipFile, ZipInfo
import zlib

import numpy as np
from scipy import signal
from scipy.ndimage import gaussian_filter1d, median_filter
import soundfile as sf


ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "sib_studio/data/vocal-phrases.zip"
CACHE = ROOT / "build/samples/vocalset-1.2"
ORIGIN = "https://zenodo.org/records/1442513"
URL = ORIGIN + "/files/VocalSet1-2.zip"
RATE = 44100

# Member name, ZIP local header offset, compressed bytes, SHA-256 of original
# WAV and usable time span. Use isolated sounds from the sung exercises.
TAKES = {
    "air": ("f5_scales_breathy_u", 5607858368, 540028,
            "2d9406e8fbf12bc65a8fae67405c88694f95541667c4550d5a2632041420370b", .81, 9.29),
    "open": ("f5_scales_breathy_a", 5616305984, 695850,
             "98d5c72d7aeeb48417ea943040b6ac68816a708aaa5ac729ebc11f7d19832738", .99, 9.22),
    "round": ("f5_scales_breathy_o", 5555949845, 544692,
              "4f2320894308fb8669eadcc39cf237bf13ecb75b29c6f9ee3a91a765c62ed7f7", .82, 9.36),
    "hush": ("f5_arpeggios_breathy_u", 5598276634, 441252,
             "a1b866a4507bd9cdd04c38847d3242a7c7f3f7ba2d3b11a4a4d5d850e564ccbc", .68, 7.61),
    "run": ("f5_scales_c_fast_piano_u", 5675533503, 207286,
            "517a05c97236542446dc8475b6ec27353a48eb18b64891dc9023d97f7e4840b2", .4, 2.78),
    "turn": ("f5_scales_c_fast_piano_a", 5679809894, 211043,
             "576811d03b7a7746868fbfef8aca6b20ee766984a537e84ae0d9403862fdca19", .38, 2.77),
    "eh": ("f5_scales_c_fast_piano_e", 5689838869, 199860,
           "68f6675b1c0149e8874c8a72925c3e9b50ec8c63605f4e7349e31588f1fb1336", .4, 2.75),
    "na": ("f5_dona_straight", 5126023120, 1329843,
           "f5da8c744623d4b14ce3b3d04daa3e133cb1561425a5523b78d511f10a28fdef", 1.561, 2.99),
    "la": ("f5_caro_straight", 4959975452, 2747499,
           "2578c28e2e48d4acd13b20a2ed36c222a3e50f12361f83ba52ae4053c78d47a5", 17.115, 17.99),
    "meh": ("f5_row_straight", 4968701648, 958924,
            "369237d97cc9f6d606e5e847b69419474554bd556feb36ec963f985e71e40996", 9.128, 9.496),
    "breath": ("f5_dona_straight", 5126023120, 1329843,
               "f5da8c744623d4b14ce3b3d04daa3e133cb1561425a5523b78d511f10a28fdef", 10.64, 11.29),
    "inhale": ("f5_caro_straight", 4959975452, 2747499,
               "2578c28e2e48d4acd13b20a2ed36c222a3e50f12361f83ba52ae4053c78d47a5", 16.35, 16.94),
    "alto": ("f8_scales_breathy_u", 5577539832, 558183,
             "e57d1c0db2ae7a1251c8530da91631c8cd8a428718de6a8a59ce2d3e68ec6f24", .63, 9.81),
    "soft": ("f3_scales_breathy_a", 5543752646, 794805,
             "31ceaad9715e2a56c69b48087770dbb5e4ccb912d550f1c5f61dba5c3fc84c09", .87, 10.82),
    "high": ("f2_scales_breathy_o", 5593911189, 469516,
             "937de5649b441c4120cdc5643d80ed67ac6a42cb895799ba6ce68f6199731919", .59, 6.73),
}


# Reuse the verified WAVs above. Keep the transition into the closed sound
# on each release so it can be joined to a longer sung note at playback.
ARTICULATIONS = {
    "em":    (*TAKES["na"][:4], 9.67, 10.549),
    "om":    (*TAKES["na"][:4], 20.22, 21.024),
    "en":    (*TAKES["la"][:4], 4.11, 5.052),
    "eem":   (*TAKES["meh"][:4], 7.67, 8.49),
    "mm":    (*TAKES["meh"][:4], 15.466, 16.283),
    "lai":   (*TAKES["meh"][:4], 13.253, 13.766),
    "yah":   (*TAKES["na"][:4], 1.492, 2.47),
}


# Independent onsets and closures for the two duet responses. The short
# vowel changes below are always performed by the same singer as the line.
REPLIES = {
    "f3_dona": ("f3_dona_straight", 5107578066, 1394375,
                "e811870218f97abcc0e4c70b939b10f175825ff9d9f1eee549ba60e768d0ad44"),
    "f3_row": ("f3_row_straight", 5078180590, 922090,
               "28ee7862f84a3b4eec85fd763683f6d67f4f8d0a399fcca5b62ce5a182e7dd56"),
    "f8_dona": ("f8_dona_straight", 4915947404, 1436402,
                "38eff26f2edb069d80ab161c0f7e1052f52e3433376e45a90d33f9235902ad9f"),
    "f8_row": ("f8_row_straight", 5054349001, 1204892,
               "3a07840a89a94d0090b5df731a54a19a1e3ebd2c83d51e7ed1a2c8f40ca05254"),
}

GESTURES = {
    "f3_na": (*REPLIES["f3_dona"], 4.442, 5.47),
    "f3_oh": (*REPLIES["f3_row"], .494, 1.12),
    "f3_mm": (*REPLIES["f3_row"], 12.24, 13.23),
    "f3_em": (*REPLIES["f3_dona"], 11.04, 11.69),
    "f3_ay": (*REPLIES["f3_row"], 10.37, 10.81),
    "f3_ya": (*REPLIES["f3_row"], 2.574, 2.827),
    "f8_na": (*REPLIES["f8_dona"], 1.497, 3.024),
    "f8_oh": (*REPLIES["f8_row"], .706, 1.455),
    "f8_mm": (*REPLIES["f8_row"], 17.16, 18.024),
    "f8_em": (*REPLIES["f8_dona"], 9.52, 10.301),
    "f8_ay": (*REPLIES["f8_row"], 14.094, 14.733),
    "f8_ya": (*REPLIES["f8_row"], 3.59, 3.939),
    "f5_ya": (*TAKES["meh"][:4], 3.333, 3.649),
    "f5_oh": (*TAKES["meh"][:4], .825, 1.59),
}


def source(name, start, length, digest):
    path = CACHE / (name + ".wav")
    if path.exists():
        raw = path.read_bytes()
    else:
        request = Request(URL, headers={"Range": f"bytes={start}-{start+length+400}"})
        with urlopen(request, timeout=45) as response:
            block = response.read(length + 401)
        if block[:4] != b"PK\x03\x04":
            raise ValueError("Expected a ZIP local file header")
        offset = 30 + sum(struct.unpack_from("<HH", block, 26))
        raw = zlib.decompress(block[offset:offset+length], -15)
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Source changed for {name}")
    if not path.exists():
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(raw)
    x, rate = sf.read(io.BytesIO(raw))
    if rate != RATE or x.ndim != 1 or not np.isfinite(x).all():
        raise ValueError(path)
    return x


def contour(y):
    """Estimate the sung pitch center at 5 ms intervals in a solo voiced region."""
    x = signal.resample_poly(y, 1, 4)
    size = 440
    centers = np.rint(np.arange(len(y) / RATE / .005) * RATE * .005 / 4).astype(int)
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(x, size//2), size)
    f = frames[np.minimum(centers, len(x))] * np.hanning(size)
    ac = np.fft.irfft(abs(np.fft.rfft(f, 1024))**2, 1024)[:, :85]
    # Search the recorded C4-D5 range with room for scoops either side.
    lag = np.arange(15, 51)
    j = np.argmax(ac[:, lag] * np.exp(-.001 * lag), axis=1) + lag[0]
    a, b, c = ac[np.arange(len(j)), j + np.array([-1, 0, 1])[:, None]]
    period = j + np.clip(.5 * (a-c) / (a-2*b+c+1e-14), -.5, .5)
    midi = 69 + 12*np.log2((RATE/4) / period / 440)
    good = (b > .46*ac[:, 0]) & (ac[:, 0] > 1e-6) & (midi > 57) & (midi < 77)
    t = np.arange(len(midi))
    pitch = median_filter(np.interp(t, t[good], midi[good]), 5)
    # Leave the fastest natural pitch fluctuations in the original performance.
    return gaussian_filter1d(pitch, 1.6).round(3).tolist()


def build(reuse=False):
    metadata = dict(url=URL, license="CC-BY-4.0", interval=.005, recordings={})
    stream = io.BytesIO()
    with ZipFile(stream, "w") as z:
        if reuse:
            with ZipFile(DEST) as old:
                index = json.loads(old.read("index.json"))["recordings"]
                for key, (name, _, _, digest, left, right) in {**TAKES, **ARTICULATIONS}.items():
                    if key not in index and key in ARTICULATIONS:
                        continue
                    rec = index[key]
                    if (rec["wav"], rec["sha256"], rec["span"]) != (name+".wav", digest, [left, right]):
                        raise ValueError(f"Existing recording differs for {key}")
                    metadata["recordings"][key] = rec
                    z.writestr(ZipInfo(key+".flac"), old.read(key+".flac"))
        recordings = {key: take for key, take in {**TAKES, **ARTICULATIONS, **GESTURES}.items()
                      if key not in metadata["recordings"]}
        for key, (name, start, length, digest, left, right) in recordings.items():
            y = source(name, start, length, digest)
            y = y[round(left*RATE):round(right*RATE)]
            y = signal.sosfilt(signal.butter(2, 115, fs=RATE, btype="highpass", output="sos"), y)
            y *= min(.145/np.std(y), .91/abs(y).max())
            data = io.BytesIO()
            sf.write(data, y, RATE, format="FLAC", subtype="PCM_16")
            z.writestr(ZipInfo(key+".flac"), data.getvalue())
            metadata["recordings"][key] = dict(wav=name+".wav", sha256=digest,
                                                span=[left, right], pitch=[] if key in
                                                ("breath", "inhale") else contour(y))
        z.writestr(ZipInfo("index.json"), json.dumps(metadata))
    target = DEST.with_suffix(".zip.tmp")
    target.write_bytes(stream.getvalue())
    target.replace(DEST)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reuse", action="store_true", help="Keep earlier samples unchanged.")
    build(parser.parse_args().reuse)
