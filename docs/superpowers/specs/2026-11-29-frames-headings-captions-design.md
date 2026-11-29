# Facecam frames, headings and captions — design

Date: 2026-11-29 · Status: approved · Captions delivered (Plan 1) · Mockups: `.superpowers/brainstorm/82-1795907863/content/` (frames-v2, headings, captions)

## Why

Clipynator's clips look like everyone else's: a plain facecam box, one caption look per style with shadows baked in, and four heading looks with no motion. The owner wants clips that stand out (animated facecam frames, better headings) and captions that are smooth, never run off the frame, have no unwanted shadows, and are fully adjustable. The looks were chosen in the mockups on real footage; this document turns them into a buildable plan.

## Goals

- **Facecam frames**: 9 animated styles, all with colour/thickness/glow/roundness/speed controls and an optional name tag and LIVE pill.
- **Headings** (the opening line): 8 new looks and 6 entrance animations, with position, key-word colour, size and time on screen.
- **Captions**: full control over every visual part; per-word motion; no text outside a chosen safe width; shadow only when the user turns it on.
- The **Editor preview shows the same look** the export produces (close enough that nothing surprises: same layout, colours, sizes, timing; tiny anti-aliasing differences are acceptable).
- Everything is **saved per clip** and can be **saved as a creator's style** (existing Creators → Edit style / "Save this look as X's style").

## Non-goals

- No motion tracking (the frame follows the facecam box, which is fixed per clip).
- No new caption timing or transcription work; word timings stay as they are.
- No per-word manual styling (e.g. colouring one word by hand) in this round.
- No 3D, particles or video-file overlays from outside.

## Anti-goals (would be a failure even if it "works")

- Renders noticeably slower: a normal clip must not get more than ~3 s slower; live clipping must stay near real time.
- The preview and the export disagreeing (the reason the Editor preview was rebuilt earlier).
- Breaking existing clips: old clips re-edit and export exactly as before unless the user picks a new option.
- Shadows or outlines returning by default after the user switched them off.

## Approaches considered

| | How | Trade-off |
|---|---|---|
| 1. All libass (ASS subtitles) | Frames as ASS vector drawings with `\t` colour/alpha animation; headings and captions as ASS | Fastest. Cannot do the rotating gradient ring, gold light sweep, glass shine or blur; exports would not match the mockups. |
| 2. Headless browser | Render the mockup HTML/CSS frame by frame in Chromium, overlay the PNG sequence | Pixel-identical to the mockups. +~150 MB Chromium, +10–20 s per clip for heading frames; too slow for live and batch clipping. |
| **3. Hybrid (chosen)** | **Captions in libass** (fast, frame-accurate to words). **Frames and headings drawn in Python with Pillow** into short transparent animated layers overlaid by FFmpeg | All mockup looks are possible; frames are drawn once per style+size and cached; headings cost ~1–3 s per clip. The Editor preview must re-implement each look in canvas (small differences possible). |

**Chosen: 3 (hybrid)**, picked by the owner for speed plus fidelity.

## The design

### 1. Settings (what is stored per clip)

New keys, all optional; absent = today's behaviour. They join `styling.KEYS`-style lists so they flow through re-edit (`reedit.CHANGE_KEYS`), creator styles (`creators.OPT_KEYS`), Make clips (`extras.styleFields`) and live clipping (creator opts), like existing style keys do.

