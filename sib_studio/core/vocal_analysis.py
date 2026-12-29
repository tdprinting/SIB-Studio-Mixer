"""Small musical cues from an isolated vocal, on its original recording clock.

Pitch and syllable timing are independent. A whispered or rapped take still
defines a groove when there is no trustworthy key. No samples leave analyze().
"""
from __future__ import annotations

from dataclasses import dataclass
from math import ceil, gcd

import numpy as np
from scipy import fft, ndimage, signal

from .analysis import KK_MAJOR, KK_MINOR, SCALES
from .audio_io import _int_to_float
from .beatgen import humming


@dataclass(frozen=True)
class Onset:
    time: float
    strength: float


@dataclass(frozen=True)
class Phrase:
    start: float
    end: float
    energy: float


@dataclass(frozen=True)
class Note:
    start: float
    end: float
    midi: int
    confidence: float


@dataclass(frozen=True)
class VocalAnalysis:
    """Seconds from sample zero, including any leading silence.

    Envelope[i] describes [i*hop, (i+1)*hop). All energies, strengths and
    confidence scores are relative values from zero to one. Breaths are
    quiet windows inside the take, not a classification of inhalation noise.
    """
    duration: float
    bpm: float
    tempo_confidence: float
    onsets: tuple[Onset, ...]
    phrases: tuple[Phrase, ...]
    breaths: tuple[tuple[float, float], ...]
    notes: tuple[Note, ...]
    root: int | None
    scale: str | None
    key_confidence: float
    pitch_confidence: float
    envelope: tuple[float, ...]
    hop: float = .05


_RATE = humming._RATE
_FPS = _RATE // humming._HOP


def _mono(block):
    # Convert only this block, even when the source is a long stereo memmap.
    x = np.nan_to_num(_int_to_float(block), copy=False, posinf=0., neginf=0.)
    if x.ndim == 1:
        return x
    y = x.mean(axis=1)
    if x.shape[1] == 2:
        # A polarity-inverted channel must not cancel a close-mic performance.
        levels = np.mean(x*x, axis=0)
        if np.mean(y*y) < .1 * max(levels):
            y = x[:, int(np.argmax(levels))]
    return y


