---
name: talking-head-edit
description: Dominik's workflow for editing a phone-shot talking-head or founder video (iPhone selfie, launch announcement, product update) into a polished vertical post for X, TikTok and Instagram Reels. Use whenever the user wants to edit a selfie or talking-to-camera clip, cut out fumbles, filler words, pauses or tongue/lip-lick frames, colour grade it, add burned-in subtitles or captions, add logos or emoji overlays when a product is mentioned, splice in another section, or export platform versions. Also use when they send a video from their phone and want it "ready for Twitter/TikTok/Instagram".
---

# talking-head-edit

Turns raw iPhone selfie footage into a captioned, graded vertical video with
soft jump cuts, then exports an X version and a 4K TikTok/Instagram version.
Every default below is a preference the user stated while editing; follow them
unless they say otherwise.

Scripts live in `scripts/`. A project is one folder holding `edit.json`,
`captions.json` and the assets they name (see `references/*.example.json`).

## 1. Get the footage

The user is often away from their computer. Offer a phone upload link:

```bash
PHONE_TOKEN=$(openssl rand -hex 12) UPLOAD_DIR=<project>/incoming bun scripts/phone.ts   # background
cloudflared tunnel --url http://localhost:8787                                          # background
```

Send `https://<quick-tunnel>.trycloudflare.com/<token>`. The page uploads in
20 MB chunks because quick tunnels reject single requests over 100 MB. Check
the logged size matches, then stop both processes. To deliver finished files,
run it again with `SERVE_DIR=<out>` and link `/<token>/f/<file>.mp4`. Kill the
tunnel as soon as the user has the files.

## 2. Transcribe and find the cuts

- Words: `npx hyperframes transcribe <audio.wav> --engine parakeet --json`
  (`hyperframes models install parakeet` once). Whisper.cpp word timestamps
  drift by up to 0.4 s and are only good for slice checks.
- Map the waveform with 20 ms RMS bars and `silencedetect`. Confirm what a
  range contains by transcribing just that slice.
- Cut: filler ("and, um, yeah"), false starts, long breath gaps, words the user
  names ("cut out per person"), and dead air at the head and tail.
- Before fixing any cut point, tile the mouth region at 15 fps around it. The
  user does not want tongue-out or lip-licking frames on screen; end the cut
  on the last clean frame even if the audio pause is shorter.
- Keep about 0.1 to 0.25 s of natural pause on each side. Cuts that are too
  tight were rejected as "too aggressive".
- Inserting another clip: split the main clip at a waveform dip between
  sentences and put the new section there.

Write the result as `keep: [[source, start, end], ...]` in output order.
`render.py` joins every cut with a 0.16 s dissolve over held frames plus an
audio crossfade, so cut-out frames never bleed into the blend.

## 3. Colour

- iPhone footage is HDR (HLG, BT.2020). Never hand-roll the HDR to SDR
  conversion; a custom LUT blew out the face. Use Apple's tone mapping on the
  Mac, then grade on top:
  `avconvert -s in.MOV -p Preset3840x2160 -o sdr.mov --multiPass` (outputs 4K
  30 fps H.264 SDR; HEVC and ProRes presets keep HDR).
- Default look: `film` in `scripts/looks.sh` (faded blacks, olive greens, warm
  mids, cool shadows). `clean` and `moody` exist; when the user is unsure,
  render one frame of each side by side and let them pick.
- Every look includes skin-only smoothing: a bilateral blur masked by a
  `colorkey` on the skin tone. Sample the skin hex from the SDR frame and set
  `skin_key` in `edit.json`. The user wanted less skin detail and a less
  bright face, never a globally soft image.
- A clip shot somewhere else (warm indoor light) gets a per-source `pre`
  filter that matches it before the look, e.g.
  `colortemperature=temperature=8200:mix=1,huesaturation=colors=r+y:saturation=-0.2`.

## 4. Audio

Use the original audio. Noise reduction, EQ, de-essing, compression and
loudness normalisation were tried and rejected as worse. The only processing
is the crossfade at each cut. If two clips differ a lot in level, ask before
matching volume.

