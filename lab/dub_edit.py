"""Brazilian Portuguese pause edits against the approved 24 fps picture."""
import numpy as np

# Onset, then pairs of (centre of a quiet gap, seconds added to that gap).
# The source times apply to the selected studio recordings only.
EDITS = {
    "cold": (.16, (3.75,-.39), (7.57,-.52), (11.92,-.32)),
    "brief": (.65, (3.26,.43), (5.31,.50)),
    "launch": (.80, (2.24,.66)),
    "build": (.55, (3.28,.53)),
    "screens": (.68, (4.94,.46)),
    "alert": (.44, (3.61,.16), (6.42,.48)),
    "replay": (.80, (1.65,.55), (3.77,.42)),
    "proof": (.55, (4.47,.28)),
    "expand": (.55, (1.73,.40)),
    "rules": (.64, (4.14,.64)),
    "handoff": (.54, (5.27,.26)),
    "code": (.54, (1.49,.42), (4.60,.57)),
    "read": (.72, (.76,.20), (2.99,.82), (6.35,.58)),
    "migration": (.76, (2.06,.53), (3.85,.22), (5.50,.74)),
    "changes": (.91, (3.8,.66), (5.93,.81)),
    "size": (.48, (2.18,.24), (6.42,.35)),
    "meter": (.54, (3.46,.28), (7.38,.18)),
    "price": (.60, (1.70,.48), (3.19,.34), (5.84,.47)),
    "curve": (.53, (3.02,.29), (5.06,.54), (8.41,.25)),
    "close": (.50, (3.38,.38), (5.83,.21)),
}


def place(spans, segments, alignment):
    """Change only measured room tone. The original speech and picture stay untouched."""
    frames, takes, timed = [], [], {}
    for span, raw in zip(spans,segments,strict=True):
        slug = span["id"]
        onset, *pauses = EDITS.get(slug,(span["inset"],))
        clip = raw.copy()
        for center, delta in reversed(pauses):
            left = round((center + min(0.,delta/2))*48000)
            right = left + round(max(0.,-delta)*48000)
            if left<240 or right+240>len(raw) or np.abs(raw[left-240:right+240]).max()>.015*np.abs(raw).max():
                raise ValueError(f"{slug} at {center}s is no longer quiet. Review the dub edit.")
            fade = np.linspace(0,1,240)
            clip[left-240:left] *= fade[::-1]
            clip[right:right+240] *= fade
            gap = np.zeros(round(max(0.,delta)*48000),dtype=clip.dtype)
            clip = np.concatenate([clip[:left],gap,clip[right:]])
        def shift(t):
            return t + sum(dt for mid,dt in pauses if t>mid)
        timed[slug]=[(w,shift(a),shift(b)) for w,a,b in alignment.get(slug,())]
        frames.append(dict(span,inset=onset))
        takes.append(clip)
    return frames,takes,timed
