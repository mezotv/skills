# /// script
# dependencies = ["pillow", "numpy"]
# ///
import json
import math
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import safezone

# Flags may sit anywhere: --safe-zones (draw the zones on the output), --still T (write one PNG
# of the output at time T instead of a video; OUT must end in .png).
args, DEBUG_ZONES, STILL = [], False, None
_it = iter(sys.argv[1:])
for _a in _it:
    if _a == "--safe-zones":
        DEBUG_ZONES = True
    elif _a == "--still":
        STILL = float(next(_it))
    else:
        args.append(_a)
PROJECT, OUT = os.path.abspath(args[0]), args[1]
W, H, FPS, CRF = int(args[2]), int(args[3]), args[4], args[5]
RATE = args[6:]
S = W / 1080
EDIT = json.load(open(os.path.join(PROJECT, "edit.json")))
SOURCES = EDIT["sources"]
KEEP = [tuple(k) for k in EDIT["keep"]]
CARDS = EDIT.get("cards", [])
SPRITE = EDIT.get("sprite")
STYLE = EDIT.get("caption_style", "classic")
POP = {"max_words": 4, "duration": 0.12, "overshoot": 1.08, "highlight": None, "stroke": 7, "y": None, "lead": 0.03, **EDIT.get("pop", {})}
SFX = {"pop": False, "volume_db": -4, "file": None, **EDIT.get("sfx", {})}
# Vertical exports keep captions and overlays inside the 9:16 safe window unless edit.json says "safe_zones": false.
SAFE_ON = EDIT.get("safe_zones", True) and safezone.is_vertical(W, H)
SX0, SY0, SX1, SY1 = safezone.rect(W, H) if SAFE_ON else (0, 0, W, H)
LOOK = subprocess.run(
    ["bash", os.path.join(HERE, "looks.sh"), EDIT.get("look", "film")],
    env={**os.environ, "SMOOTH_S": f"{8 * S:.0f}", "SKIN_KEY": EDIT.get("skin_key", "0xE2A096")},
    capture_output=True, text=True, check=True,
).stdout.strip()
TAG = os.path.splitext(os.path.basename(OUT))[0]
HOLD, FADE = 0.12, 0.16
GAP = 2 * HOLD - FADE
RED = "#FF4D4D"
asset = lambda name: os.path.join(PROJECT, name)
FPSN = float(FPS)


def to_out(src, t):
    acc = 0.0
    for s, a, b in KEEP:
        if s == src and t <= b:
            return acc + max(t, a) - a
        acc += b - a + GAP
    raise ValueError((src, t))


def to_out_clamped(src, t):
    try:
        return to_out(src, t)
    except ValueError:
        return TOTAL


CAPTIONS = sorted(json.load(open(asset("captions.json"))), key=lambda c: to_out(c.get("src", 0), c["start"]))
TOTAL = sum(b - a for _, a, b in KEEP) + GAP * (len(KEEP) - 1)
AUDIT = []  # (what, bbox in output pixels) checked against the safe window at the end

font = ImageFont.truetype(asset(EDIT.get("font", "Satoshi-Variable.ttf")), round(84 * S))
font.set_variation_by_name("Black")
MAXW = ((SX1 - SX0) / (POP["overshoot"] if STYLE == "pop" else 1) if SAFE_ON else 860 * S)  # widest caption line (pop leaves room for its overshoot)


def wrap(text, draw, stroke=0):
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial.replace("~", ""), font=font) + 2 * stroke > MAXW and cur:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    return lines + [cur]


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))


def ease_out_back(x, overshoot):
    c1 = 1.70158 * (overshoot - 1) / 0.1
    c3 = c1 + 1
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


def pop_scale(t_since_start):
    """0 -> 1 with a slight overshoot; sampled half a frame in so the first frame is already visible."""
    x = (t_since_start + 0.5 / FPSN) / POP["duration"]
    return 1.0 if x >= 1 else ease_out_back(max(x, 0.0), POP["overshoot"])


