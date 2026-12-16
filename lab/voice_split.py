"""Recover independent narration clips separated by 160 ms of digital silence before MP3."""
from pathlib import Path
import subprocess

import numpy as np


RATE = 48_000
_MS = RATE // 1000
_PAD = 50 * _MS


def load(source):
    """Decode locally, retaining the floating-point noise floor inside natural pauses."""
    raw = subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file,pipe",
        "-i", str(Path(source).absolute()), "-map", "0:a:0", "-ac", "1", "-ar", str(RATE),
        "-c:a", "pcm_f32le", "-f", "f32le", "pipe:1",
    ])
    audio = np.frombuffer(raw, dtype="<f4")
    if not audio.size or not np.isfinite(audio).all():
        raise ValueError("No valid audio samples in narration.")
    return audio.copy()


def trim(a):
    """Keep 50 ms of room at both ends. Never cut pauses inside a spoken line."""
    audio = np.asarray(a, dtype=np.float32)
    if audio.ndim != 1 or not audio.size or not np.isfinite(audio).all():
        raise ValueError("Expected finite mono samples.")
    amplitude = np.abs(audio)
    active = amplitude > max(1e-6, float(amplitude.max()) * .001)
    if not active.any():
        raise ValueError("Silent narration clip.")
    first = max(0, int(active.argmax()) - _PAD)
    last = len(audio) - max(0, int(active[::-1].argmax()) - _PAD)
    return audio[first:last].copy()


def _gaps(peaks, floor, first, last):
    # The decoded core of a separator can shrink by several codec frames. Ordinary
    # pauses in narration still have a noise floor far above these thresholds.
    quiet = peaks <= floor
    edges = np.flatnonzero(np.diff(np.r_[False, quiet, False])).reshape(-1, 2)
    return [(int(a), int(b)) for a, b in edges if first < a and b <= last and b-a >= 35]


def _diagnostic(peaks, count, attempts):
    """Draw a plain-text timeline in the exception, without writing sidecar files."""
    lines = [f"Expected {count-1} separators over {len(peaks)/1000:.3f} s.",
             "Digital silence by threshold. Each | marks a candidate cut."]
    for floor, gaps in attempts:
        plot = ["."] * 68
        for a, b in gaps:
            plot[min(67, (a+b)*34//len(peaks))] = "|"
        lines.append(f"{floor:6.0e}  {''.join(plot)}  {len(gaps)}")
    gaps = min(attempts, key=lambda row: abs(len(row[1])-(count-1)))[1]
    if gaps:
        lines.append("Midpoint in seconds and gap length in ms")
        lines.append("  ".join(f"{(a+b)/2000:.3f} [{b-a}]" for a,b in gaps[:60]))
    return "\n".join(lines)


def split(source, count):
    """Return a list of 48 kHz mono float32 arrays. Refuse ambiguous cut counts."""
    if type(count) is not int or count < 1:
        raise ValueError("Expected a positive clip count.")
    audio = load(source)
    if count == 1:
        return [trim(audio)]
    size = len(audio) // _MS
    peaks = np.abs(audio[:size*_MS].reshape(size, _MS)).max(axis=1)
    active = np.flatnonzero(peaks > max(1e-6, float(peaks.max(initial=0)) * .001))
    first, last = (active[0], active[-1]) if len(active) else (0, 0)
    attempts = []
    for floor in (0.0, 1e-9, 1e-8, 1e-7, 1e-6):
        gaps = _gaps(peaks, floor, first, last)
        attempts.append((floor, gaps))
        if len(gaps) != count-1:
            continue
        # The middle of each gap preserves the same pre-roll for both neighbours.
        cuts = [(a+b)*(_MS//2) for a, b in gaps]
        try:
            return [trim(piece) for piece in np.split(audio, cuts)]
        except ValueError:
            continue
    raise ValueError(_diagnostic(peaks, count, attempts))