## 5. Captions and overlays

- `captions.json` entries: `{"src", "start", "text"}`; each runs until the next
  one starts. Two to five words, split at natural phrases; never let a caption
  wrap into an orphan like "for you and much / more."
- Time starts from Parakeet word starts snapped to waveform onsets:
  `uv run scripts/timing.py transcript.json audio.wav keys.json out.json [src]`
  where `keys.json` is `[["firstword", "Caption text"], ...]`. Read the printed
  waveform strip for every caption and override any that land mid-word.
- Style (built into `render.py`, `caption_style` "classic"; the pop-in alternative is below): Satoshi Black, 84 px at 1080 wide, white
  with a 7 px black stroke, centred around y = 1330 of 1920, which is clear
  of platform UI. Copy `Satoshi-Variable.ttf` into the project.
- Fix the transcript's spelling of names and products (Dominik, Notra,
  Mintlify, c15t in lowercase), but keep the words as spoken.
- On-screen corrections: wrap a word in `~` to draw it in red (#FF4D4D), e.g.
  `"~*is~ our managed solution"` over audio that says "will be".
- Product mentions: show the logo as a white rounded card with a flat 1 px
  border (`uv run scripts/logo_card.py <logo.svg|Logo.tsx> card.png`). Take
  logos from the product's own repo before searching the web. Cards sit at the
  top of the frame (y = 330), never over the face, and fade in and out over
  0.15 s, cross-fading when two products are mentioned back to back.
- A playful sprite can walk across one word: `uv run scripts/emoji_sprite.py 🕷 spider.png`
  (white sticker outline so it reads on the black stroke), then set `sprite`
  in `edit.json` to the caption text and word.

### Safe zones (9:16 exports)

Reels, TikTok and Shorts cover the edges with their own UI. The safe window,
measured from a Reels explainer that draws it (1080x1920), is **x 153 to 928,
y 212 to 1598**, i.e. 14.2 % off the left, 14.1 % off the right, 11.0 % off the
top and 16.8 % off the bottom. Inside it, the right-hand button column
(x >= 926, y >= 896) and the description strip (y >= 1596) are the worst
offenders. Numbers live in `scripts/safezone.py` as fractions of the frame, so
they hold at 270x480, 1080x1920 and 2160x3840.

- Defaults already inside the window: captions at y = 1330 (69 %) and logo cards
  at y = 330 (17 %).
- `render.py` now enforces the window on vertical outputs: caption lines wrap at
  the safe width (777 px at 1080 wide, instead of 860), caption blocks and logo
  cards are clamped between the safe top and bottom, wide cards shrink to fit,
  and the sprite stays inside. A five-word caption that used to fit on one line
  across 860 px can now wrap onto two. Set `"safe_zones": false` in `edit.json`
  to get the old placement back exactly. Landscape outputs are never touched.
- Where things go: eye line at y = 655 (34 %, band 618 to 719), not at y = 415
  (22 %); top spot x 286 to 793, y 224 to 415; caption band y 980 to 1121
  (centre 1050, 55 %); bottom spot y 1156 to 1483. Nothing in the margins or the
  bottom 17 %.
- A caption entry can move with `"y"` (fraction of the frame height for the block
  centre, e.g. `0.78` for the "down here" spot, `0.55` for the centre) in pop mode;
  it is clamped into the window.
- **Check step.** Every vertical render prints `safe-zone check: N/N items inside
  the safe window` and a `SAFE-ZONE WARN` line per caption, card or pop chunk that
  sticks out (pop chunks are checked at their overshoot size). To see it, draw the
  zones and write one frame:

  ```bash
  uv run scripts/render.py <project> out/zones.png 1080 1920 30 16 --safe-zones --still 7.0
  ```

  Red is keep clear, the green dashed outline is the safe window, the green band
  is the eye line, the tan band is the caption band. Drop `--still` (and use an
  .mp4 name) to burn the overlay into a short test video.

### Pop-in captions (optional)

Default stays `"caption_style": "classic"`. Set `"caption_style": "pop"` for the
phrase-pop look: one to four words at a time, each chunk scales in from 0 to
100 % with a slight overshoot over about 0.12 s (4 frames at 30 fps), and the
previous chunk disappears on the same frame (hard swap). Same Satoshi Black, white
fill and black stroke as classic, so the verbatim and plain-Satoshi rules hold.

```json
"caption_style": "pop",
"pop": {"max_words": 4, "duration": 0.12, "overshoot": 1.08,
        "highlight": "#8B5CF6", "stroke": 7, "y": null, "lead": 0.03}
```

- `highlight`: colour of the word being said (Notra purple above); `null` keeps
  the whole chunk white. The rest of the chunk stays white.
- `stroke`: black outline in px at 1080 wide; the reference reel has none, Dominik's
  default keeps 7. `y`: default block centre as a fraction of the height (also
  settable per entry).
- Build the chunks from word timings (they never span a cut and stay verbatim):
  `python3 scripts/pop_chunks.py transcript.json captions.json --edit edit.json`.
  Entries carry `"words": [[word, start, end], ...]` in source time (see
  `references/captions.pop.example.json`). Fix names by hand afterwards.
- Without `words`, an entry's text is split into chunks of at most `max_words`
  and spread over its time by letter count, like the classic entries.
- Chunks appear 0.03 s before the word and vanish after the last word unless the
  next chunk follows within 0.4 s. `~word~` red corrections still work.
- The captions are rendered to a transparent track (`captions-pop-<name>.mov`) in
  the project folder, then overlaid, so the animation is frame exact. The emoji
  sprite is classic-only.

### Pop SFX (optional)

`"sfx": {"pop": true, "volume_db": -4}` plays a short pop (`assets/pop.wav`, 0.16 s,
regenerate with `scripts/make_pop.py`) whenever a logo card or the sprite appears,
mixed under the voice. A card can opt out with `"pop": false`, and `"file"` points
at your own wav in the project. At -4 dB the pop peaks near -13 dBFS against
speech peaks near -4 dBFS. Overlays only; captions never get a sound, as in the
reference reel. The mix goes through a limiter at 0.97 with latency compensation,
so voice timing does not move.

## 6. Render

```bash
uv run scripts/render.py <project> out/x.mp4 1080 1920 30 14 -maxrate 25M -bufsize 50M
uv run scripts/render.py <project> out/4k.mp4 2160 3840 30 12
```

- X: 1080x1920, 30 fps, CRF 14, peaks capped at 25 Mbps.
- TikTok and Instagram Reels: 4K 2160x3840, 30 fps, CRF 12, no bitrate cap,
  because the user wants the highest quality. The file lands around 400 to
  500 MB; TikTok's phone app has historically capped uploads near 287 MB, so
  say to upload there from the web or offer a smaller copy.
- Always do a 270x480 local test render first; it catches graph errors in
  seconds.
- The user's MacBook struggles with 4K. Offload full renders to a boat.dev
  sandbox via `scripts/boat.sh` (key in `$BOAT_KEY_FILE`, default
  `~/.config/boat/key`, never on a command line or in the repo): `create large`,
  `put` a tar of the project and scripts, `detach` the renders one after
  another (two parallel `uv run` calls race on env creation), poll for a
  `.done` file, `fetch`, then `delete`. Sandboxes auto-stop after an hour, so
  start a fresh one rather than racing the TTL. `avconvert` must still run on
  the Mac.

## 7. Review before handing back

You cannot watch the video, so say so and check what you can:

- Transcribe the final file's audio and read it end to end.
- Contact sheet of stills across the timeline, plus mouth crops at every cut.
- Compare each caption start against the final file's word timings.
- Vertical exports: read the `safe-zone check` line from `render.py` and look at one `--safe-zones --still` frame (see Safe zones).

Show the user screenshots, not just file paths. They review on their phone.
