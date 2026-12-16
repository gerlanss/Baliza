"""Original instrumental underscore for Pawline. Render locally with render(cues, target)."""
from bisect import bisect_right
import math
from pathlib import Path
import wave

import numpy as np
from scipy import signal


RATE = 48_000
BEAT = 60 / 92
BAR = 4 * BEAT
TAU = 2 * math.pi

# Bass and upper voices. Keep common tones between the minor and major sections.
_CHORDS = {
    "b": (35, (50, 54, 57, 61)),  # Bm9
    "g": (31, (50, 54, 57, 59)),  # Gmaj9
    "d": (38, (52, 54, 57, 61)),  # Dmaj9
    "s": (33, (52, 54, 59, 62)),  # A6 sus4
    "a": (33, (52, 54, 59, 61)),  # A6/9
    "f": (30, (52, 57, 59, 61)),  # F#m11
    "e": (40, (50, 54, 55, 59)),  # Em9
    "i": (30, (50, 57, 59, 64)),  # D6/9 over F sharp
}
_ROUTES = ("bgdfbegs", "dgeabiga", "begsbfgd")

# Dynamics of the harmony, rhythm and piano at the centre of each scene.
_MIX = {
    "cold": (.78, .22, .80), "brief": (.85, .36, .55), "launch": (.95, .68, .73),
    "build": (1., .92, .85), "screens": (.92, .74, .55), "alert": (.70, .07, .38),
    "replay": (.84, .45, .60), "proof": (1., .88, .92), "expand": (.98, .95, .83),
    "rules": (.91, .75, .62), "handoff": (.83, .20, .85), "code": (.81, .36, .58),
    "read": (.89, .61, .70), "migration": (.80, .35, .55), "changes": (.93, .77, .72),
    "size": (.93, .69, .62), "tests": (.95, .84, .88), "meter": (.87, .62, .60),
    "price": (.84, .49, .52), "curve": (1., .84, .96), "close": (.88, .15, .78),
}


def _time(length):
    return np.arange(round(length * RATE), dtype=np.float32) / RATE


def _hz(note):
    return 440 * 2 ** ((note - 69) / 12)


def _swell(t, attack, release):
    u = np.minimum(np.clip(t / attack, 0, 1), np.clip((t[-1] - t) / release, 0, 1))
    return u * u * (3 - 2 * u)


def _noise(rng, t, low, high):
    sos = signal.butter(2, (low, high), btype="bandpass", fs=RATE, output="sos")
    x = signal.sosfilt(sos.astype("f"), rng.standard_normal(len(t), dtype="f"))
    return x / max(.01, x.std())


def _pad(rng, note, length):
    t = _time(length)
    phase = TAU * _hz(note) * t + rng.uniform(0, TAU)
    phase += .24 * np.sin(TAU * rng.uniform(.21, .44) * t)
    drift = TAU * rng.uniform(-.33, .33) * t + rng.uniform(0, TAU)
    tone = (.64 * np.sin(phase) + .46 * np.sin(phase + drift)
            + .19 * np.sin(phase * 2 - drift) + .08 * np.sin(phase * 3 + .4 * drift))
    breath = .94 + .06 * np.sin(TAU * .36 * t + rng.uniform(0, TAU))
    return tone * breath * _swell(t, rng.uniform(.55, 1.1), 1.55)


def _hammer(rng, note, held):
    # A rounded attack and a slightly stretched overtone series, with a soft key sound.
    t = _time(3.9 if held else 2.25)
    p = TAU * _hz(note) * t
    ring = 1.12 if held else .63
    tone = (.65 * np.sin(p) + .35 * np.sin(p * 1.0015 + .34)
            + .34 * np.sin(p * 2.001) * np.exp(-t * 3.5)
            + .16 * np.sin(p * 3.015 + .6) * np.exp(-t * 6))
    texture = _noise(rng, t[:4800], 240, 1700)
    tone[:4800] += .044 * texture * np.exp(-t[:4800] * 44)
    return tone * np.exp(-t / ring) * _swell(t, .009, .46)


def _bass(note, length):
    t = _time(length)
    p = TAU * _hz(note) * t
    tone = np.sin(p) + .28 * np.sin(2 * p + .21) + .11 * np.sin(3 * p)
    return np.tanh(1.2 * tone) * np.exp(-t * .50) * _swell(t, .054, .36)


def _beat(rng, add, at, bar, level):
    if level < .2:
        return
    for beat in ((0, 2.5) if bar % 4 in (0, 3) and level > .5 else (0,)):
        t = _time(.52)
        kick = np.sin(TAU * (48 * t + 1.68 * (1 - np.exp(-36 * t))))
        add(at + beat * BEAT, kick * np.exp(-10 * t) * _swell(t, .004, .10),
            level * (.142 if not beat else .084))
    if level > .42:
        t = _time(.34)
        brush = _noise(rng, t, 900, 4700) * np.exp(-20 * t)
        brush += .5 * np.sin(TAU * 193 * t) * np.exp(-32 * t)
        add(at + BEAT * 2 + .017, brush * _swell(t, .006, .10), .023 * level, -.14)
    # Loose, syncopated grain, with space at the end of every fourth bar.
    pattern = ((.5, 1.52, 2.5, 3.26, 3.52), (.52, 1.24, 1.51, 2.53, 3.52),
               (.5, 1.52, 2.25, 2.52, 3.50), (.52, 1.53, 2.51))[bar % 4]
    for beat in pattern:
        t = _time(.21)
        shaker = _noise(rng, t, 4900, 10600) * np.exp(-rng.uniform(19, 39) * t)
        add(at + BEAT * beat + rng.uniform(-.009, .009), shaker * _swell(t, .014, .05),
            rng.uniform(.004, .010) * level, rng.uniform(-.47, .47))


