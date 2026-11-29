# Hype edit (effects, sound, music, look) and the Hype caption preset — design

Date: 2026-11-30 · Status: draft for the owner's approval (captions decision added) · Reference: the Skyftbl77 Shorts analysed on 30 Nov
(C6aas9xFxm0, 0mhJZn-dnbI, 2YdCIh3VNZI, zUASu55gexo; frame sheets in the session scratchpad)

## Why

The owner's clips compete with edit channels like Skyftbl77 (up to 7.2M views a Short). Measured on four of their Shorts:
5–31 cuts in 22–44 s, punch zoom-ins on reactions, shake with motion blur, full-frame colour flashes, speed lines on
impacts, emoji pops, an ending card (dimmed last frame + a short line + emoji), a music bed that never goes silent
(quiet floor −19…−26 dB, wide stereo) ducked under speech, whooshes/booms lined up with cuts and effects, a very loud
master (−6.8…−8.8 LUFS integrated), a punchy saturated and sharpened look, and two-tone captions with a coloured keyword
line, glow, stage directions in asterisks (*STARTS RECORDING*) and star-censored swears (SH*T). Clipynator today makes
clean single-moment clips at −14 LUFS with no music and only three hand-placed cues (bass hit, sweep, white flash).
This design adds that finish as one switch. Story cutting (joining several moments) is a later, separate part.

## Owner decisions (30 Nov)

- **Off by default.** Effects go on a clip only when **Hype edit** is switched on; clips without it render exactly as today.
- **One switch in three places:** Create clips (that Make clips run), a creator's saved style (their Make and live clips),
  and the Editor (one clip).
- **Placed automatically, adjusted after.** When on, Clipynator places every effect itself; the owner moves, swaps,
  deletes or adds effects in the Editor.
- **Sounds** come from `data/sounds/` (the meme pack already cut into `data/sounds/meme/`, 32 files + `sounds.json`,
  plus anything the owner adds). Famous copyrighted sounds are skipped unless "Allow famous meme sounds" is on.
- **Music** from `data/sounds/music/`; no music until the owner puts tracks there.
- **Strength:** Light / Medium / Max (Medium ≈ an effect every 3–4 s, Max ≈ every 2–3 s like Skyftbl).
- **Loud master and Enhance look** come on with Hype edit.
- **Approach:** render with FFmpeg + Pillow layers (below); place with measured signals + a little AI.

## Goals

1. A clip with Hype edit on gets, automatically: punch zoom-ins, shake + motion blur, colour flashes, speed lines,
   emoji pops, an ending card, matching sound effects on each, a ducked music bed (when tracks exist), the loud master
   and the Enhance look.
2. Every placed effect is editable in a new Editor **Hype** tab, previewed on the Editor canvas.
3. A new **Hype** caption preset: two-tone lines with a coloured keyword line, glow, stage directions, star-censoring.
4. Works in Make clips, live clips (through the creator style) and re-edits, with the frames, headings and existing captions.

## Non-goals (this part)

Story cut / joining moments and "*10 MINUTES LATER*" cards (next part); circle highlight around a subject (needs a manual
tap; later); AI upscaling; licensed/trending music; a 1080×1400 export size (the existing 4:5 and 3:4 aspects cover it).

## Anti-goals

- Any change to clips that do not switch Hype edit on (render graph and audio must stay byte-identical).
- Famous copyrighted sounds placed without the owner opting in.
- Live clipping slowed noticeably (placement must be cheap; budget below).
- Clutter: an effect pile-up the owner has to clean every time (spacing rules below).

## Approaches considered