def build_pop_chunks():
    """One entry per on-screen chunk: output-time window, words with output times, centre y override."""
    chunks = []
    for i, cap in enumerate(CAPTIONS):
        src = cap.get("src", 0)
        a = to_out(src, cap["start"])
        nxt = to_out(CAPTIONS[i + 1].get("src", 0), CAPTIONS[i + 1]["start"]) if i + 1 < len(CAPTIONS) else TOTAL
        if cap.get("words"):
            ws = [(w[0], to_out_clamped(src, w[1]), to_out_clamped(src, w[2])) for w in cap["words"]]
        else:  # no word timings: split into <= max_words pieces spread by letter count across this caption
            toks = cap["text"].split()
            per = math.ceil(len(toks) / math.ceil(len(toks) / POP["max_words"]))
            groups = [toks[k : k + per] for k in range(0, len(toks), per)]
            total_chars = sum(len(t) for t in toks)
            span, t0, ws = nxt - a, a, []
            for g in groups:
                for tok in g:
                    d = span * len(tok) / total_chars
                    ws.append((tok, t0, t0 + d))
                    t0 += d
        words = [(w, s, e) for w, s, e in ws]
        end = nxt
        if cap.get("words"):  # captions vanish in silences instead of hanging on
            end = min(nxt, words[-1][2] + 0.2) if nxt - words[-1][2] > 0.4 else nxt
            a = max(0.0, words[0][1] - POP["lead"])
        chunks.append({"a": a, "b": end, "words": words, "y": cap.get("y", POP["y"])})
    return chunks


def pop_block(words, ai):
    """RGBA block image for one chunk with word ai highlighted. Returns (image, alpha bbox)."""
    stroke = round(POP["stroke"] * S)
    pad = stroke + 4
    probe = ImageDraw.Draw(Image.new("RGBA", (4, 4)))
    lines = wrap(" ".join(("~" if r else "") + w for (w, r) in words), probe, stroke)
    asc = font.getmetrics()[0]
    lh = 106 * S
    widths = [probe.textlength(l.replace("~", ""), font=font) for l in lines]
    img = Image.new("RGBA", (round(max(widths)) + 2 * pad, round(len(lines) * lh) + pad + 14), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    idx = 0
    for li, line in enumerate(lines):
        x = (img.width - widths[li]) / 2
        toks = line.split()
        for j, tok in enumerate(toks):
            col = RED if "~" in tok else "white"
            if idx == ai and POP["highlight"]:
                col = POP["highlight"]
            txt = tok.replace("~", "") + (" " if j < len(toks) - 1 else "")
            d.text((x, pad + asc + li * lh), txt, font=font, fill=col, anchor="ls", stroke_width=stroke, stroke_fill="black")
            x += d.textlength(txt, font=font)
            idx += 1
    return img, img.getchannel("A").getbbox(), len(lines)


def build_pop_track(path):
    """Caption track as an RGBA .mov on the output timeline: hard swap, scale-in pop, active word colour."""
    chunks = build_pop_chunks()
    nframes = int(math.ceil(TOTAL * FPSN)) + 2
    enc = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", FPS, "-i", "-",
         "-c:v", "qtrle", "-pix_fmt", "argb", path],
        stdin=subprocess.PIPE,
    )
    blank = np.zeros((H, W, 4), np.uint8)
    cache, placed, first_frame = {}, {}, {}
    ci = 0
    for n in range(nframes):
        t = n / FPSN
        while ci < len(chunks) and t >= chunks[ci]["b"] - 1e-4:
            ci += 1
        frame = blank
        if ci < len(chunks) and t >= chunks[ci]["a"] - 1e-4:
            ch = chunks[ci]
            words = [(w.lstrip("~"), w.startswith("~")) for (w, _, _) in ch["words"]]
            active = -1
            for j, (_, ws, we) in enumerate(ch["words"]):
                if t >= ws - 1e-4:
                    active = j
            if active >= 0 and t > ch["words"][active][2] + 0.35 and active < len(words) - 1:
                active = -1
            if not POP["highlight"]:
                active = -1
            key = (ci, active)
            if key not in cache:
                cache[key] = pop_block(words, active)
            img, bbox, nlines = cache[key]
            top = (1330 - nlines * 50) * S - (4 + round(POP["stroke"] * S))  # same default spot as classic captions
            if ch["y"] is not None:
                top = ch["y"] * H - img.height / 2
            if SAFE_ON:  # keep the glyph box (not the padding) inside the safe window
                top = min(max(top, SY0 - bbox[1]), SY1 - bbox[3])
            cx = W / 2
            first_frame.setdefault(ci, n)  # the pop always starts on the chunk's first rendered frame
            s = pop_scale((n - first_frame[ci]) / FPSN)
            if ci not in placed:
                placed[ci] = (cx, top + img.height / 2, bbox, img.size)
                AUDIT.append((f"pop chunk {ci} '{' '.join(w for w, _ in words)}'", (cx - img.width / 2 + bbox[0], top + bbox[1], cx - img.width / 2 + bbox[2], top + bbox[3]), POP["overshoot"], (cx, top + img.height / 2)))
            if s > 0.02:
                im = img if abs(s - 1) < 1e-3 else img.resize((max(1, round(img.width * s)), max(1, round(img.height * s))), Image.LANCZOS)
                x0 = round(cx - im.width / 2)
                y0 = round(top + img.height / 2 - im.height / 2)
                arr = np.asarray(im)
                ax0, ay0 = max(0, x0), max(0, y0)
                ax1, ay1 = min(W, x0 + im.width), min(H, y0 + im.height)
                frame = blank.copy()
                frame[ay0:ay1, ax0:ax1] = arr[ay0 - y0 : ay1 - y0, ax0 - x0 : ax1 - x0]
        enc.stdin.write(frame.tobytes())
    enc.stdin.close()
    enc.wait()
    return chunks


