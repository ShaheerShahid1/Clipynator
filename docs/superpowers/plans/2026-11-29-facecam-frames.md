# Facecam Frames (Plan 2 of 3) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 9 animated facecam frames (neon, ring, hud, sticker, glass, live, glitch, gold, duo) with colour/thickness/glow/roundness/speed, optional name tag and LIVE pill, in the export and in the Editor preview, saved per clip and per creator.

**Architecture:** A new `frames.py` owns the 10 `frame_*` keys (validation), draws one loop cycle of the chosen look with Pillow + numpy as a transparent RGBA clip (qtrle `.mov`, or one `.png` for still looks), and caches it in `data/frame_cache/`. `layouts.geometry()` gains a floating-card mode (frame on + stack/bottom/side); `layouts.render_graph()` rounds the cam with an alpha mask; `styling.Plan` adds the mask input and overlays the cached clip with `-stream_loop -1` at the cam box. Keys join `hooks.KEYS` (like `camfx.KEYS`), so re-edit, creator styles, Make clips and live clipping carry them with no edits to those loops. The Editor gets a **Frame** tab and preview drawing in a new `framedraw.js`; `editor.js` / `extras.js` get one-line hooks only.

**Tech Stack:** Python 3.13, Pillow 12, numpy 2, FFmpeg 8 (qtrle, alphamerge, overlay), plain JavaScript (canvas 2D).

**Spec:** `docs/superpowers/specs/2026-11-29-frames-headings-captions-design.md` (Goals; 1. Settings → Frame; 2. Rendering → Facecam frames; 3. Editor; 4. Compatibility; Answers from the builder check → "Frames on edge-to-edge facecams"). Visual reference: `G:/Youtube Automation/neonclipping/.superpowers/brainstorm/82-1795907863/content/frames-v2.html` (CSS of all 9 looks; match by eye).

## Global Constraints