| Approach | Trade-off |
|---|---|
| **Render: FFmpeg + Pillow layers (chosen)** | Zoom/shake/flash/grade/sharpen and all audio in the existing export graph; emoji, speed lines and the ending card as small cached animated RGBA layers, exactly like facecam frames and the new headings. +1–3 s per clip. Editor preview re-implements them on canvas (small differences possible). |
| Render: headless browser | Any effect a web page can do, but +150 MB and +10–20 s per clip; too slow for live clips (already rejected for headings). |
| **Placement: signals + a little AI (chosen)** | Timing from what Clipynator already measures (loudness jumps, excitement words, laughter, cuts, action/flash detector, chat spikes); deterministic, free, instant. The AI only picks emoji, writes the ending line and stage directions, inside the opening-heading call Make clips already makes (`smart.py`). |
| Placement: full AI plan | Smarter on jokes, but an extra AI call per clip, slower, sometimes erratic. |

## The design

### 1. Settings (per clip; also in creator styles and Make clips)

- `hype` (bool, default absent = off), `hype_level` (`light` | `medium` | `max`, default `medium`),
  `hype_famous` (bool, default false), `hype_music` (`auto` | `none` | a file name in `data/sounds/music/`, default `auto`).
- `hype_cues`: the placed effects, **times relative to the clip start**, each
  `{kind, at, dur, sound?, emoji?, color?, auto}` with `kind` in `zoom | shake | flash | speed | emoji | whoosh`.
  `auto: true` marks a cue Clipynator placed; the owner's edits set `auto: false`.
- `hype_end`: `{text, emoji}` for the ending card (`text` ≤ 30 chars; empty = no card).
- The existing `effect_cues` (bass hit / sweep / white flash) and their Editor block stay as they are.
- Keys flow everywhere the frame and heading keys flow (validation, re-edit, creator styles, live clips, Make clips).

### 2. Placement (when `hype` is on and `hype_cues` is absent, or on "Re-place automatically")

Inputs (all already computed or cheap): the clip's audio loudness per 100 ms, the word list (excitement words via
`excite`, laughter words like haha/lmao/bro/no way), cut points (piece boundaries and scene cuts), the action
detector's flash/motion where available, and chat spikes for live clips.

- **zoom:** on the top loudness/excitement peaks; 1.00→1.18 in 0.12 s, hold ~0.5 s, ease back 0.25 s; centred on the
  facecam when the moment is a reaction (loud voice), else the frame centre; sound: boom/hit.
- **shake:** once on the single biggest peak; ~0.4 s, amplitude ~2–3 % of the frame, with motion blur; sound: impact.
- **flash:** on hard cuts; 0.15 s full-frame tint, colour rotating white / yellow / red; sound: whoosh.
- **speed:** on action-detector flashes or impact words ("crash", "boom", "WHAT"); 0.35 s radial lines; sound: whoosh/impact.
- **emoji:** on laughter / shock / wholesome words; 😂 💀 😭 ❤️ 🔥 🥹 picked by the AI from the words (fallback: a word map);
  0.9 s pop (0→1.2→1) in the upper third, kept out of the caption line and the app-UI safe zones.
- **ending card:** 1.2 s **added after** the clip's last frame (no content is lost): that frame frozen, dimmed ~45 %,
  desaturated ~50 %, the `hype_end` line in the heading font (white + accent colour) with one emoji; sound: a short
  sting. The AI writes the line ("SPEED MADE HIS DAY") in the title/hook step; live clips without that step get a line
  from a small template list keyed by the detected mood (funny / shock / wholesome), or no card.
- **Density:** Light one effect per ~6 s, Medium per 3–4 s, Max per 2–3 s; never two within 1.2 s; none before 0.6 s;
  none in the ending card. Sounds never stack: one sound per cue.
- **Sounds:** chosen by tag from `data/sounds/**/sounds.json` (`tags`: whoosh, boom, impact, laugh, ding, sting, …;
  `famous`: true/false). Built-in basics (whoosh, boom, impact, riser, ding, pop) are generated by FFmpeg once into
  `data/sounds/basic/` so Hype works with no packs. Famous sounds only when `hype_famous`.

### 3. Rendering (FFmpeg + Pillow, in the existing export)

- Zoom and shake: a `crop`/`scale` stage driven by per-frame expressions on the composed frame (before captions, after
  the layout, frame and heading layers), motion blur via `tblend`/`tmix` only inside shake spans.