n_src = len(SOURCES)
SPRITE_IN = 2 * n_src
FIRST_CARD = SPRITE_IN + (1 if SPRITE else 0)
FIRST_CAP = FIRST_CARD + len(CARDS)
inputs, filters, prev = [], [], "[v]"
sprite_path = None
pop_events = []  # output times where a pop SFX fires (cards, sprite)
if STYLE == "pop":
    track = asset(f"captions-pop-{TAG}.mov")
    build_pop_track(track)
    inputs += ["-i", track]
    filters.append(f"[{FIRST_CAP}:v]format=rgba[popcap];{prev}[popcap]overlay=format=auto[cpop]")
    prev = "[cpop]"
else:
    for i, cap in enumerate(CAPTIONS):
        a = to_out(cap.get("src", 0), cap["start"])
        b = to_out(CAPTIONS[i + 1].get("src", 0), CAPTIONS[i + 1]["start"]) if i + 1 < len(CAPTIONS) else TOTAL + 1
        text = cap["text"]
        img = Image.new("RGBA", (W, H))
        draw = ImageDraw.Draw(img)
        lines = wrap(text, draw, round(7 * S) if SAFE_ON else 0)
        y = (1330 - len(lines) * 50) * S
        if SAFE_ON:  # a caption block always stays between the safe top and bottom
            block = len(lines) * 106 * S
            y = min(max(y, SY0 + 8 * S), SY1 - block)
        for line in lines:
            x = W / 2 - draw.textlength(line.replace("~", ""), font=font) / 2
            for j, word in enumerate(line.split()):
                text_word = word.replace("~", "") + (" " if j < len(line.split()) - 1 else "")
                draw.text((x, y + font.getmetrics()[0]), text_word, font=font, fill=RED if "~" in word else "white", anchor="ls", stroke_width=round(7 * S), stroke_fill="black")
                if SPRITE and text == SPRITE["caption"] and word.strip(",.") == SPRITE["word"]:
                    sprite_path = (x, x + draw.textlength(word, font=font), y + font.getmetrics()[0] * 0.55, a, b)
                x += draw.textlength(text_word, font=font)
            y += 106 * S
        bb = img.getchannel("A").getbbox()
        if bb:
            AUDIT.append((f"caption {i} '{text}'", bb, 1.0, None))
        path = os.path.join(PROJECT, f"cap-{TAG}-{i:02d}.png")
        img.save(path)
        inputs += ["-i", path]
        filters.append(f"{prev}[{FIRST_CAP + i}:v]overlay=enable='between(t,{a:.3f},{b - 0.001:.3f})'[c{i}]")
        prev = f"[c{i}]"

