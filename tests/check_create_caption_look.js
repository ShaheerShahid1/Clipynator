// Runs extras.js (Create clips page) against a stub DOM and checks which caption look keys each request carries.
//   node tests/check_create_caption_look.js <presets.json>
// presets.json is caption_look.PRESETS (test_create_caption_look_js.py writes it). Prints a JSON report on stdout; exit 1 on a failed check.
'use strict';
const fs = require('fs'), path = require('path'), vm = require('vm');

const KEYS = ['caption_lines', 'caption_case', 'caption_width', 'caption_outline_w', 'caption_shadow', 'caption_shadow_d',
  'caption_bg', 'caption_bg_c', 'caption_bg_a', 'caption_hl', 'caption_in', 'caption_reveal'];
const presets = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const failures = [];
const check = (ok, what) => { if (!ok) failures.push(what); };

// ---- stub DOM: just the elements extras.js reads for the style fields, the caption look and the step 05 block
const classList = () => { const s = new Set(); return { add: c => s.add(c), remove: c => s.delete(c), toggle: (c, on) => (on === undefined ? !s.has(c) : on) ? s.add(c) : s.delete(c), contains: c => s.has(c) }; };
function element(id, type, value) {
  return { id, type: type || 'text', value: value === undefined ? '' : String(value), checked: false, textContent: '', innerHTML: '', hidden: false, dataset: {}, style: {},
    classList: classList(), offsetWidth: 0, addEventListener() {}, dispatchEvent(e) { (this.events = this.events || []).push(e.type); return true; }, querySelector() { return null; }, querySelectorAll() { return []; }, closest() { return null; } };
}
const els = {};
const add = (id, type, value) => { els[id] = element(id, type, value); };
[['st-template', 'select', 'none'], ['st-tpl-name'], ['st-tpl-handle'], ['st-bg-mode', 'select', 'none'], ['st-bg-color', 'color', '#0b0912'], ['st-bg-color2', 'color', '#ff4ba5'],
  ['st-bg-dim', 'range', 25], ['st-padding', 'range', 0], ['st-radius', 'range', 0], ['st-wm-pos', 'select', 'tr'], ['st-wm-size', 'range', 16], ['st-wm-opacity', 'range', 85],
  ['st-credit'], ['st-outro'], ['st-outro-sec', 'number', 3], ['st-music-vol', 'range', 15], ['st-music-peak', 'range', 85], ['st-music-riser', 'number', 4],
  ['st-credit-auto', 'checkbox'], ['st-bg-name'], ['st-wm-name'], ['st-music-name'], ['st-reset', 'button'], ['captions', 'checkbox'],
  ['cl-block'], ['cl-groups'], ['cl-note']].forEach(a => add(...a));
for (const k of KEYS) add('cl-' + k, 'hidden');
for (const k of ['caption_font', 'caption_size', 'caption_color', 'caption_active', 'caption_outline', 'caption_max_words']) add('brand-' + k);
els.captions.checked = true;

const sent = [];
const context = {
  console, setTimeout, clearTimeout, JSON, Promise, Math, Number, String, Object, Array, Set, Map, Error,
  Event: class { constructor(type, o) { this.type = type; Object.assign(this, o || {}); } },
  document: { readyState: 'complete', getElementById: id => els[id] || null, querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, createElement: tag => element('', tag), body: element('body') },
  fetch: async url => url === '/captions/presets' ? { ok: true, json: async () => presets } : { ok: false, json: async () => ({}) },
  style: 'karaoke', editingClip: null, setSource() { context.editingClip = null; },
  request: (p, body) => { sent.push({ path: p, body }); return Promise.resolve({}); },
  exportSettings: () => ({}), openSavedClip: async () => {},
};
context.window = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'extras.js'), 'utf8'), context, { filename: 'extras.js' });
const w = context;
const lookKeysIn = o => KEYS.filter(k => Object.prototype.hasOwnProperty.call(o, k));
const last = () => sent[sent.length - 1].body;
const reedit = () => { w.window.request('/clips/reedit', { file: 'oldclip', scope: 'one', changes: { layout: 'stack' }, trim: { start: 1, end: 20 } }); return last().changes; };
const report = { make_bodies: {} };

