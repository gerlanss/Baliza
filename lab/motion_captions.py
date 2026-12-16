"""Time the written script against local speech. Recognition only supplies timestamps."""
import difflib
import re
from functools import lru_cache

from numpy import interp


def word_times(text, words, duration):
    def token(w):
        return re.sub(r"\W", "", w.casefold())

    script = text.split()
    keys = [token(w) for w in script]
    found = [token(w[0]) for w in words]
    edge = {0: 0., len(keys): duration}
    matches = difflib.SequenceMatcher(None, keys, found, autojunk=False)
    for first, second, count in matches.get_matching_blocks():
        for i in range(count):
            a, b = first+i, second+i
            if not a or not b:
                continue
            # Start the next subtitle just before the new word, inside any natural pause.
            onset = words[b][1]
            point = max(onset-.12, (onset+words[b-1][2])/2)
            if 0 < point < duration:
                edge[a] = point
    order = sorted(edge)
    return interp(range(len(script)+1),order,[edge[k] for k in order])


def wrap(words):
    text = " ".join(words)
    if len(text) <= 42:
        return text, 0
    options = []
    for i in range(1,len(words)):
        left, right = " ".join(words[:i]), " ".join(words[i:])
        if max(len(left),len(right)) > 42:
            continue
        cost = abs(len(left)-len(right))
        if words[i-1].endswith((",",".","?")):
            cost -= 12
        if words[i-1].lower() in {"the","a","an","as","to","of","and","o","um","uma","os","do","da","de","e","no","na"}:
            cost += 55
        options.append((cost, left+"\n"+right))
    if not options:
        return None, 0
    cost, result = min(options)
    return result, max(0,cost)*.05


def cues(text, words, start, duration, original):
    """Balance line lengths, reading speed and clause boundaries for each scene."""
    script = text.split()
    seconds = word_times(text,words,original) * (duration/original)
    count = len(script)

    @lru_cache(None)
    def best(index):
        if index == count:
            return 0, []
        options = []
        for end in range(index+1,count+1):
            line, raggedness = wrap(script[index:end])
            if line is None:
                break
            delta = seconds[end]-seconds[index]
            if delta <= 0:
                continue
            cost = raggedness + (delta - 3.1)**2 * .36
            cost += max(0,len(line)/delta-17.5)**2 * .32 + max(0,1.25-delta)**2 * 60
            if end<count and not line.endswith((".","?","!")):
                cost += 2 if line.endswith(",") else 4 if script[end] in {"and","but","e","mas","que","sem","with","without"} else 8
            cost += 4*len(re.findall(r"[.?!] ",line.replace("\n"," ")))
            future, tail = best(end)
            options.append((cost+future,[(float(start+seconds[index]), float(start+seconds[end]), line)]+tail))
        return min(options,default=(float('inf'),[]))

    _, result = best(0)
    if " ".join(" ".join(item[2].split()) for item in result) != " ".join(script):
        raise ValueError("Incomplete caption alignment")
    # Borrow a fraction of a second across a cut for faster clauses.
    for i in range(len(result)-1):
        first,cut,left = result[i]
        _,end,right = result[i+1]
        lo,hi = first+max(1.15,len(left)/18.5),end-max(1.15,len(right)/18.5)
        target = min(max(cut,lo),hi) if lo<=hi else (lo+hi)/2
        point = min(cut+.19,max(cut-.19,target))
        result[i] = (first,point,left)
        result[i+1] = (point,end,right)
    return result