if SPRITE:
    sx0, sx1, sy, sa, sb = sprite_path
    size = round(80 * S)
    pop_events.append(sa)
    sprite_x = f"{sx0 - size:.0f}+{sx1 - sx0 + 2 * size:.0f}*(t-{sa:.3f})/{sb - sa:.3f}-overlay_w/2"
    if SAFE_ON:
        sprite_x = f"clip({sprite_x},{SX0:.0f},{SX1:.0f}-overlay_w)"
    filters.append(
        f"[{SPRITE_IN}:v]scale={size}:-1,format=rgba,rotate=a='PI/2+0.14*sin(45*t)':c=none:ow=hypot(iw\\,ih):oh=ow[sp];"
        f"{prev}[sp]overlay=x='{sprite_x}':"
        f"y='{sy:.0f}-overlay_h/2+{3 * S:.1f}*sin(70*t)':enable='between(t,{sa:.3f},{sb:.3f})'[csp]"
    )
    prev = "[csp]"

for k, card in enumerate(CARDS):
    la, lb = to_out(card["src"], card["start"]), to_out(card["src"], card["end"])
    cw, ch = Image.open(asset(card["image"])).size
    scale, cy = S * 0.95, 330 * S
    if SAFE_ON:  # shrink a wide card to the safe width, and keep it inside the safe top and bottom
        scale = min(scale, (SX1 - SX0) / cw)
        cy = min(max(cy, SY0), SY1 - ch * scale)
    AUDIT.append((f"card {k} {card['image']}", ((W - cw * scale) / 2, cy, (W + cw * scale) / 2, cy + ch * scale), 1.0, None))
    if card.get("pop", True):
        pop_events.append(la)
    filters.append(
        f"[{FIRST_CARD + k}:v]scale=iw*{scale:.4f}:-1,format=rgba,fade=t=in:st={la:.3f}:d=0.15:alpha=1,fade=t=out:st={lb - 0.15:.3f}:d=0.15:alpha=1[lg{k}];"
        f"{prev}[lg{k}]overlay=x=(W-w)/2:y={cy:.0f}:enable='between(t,{la:.3f},{lb:.3f})'[clg{k}]"
    )
    prev = f"[clg{k}]"

extra = FIRST_CAP + len(inputs) // 2
if DEBUG_ZONES:
    if not safezone.is_vertical(W, H):
        print("--safe-zones ignored: output is not vertical", file=sys.stderr)
    else:
        dbg = asset(f"safezones-{W}x{H}.png")
        safezone.debug_layer(W, H, dbg)
        inputs += ["-i", dbg]
        filters.append(f"{prev}[{extra}:v]overlay=0:0[cdbg]")
        prev = "[cdbg]"
        extra += 1

n = len(KEEP)
segs = []
for i, (src, a, b) in enumerate(KEEP):
    vpad = (f",tpad=start_mode=clone:start_duration={HOLD}" if i else "") + (f",tpad=stop_mode=clone:stop_duration={HOLD}" if i < n - 1 else "")
    apad = (f",adelay={HOLD * 1000:.0f}:all=1" if i else "") + (f",apad=pad_dur={HOLD}" if i < n - 1 else "")
    pre = SOURCES[src].get("pre", "null")
    segs.append(f"[{src}:v]trim={a}:{b},setpts=PTS-STARTPTS,fps={FPS},scale={W}:{H}:flags=lanczos,format=yuv420p,{pre},format=yuv420p{vpad}[v{i}];")
    segs.append(f"[{n_src + src}:a:0]atrim={a}:{b},asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo{apad}[a{i}];")