def _transition(rng, add, when, weight):
    # Short stereo air sweep into the cut. No pitched notification sound.
    t = _time(1.16)
    for pan in (-.7, .7):
        air = _noise(rng, t, 310, 1600) + .26 * _noise(rng, t, 2100, 5100)
        crest = np.exp(-np.abs(t - .74) * 7)
        add(when - .74 + pan * .028, air * crest * _swell(t, .34, .28), .013 * weight, pan)
    t = _time(.8)
    low = np.sin(TAU * (43 * t + 3 * (1 - np.exp(-13 * t))))
    add(when, low * np.exp(-6 * t) * _swell(t, .016, .19), .092 * weight)


def _room(mix, rng):
    # A short diffuse stereo tail. Overlap-add in blocks keeps the working set bounded.
    t = _time(1.6)
    for channel in (0, 1):
        impulse = _noise(rng, t, 210, 3900) * np.exp(-4.3 * t) * _swell(t, .06, .2)
        impulse *= .105 / np.linalg.norm(impulse)
        tail = np.zeros(len(t)-1, dtype="f")
        for i in range(0, len(mix), RATE * 12):
            block = mix[i:i + RATE * 12, channel]
            wet = signal.fftconvolve(block, impulse)
            wet[:len(tail)] += tail
            block += wet[:len(block)]
            tail = wet[len(block):]


def render(cues, target):
    """Write stereo signed PCM16 at 48 kHz, ending at the last cue's end time."""
    scenes = sorted(cues, key=lambda item: item[1])
    if not scenes or any(not (0 <= a < b < math.inf) for _, a, b in scenes):
        raise ValueError("Expected finite, positive scene durations")
    duration = max(b for _, _, b in scenes)
    starts = [s for _, s, _ in scenes]
    rng = np.random.default_rng(10246)
    mix = np.zeros((round(duration * RATE), 2), dtype="f")

    def add(at, wavelet, gain, pan=0):
        i = round(at * RATE)
        first, last = max(i, 0), min(i + len(wavelet), len(mix))
        if last <= first:
            return
        source = wavelet[first-i:last-i] * gain
        mix[first:last, 0] += source * math.sqrt((1 - pan) / 2)
        mix[first:last, 1] += source * math.sqrt((1 + pan) / 2)

    # Two-bar phrases. A held note answers a loosely voiced chord across the bar line.
    shapes = (((0, 1), (.16, 3), (2.5, 2), (5, 0)), ((.48, 0), (2, 2), (2.19, 3), (6, 1)),
              ((0, 2), (1.54, 3), (3.5, 1)), ((1, 0), (1.22, 1), (4.5, 3)))
    for phrase in range(math.ceil(duration / (2 * BAR))):
        at = phrase * 2 * BAR
        slug = scenes[max(0, bisect_right(starts, at + BEAT) - 1)][0]
        pad, rhythm, keys = _MIX.get(slug, (.9, .52, .7))
        chord = _ROUTES[(phrase // 8) % len(_ROUTES)][phrase % 8]
        ending = duration - at
        if ending < 8:
            chord, rhythm = "d", 0
        elif slug == "close":
            chord = "s"
        root, notes = _CHORDS[chord]
        for j, note in enumerate(notes):
            add(at - .46 + .083 * j, _pad(rng, note, 2 * BAR + 1.66),
                pad * .044, (-.56, .32, .58, -.24)[j])
        for k in (0, 1):
            bar = at + k * BAR
            _beat(rng, add, bar, 2 * phrase + k, rhythm)
            if bar < duration - 2.4:
                add(bar + .034, _bass(root, BAR + .22), pad * (.10 + .035 * rhythm))
        for j, (beat, index) in enumerate(shapes[phrase % 4]):
            if (j >= 2 and rhythm < .4) or (beat > 4 and phrase % 3 == 2):
                continue
            stamp = at + .065 + beat * BEAT + rng.uniform(-.014, .014)
            if stamp > duration - 2.2:
                continue
            note = notes[index] + (12 if j or phrase % 2 == 0 else 0)
            tone = _hammer(rng, note, j == 0 or beat >= 4)
            pan = rng.uniform(-.38, .38)
            gain = keys * rng.uniform(.046, .075)
            add(stamp, tone, gain, pan)
            add(stamp + BEAT * .75, tone, .19 * gain, -pan)
            add(stamp + BEAT * 1.5, tone, .07 * gain, pan)
    accents = {"launch": .70, "alert": .56, "proof": .96, "handoff": .74,
               "migration": .59, "tests": .68, "curve": .75, "close": .51}
    for slug, start, _ in scenes:
        if slug in accents:
            _transition(rng, add, start, accents[slug])
    _room(mix, rng)
    for side, length in ((mix, .34), (mix[::-1], 2.6)):
        n = min(len(mix), round(length * RATE))
        side[:n] *= np.sin(np.linspace(0, math.pi / 2, n, dtype="f")[:, None]) ** 2
    rms = math.sqrt(float(np.einsum("ij,ij->", mix, mix, dtype=np.float64)) / mix.size)
    peak = max(float(mix.max()), -float(mix.min()))
    gain = min(.082 / max(rms, 1e-8), .60 / max(peak, 1e-8))
    with wave.open(str(Path(target)), "wb") as output:
        output.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
        for i in range(0, len(mix), RATE * 10):
            chunk = mix[i:i + RATE * 10] * (32767 * gain)
            output.writeframesraw(np.rint(chunk).astype("<i2").tobytes())
