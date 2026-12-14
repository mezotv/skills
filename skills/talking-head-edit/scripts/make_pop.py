"""Writes assets/pop.wav: a short "bubble pop" (about 0.16 s, 48 kHz mono, peak -1 dBFS).
No dependencies. Re-run to regenerate:  python3 scripts/make_pop.py assets/pop.wav
"""
import math
import random
import struct
import sys
import wave

OUT = sys.argv[1] if len(sys.argv) > 1 else "assets/pop.wav"
SR, DUR = 48000, 0.16
random.seed(7)
n = int(SR * DUR)
samples, phase = [], 0.0
for i in range(n):
    t = i / SR
    freq = 260 + 1500 * math.exp(-t / 0.018)  # fast downward chirp
    phase += 2 * math.pi * freq / SR
    body = math.sin(phase) * math.exp(-t / 0.035)
    click = (random.random() * 2 - 1) * math.exp(-t / 0.0015) * 0.6  # crisp first millisecond
    fade = min(1.0, (n - i) / (SR * 0.01))
    samples.append((body + click) * fade)
peak = max(abs(x) for x in samples)
gain = 10 ** (-1 / 20) / peak
with wave.open(OUT, "wb") as w:
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes(b"".join(struct.pack("<h", round(x * gain * 32767)) for x in samples))
print(f"wrote {OUT}: {n} samples, peak -1 dBFS")
