# Captions Overhaul (Plan 1 of 3) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Captions never run off the frame, have a shadow only when the user turns it on, move smoothly per word, and every visual part is adjustable (with 8 presets), in the export and in the Editor preview.

**Architecture:** A new `caption_look.py` owns the new caption keys (validation, presets, text measuring with Pillow). `captions.write()` (libass ASS) gains a measured fit-to-width step for every clip and draws the new looks when their keys are present; `captions.preview()` returns the same values so the Editor draws what the export burns in. Keys flow through the existing style-key plumbing (re-edit, creator styles, Make clips, live clipping). Plans 2 (frames) and 3 (headings) follow separately.

**Tech Stack:** Python 3.13, FastAPI, libass via FFmpeg `ass` filter, Pillow (`ImageFont`), plain JavaScript (editor.js, extras.js).

**Spec:** `docs/superpowers/specs/2026-11-29-frames-headings-captions-design.md` (sections "Captions", "Answers from the builder check").

## Global Constraints

- New keys are optional; a clip without them renders as today, **except** the fit-to-width fix, which only changes lines that would otherwise overflow.
- New clips (Create clips, live clipping) are written with `caption_shadow: "off"`; the Editor only sends `caption_*` keys the user changed or the clip already has.
- Ranges (validate, plain error messages like `brands.appearance`): `caption_lines` 1|2 · `caption_case` upper|normal|lower · `caption_width` 60–92 (% of frame width) · `caption_outline_w` 0–10 · `caption_shadow` off|soft|hard · `caption_shadow_d` 0–10 · `caption_bg` none|line|word · `caption_bg_c` #RRGGBB · `caption_bg_a` 20–100 · `caption_hl` color|pill|under|scale · `caption_in` pop|bounce|fade|slide|none · `caption_reveal` line|spoken.
- Outline **colour** stays the existing key `caption_outline` (the spec's `caption_outline_c` is that key; no duplicate).
- When `caption_in` or `caption_reveal` is set it wins over `caption_anim`.
- Fonts: only `fonts/*.ttf` (bundled) and the system Arial are measured; any other font measures as Arial.
- Default safe width when `caption_width` is absent: `(width - 100*width/1080) / width` (= today's 50 px margins at 1080 wide).
- Tests run with `.venv/Scripts/python.exe -m unittest discover -s tests` (no pytest in this venv).

## Review Focus

- A single very long word (e.g. "unbelievableeeeee" or a URL) at a large size: must shrink to fit, never leave the frame (Task 2).
- Words with emoji or Devanagari: measuring must not crash; unmeasurable text falls back to today's behaviour (Task 1).
- `caption_lines: 2` with 1 word groups or an odd count: no empty line, no leading/trailing `\N` (Task 3).
- A re-edit of an old clip that only trims: its ASS output stays identical except overflow fixes (Task 5).
- Pop/scale highlight growing the active word to 118 %: the line still fits (fit uses the largest scale reached) (Task 2).

---

### Task 1: `caption_look.py` — keys, validation, presets, measuring

**Files:**
- Create: `caption_look.py`
- Test: `tests/test_caption_look.py`

**Interfaces:**
- Produces:
  - `KEYS: tuple[str, ...]` = the 12 keys in Global Constraints.
  - `validate(body: dict) -> dict` — only the present, valid new keys (types normalised: ints for numbers, upper-case hex); raises `ValueError` with a plain message.
  - `PRESETS: dict[str, dict]` — 8 entries `karaoke, tiktok, pill, bold, boxed, clean, softneon, comic`; each value has `caption_style` plus explicit values (from the mockup `captions.html` PRESETS: e.g. `karaoke = {caption_style:'karaoke', caption_case:'upper', caption_outline_w:5, caption_shadow:'off', caption_bg:'none', caption_hl:'color', caption_in:'pop', caption_reveal:'line', caption_max_words:3}`; `bold` → `caption_style:'hormozi'`, `softneon` → `caption_style:'softneon'`).
  - `pillow_size(font: str, libass_size: float) -> float` — the Pillow em size that draws as tall as libass `Fontsize=libass_size` (libass sets ascent+descent = Fontsize): `libass_size * N / (ascent+descent)` using `ImageFont.truetype(path, N).getmetrics()` at N=100.
  - `text_width(text: str, font: str, libass_size: float) -> float | None` — pixel width via `ImageFont.getlength`; `None` when the font file or a glyph cannot be measured.
  - `fit_scale(text: str, font: str, libass_size: float, max_width: float, grow: float = 1.0) -> int` — percent (≤100, ≥50) to apply as `\fscx\fscy` so `width * grow` fits `max_width`; 100 when it already fits or cannot be measured.
- `captions.py` registers the new style `softneon` in `STYLES`/`STYLE_FONTS` (light cyan glow, Poppins ExtraBold, no baked `\4c`).

- [ ] **Step 1: Write the failing tests** — `test_validate_ranges` (each bad value from Global Constraints raises; good values normalise, e.g. `caption_bg_c:'#ff00aa' → '#FF00AA'`, `caption_width:'80' → 80`); `test_presets_are_valid` (every preset passes `validate` + `brands.appearance` and its `caption_style` is in `captions.STYLE_NAMES`); `test_width_measures_and_scales` (`text_width('HELLO','Poppins Black',100) > text_width('HI','Poppins Black',100)`; `fit_scale('A'*60,'Poppins Black',84,500) < 100`; `fit_scale('HI','Poppins Black',84,500) == 100`; `fit_scale('x','No Such Font',84,10)` uses Arial, not crash); `test_unmeasurable_falls_back` (`fit_scale('🎮🎮🎮','Poppins Black',84,5) == 100` when getlength fails → returns 100 because width is None).
- [ ] **Step 2:** Run `.venv/Scripts/python.exe -m unittest tests.test_caption_look -v` → FAIL (module missing).
- [ ] **Step 3:** Implement `caption_look.py` (fonts resolved like `captions._css_cap`: map family+style names of `captions.FONTS_SRC/*.ttf`, Arial → `%WINDIR%/Fonts/arialbd.ttf`; cache `ImageFont` objects per (path, size)). Add `softneon` to `captions.STYLES` (`('&H00FFFBE9&','&H00FFF339&',r'\bord2\3c&H00442A0A&\shad0',76,0)`), `STYLE_FONTS['softneon']='Poppins ExtraBold'`.
- [ ] **Step 4:** Run the test → PASS; run the full suite → all pass.
- [ ] **Step 5:** Commit `feat(captions): caption_look keys, presets and text measuring`.

### Task 2: Fit every caption line inside the safe width (the "bleeding" fix)

**Files:**
- Modify: `captions.py` (`write`, around the per-group loop; `group_words` call)
- Test: `tests/test_caption_fit.py`

**Interfaces:**
- Consumes: `caption_look.fit_scale`, `caption_look.text_width`.
- Produces: in `write()`, every group's text is wrapped in `{\fscxN\fscyN}` with N = `fit_scale(line_upper_or_cased, font, size, safe_px, grow)` **only when N < 100** (so non-overflowing lines are byte-identical to today). `grow` = 1.18 when the style pops (`pop` value or `anim in ('pop_in','one_by_one')` or `caption_hl == 'scale'`), else 1.0. `safe_px` = `caption_width/100*width` if set, else the Global Constraints default.

- [ ] **Step 1: Write the failing tests** — `test_long_line_is_shrunk`: write captions for words `['UNBELIEVABLEEEEEEEE','INCOMPREHENSIBLE']` with style `karaoke`, size 120, parse the `.ass`, assert each Dialogue line contains `\fscx` < 100. `test_short_line_unchanged`: words `['hi','there']` → ASS text identical to the output of the current code for the same input (store the expected line in the test). `test_pop_growth_is_counted`: style `hormozi` (pops to 112 %) with a line that fits at 100 % but not at 118 % of `safe_px` → the line gets `\fscx` < 100. `test_render_stays_inside`: render the ASS over a 1080×1920 black colour source with FFmpeg (`-f lavfi color=black:s=1080x1920:d=1`, `ass=` filter, one frame to PNG), load with Pillow, assert no non-black pixel in the 40 px left/right edge columns.
- [ ] **Step 2:** Run → `test_long_line_is_shrunk` and `test_render_stays_inside` FAIL.
- [ ] **Step 3:** Implement in `write()`: compute `cased_line` with the same `cs` used for drawing, call `fit_scale`, prepend the scale tag to `pos` when < 100.
- [ ] **Step 4:** Run the test file → PASS; full suite → PASS.
- [ ] **Step 5:** Commit `fix(captions): shrink lines that would run off the frame`.

### Task 3: New caption looks in `captions.write`

**Files:**
- Modify: `captions.py` (`write`)
- Test: `tests/test_caption_looks.py`

**Interfaces:**
- Consumes: `caption_look.validate`, `text_width`, `pillow_size`.
- Produces (only when the key is present in `appearance`):
  - `caption_case` overrides the style's case function.
  - `caption_lines: 2` → group size `2 × words per line`, the group text split into two lines with `\N` at the word boundary nearest the middle.
  - `caption_outline_w` → `\bordW` (scaled like size); `caption_outline` colour unchanged.
  - `caption_shadow`: `off` → `\shad0\4a&HFF&` and the style's `\4c` removed; `hard` → `\shad{d}\4c{outline colour}`; `soft` → `\shad0` on the text plus a Layer 0 copy of the same Dialogue drawn in black with `\bord0\blur8\1a&H60&` moved by `d` px down.
  - `caption_bg: line` → event style `Boxed` with `\3c{bg}\3a{alpha}`; `word` → per-word rounded boxes (`hooks.rounded`) as Layer 0 drawings positioned from `text_width` measurements around the line centre.
  - `caption_hl`: `color` = today; `pill` = Layer 0 rounded box behind the active word (`\t(0,150,\alpha&H00&)` fade-in) with text colour `#000000` on it; `under` = 0.14 em bar under the active word; `scale` = active word `\fscx118\fscy118`.
  - `caption_in` per newly shown word: `pop` scale 40→100 % in 220 ms; `bounce` `\move` up 0.6 em with overshoot in 350 ms; `fade` `\fad(250,0)` + `\blur3→0`; `slide` whole line `\move` up 0.5 em in 250 ms; `none` no tags. `caption_reveal: spoken` = visible words up to the spoken one (as `build_up`), `line` = all words (as `highlight`).

- [ ] **Step 1: Write the failing tests** — one test per key reading the generated `.ass` text: `test_shadow_off_removes_style_shadow` (style `gta` + `caption_shadow:'off'` → no `\4c&H00FFCC00&`, has `\shad0`); `test_shadow_soft_adds_blurred_layer` (a `Dialogue: 0,` line with `\blur8`); `test_two_lines` (exactly one `\N` per Dialogue, never at the start/end; 1-word group → no `\N`); `test_case_override` (`caption_case:'normal'` on `karaoke` keeps "Granny"); `test_bg_line_uses_boxed`; `test_bg_word_draws_one_box_per_word` (count `\p1` drawings = words on screen); `test_hl_modes` (pill → Layer 0 drawing; under → bar drawing; scale → `\fscx118`); `test_in_and_reveal_override_anim` (`caption_anim:'full_line'` + `caption_reveal:'spoken'` → build-up visible sets); `test_no_new_keys_is_identical` (output equals today's for `karaoke`, `gta`, `pill`, `hormozi`, `clean` on a fixed 6-word sample; expected strings stored in `tests/fixtures/captions_before/*.ass`, generated from the code before this task).
- [ ] **Step 2:** Generate the "before" fixtures with the current code, then run the tests → new-key tests FAIL, `test_no_new_keys_is_identical` PASSES.
- [ ] **Step 3:** Implement in `write()` as specified (keep the old code path untouched when no new key is present).
- [ ] **Step 4:** Run the test file → PASS; full suite → PASS.
- [ ] **Step 5:** Commit `feat(captions): outline, shadow, background, highlight, motion and 2-line options`.

### Task 4: Preview returns the new look; `/captions/preview` passes the keys

**Files:**
- Modify: `captions.py` (`preview`), `app.py:86-96` (`/captions/preview`)
- Test: `tests/test_caption_preview.py`

**Interfaces:**
- Produces: `preview()` dict gains `outline_w`, `shadow_mode` (off|soft|hard|style), `shadow_d`, `bg` (none|line|word), `bg_color`, `bg_alpha`, `hl` (color|pill|under|scale), `anim_in`, `reveal`, `lines`, `case` (now respecting `caption_case`), `safe_width` (px of 1080), and per group `scale` (list aligned with `groups`, the same N Task 2 writes, 100 when untouched).
- `/captions/preview` forwards every key in `caption_look.KEYS` from the body.

- [ ] **Step 1: Write the failing tests** — `test_preview_matches_write_scale` (same long words: `preview()['scale'][0]` equals the `\fscx` value `write()` produced); `test_preview_new_fields` (each new key appears in the dict with the passed value); `test_preview_defaults` (no new keys → `shadow_mode:'style'`, `bg:'none'`, `hl:'color'`, `reveal:'line'`).
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement; share the fit computation with `write()` via a helper `_fit(group_text, font, size, appearance, width, pop) -> int` in `captions.py` used by both.
- [ ] **Step 4:** Run → PASS; full suite → PASS.
- [ ] **Step 5:** Commit `feat(captions): preview reports the new caption look`.

### Task 5: Key plumbing and the shadow default for new clips

**Files:**
- Modify: `reedit.py:15-18` (CHANGE_KEYS), `creators.py:29` (OPT_KEYS), `app.py:723,819,844` (the three `styling.KEYS+brands.KEYS+hooks.KEYS` loops), `extras.js` (`styleFields`, `loadStyleFields`, STYLE_KEYS list), `app.py` live clip body (add `caption_shadow:'off'` unless the creator opts set it)
- Test: `tests/test_caption_plumbing.py`

**Interfaces:**
- Consumes: `caption_look.KEYS`, `caption_look.validate`.
- Produces: new keys accepted by `/clips/reedit`, saved in creator opts, copied into Make clips and live render bodies; validation errors surface as HTTP 400 with the plain message.

- [ ] **Step 1: Write the failing tests** — `test_reedit_accepts_new_keys` (a `/clips/reedit` change with `caption_shadow:'soft'` is accepted; `caption_shadow:'glow'` → 400); `test_creator_opts_keep_new_keys` (`opts_from({'caption_bg':'line'})` keeps it); `test_live_body_defaults_shadow_off` (the live render body built for a creator without `caption_shadow` contains `'caption_shadow':'off'`; with `'soft'` in opts → `'soft'`); `test_trim_only_reedit_keeps_old_look` (re-edit with only `trim` on a clip without new keys → its new settings have no `caption_shadow`).
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement: add `caption_look.KEYS` to the tuples; validate with `caption_look.validate` where `brands.appearance` is validated today; extras.js `styleFields()` includes `caption_shadow:'off'` by default and the values of the Create clips controls from Task 7.
- [ ] **Step 4:** Run → PASS; full suite → PASS.
- [ ] **Step 5:** Commit `feat(captions): carry the new caption keys through edits, creators, Make and live`.

### Task 6: Editor Captions tab: presets, full controls, matching preview

**Files:**
- Modify: `editor.js` (`st` fields in `openClip`, `drawPane` captions tab, click handlers, `fetchCapSpec` body, `drawCaption`, the `exportNow` key list, `STYLE_KEYS_FOR_CREATOR`), `editor.css` (new control styles)
- Test: manual verification in the app (below); no JS test runner exists.

**Interfaces:**
- Consumes: `/captions/preview` fields from Task 4; `caption_look.PRESETS` exposed as `GET /captions/presets` (add to `app.py`, returns the dict).
- Produces: Captions tab sections in this order: **Presets** (8 chips) · Text (font, size, words per line, lines 1/2, case, max width) · Colour (text, spoken word, spoken word shows as) · Edges & shadow (outline width + colour, shadow off/soft/hard + distance) · Background (none/line/word, colour, opacity) · Motion (words appear, reveal). A "Show safe area" checkbox in the stage bar draws two dashed guides at `safe_width`.
- `drawCaption()` draws from the preview spec: case, 2 lines, per-group `scale` (CSS `transform: scale()` on the caption box), outline width, shadow mode, background line/word, highlight mode, and replays the entrance animation (CSS classes mirroring the mockup) when a new word starts.
- The Editor sends a new key only if the user changed it or the clip already has it (track a `touched` set; `exportNow` copies `touched ∪ keys present in info.settings`).

- [ ] **Step 1:** Implement the tab, the handlers and `drawCaption` changes.
- [ ] **Step 2: Verify in the app** — restart (`preview_start neonclipping`), open a clip in the Editor: each preset changes the preview; Long words (edit a word to `UNBELIEVABLEEEEEEEEEEE`) stay inside the safe-area guides in the preview; Export changes → the exported MP4 frame at that word shows the same fit (grab a frame with FFmpeg and compare by eye); shadow off/soft/hard visibly differ; no console errors.
- [ ] **Step 3:** Commit `feat(editor): caption presets and full caption controls`.

### Task 7: Create clips: caption look controls and presets in the right bar

**Files:**
- Modify: `index.html` (Style panel "05": a "Caption look" block with inputs `cl-<key>` for the 12 keys + preset select), `extras.js` (`raw`/`styleFields`/`loadStyleFields` read and write them), `right-bar.js` (Caption tab: preset chips that set the `cl-*` inputs; selected preset highlighted)
- Test: manual verification

**Interfaces:**
- Consumes: `GET /captions/presets` (Task 6).
- Produces: Make clips and live clipping receive the chosen caption look; creator "Save this look" includes it.

- [ ] **Step 1:** Implement.
- [ ] **Step 2: Verify** — pick the Boxed line preset in the right bar, make 1 clip from a short YouTube link, confirm the exported clip has a bar behind the line and no shadow; confirm `data/<clip>.json` settings contain the preset's keys.
- [ ] **Step 3:** Commit `feat(create): caption look controls and presets`.

### Task 8: Ship

- [ ] Run the full suite: all pass.
- [ ] Re-render one existing clip without changes via re-edit (only trim 0 s) and diff its `.ass` against the pre-change file: identical except overflow lines.
- [ ] Update `docs/superpowers/specs/...design.md` status line: "Captions delivered (Plan 1)".
- [ ] Commit, then ask the owner before pushing.