def _frames(data, sr, progress):
    """Bound the cost of resampling and pitch detection to eight seconds."""
    n = (len(data) * _FPS + sr - 1) // sr
    tones = np.zeros((n, 2), dtype=np.float32)
    bands = np.zeros((n, 5), dtype=np.float32)
    window = np.hanning(360).astype(np.float32)
    window *= np.sqrt(2 / (len(window) * np.sum(window**2)))
    edges = np.rint(np.array([0, 260, 570, 1200, 2600]) * len(window) / _RATE).astype(int)
    high = signal.butter(2, 58, "highpass", fs=_RATE, output="sos").astype(np.float32)
    low = signal.butter(3, 1800, "lowpass", fs=_RATE, output="sos").astype(np.float32)
    for start in range(0, n, 8*_FPS):
        if progress:
            progress("Listening for syllables and sung notes", .01 + .78 * start / n)
        end = min(start + 8*_FPS, n)
        # Context covers the pitch tracker's longest lag, window and filter
        # settling, so boundaries stay silent if no new syllable begins.
        first = max(0, start - 10)
        block = data[first*sr//_FPS:ceil((end+10)*sr/_FPS)]
        x = _mono(block)
        x -= x.mean(dtype=np.float64)
        if not np.max(np.abs(x)) > 1e-6:
            continue
        if sr != _RATE:
            if sr // gcd(sr, _RATE) > 1000:
                x = signal.resample(x, round(len(x)*_RATE/sr))
            else:
                x = signal.resample_poly(x, _RATE, sr)
        y = signal.sosfilt(high, x)
        dest = slice(start, end)
        src = slice(start-first, end-first)
        frames = np.lib.stride_tricks.sliding_window_view(np.pad(y, len(window)//2), len(window))
        magnitudes = np.abs(fft.rfft(frames[::humming._HOP][src]*window))
        bands[dest] = np.sqrt(np.add.reduceat(magnitudes**2, edges, axis=1))
        pitch, clarity, _ = humming._track(signal.sosfilt(low, y))
        tones[dest, 0] = pitch[src]
        tones[dest, 1] = clarity[src]
    return bands, tones.T


def _notes(pitch, clarity, active, level, duration):
    valid = active & (pitch > 0) & (clarity >= .68)
    for a, b in humming._runs(~valid):
        if a and b < len(valid) and b-a <= 3 and active[a:b].all():
            pitch[a:b] = np.linspace(pitch[a-1], pitch[b], b-a+2)[1:-1]
            valid[a:b] = True
    candidates = []
    for start, end in humming._runs(valid):
        if end-start < humming._MIN:
            continue
        for a, b, midi in humming._split(pitch[start:end], level[start:end]):
            i, j = start+a, start+b
            # A clear but continuously gliding spoken syllable is not a
            # sustained note. Ignore the attack/release when judging vibrato.
            spread = np.median(np.abs(pitch[i+1:j-1]-midi))
            reliability = float(np.median(clarity[i:j])) * max(0., 1. - .65*spread)
            if reliability >= .60:
                candidates.append((i, j, midi, reliability))
    if not candidates:
        return (), 0.
    # A consistent sharp/flat singer gets one tuning correction for the take.
    phase = np.mean(np.exp(2j*np.pi*np.array([m for _, _, m, _ in candidates])))
    offset = np.angle(phase) / (2*np.pi)
    if len(candidates) < 3 or abs(phase) < .65 or abs(offset) >= .43:
        offset = 0.
    notes = []
    coverage = 0.
    for i, j, center, clarity in candidates:
        midi = int(round(center-offset))
        confidence = min(1., float(clarity * (1-.55*abs(midi-center+offset))))
        notes.append(Note(float(i/_FPS), min(duration, float(j/_FPS)), midi, confidence))
        coverage += (j-i)*confidence*min(1., (j-i)/15)
    return tuple(notes), min(1., float(coverage / max(1, active.sum())))


def _key(notes, coverage):
    """Compare stable pitch classes and cadences, abstaining on weak evidence."""
    if coverage < .28 or len(notes) < 3:
        return None, None, 0.
    hist = np.zeros(12)
    for note in notes:
        hist[note.midi % 12] += note.confidence * min(1., note.end-note.start)**.65
    hist /= hist.sum()
    if np.count_nonzero(hist >= .04) < 3:
        return None, None, 0.
    norm = max(1.e-8, np.linalg.norm(hist-hist.mean()))
    choices = []
    for name, profile in (("Major", KK_MAJOR), ("Minor", KK_MINOR)):
        degrees = SCALES[name]
        shape = (profile-profile.mean()) / np.linalg.norm(profile-profile.mean())
        for root in range(12):
            local = np.roll(hist, -root)
            in_key = local[degrees].sum()
            chord = local[0] + local[degrees[2]] + local[7]
            score = .38*in_key + .19*chord + .15*local[0] + .22*np.dot(local, shape)/norm
            score += .045*(notes[0].midi % 12 == root) + .075*(notes[-1].midi % 12 == root)
            choices.append((score, root, name.lower(), in_key))
    choices.sort(reverse=True)
    score, root, scale, fit = choices[0]
    separation = score-choices[1][0]
    confidence = float(min(1., coverage*1.4) * fit * min(1., .20 + 3.8*separation))
    if fit < .78 or confidence < .32:
        return None, None, 0.
    return root, scale, confidence


def _attacks(bands, level, active, notes):
    # Sum positive changes by vocal register. A consonant can cut through a
    # held vowel when the broadband level of the two is almost the same.
    smooth = ndimage.gaussian_filter1d(bands, .95, axis=0)
    rise = np.maximum(smooth - np.pad(smooth[:-3], ((3, 0), (0, 0))), 0.)
    change = np.linalg.norm(rise, axis=1)
    candidates = {}
    for a, b in humming._runs(active):
        candidates[a] = float(level[a:min(a+9,b)].max())
    for i in signal.find_peaks(change, distance=7, prominence=.085, height=.12)[0]:
        # Steady vowels can drift across a band edge. A spectral change
        # alone is weak evidence unless the syllable gets louder as well.
        before = level[max(0, i-6):i]
        if not active[i] or (before.size and level[i] < 1.18*before.mean() and change[i] < .36):
            continue
        # Trace the leading edge rather than placing a drum at peak loudness.
        pos = max(0, i-2)
        candidates[pos] = max(float(change[i]), candidates.get(pos, 0.))
    for note in notes:
        if note.confidence < .72 or note.end-note.start < .10:
            continue
        i = round(note.start*_FPS)
        candidates[i] = max(float(level[i:i+6].max())*.85, candidates.get(i, 0.))
    attacks = []
    for i, weight in sorted(candidates.items()):
        if attacks and i-attacks[-1][0] < 8:
            # A noisy consonant can lead a stronger vowel by a few frames.
            start, prev = attacks[-1]
            attacks[-1] = (i if weight > 3*prev else start, max(prev, weight))
        else:
            attacks.append((i, weight))
    return tuple(Onset(float(i/_FPS), min(1., strength)) for i, strength in attacks)


def _tempo(onsets, hint):
    """Score periodic attacks over short spans without requiring a fixed phase."""
    fallback = float(hint or 120.)
    if len(onsets) < 4 or onsets[-1].time - onsets[0].time < 1.:
        return fallback, 0.
    positions = np.rint([(a.time-onsets[0].time)*_FPS for a in onsets]).astype(int)
    train = np.zeros(positions[-1]+1)
    train[positions] = [a.strength for a in onsets]
    ac = signal.correlate(train, train, mode="full", method="fft")[len(train)-1:len(train)+4*_FPS]
    ac /= max(ac[0], 1.e-10)
    ac[0] = 0
    # The period is inferred from many adjacent pairs. Don't move the
    # whole take toward a single strong accent or the last line's drift.
    width = .022*_FPS
    matches = ndimage.gaussian_filter1d(ac, width) * width * np.sqrt(2*np.pi)
    bpms = np.arange(60., 186., .25)

    def support(beats):
        return np.interp(beats*60*_FPS/bpms, np.arange(len(matches)), matches, right=0.)

    strength = .40*support(1) + .26*support(2) + .12*support(3) + .14*support(4)
    strength += .05*support(.5) + .03*support(1.5)
    # A syncopated line often accents every third sixteenth. Treating those
    # as quarter notes produces a very plausible but wrong 4:3 tempo. Check
    # the unaccented syllables against the same subdivision. Each lag in ac
    # pools many local pairs. A cosine sum over lags measures their phase
    # agreement without assuming a fixed bar origin for the entire take.
    coherence = fft.rfft(ac, n=240*_FPS).real / max(1.e-6, ac.sum())
    grid = coherence[(16*bpms).astype(int)]  # (4*bpm/60) Hz in 1/240 Hz bins
    strength = .62*strength + .38*np.maximum(0., grid)
    rank = strength * np.exp(-.16*np.log2(bpms/115.)**2)
    best = int(np.argmax(rank))
    bpm = float(bpms[best])
    contrast = strength[best] - np.median(strength)
    evidence = min(1., (len(onsets)-2)/6.) * min(1., positions[-1]/(2*_FPS))
    alternatives = np.abs(np.log2(bpms/bpm)) > .08
    rival = rank[alternatives].max() / max(1.e-6, rank[best])
    certainty = 1. - .28 * np.clip((rival-.75)/.25, 0., 1.)
    confidence = float(np.clip(contrast*2.65, 0., 1.)*evidence*certainty)
    if hint:
        if confidence < .3:
            return fallback, confidence
        family = [b for b in (bpm/2, bpm, bpm*2) if 40 <= b <= 220]
        bpm = min(family, key=lambda x: abs(np.log(x/hint)))
    return bpm, confidence


def analyze(audio, sr, bpm_hint=None, progress=None) -> VocalAnalysis:
    """Analyze sample-major mono or stereo PCM. Never trim or quantize the take."""
    data = np.asarray(audio)
    if (data.ndim not in (1, 2) or data.ndim == 2 and data.shape[1] not in (1, 2)
            or data.dtype.kind not in "fiu" or not 4000 <= sr <= 384000):
        raise ValueError("Choose a mono or stereo vocal recording at a valid sample rate.")
    sr = int(sr)
    duration = len(data) / sr
    if duration < .15:
        raise ValueError("Record a longer vocal phrase to build a beat.")
    if bpm_hint is not None and not 40 <= bpm_hint <= 220:
        raise ValueError("Choose a tempo between 40 and 220 BPM.")
    bands, (pitch, clarity) = _frames(data, sr, progress)
    level = np.linalg.norm(bands, axis=1)
    peak = float(level.max())
    if peak < 1.e-5:
        raise ValueError("No vocal was audible. Check the recording level and try again.")
    reference = max(float(np.percentile(level[level > peak*.01], 95)), peak*.12)
    bands /= reference
    level /= reference
    floor = min(.16, float(np.percentile(level, 12)))
    active = level > max(.04, floor*2.2)
    for a, b in humming._runs(active):
        if b-a < 3:
            active[a:b] = False
    if active.sum() < 8:
        raise ValueError("No clear vocal phrase was audible. Try a longer, closer recording.")
    if progress:
        progress("Following the melody and finding its key", .81)
    notes, pitch_confidence = _notes(pitch, clarity, active, level, duration)
    root, scale, key_confidence = _key(notes, pitch_confidence)
    if progress:
        progress("Measuring the groove and the ends of lines", .91)
    onsets = _attacks(bands, level, active, notes)
    bpm, tempo_confidence = _tempo(onsets, bpm_hint)
    amplitude = np.clip((level-floor)/(1-floor), 0., 1.)
    amplitude[~active] = 0.
    breaths = []
    connected = active.copy()
    # Slow, clipped rap can have a gap after every syllable. Let a line
    # bridge its usual spacing without swallowing a longer pause.
    typical = np.median(np.diff([a.time for a in onsets])) if len(onsets) >= 4 else 0.
    join = np.clip(max(42/bpm, .95*typical), .30, .72)*_FPS
    for a, b in humming._runs(~active):
        if a and b < len(active):
            if b-a >= 24:
                breaths.append((float(a/_FPS), float(b/_FPS)))
            if b-a < join:
                connected[a:b] = True
    phrases = tuple(Phrase(float(a/_FPS), min(duration, float(b/_FPS)),
                           float(np.sqrt(np.mean(amplitude[a:b]**2))))
                    for a, b in humming._runs(connected))
    env = np.sqrt(np.mean(np.pad(amplitude, (0, -len(amplitude) % 5)).reshape(-1, 5)**2, axis=1))
    if progress:
        progress("Vocal analysis ready", 1.)
    return VocalAnalysis(duration, bpm, tempo_confidence, onsets, phrases, tuple(breaths), notes,
                         root, scale, key_confidence, pitch_confidence, tuple(map(float, env)))