length = KEEP[0][2] - KEEP[0][1] + HOLD
vchain, achain = "[v0]", "[a0]"
for i in range(1, n):
    _, a, b = KEEP[i]
    seg_len = b - a + HOLD + (HOLD if i < n - 1 else 0)
    segs.append(f"{vchain}[v{i}]xfade=transition=fade:duration={FADE}:offset={length - FADE:.3f}[vx{i}];")
    segs.append(f"{achain}[a{i}]acrossfade=d={FADE}:c1=tri:c2=tri[ax{i}];")
    vchain, achain = f"[vx{i}]", f"[ax{i}]"
    length += seg_len - FADE

# Optional pop SFX under the voice at every card / sprite appearance.
sfx_in, audio_tail = [], f"{achain}anull[aout]"
if SFX["pop"] and pop_events:
    pop_file = asset(SFX["file"]) if SFX["file"] else os.path.join(HERE, "..", "assets", "pop.wav")
    sfx_in = ["-i", pop_file]
    sfx_idx = extra
    k = len(pop_events)
    parts = [f"[{sfx_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={SFX['volume_db']}dB,asplit={k}" + "".join(f"[s{j}]" for j in range(k))]
    for j, t in enumerate(pop_events):
        parts.append(f"[s{j}]adelay={max(0, round(t * 1000))}:all=1[p{j}]")
    parts.append(f"{achain}" + "".join(f"[p{j}]" for j in range(k)) + f"amix=inputs={k + 1}:normalize=0:duration=first,alimiter=limit=0.97:latency=1[aout]")
    audio_tail = ";".join(parts)
if STILL is not None:
    audio_tail = f"{achain}anullsink"

graph = (
    "".join(segs)
    + f"{vchain}{LOOK},format=rgb24[v];"
    + ";".join(filters)
    + f";{prev}scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[out];"
    + audio_tail
)

# Safe-zone check: every caption, card and pop chunk against the safe window (vertical exports).
if safezone.is_vertical(W, H):
    bad = 0
    for what, bb, grow, centre in AUDIT:
        if grow != 1.0 and centre:  # pop overshoot grows the box about its centre
            bb = (centre[0] + (bb[0] - centre[0]) * grow, centre[1] + (bb[1] - centre[1]) * grow, centre[0] + (bb[2] - centre[0]) * grow, centre[1] + (bb[3] - centre[1]) * grow)
        v = safezone.violations(bb, W, H)
        if v and SAFE_ON:
            bad += 1
            print(f"SAFE-ZONE WARN {what}: outside by {', '.join(v)}", file=sys.stderr)
        elif v:
            print(f"safe zones off; {what} would be outside: {', '.join(v)}", file=sys.stderr)
    print(f"safe-zone check: {len(AUDIT) - bad}/{len(AUDIT)} items inside the safe window" + ("" if SAFE_ON else " (placement not enforced)"), file=sys.stderr)

loop = lambda name: ["-loop", "1", "-framerate", FPS, "-t", f"{TOTAL:.3f}", "-i", asset(name)]
if STILL is not None:
    out_args = ["-map", "[out]", "-ss", f"{STILL:.3f}", "-frames:v", "1", OUT]
else:
    out_args = [
        "-map", "[out]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "slow", "-crf", CRF, *RATE, "-profile:v", "high", "-level", "5.2" if W > 1920 else "4.2",
        "-r", FPS, "-g", str(int(FPS) * 2), "-x264-params", "aq-mode=3",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-movflags", "+faststart", OUT,
    ]
subprocess.run(
    ["ffmpeg", "-v", "error", "-stats", "-y",
     *[x for s in SOURCES for x in ("-i", asset(s["video"]))],
     *[x for s in SOURCES for x in ("-i", asset(s["audio"]))],
     *(loop(SPRITE["image"]) if SPRITE else []),
     *[x for c in CARDS for x in loop(c["image"])],
     *inputs, *sfx_in, "-filter_complex", graph,
     *out_args],
    check=True,
)
