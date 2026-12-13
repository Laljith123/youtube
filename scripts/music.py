"""Make an original background track (no copyrighted music).

If you put royalty-free tracks you have the rights to in assets/music/ (mp3/wav/m4a),
one is picked per day. Otherwise a short lo-fi loop is synthesised from scratch,
with a different chord progression each day.
"""
import random
import wave
from pathlib import Path

import numpy as np

from common import ROOT

SR = 44100
NOTE = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}
PROGRESSIONS = [
    [("A", "m"), ("F", ""), ("C", ""), ("G", "")],
    [("D", "m"), ("A#", ""), ("F", ""), ("C", "")],
    [("E", "m"), ("C", ""), ("G", ""), ("D", "")],
    [("C", ""), ("A", "m"), ("F", ""), ("G", "")],
    [("F#", "m"), ("D", ""), ("A", ""), ("E", "")],
]


def freq(midi):
    return 440.0 * 2 ** ((midi - 69) / 12)


def chord(root, quality, octave=4):
    base = 12 * (octave + 1) + NOTE[root]
    third = 3 if quality == "m" else 4
    return [base, base + third, base + 7, base + 12]


def synth(seconds, seed):
    rng = random.Random(seed)
    prog = rng.choice(PROGRESSIONS)
    bpm = rng.choice([80, 84, 88, 90])
    beat = 60 / bpm
    n = int(seconds * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    bar = beat * 4
    for b in range(int(seconds / bar) + 1):
        root, q = prog[b % len(prog)]
        s, e = int(b * bar * SR), min(n, int((b + 1) * bar * SR))
        if s >= n:
            break
        tt = t[s:e] - b * bar
        env = np.minimum(1, tt / 0.3) * np.exp(-tt * 0.35)
        for m in chord(root, q):
            f = freq(m)
            out[s:e] += 0.12 * env * (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(2 * np.pi * 2 * f * tt))
        bass = freq(chord(root, q, 2)[0])
        out[s:e] += 0.25 * env * np.sin(2 * np.pi * bass * tt)
        # arpeggio
        notes = chord(root, q, 5)
        for k in range(8):
            ps = s + int(k * beat / 2 * SR)
            pe = min(e, ps + int(beat / 2 * SR))
            if ps >= e:
                break
            pt = np.arange(pe - ps) / SR
            f = freq(rng.choice(notes))
            out[ps:pe] += 0.08 * np.exp(-pt * 6) * np.sin(2 * np.pi * f * pt)
    # kick on every beat, hat on off-beats
    for k in range(int(seconds / beat) + 1):
        ps = int(k * beat * SR)
        if ps >= n:
            break
        pe = min(n, ps + int(0.25 * SR))
        pt = np.arange(pe - ps) / SR
        out[ps:pe] += 0.5 * np.exp(-pt * 18) * np.sin(2 * np.pi * (50 + 90 * np.exp(-pt * 30)) * pt)
        hs = ps + int(beat / 2 * SR)
        if hs < n:
            he = min(n, hs + int(0.05 * SR))
            out[hs:he] += 0.05 * np.random.default_rng(seed + k).standard_normal(he - hs) * np.exp(-np.arange(he - hs) / SR * 80)
    fade = int(1.0 * SR)
    out[-fade:] *= np.linspace(1, 0, fade)
    out[: int(0.2 * SR)] *= np.linspace(0, 1, int(0.2 * SR))
    out /= max(1e-9, np.abs(out).max()) / 0.8
    return out


def make_track(seconds, seed, path):
    """Return a path to an audio file for this video."""
    tracks = sorted(p for p in (ROOT / "assets" / "music").glob("*") if p.suffix.lower() in {".mp3", ".wav", ".m4a"})
    if tracks:
        return tracks[seed % len(tracks)]
    data = (synth(seconds, seed) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data.tobytes())
    return Path(path)