(async () => {
  await new Promise(r => setTimeout(r, 20));       // the presets fetch

  // 1. A new clip with nothing chosen: no shadow, no other look key.
  w.window.request('/make', { url: 'https://example.com/v', count: 1 });
  report.make_bodies.plain = last();
  check(last().caption_shadow === 'off' && lookKeysIn(last()).length === 1, 'Make with nothing chosen sends only caption_shadow off: ' + JSON.stringify(lookKeysIn(last())));

  // 2. Boxed line preset: the tile is highlighted and Make clips carries the preset (look keys, colours, words, base style).
  //    Look options it does not set (chosen earlier) go back to unset, so the controls match the tile.
  w.captionLook.choose('caption_lines', '2'); els['cl-caption_width'].value = '70';
  check(w.captionLook.applyPreset('boxed') === true, 'applyPreset(boxed) works once the presets loaded');

  check(w.style === presets.boxed.caption_style, 'base style is the preset style, got ' + w.style);
  check(/class="ed-style ed-preset on" data-clp="boxed"/.test(els['cl-groups'].innerHTML), 'the Boxed line tile is highlighted in step 05');
  check((els['cl-groups'].innerHTML.match(/ed-preset on/g) || []).length === 1, 'exactly one preset tile is highlighted');
  check(w.captionLook.matched()[0] === 'boxed', 'the matched preset is boxed');
  check(/✓ Boxed line preset applied/.test(els['cl-note'].textContent), 'a confirmation note is shown: ' + els['cl-note'].textContent);
  w.window.request('/make', { url: 'https://example.com/v', count: 1 });
  report.make_bodies.boxed = last();
  check(!('caption_lines' in last()) && !('caption_width' in last()), 'options chosen before the preset are not carried into it: ' + JSON.stringify(lookKeysIn(last())));
  for (const [k, v] of Object.entries(presets.boxed)) if (k !== 'caption_style') check(String(last()[k]).toUpperCase() === String(v).toUpperCase(), 'Make body has the preset ' + k + '=' + v + ', got ' + last()[k]);
  check(last().caption_bg === 'line' && last().caption_shadow === 'off', 'Boxed line: bar behind the line and no shadow');
  check(typeof last().caption_outline_w === 'number' && typeof last().caption_max_words === 'number', 'numbers are sent as numbers');

  // 3. Live clipping and a creator style saved here carry the look as well.
  w.window.request('/live/start', { url: 'https://twitch.tv/x' });
  report.make_bodies.live = last();
  check(last().caption_bg === 'line' && last().caption_in === presets.boxed.caption_in, 'live start carries the chosen look');
  w.window.request('/creators/abc/layout', { layout: 'stack' });
  check(last().caption_bg === 'line' && last().caption_shadow === 'off', 'creator Save carries the chosen look and the no-shadow default');

  // 4. An old clip (no new keys) opened for a trim-only re-edit: nothing new is sent, even though a preset was picked before opening it.
  w.editingClip = 'oldclip';
  w.loadStyleFields({ caption_style: 'tiktok', template: 'none', caption_max_words: 4 });
  check(KEYS.every(k => els['cl-' + k].value === ''), 'loading an old clip leaves every look input unset (no shadow off)');
  let changes = reedit();
  check(lookKeysIn(changes).length === 0, 'trim-only re-edit of an old clip sends no caption look keys, got ' + JSON.stringify(lookKeysIn(changes)));
  report.old_clip_trim_changes = changes;

  // 5. An old soft-shadow clip keeps its key; a key the user changes is sent; the rest stay off the re-edit.
  w.loadStyleFields({ caption_style: 'tiktok', caption_shadow: 'soft' });
  check(els['cl-caption_shadow'].value === 'soft', 'a saved key is put back on the screen');
  changes = reedit();
  check(JSON.stringify(lookKeysIn(changes)) === '["caption_shadow"]' && changes.caption_shadow === 'soft', 'a clip with a key sends only that key, got ' + JSON.stringify(lookKeysIn(changes)));
  w.captionLook.choose('caption_bg', 'line');
  changes = reedit();
  check(JSON.stringify(lookKeysIn(changes)) === '["caption_shadow","caption_bg"]' && changes.caption_bg === 'line', 'a key changed here is sent too, got ' + JSON.stringify(lookKeysIn(changes)));

  // 6. Reset on an opened clip clears the keys it had (sent as ''), still nothing else.
  els['st-reset'].onclick();
  changes = reedit();
  check(JSON.stringify(lookKeysIn(changes)) === '["caption_shadow","caption_bg"]' && changes.caption_shadow === '' && changes.caption_bg === '', 'reset clears the clip\'s own keys, got ' + JSON.stringify(changes));

  // 7. A creator look saved before the change (no keys): loading it leaves the inputs unset; a new clip made from it has no shadow.
  w.editingClip = null;
  w.loadStyleFields({ caption_style: 'clean', layout: 'stack' });
  check(els['cl-caption_shadow'].value === '', 'a creator look without the key leaves the shadow input unset');
  w.window.request('/make', { url: 'https://example.com/v', count: 1 });
  check(last().caption_shadow === 'off', 'a new clip from an old creator look gets no shadow');

  // 8. Choices give feedback; choosing what is already shown says so and changes nothing.
  check(w.captionLook.choose('caption_shadow', 'off') === false && /^Already Off/.test(els['cl-note'].textContent), 'choosing the shown shadow says Already Off');
  check(w.captionLook.choose('caption_shadow', 'soft') === true && /✓ Shadow: Soft/.test(els['cl-note'].textContent), 'choosing a shadow confirms it');

  // 9. Preset leftovers were cleared; changing an option the preset does not set un-highlights the tile.
  w.captionLook.applyPreset('boxed');
  check(els['cl-caption_lines'].value === '' && els['cl-caption_width'].value === '', 'the preset clears look options it does not set');
  check(w.captionLook.matched()[0] === 'boxed', 'boxed matches right after it is applied');
  w.captionLook.choose('caption_lines', '2');
  check(!w.captionLook.matched() && /Custom look/.test(els['cl-groups'].innerHTML), 'setting lines after the preset makes it a custom look');
  check((els['brand-caption_color'].events || []).includes('input'), 'a preset tells the brand colour field it changed (input event)');
  // 10. A new video (setSource) closes the saved clip: the Shadow row loses its Style option.
  w.editingClip = 'oldclip'; w.captionLook.choose('caption_lines', '1');
  check(/data-cl="caption_shadow" data-v=""/.test(els['cl-groups'].innerHTML), 'a saved clip being edited shows the Style shadow option');
  w.setSource({ id: 'new' });
  check(!/data-cl="caption_shadow" data-v=""/.test(els['cl-groups'].innerHTML), 'loading a new video redraws the Shadow row without Style');

  report.failures = failures;
  process.stdout.write(JSON.stringify(report));
  process.exit(failures.length ? 1 : 0);
})().catch(e => { process.stdout.write(JSON.stringify({ failures: ['crashed: ' + (e && e.stack || e)] })); process.exit(1); });
