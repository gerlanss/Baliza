"""Mix dialogue and the original score against locked scene boundaries."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import wave

import numpy as np
from scipy import ndimage, signal

if __package__:
    from . import score
else:
    import score


RATE = 48_000
_MAX_TEMPO = 1.15
_K = np.array([
    [1.53512485958697, -2.69169618940638, 1.19839281085285, 1., -1.69065929318241, .73248077421585],
    [1., -2., 1., 1., -1.99004745483398, .99007225036621],
])


def _lufs(samples):
    """BS.1770 gating at 48 kHz. A mono voice goes to both stereo channels."""
    hop = RATE // 10
    energy = np.zeros(max(4, len(samples) // hop))
    for channel in samples.T if samples.ndim == 2 else (samples,):
        state = np.zeros((2, 2))
        for start in range(0, len(channel), 100 * hop):
            x, state = signal.sosfilt(_K, channel[start:start + 100 * hop], zi=state)
            if len(channel) < 4 * hop:
                x = np.pad(x, (0, 4 * hop - len(x)))
            frames = x[:len(x)//hop*hop].reshape(-1, hop)
            index = start // hop
            energy[index:index+len(frames)] += np.einsum("ij,ij->i", frames, frames) / hop
    if samples.ndim == 1:
        energy *= 2
    blocks = np.convolve(energy, np.full(4, .25), mode="valid")
    blocks = blocks[blocks > 10 ** ((-70 + .691) / 10)]
    if not len(blocks):
        raise ValueError("No audible signal to normalize.")
    return -.691 + 10 * np.log10(blocks[blocks >= .1 * blocks.mean()].mean())


def _limit(mix):
    """Stereo-linked lookahead using oversampled peaks. Gain alone changes, never timing."""
    # A millisecond of overlap protects interpolation across block boundaries.
    step = RATE // 1000
    peaks = []
    for start in range(0, len(mix), RATE * 6):
        end = min(len(mix), start + RATE * 6)
        left = max(0, start-step)
        high = signal.resample_poly(mix[left:end+step], 4, 1, axis=0)
        high = high[(start-left)*4:(end-left)*4]
        if len(high) % (4*step):
            high = np.pad(high, ((0, -len(high) % (4*step)), (0, 0)))
        peaks.append(np.abs(high).reshape(-1, step*4*2).max(axis=1))
    peak = np.concatenate(peaks)
    if peak.max() <= .77:
        return
    gain = .77 / np.maximum(peak, .77)
    gain = ndimage.minimum_filter1d(gain, 17, mode="nearest")
    release = np.exp(-1 / 65)
    for i in range(1, len(gain)):
        gain[i] = min(gain[i], 1 - (1-gain[i-1]) * release)
    gain = ndimage.uniform_filter1d(gain, 11, mode="nearest")
    for i in range(0, len(mix), RATE * 10):
        chunk = mix[i:i+RATE*10]
        position = np.arange(i, i+len(chunk)) / step - .5
        chunk *= np.interp(position, np.arange(len(gain)), gain)[:, None]


def _tempo(voice, room, slug):
    # WSOLA can return a few milliseconds beyond the requested duration.
    factor = min(_MAX_TEMPO, len(voice) / max(1, room-round(.055*RATE)))
    raw = subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-f", "f32le", "-ar", str(RATE), "-ac", "1",
        "-i", "pipe:0", "-af", f"atempo={factor:.9f}", "-f", "f32le", "pipe:1",
    ], input=voice.astype("<f4", copy=False).tobytes(), stdout=subprocess.PIPE, check=True).stdout
    result = np.frombuffer(raw, dtype="<f4")
    if not len(result) or len(result) > room:
        raise ValueError(f"{slug}: Portuguese audio did not fit after atempo={factor:.4f}.")
    print(f"{slug} · PT atempo {factor:.4f}", flush=True)
    return result


def _plan(spans, segments, language):
    if language not in ("pt", "en") or not spans or len(spans) != len(segments):
        raise ValueError("Expected one segment per scene in pt or en.")
    limit = 1. if language == "en" else _MAX_TEMPO
    clips, problems, previous = [], [], 0
    for span, samples in zip(spans, segments):
        slug, start, end = span["id"], span["start"], span["end"]
        at = round((start + span.get("inset", .36)) * RATE)
        room = round(end * RATE) - at
        if round(start*RATE) < previous or at < round(start*RATE) or room <= 0:
            raise ValueError(f"{slug}: invalid scene or voice inset.")
        previous = round(end * RATE)
        voice = np.asarray(samples, dtype=np.float32)
        if voice.ndim != 1 or not voice.size or not np.isfinite(voice).all():
            raise ValueError(f"{slug}: invalid mono samples.")
        if len(voice) / room > limit:
            problems.append(f"{slug} ({len(voice)/RATE:.3f}s in {room/RATE:.3f}s, "
                            f"{len(voice)/room:.4f}x required)")
        clips.append((slug, at, room, voice))
    if problems:
        raise ValueError(f"{language} exceeds {limit:.2f}x in " + ", ".join(problems))
    return clips


def mix(folder, spans, segments, language):
    """Write mix-{language}.wav and return actual (speech onset, duration) pairs in seconds."""
    clips = _plan(spans, segments, language)
    cues = [(item["id"], item["start"], item["end"]) for item in spans]
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder) as scratch:
        music = Path(scratch) / "score.wav"
        score.render(cues, music)
        with wave.open(str(music), "rb") as stream:
            size = round(spans[-1]["end"] * RATE)
            if stream.getparams()[:4] != (2, 2, RATE, size):
                raise ValueError("Score does not match the locked edit.")
            master = np.frombuffer(stream.readframes(size), dtype="<i2").reshape(size, 2).astype("f")
        master /= 32768
        # Let the existing music breathe slightly across the cut, before the next line.
        width = round(.29 * RATE)
        lift = 1 + .18 * np.hanning(2*width)
        for _, start, _ in cues[1:]:
            center = round(start * RATE)
            left, right = max(-width, -center), min(width, size-center)
            master[center+left:center+right] *= lift[width+left:width+right, None]
        master *= 10 ** ((-34 - _lufs(master)) / 20)
        timings = []
        highpass = signal.butter(2, 55, "highpass", fs=RATE, output="sos")
        for slug, at, room, voice in clips:
            if language == "pt" and len(voice) > room:
                voice = _tempo(voice, room, slug)
            line = signal.sosfilt(highpass, voice).astype("f")
            fade = min(round(.006*RATE), len(line)//2)
            if fade:
                edge = np.sin(np.linspace(0, np.pi/2, fade))**2
                line[:fade] *= edge
                line[-fade:] *= edge[::-1]
            line *= 10 ** ((-16 - _lufs(line)) / 20)
            master[at:at+len(line)] += line[:, None]
            timings.append((at / RATE, len(line) / RATE))
        _limit(master)
        target = Path(scratch) / f"mix-{language}.wav"
        with wave.open(str(target), "wb") as out:
            out.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
            for i in range(0, size, RATE*10):
                frame = master[i:i+RATE*10]
                if not np.isfinite(frame).all() or np.max(np.abs(frame)) >= 1:
                    raise ValueError("Master outside PCM range.")
                out.writeframesraw(np.rint(frame * 32767).astype("<i2").tobytes())
        target.replace(folder / target.name)
    return timings
