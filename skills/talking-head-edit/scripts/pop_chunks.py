"""Turn a word transcript into pop-in caption chunks (1-4 words) for caption_style "pop".

  python3 scripts/pop_chunks.py transcript.json captions.json [--edit edit.json] [--src 0]
                                [--max-words 4] [--gap 0.35] [--keep-punct]

transcript.json is Parakeet / hyperframes output ([{"text","start","end"}, ...] or {"words": [...]}).
With --edit, only words inside that source's keep ranges are used and a chunk never spans a cut.
Words stay exactly as transcribed (verbatim); only trailing . , ; : are dropped unless
--keep-punct. Fix names and product spellings by hand afterwards (Dominik, Notra, c15t).
Each entry: {"src", "start", "text", "words": [[word, start, end], ...]} in SOURCE time.
"""
import argparse
import json

ap = argparse.ArgumentParser()
ap.add_argument("transcript")
ap.add_argument("out")
ap.add_argument("--edit")
ap.add_argument("--src", type=int, default=0)
ap.add_argument("--max-words", type=int, default=4)
ap.add_argument("--gap", type=float, default=0.35)
ap.add_argument("--keep-punct", action="store_true")
a = ap.parse_args()

data = json.load(open(a.transcript))
words = data if isinstance(data, list) else data["words"]
ranges = None
if a.edit:
    ranges = [(lo, hi) for s, lo, hi in json.load(open(a.edit))["keep"] if s == a.src]


def range_of(w):
    if ranges is None:
        return 0
    for i, (lo, hi) in enumerate(ranges):
        if lo - 0.02 <= w["start"] and w["end"] <= hi + 0.05:
            return i
    return None


clean = lambda t: t if a.keep_punct else t.rstrip(".,;:")
chunks, cur, cur_range = [], [], None


def flush():
    global cur
    if cur:
        chunks.append(cur)
    cur = []


for w in words:
    r = range_of(w)
    if r is None:
        continue
    if cur and (r != cur_range or len(cur) >= a.max_words or w["start"] - cur[-1]["end"] > a.gap):
        flush()
    cur.append(w)
    cur_range = r
    text = w["text"]
    if text[-1] in ".?!" or (text[-1] in ",;:" and len(cur) >= 2):
        flush()
flush()

out = [
    {
        "src": a.src,
        "start": round(c[0]["start"], 2),
        "text": " ".join(clean(w["text"]) for w in c),
        "words": [[clean(w["text"]), round(w["start"], 2), round(w["end"], 2)] for w in c],
    }
    for c in chunks
]
json.dump(out, open(a.out, "w"), indent=1, ensure_ascii=False)
print(f"{len(words)} words -> {len(out)} chunks")
for c in out:
    print(f"{c['start']:7.2f}  {c['text']}")