- Flash: `drawbox`/`colorchannelmixer` spans like today's white flash.
- Speed lines, emoji, ending-card text: Pillow-drawn RGBA layers, cached like headings, overlaid at their times;
  the ending card freezes the last frame with `tpad`/`trim` and darkens it.
- Enhance (Hype only): saturation ~1.15, contrast ~1.06, `unsharp` light sharpening, light denoise only on 720p-or-less sources.
- Audio: cue sounds mixed at their times; music looped/trimmed to the clip at about −20 dB and ducked a further ~8 dB
  under speech (sidechain on the voice); then the **loud master** (−9 LUFS integrated, −1 dBTP, stronger compression)
  instead of the −14 LUFS chain. Clips without Hype keep today's chain.
- Budget: +≤ 3 s export time on a 60 s 1080p clip; placement ≤ 0.5 s; cached layers reused.

### 4. Hype caption preset

A ninth caption preset **Hype**: Poppins Black, upper case, two lines; line 1 white, line 2 (the keyword line) in an
accent colour that rotates per group (purple #B266FF, yellow #FFE600, green #39FF14, red #FF3B3B); soft glow (a wide
blurred outline in the line's colour); position centre (on stack layouts, at the cam/game seam); pop-in per word.
- **Owner decision (30 Nov): switching Hype edit on also switches the captions to the Hype preset** (in Create clips, the
  creator style and the Editor). The owner can still pick another preset afterwards; switching Hype edit off puts the
  captions back to what they were before it was switched on.
- **Stage directions:** when Hype edit is on, the AI adds 0–3 short lines in asterisks (*STARTS RECORDING*) at moments
  with action but no speech; shown in the caption line's place; editable in the Editor.
- **Star-censoring** (`caption_star`, on with the preset): swear words in captions show as SH*T / F*CK (first letter kept,
  middle starred); the audio is unchanged unless the existing censor mode bleeps it.

### 5. Editor and Create clips

- **Editor › Hype tab:** the on/off switch, strength, "Allow famous meme sounds", music pick, the ending line + emoji,
  and the cue list (time · effect · sound) with move (± or drag on the timeline), swap sound, delete, add, and
  **Re-place automatically**. The canvas preview shows zoom, shake, flash, speed lines, emoji and the ending card at
  their times, and plays the cue sounds during playback. Selected items solid orange (existing rule).
- **Create clips:** a "Hype edit" switch + strength in the right bar (Style/Output area); **creator style** carries it.

### 6. Compatibility and safety

- `hype` absent or false → nothing in this design runs; the golden render-graph and audio tests prove it.
- Re-edits keep the owner's cues (`auto: false`) and drop cues that fall outside the new clip length; auto cues are re-placed.
- Missing/corrupt sound or music file → that cue is silent, the export never fails; missing emoji font → emoji skipped.

## Builder's calls (made by me; easy to revisit)

- `hype_cues` is a new key rather than widening `effect_cues`, so old clips and the existing Effects block are untouched.
- Built-in generated basics so Hype works before any pack is added.
- Famous list for the meme pack: Windows (3), GTA 5 Wasted, Mario Kart, Taco Bell, A Few Moments Later, 2 Hours Later,
  Inception Horns, Heavenly Music, Just Do It, Oh My God (Ninja), Hey That's Pretty Good, Easy, Falcon Punch, Dolphins,
  Titanic Flute — the rest are generic.
- Loud master only with Hype (the owner can still choose −14 by switching Hype off).

## Left to the builder

Exact easing curves, glow radius, the word maps for laughter/shock/wholesome, shake pattern, the music track choice
(seeded by clip id), the Editor timeline drag interaction, and the speed-line drawing — matched by eye to the reference
Shorts.

## Delivery order

1. Sound library + placement + audio (cue sounds, music, loud master).
2. Visual effects + Enhance + ending card (export).
3. Editor Hype tab + preview; Create clips / creator style switch.
4. Hype caption preset (two-tone, glow, stage directions, star-censoring).