**Frame** (`frame_*`): `frame_style` (none | neon | ring | hud | sticker | glass | live | glitch | gold | duo), `frame_c1`, `frame_c2` (hex), `frame_thickness` (1–10 px at 1080 wide), `frame_glow` (0–40), `frame_radius` (0–60, ignored for circle), `frame_speed` (0.3–2.5), `frame_name` (bool), `frame_name_text` (≤ 30 chars; default the creator's display name, else empty), `frame_name_pos` (bottom | corner), `frame_live` (bool).

**Heading** (existing `hook_*` plus): `hook_style` gains `highlight | glass | outline | split | news | gradient | bubble` alongside the existing `impact | neon | banner | box` (Impact gets the thicker outline + drop shadow from the mockup). New: `hook_in` (pop | slide | drop | punch | wipe | type; default pop), `hook_pos` (under_cam | middle | over_cam), `hook_key` (the accent word; empty = today's automatic keyword pick in `hooks.keyword`), `hook_c1`, `hook_c2`, `hook_size` (0.7–1.4). `hook_duration` already exists.

**Captions** (existing `caption_*` / `brands.KEYS` plus): `caption_lines` (1 | 2), `caption_case` (upper | normal | lower), `caption_width` (60–92 % of frame width; the safe area), `caption_outline_w` (0–10), `caption_outline_c`, `caption_shadow` (off | soft | hard; **default off**), `caption_shadow_d` (0–10), `caption_bg` (none | line | word), `caption_bg_c`, `caption_bg_a` (20–100 %), `caption_hl` (color | pill | under | scale), `caption_in` (pop | bounce | fade | slide | none), `caption_reveal` (line | spoken). The 8 caption presets (Karaoke, TikTok, Pill, Bold pop, Boxed line, Clean, Soft neon, Comic) are named bundles of these values; picking a preset fills the controls, the clip stores the values, not the preset name. Existing caption styles keep rendering as they do now when none of the new keys are set.

### 2. Rendering

**Captions (libass, `captions.write`)**
- Wrapping: `MarginL`/`MarginR` from `caption_width`, `WrapStyle` smart wrap, words grouped by `caption_lines × words per line` as now; one long word is scaled down (`\fscx`) instead of leaving the safe area. This is the "no bleeding" fix: no line is ever wider than the safe width.
- Outline/shadow: `Outline` = `caption_outline_w`, `Shadow` = 0 when off; soft = `\shad` with a `\blur` on the shadow layer via a second event layer, hard = `\shad` without blur. Styles stop baking shadow colours (`\4c`) unless their preset sets them.
- Background: `line` = `BorderStyle 3` box per line; `word` = an ASS drawing box per word measured with the font's metrics (Pillow `ImageFont.getbbox`) so boxes fit words exactly.
- Spoken-word highlight: colour (today), pill (a drawn rounded box behind the active word, animated in with `\t`), underline (drawn bar), scale (`\t(\fscx118\fscy118)`).
- Motion: per-word `\t` and `\fad` (pop = scale 40→100 % over 0.22 s; bounce = move up 0.6 em with overshoot; fade = alpha + blur; slide = whole line moves 0.5 em up). Reveal = line (all words, spoken one lit) or spoken (words appear at their start time; their space is kept so the line does not jump).

**Facecam frames (new `frames.py`, Pillow)**
- Input: the cam layer's box from `layouts.geometry()` (rectangle or circle), the frame settings, fps.
- Output: a loopable RGBA clip (`.mov`, qtrle or png codec) of one animation cycle, sized to the cam box plus glow margin, cached in `data/frame_cache/` keyed by style + every frame setting + box size + fps. A clip reuses the cache; first use draws it (target < 2 s for a 2–3 s loop at 30 fps).
- Drawing per style follows the mockups: neon (two-layer stroke + Gaussian glow with a short flicker), ring (conic gradient rotated per frame, masked to a ring, glow), hud (corner brackets scaled per frame, scanlines over the cam, blinking REC), sticker (white + colour outline, hard shadow; the wobble rotates the **frame overlay only**, not the cam video), glass (shine gradient, soft drop shadow, thin light border), live (red border + glow, LIVE pill pulse), glitch (RGB-split offsets on a few frames per cycle), gold (metal gradient with a moving highlight band), duo (two-colour split that swaps). Name tag and LIVE pill are drawn into the same layer (font: bundled Poppins).
- Compositing: `styling.Plan` adds the cached clip as an extra input with `-stream_loop -1` and overlays it at the cam box position, after the layout and before captions. Circle layouts get round frames.

**Headings (`hooks.py` + new `headings.py`, Pillow)**
- New looks are drawn by Pillow as an RGBA clip lasting `hook_duration` (+ 0.3 s fade out), sized to the heading's bounding box, at the chosen position (`under_cam` = just below the cam layer, `middle`, `over_cam` = over the top of the cam layer). Entrance animations are computed per frame (per-word scale/offset/alpha for pop, drop, type; whole-block for slide, punch, wipe).
- Existing looks (impact, neon, banner, box) keep their ASS rendering so old clips are unchanged; the improved Impact is a parameter change there.
- The key word uses `hook_key` when set, otherwise `hooks.keyword()` as today.
- Composited by `styling.Plan` like the frame layer, starting at t = 0.

### 3. Editor and Create clips

- **Editor** (Clip editor right panel): new tab **Frame** (style grid, two colours + 5 colour pairs, thickness, glow, roundness, speed, name tag text + position, LIVE pill); the **Captions** tab gains the presets row and the new controls (grouped as Text, Colour, Edges & shadow, Background, Motion, like the mockup); the heading controls gain look, entrance, position, key word, colours, size, time on screen.
- **Preview**: the editor canvas draws frames, headings and captions with the same parameters (CSS-equivalent canvas code ported from the mockups), animated in time with playback. A "Show safe area" toggle draws the caption width guides.
- **Create clips** right bar: Caption / Heading tabs get the presets and the main choices; full controls live in the Editor.
- **Creators**: "Save this look as X's style" already saves the editor look; it now includes the new keys, so live auto-clips and pasted videos of that creator use them.

### 4. Compatibility and safety

- All new keys optional; validation rejects out-of-range values with a plain message (like `styling.number`).
- Clips without the new keys export byte-for-byte the same filter graph as today (test).
- Cache folder is size-capped (oldest entries removed past ~500 MB) and safe to delete.
- Fonts: only bundled fonts (fonts/) are used by Pillow and libass so preview, frames and captions agree.

## Decisions made (owner)

- All 9 frame styles; name tag and LIVE pill optional on every frame.
- All 8 new heading looks and 6 entrances; old 4 looks stay.
- Captions: the 8 presets and every control in the mockup; shadow off by default; "whole line, spoken word lit" is the default reveal.
- Hybrid rendering.

## Builder's calls (made by me; easy to revisit)

- Frame cycle length per style (2–3 s) and the exact glow radii are tuned to match the mockups by eye.
- Long single words shrink (`\fscx`) rather than break mid-word.
- Heading layer is drawn at output resolution only for its bounding box (smaller, faster).
- Cache key includes fps and size, so a 60 fps export draws its own frame clip.

## Answers from the builder check

- **Captions, new keys vs old styles.** The 13 `caption_style` values stay selectable everywhere. New `caption_*` keys are **overrides on top of the chosen style's look**; an unset key keeps that style's current behaviour. A preset sets `caption_style` (to the matching existing style: karaoke, tiktok, pill, boxed, clean, comic; Bold pop → hormozi, Soft neon → a new `softneon` style) plus explicit values for the new keys. When `caption_in` or `caption_reveal` is set it wins over `caption_anim`; otherwise `caption_anim` works as today.
- **Shadow default.** Every **new** clip (Create clips, live clipping, Studio) is written with an explicit `caption_shadow: off`, and creator styles saved from now on include it; so new clips have no shadow in any style unless the user turns it on. Clips without the key (all existing clips) keep their style's baked shadow, including when re-edited for something unrelated: the Editor only writes `caption_*` keys the user changed or that the clip already has. Creator styles saved before this change keep producing their shadow until re-saved.
- **Headings, old looks.** impact / neon / banner / box stay exactly as they are (ASS), so existing clips do not change. "Impact (better)" is a new look id `impact2` drawn by Pillow like the other new looks. The entrance, position, key word, colours and size controls apply to the new looks; the Editor hides them for the 4 old looks (and shows a hint to pick a new look for animation).
- **Text drawn by Pillow** (headings, name tags, caption word-box measuring) supports Latin text and emoji: bundled Poppins / Montserrat / Anton / Bangers / Bebas Neue / Luckiest Guy plus a bundled colour emoji font (Noto Color Emoji). Headings and captions are already written in Roman letters (Hinglish rule), so Devanagari is not drawn by Pillow; a heading containing Devanagari falls back to the old ASS look. Caption fonts set to a system font keep rendering through libass as today; for Pillow-drawn headings a system font maps to the closest bundled one.

- **Frames on edge-to-edge facecams** (stack, bottom, side): when a frame is on, the facecam becomes a **floating card** as in the approved mockups: the gameplay fills the whole frame behind it, and the cam is inset (margin ≈ 4 % of the width), rounded with `frame_radius` through an alpha mask, with the frame drawn around it. Captions and headings keep their positions relative to the card. With no frame (`frame_style` none/absent) layouts are exactly as today.

Status: approved by the owner on 2026-11-29 ("implement the design").

## Left to the builder

- Exact Pillow drawing code per style, codec choice for the RGBA clips (qtrle vs png in mov) after a speed check.
- How the editor canvas code is shared with capdraw.js (extend it or add `framedraw.js` / `headdraw.js`).
- Order of delivery: captions first (fixes the reported problems), then frames, then headings, then presets polish.