- Keys and ranges: `frame_style` none|neon|ring|hud|sticker|glass|live|glitch|gold|duo · `frame_c1`, `frame_c2` #RRGGBB · `frame_thickness` 1–10 · `frame_glow` 0–40 · `frame_radius` 0–60 (ignored for circle) · `frame_speed` 0.3–2.5 · `frame_name` bool · `frame_name_text` ≤ 30 chars · `frame_name_pos` bottom|corner · `frame_live` bool.
- Defaults (mockup): c1 `#39F3FF`, c2 `#9B5CFF`, thickness 4, glow 18, radius 16, speed 1, name off, name_pos bottom, live off.
- `frame_style` absent, `''` or `none` = today's behaviour: **identical filter graph and layout**. A frame is ignored when a social-card `template` is on, and on layouts without a cam layer (blur, fill, game).
- **Units (builder's call, flag to owner):** all sizes (thickness, glow, radius, tags, offsets) are mockup px on the 288-px-wide phone, scaled by `k = output_width / 288` (3.75 at 1080). The spec's "1–10 px at 1080 wide" would draw 4× thinner than the approved mockup.
- Floating card (frame on, layout stack|bottom|side): gameplay fills the whole frame; cam inset with margin `m = int(width*0.04)//2*2`, rounded with the frame radius. Pip layouts keep their box but are rounded too. Circle keeps its round mask; frames draw round.
- HUD radius is fixed at 6 (mockup `.s-hud .box`), not the slider.
- LIVE pill drawn only when `frame_live` is true (the Editor turns it on when Live is picked). Name tag drawn only when `frame_name` is true; text = `frame_name_text`, else the clip's creator display name, else `uploader`, else no tag.
- Fonts: bundled `fonts/Poppins-ExtraBold.ttf` for tags; emoji runs drawn with `C:/Windows/Fonts/seguiemj.ttf` (`embedded_color=True`) when it exists, otherwise dropped. Never crash on any text.
- Cache: `data/frame_cache/`, file name = sha1 of (version, style, every frame setting, name text, box w/h/circle, output w/h, clip position, fps); written to a temp name then `os.replace`; folder capped at 500 MB (oldest mtime removed first); a cache hit touches mtime.
- Speed: first draw of a cycle < ~2 s; a cached export ≤ ~3 s slower than the same export without a frame.
- Do not touch: caption code in `captions.py`, `caption_look.py`, the Captions tab in `editor.js`, the `styling.KEYS+brands.KEYS+hooks.KEYS` loops in `app.py` (another branch edits them).
- Tests: `"G:/Youtube Automation/neonclipping/.venv/Scripts/python.exe" -m unittest discover -s tests` from the worktree (no pytest). Tests that run FFmpeg call `static_ffmpeg.add_paths()` first (see `tests/test_audio_cut.py`).

## Review Focus

- A cam box at the frame edge (stack card at y=m, pip at the right edge) with big glow: the overlay must be clipped to the output frame (no negative/oversized overlay that FFmpeg rejects). Test in Task 3 (`test_overlay_inside_output`).
- Name text with emoji, only emoji, 30 chars, or empty with `frame_name` on: no crash; empty draws no tag. Test in Task 3 (`test_name_texts`).
- A 60 fps export and a 30 fps export of the same clip use different cache files; the same settings twice reuse one. Test in Task 3 (`test_cache_key`).
- An old clip re-edited without touching the frame (no frame keys) exports the same graph as today. Golden test in Task 2, plan test in Task 4.
- Square / landscape aspects (1080×1080, 1920×1080): card geometry and the overlay still fit; landscape side layout card stays inside. Test in Task 2 (`test_card_fits_every_aspect`).

---

### Task 1: `frames.py` keys + validation, carried everywhere style keys go

**Files:**
- Create: `frames.py`
- Modify: `hooks.py:1-4` (`KEYS`), `hooks.py` `settings()` (validate frames like `camfx.settings`)
- Test: `tests/test_frames_settings.py`

**Interfaces:**
- Produces (`frames.py`):
  - `KEYS: tuple[str, ...]` — the 10 keys, in Global Constraints order.
  - `STYLES: tuple[str, ...]` = `('none','neon','ring','hud','sticker','glass','live','glitch','gold','duo')`.
  - `DEFAULTS: dict` — the Global Constraints defaults.
  - `settings(body: dict) -> dict | None` — `None` when `frame_style` is absent/''/`none`; else a full dict with all 10 keys (defaults filled, colours upper-case, numbers as float, `frame_name_text` cleaned with `styling.text_field(value, 30, ...)`). Raises `ValueError` with plain messages, e.g. `'Choose a facecam frame style.'`, `'Frame thickness must be between 1 and 10.'` (use `styling.number` / `styling.hexcolor`). Booleans must be real bools (`'Name tag must be on or off.'`).
  - `card(fs: dict | None, layout: str) -> bool` — `fs is not None and layout in ('stack','bottom','side')`.
  - `layout_frame(body: dict, layout: str, width: int) -> dict | None` — `None` without a frame or when `body.get('template') not in (None,'','none')`; else `{'card': card(...), 'radius': px}` where px = 0 for `circle`, `round(6*k)` for hud, else `round(frame_radius*k)`, `k = width/288`.
- `hooks.KEYS` ends with `+camfx.KEYS+frames.KEYS`; `hooks.settings(body)` calls `frames.settings(body)`. This alone carries the keys through `reedit.CHANGE_KEYS`, `creators.OPT_KEYS`, Make clips and live clipping (they all use `hooks.KEYS`).

- [ ] **Step 1: Write the failing tests** — `test_absent_or_none_is_none` (`settings({})`, `{'frame_style':''}`, `{'frame_style':'none'}` → None); `test_defaults_filled` (`settings({'frame_style':'neon'})` has all 10 keys, `frame_c1=='#39F3FF'`, `frame_thickness==4`); `test_rejects_bad_values` (each of `frame_style:'x'`, `frame_c1:'red'`, `frame_thickness:0`, `11`, `frame_glow:41`, `frame_radius:-1`, `frame_speed:0.2`, `2.6`, `frame_name:'yes'`, `frame_name_pos:'top'`, `frame_live:1` raises `ValueError`); `test_name_text_cleaned` (`'{a}'*20` → ≤30 chars, no braces); `test_layout_frame` (stack → `{'card':True,'radius':60}` at width 1080 radius 16; circle → radius 0, card False; hud → radius `round(6*1080/288)`; with `template:'x_dark'` → None); `test_keys_flow_everywhere` (every `frames.KEYS` key is in `hooks.KEYS`, `reedit.CHANGE_KEYS`, `creators.OPT_KEYS`; `hooks.settings({'frame_style':'bad'})` raises).
- [ ] **Step 2:** Run `... -m unittest tests.test_frames_settings -v` → FAIL (no module `frames`).
- [ ] **Step 3:** Implement `frames.py` (settings part only) and the `hooks.py` change. `frames.py` imports `styling` lazily inside functions if a circular import appears (`styling` will import `frames` in Task 4).
- [ ] **Step 4:** Run the test file → PASS; full suite → no new failures (note pre-existing failures, if any, before your change).
- [ ] **Step 5:** Commit `feat(frames): frame keys, validation, carried with the style keys`.

### Task 2: Floating card geometry and a rounded cam in the layout graph

**Files:**
- Modify: `layouts.py` (`geometry`, `render_graph`)
- Create: `tests/fixtures/render_graph_golden.json` (generated from the **unmodified** code first)
- Test: `tests/test_frames_layout.py`

**Interfaces:**
- Consumes: nothing from Task 1 (plain dict argument).
- Produces:
  - `geometry(name, top=.32, width=1080, height=1920, card=False)` — `card=False` returns exactly today's result. `card=True` only changes stack/bottom/side: layers = `[{'source':'game','x':0,'y':0,'w':width,'h':height}, cam]` with `h = int(top*height)//2*2`, `m = int(width*.04)//2*2`, and cam = stack `(m, m, width-2m, h-2m)`, bottom `(m, height-h+m, width-2m, h-2m)`, side `(m, m, w-2m, height-2m)` with `w = int(top*width)//2*2`; all even.
  - `render_graph(name, rects, top=.32, width=1080, height=1920, cam_fx='', frame=None)` — `frame=None` returns exactly today's string. With `frame={'card':bool,'radius':int}`: uses `geometry(..., card=frame['card'])`; for a non-circle cam layer with `radius > 0` its chain ends `...{cam_fx},format=yuv420p[pc{i}];[pc{i}][fmask]alphamerge[p{i}]` (the caller must supply a gray `[fmask]` stream of the cam's w×h — Task 4 does).
  - `text_positions` is **not** changed (captions/heading keep today's spots, which already sit relative to the card).

- [ ] **Step 1: Freeze the golden** — before editing `layouts.py`, write a one-off script (not committed) that stores `render_graph(name, [(0,0,640,360),(100,0,1180,720)], .32, w, h, cf)` for every layout in `CATALOG` × sizes `(1080,1920),(1080,1080),(1920,1080)` × `cf in ('', ',eq=contrast=1.300:brightness=0.000:saturation=1.000')` into `tests/fixtures/render_graph_golden.json`, keyed `"name|w|h|cf"`.
- [ ] **Step 2: Write the failing tests** — `test_no_frame_is_byte_identical` (every golden entry equals `render_graph(..., frame=None)` and the call without `frame`); `test_card_geometry` (stack 1080×1920 card: game layer is full frame and first, cam `== {'source':'cam','x':42,'y':42,'w':996,'h':530}` (h=614, m=42); bottom cam y == `1920-614+42`; side cam w == `344-84`); `test_card_fits_every_aspect` (for all `ASPECTS` sizes and stack/bottom/side, card cam is inside the frame with even w/h > 0); `test_card_false_unchanged` (`geometry(n, card=False) == geometry(n)` for every layout); `test_rounded_cam_chain` (stack with `frame={'card':True,'radius':60}` contains `[fmask]alphamerge` once and `overlay=42:42`; circle with radius 0 has no `fmask`; pip_tr with radius 60 has `fmask`).
- [ ] **Step 3:** Run → new tests FAIL, golden test PASSES (proves the fixture).
- [ ] **Step 4:** Implement.
- [ ] **Step 5:** Run the file → PASS; full suite → PASS.
- [ ] **Step 6:** Commit `feat(frames): floating facecam card and rounded cam in the layout graph`.

### Task 3: Draw the 9 looks and cache the loop clip

**Files:**
- Modify: `frames.py` (drawing + cache)
- Test: `tests/test_frames_draw.py`

**Interfaces:**
- Consumes: `settings()` dict from Task 1; a cam layer dict from `layouts.geometry` (`x,y,w,h`, optional `circle`).
- Produces:
  - `cycle_seconds(fs: dict) -> float | None` — base cycle ÷ `frame_speed`; `None` for still looks (glass; live without the LIVE pill). Base: neon 1.8, ring 3.0, hud 2.4, sticker 3.0, live 1.2 (pill beat), glitch 2.2, gold 2.6, duo 2.0. Glass + LIVE pill → 1.2.
  - `draw(fs: dict, box: dict, out_w: int, out_h: int, fps: float, name_text: str = '') -> tuple[list[PIL.Image.Image], int, int]` — RGBA frames (one for a still look; else `max(2, round(cycle*fps))`), and the overlay's top-left `(ox, oy)` in output px. The overlay covers the box grown by `M = ceil(k*(2*thickness + 2.5*glow + 24))` (+ room for the bottom name tag) and is **clipped to the output frame**.
  - `render(fs, box, out_w, out_h, fps, data, name_text='') -> FrameLayer` — `FrameLayer = namedtuple('FrameLayer', 'path x y still')`; uses the cache (Global Constraints); animated → `.mov` via FFmpeg `-f rawvideo -pix_fmt rgba ... -c:v qtrle -pix_fmt argb`, still → `.png`. Calls `prune(cache_dir)` after a write.
  - `prune(folder: Path, cap: int = 500*2**20) -> None`.
  - `name_for(body: dict, data) -> str` — `frame_name_text`, else the creator's `display_name or name` from `creators.creator_of(creators.read_store(data), body)` (wrapped in try), else `body.get('uploader')`, else `''`.
- Drawing rules (port the mockup CSS by eye; sizes are mockup px × k; glow = Gaussian with sigma = CSS blur/2 × k, blurred at ¼ resolution and scaled up; ease = ease-in-out; the cam area inside the shape is cleared to alpha 0 after glows are drawn, then the inside items are drawn):

  | look | per frame (phase p ∈ [0,1)) |
  |---|---|
  | neon | c1 band of width `th` just outside the shape + 1.5 px white (α .85) line just inside; glow c1 blur `gl*.3` at p=0 → `gl` c1 + `gl*1.6` c2 at p=.5 (eased); flicker: no glow for p∈[.04,.08) except full glow at p∈[.055,.065) |
  | ring | conic gradient c1 → c2 → `#FFB020` → c1 starting at angle 360°·p, masked to the band `th` outside the shape; glow c1 blur `gl*.6` |
  | hud | 4 L brackets, arm 26, stroke `th`, c1, set 6 outside each corner; each scales 1→1.15 and α 1→.65 at p=.5 about its own corner (eased); glow c1 blur `gl*.4`; inside: black scanlines α .18, 1 px every 3 px; "REC" pill at (12,12) inside, bg rgba(0,0,0,.6), 10 px text, red `#FF2E4D` 7 px dot blinking on/off 3 times per cycle |
  | sticker | white band `th+2` then c1 band to `2th+3` outside the shape; hard shadow rgba(0,0,0,.5) of that outer shape offset (8,10); whole layer rotated −2.5° at p=0 → +1.5° and up 3 at p=.5 (eased) about the box centre; the cam video does not rotate |
  | glass | 1.5 px rgba(255,255,255,.55) line outside; soft shadow rgba(0,0,0,.6) offset (0,14) blur 34 outside only; inside: 140° gradient rgba(255,255,255,.22) → transparent at 38% |
  | live | `#FF2E4D` band `th`; glow rgba(255,46,77,.6) blur `gl` |
  | glitch | p<.86 or p≥.94: white band `th` (p≥.94: layer moved down 1); p∈[.88,.91): `#FF2E6E` band offset −5 x and `#2EF3FF` band offset +5 x, layer moved +3 x and skewed −2°; p∈[.91,.94): offsets +4/−4, layer moved −3 x; p∈[.86,.88): as p<.86 |
  | gold | band `th` filled with a 110° gradient `#8A6A1F 0, #F5D77A 20%, #B8902C 40%, #FFF3C4 s, #B8902C s+12%, #F5D77A 80%, #8A6A1F 100%`, s from −20% (p=0) to 110% (p=.6, eased) then held; glow rgba(245,215,122,.7) blur `gl*.5` |
  | duo | band `th`: left of the box centre c1, right c2; swapped for p∈[.5,1); glow c2 blur `gl*.5` |

  Name tag: pill rgba(14,14,20,.78), 1 px rgba(255,255,255,.22) border, white Poppins ExtraBold 11.5, padding 6/10; `bottom` = centred, bottom edge 12 below the box; `corner` = top 10 / right 10 inside. LIVE pill: "● LIVE", bg `#FF2E4D`, same type, top 10 / left 10 inside; scales 1→1.1 with a 14 blur `#FF2E4D` glow at the middle of each beat; beats per cycle = `max(1, round(cycle/(1.2/speed)))`. Both static otherwise (the mockup's one-shot rise is not looped). Shape = rounded rect with the Task 1 radius in px (`layout_frame` rule), or a circle when `box['circle']`.
- [ ] **Step 1: Write the failing tests** (box `{'x':42,'y':42,'w':996,'h':530}` in 1080×1920, fps 30, unless stated) — `test_every_look_draws` (each style: frames are RGBA, same size, count `== round(cycle_seconds*30)` or 1); `test_still_looks` (glass and live-without-pill give 1 frame; live with `frame_live` gives `round(1.2*30)`); `test_speed` (neon speed 2 → `round(0.9*30)` frames); `test_inside_is_clear` (neon, ring, live, gold, duo: overlay pixel at the box centre has alpha 0); `test_band_has_colour` (neon glow 0: pixel 1 px outside the left edge at mid height has alpha > 200 and RGB within 40 of (57,243,255)); `test_it_moves` (neon, ring, gold, duo, hud, sticker, glitch: some frame differs from frame 0); `test_overlay_inside_output` (`ox>=0, oy>=0, ox+w<=1080, oy+h<=1920` for the card box with glow 40 thickness 10, and for a box touching the right edge); `test_circle` (box `{'x':72,'y':72,'w':486,'h':486,'circle':True}`, neon glow 0: pixel 1 px above the top centre of the circle opaque, pixel at the box corner `(72+2,72+2)` alpha < 50); `test_name_texts` (glass with `frame_name` on: tag pixels present under the box for `'Foltyn'`, `'🎮 Foltyn'`, `'🎮'`, `'W'*30`; `''` draws nothing there; no exceptions); `test_cache_key` (with `draw` patched to count calls: same args twice → 1 draw and same path; fps 60 vs 30 → different paths; c1 changed → different path); `test_render_writes_mov_and_png` (real FFmpeg: neon → `.mov` whose ffprobe frame count equals the cycle; glass → `.png`); `test_prune` (four 1 KB files with increasing mtimes, cap 2.5 KB → the two oldest removed).
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement with numpy arrays (draw the static band/shape masks once per call; per frame only blend alphas/colours, rotate, or shift). Pipe raw RGBA frames to FFmpeg's stdin, don't write PNGs.
- [ ] **Step 4:** Run the file → PASS; full suite → PASS.
- [ ] **Step 5: Speed check** — print first-draw time of `render` for every look with the card box at 30 fps (fresh cache dir). Expected: each ≤ ~2 s. If one is slower, optimise that look (lower-res glow, precomputed layers) before committing.
- [ ] **Step 6:** Commit `feat(frames): draw and cache the 9 animated facecam frames`.

### Task 4: Composite the frame in the export

**Files:**
- Modify: `styling.py` (`plan()`, `Plan.active`, `Plan.graph`, new `Plan._frame_graph`)
- Modify: `app.py` `start_export` (lines ~177–191: compute `frame`, pass it to `geometry(..., card=)` and `render_graph(..., frame)`) and the `/assets/{name}` allow-list (add `'framedraw.js'`, used by Task 5)
- Test: `tests/test_frames_export.py`

**Interfaces:**
- Consumes: `frames.settings`, `frames.layout_frame`, `frames.card`, `frames.render`, `frames.name_for` (Tasks 1, 3); `layouts.geometry(card=)`, `render_graph(frame=)` (Task 2).
- Produces:
  - `styling.plan(body, data)` adds `frame=frames.settings(body)`, `layout`, `top`, `out_fps=int(body.get('fps') or 0)` and `name_text=frames.name_for(body, data)` (only when a frame is set) to the spec; `Plan.active` is also true when `self.frame and self.template == 'none'`.
  - `Plan.graph(...)`: when a frame applies, first `g = self._frame_graph(g, width, height)`, and the card/background branch wraps that `g` (the frame scales with the card). Template branch unchanged (frame ignored).
  - `Plan._frame_graph(g, W, H) -> str` — cam layer = `layouts.geometry(self.layout, self.top, W, H, card=frames.card(self.frame, self.layout))` cam; none → return `g`. If `layout_frame(...)['radius'] > 0` and not circle: `idx = add_input(['-loop','1','-framerate',f'{fps:.3f}','-i', str(self._mask_png(w,h,r))])` and append `;[{idx}:v]format=gray,scale={w}:{h}[fmask]`. Then `layer = frames.render(self.frame, cam, W, H, out_fps or round(source fps), self.data, self.name_text)`, input `['-stream_loop','-1','-i',path]` (`.mov`) or `['-loop','1','-framerate',f'{fps:.3f}','-i',path]` (`.png`), and replace the **last** `[base]` with `[frbase]` + `;[{i}:v]format=rgba[frlayer];[frbase][frlayer]overlay={x}:{y}:shortest=1[base]`.
  - `app.py`: `frame=frames.layout_frame(b,layout,width)` (ValueError → 400) before `camera_layer`; `camera_layer` uses `geometry(layout,top,width,height,card=bool(frame and frame['card']))`; `graph=render_graph(layout,rects,top,width,height,cam_fx,frame)`.
- [ ] **Step 1: Write the failing tests** — `test_no_frame_plan_unchanged` (`styling.plan({}, data)` and `plan({'frame_style':'none'}, data)` are None; a body with `padding: 6` gives the same `graph()` string and `inputs` as before (compare with a body that adds `frame_style:'none'`)); `test_frame_makes_plan` (`plan({'frame_style':'neon','layout':'stack','top':.32}, data)` is a Plan); `test_frame_graph` (with `frames.render` patched to return `FrameLayer(path, 0, 0, False)`: graph from `render_graph('stack', rects, .32, 1080, 1920, '', layout_frame(...))` + `Plan.graph` ends with `overlay=0:0:shortest=1[base]`, contains `[fmask]` exactly twice (produced + used), `inputs` contain `-stream_loop -1` and the mask PNG; circle → no `[fmask]`; blur layout → graph equals the no-frame graph and no inputs; `template:'x_dark'` → no frame input); `test_real_export_has_frame` (FFmpeg: make a 3 s 1920×1080 `testsrc2` mp4 in a temp dir, build the graph for stack + neon glow 0 with the real `frames.render`, run `ffmpeg ... -filter_complex <g> -map [base] -frames:v 1 out.png` with `plan.inputs`; the pixel 2 px left of the card's left edge at mid height is within 60 of (57,243,255)).
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement `styling.py` and the `app.py` lines.
- [ ] **Step 4:** Run the file → PASS; full suite → PASS.
- [ ] **Step 5:** Commit `feat(frames): overlay the cached frame in exports; floating card on edge-to-edge layouts`.

### Task 5: Editor Frame tab and preview (`framedraw.js`)

**Files:**
- Create: `framedraw.js`
- Modify (one-line hooks only): `editor.js` — tab list (line ~113: add `['frame','Frame']`); `openClip` (new line after the `st = {...};` block: `if (window.FrameDraw) FrameDraw.load(st, s, info);`); `paint()` layout `if` (line ~240 becomes `if (v.readyState >= 2 && v.videoWidth && !(window.FrameDraw && FrameDraw.paint(ctx, st, v, vt, W, H, cover))) {`); `drawPane` (new `else if (tab === 'frame' && window.FrameDraw) pane.innerHTML = FrameDraw.pane(st, info);` before the `audio` branch); `onClick` and `onChange` (first line after `if (!st) return;`: `if (window.FrameDraw && FrameDraw.event(e, st, commit)) return;`); `exportNow` (new line before `exporting = true;`: `if (window.FrameDraw) Object.assign(changes, FrameDraw.changes(st));`); `saveStyle` (new line after `const opts = ...`: same with `opts`).
- Modify: `index.html` `<head>`: `<script src="/assets/framedraw.js?v=20261129-fr1" defer></script>` after the `right-bar.css` link (not on the big script line 101).
- Test: `tests/test_framedraw_js.py`

**Interfaces:**
- Consumes: `frames.KEYS`/defaults (mirror them in JS), `layouts.geometry` (ported), Task 3 drawing rules (ported to canvas: `shadowBlur`/`shadowColor` for glow, `createConicGradient` for ring, `roundRect`).
- Produces `window.FrameDraw`:
  - `KEYS`, `DEFAULTS`, `geometry(name, top, W, H, card)` — exact port of `layouts.geometry` (incl. card mode).
  - `load(st, settings, info)` — copies `frame_*` from the clip's settings into `st` (absent → not set); `changes(st)` → `{}` when `st.frame_style` was never set, else all 10 keys.
  - `pane(st, info) -> string` — style grid (9 looks + None, mockup names "Neon pulse", "Spinning ring", "HUD", "Sticker", "Glass card", "Live", "Glitch", "Gold shimmer", "Duotone"), two colour inputs + the 5 pairs (Cyber `#39f3ff,#9b5cff`, Clipynator `#ff5b2e,#ffb020`, Toxic `#3ddc84,#d4ff3a`, Vice `#ff3d9a,#7a5cff`, Clean `#ffffff,#9aa2b1`), ranges Thickness 1–10, Glow 0–40, Roundness 0–60 (hint "not used by HUD or circle"), Speed 0.3–2.5 step .1, name tag checkbox + text (placeholder = creator name) + "in the corner", LIVE pill checkbox; a note when the layout has no facecam ("Frames need a layout with a facecam").
  - `event(e, st, commit) -> bool` — handles clicks/changes inside the Frame pane (attributes `data-fr*`), sets numbers as numbers, picking Live sets `frame_live = true`, picking a style first time fills `DEFAULTS` and `frame_name_text` = creator name; returns true when handled.
  - `paint(ctx, st, v, vt, W, H, cover) -> bool` — false when no frame or no cam layer (editor draws as today); else draws the whole layout at the exact export geometry scaled from 1080×1920 to W×H (gameplay layers, cam clipped to the rounded shape / circle), then the frame at time `vt` (phase from `vt / cycle`), and returns true.
- [ ] **Step 1: Write the failing test** — `test_geometry_matches_python`: run `node -e` that evaluates `framedraw.js` in a `vm` context with stub `window`/`document`, prints `JSON.stringify` of `geometry()` for every layout × card true/false × sizes (1080,1920),(1080,1080),(1920,1080); assert equal to `layouts.geometry` for each. `test_changes`: via node, `changes({})` is `{}` and `changes({frame_style:'neon', ...DEFAULTS})` has the 10 keys. `test_hooks_present`: `editor.js` contains `FrameDraw.paint(`, `FrameDraw.pane(`, `FrameDraw.event(` twice, `FrameDraw.changes(` twice, `FrameDraw.load(`; `index.html` loads `framedraw.js`; `app.py` allow-list contains it.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement `framedraw.js` and the hooks. `node --check framedraw.js editor.js` passes.
- [ ] **Step 4:** Run the file → PASS; full suite → PASS.
- [ ] **Step 5:** Commit `feat(frames): Frame tab and matching preview in the Editor`.

### Task 6: Make clips carries and offers frames

**Files:**
- Modify: `framedraw.js` (add `window.FrameFields`), `extras.js` (two one-line hooks), `creator-style.js:20` (summary bit)
- Test: `tests/test_framedraw_js.py` (extend)

**Interfaces:**
- Produces `window.FrameFields()` → the frame keys to send with Make clips / live / creator saves (`{}` when the picker is None and nothing was loaded); `FrameFields.load(s)` → remembers `s`'s `frame_*` keys and sets the picker. On page load `framedraw.js` injects, before the Style panel's `#st-reset` controls row, a "Facecam frame" row: a style `<select id="fr-style">` (None + 9 looks) and two colour inputs `#fr-c1`, `#fr-c2`; choosing a look keeps other loaded keys (thickness, name…) or fills defaults.
- `extras.js` hooks: in `styleFields()` right after `const v = raw(), o = {};` → `if (window.FrameFields) Object.assign(o, window.FrameFields());`; in `loadStyleFields(s)` right after `s = s || {};` → `if (window.FrameFields) window.FrameFields.load(s);`.
- `creator-style.js` summary: `if (o.frame_style && o.frame_style !== 'none') bits.push(cap(o.frame_style) + ' frame');`.
- [ ] **Step 1: Write the failing test** — node vm test: with a stub DOM holding `#fr-style` etc., `FrameFields.load({frame_style:'gold', frame_thickness:7})` then `FrameFields()` returns `frame_style:'gold', frame_thickness:7` and the 8 other keys; `load({})` with picker None → `{}`; `extras.js` contains both hook lines.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS; `node --check` all three files; full suite → PASS.
- [ ] **Step 5:** Commit `feat(frames): Make clips and creator styles carry the frame`.

---

**After the tasks (controller, not a task):** run a real export with each of the 9 looks through a second app instance from this worktree (own port and `NEONCLIPPING_DATA_DIR`, never the live app), grab frames to compare with the mockup, time a cached vs no-frame export (≤ ~3 s difference), check the Editor preview in the browser, then stop for the owner's review. No merge, no push.
