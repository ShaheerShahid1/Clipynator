"""Story clips: several moments of one stream cut together into one clip under a minute that makes sense on its own.

Two kinds, picked by the AI from what the stream has: "event" (one thing followed from setup to payoff) and "theme" (separate
moments that share a theme). The best moment opens the clip as a hook, then the story is told in order. Every piece is a run of
whole transcript lines, so a cut never lands inside a word or a sentence.

The pieces are joined into one small file (the origin, with a little spare footage around every piece so the Editor can stretch
a piece) and then cut exactly with segments.build, the same way the Editor cuts pieces: a story clip opens in the Editor as its
pieces and is exported, captioned and Hype-edited like any other clip.
"""
import hashlib
import json
import logging
import math
import re
import subprocess

log = logging.getLogger(__name__)

TARGET = (30.0, 58.0)       # the finished story's length, seconds
MIN_TOTAL = 18.0            # thin material: a shorter story is still made, down to this
MAX_STORIES = 3
MAX_PIECES = 6
HOOK_MAX = 7.0              # the opening hook piece is short
PIECE_MAX = 26.0
LINE_BUDGET = 320           # transcript lines shown to the AI (one call, about 5-6k tokens)
HOOK_MIN = 1.5              # a hook shorter than this takes the next line too
CONTEXT = 50.0              # seconds of talk kept around each candidate moment, so a setup said in a quiet part is seen too
PAD = 2.0                   # spare footage kept around every piece in the origin file
KINDS = ('event', 'theme')

PROMPT = '''You are cutting a YouTube Short (vertical, fast) out of a long live stream{about}.
Below are numbered transcript lines from the stream's most eventful scenes: number | time in the stream | seconds | what is said.
A row of dashes means a jump in time.

Build {count} STORY CLIP(S). A story clip is 3 to 6 pieces cut together, 30 to 55 seconds in total, that someone who never saw
the stream can follow and enjoy. Two kinds:
- "event": ONE thing that happens, followed from its setup to its payoff (pieces close together in time).
- "theme": separate moments that clearly share one theme (every time he rages, every fail, every scare), best last.
Pick the kind the material really supports. Never glue unrelated moments together.

Rules:
- Piece 1 is the HOOK: the single most shocking or funniest line or reaction, 2 to 6 seconds. After it the story starts from
  the beginning and builds up, so the viewer learns how it came to that. The hook moment may be seen again at its place in the
  story; no other line is used twice.
- A piece is a run of consecutive lines: "from" and "to" are line numbers (the same number for a single line).
- Keep it tight: leave out greetings, reading chat, repeated lines, filler and dead air. Every piece must be understandable
  where it starts.
- Different stories use different moments.

Return JSON only:
{{"stories":[{{"kind":"event" or "theme","title":"post title, max 60 characters","hook":"on-screen heading, max 8 words, no spoilers",
"description":"one line saying what happens","pieces":[{{"from":12,"to":13}},{{"from":4,"to":7}}],
"ending":"3 or 4 word reaction line for the end card"}}]}}

LINES:
{lines}'''


# ---------------------------------------------------------------------------------------------------------------- lines
def _clean(words):
    out = []
    for w in words or ():
        try:
            a, b, text = float(w['start']), float(w['end']), str(w.get('text') or '').strip()
        except (KeyError, TypeError, ValueError):
            continue
        if text and math.isfinite(a) and math.isfinite(b) and b >= a >= 0:
            out.append({'start': a, 'end': b, 'text': text})
    out.sort(key=lambda w: w['start'])
    return out


def lines_of(words, gap=.6, max_words=16, max_seconds=7.0):
    """The transcript as lines a cut can land on: a line ends after . ? ! or a pause of `gap` s; a run with neither is broken at
    its longest pause once it is `max_words` words or `max_seconds` long. Each line: {start, end, text, cut_start, cut_end},
    where cut_* are where a cut goes: a little air before the first word and after the last, never into a neighbour's word."""
    ws = _clean(words)
    lines, cur = [], []

    def flush(upto=None):
        nonlocal cur
        take, cur = (cur, []) if upto is None else (cur[:upto], cur[upto:])
        if take:
            lines.append({'start': take[0]['start'], 'end': take[-1]['end'], 'text': ' '.join(w['text'] for w in take)})

    for i, w in enumerate(ws):
        cur.append(w)
        nxt = ws[i + 1] if i + 1 < len(ws) else None
        pause = nxt['start'] - w['end'] if nxt else math.inf
        if nxt is None or pause >= gap or w['text'][-1:] in '.?!…।':
            flush()
        elif len(cur) >= max_words or w['end'] - cur[0]['start'] >= max_seconds:
            half = len(cur) // 2
            best = max(range(half, len(cur)), key=lambda k: (cur[k + 1]['start'] if k + 1 < len(cur) else nxt['start']) - cur[k]['end'])
            flush(best + 1)
    flush()
    for i, line in enumerate(lines):
        before = line['start'] - lines[i - 1]['end'] if i else line['start']
        after = lines[i + 1]['start'] - line['end'] if i + 1 < len(lines) else .35
        line['cut_start'] = round(line['start'] - min(.15, max(0.0, before) / 2), 3)
        line['cut_end'] = round(line['end'] + min(.35, max(0.0, after) * .6), 3)
    return lines


def _score(c):
    for key in ('rank', 'score'):
        try:
            v = float(c.get(key))
            if math.isfinite(v):
                return v if key == 'rank' else v / 100
        except (TypeError, ValueError):
            pass
    return 0.0


def shown_lines(lines, candidates, budget=LINE_BUDGET, context=CONTEXT):
    """Indices of the lines the AI reads: every line when they fit the budget, else the lines around the best candidate
    moments (best first) until the budget is used."""
    if len(lines) <= budget:
        return list(range(len(lines)))
    keep = set()
    for c in sorted((c for c in candidates or () if isinstance(c, dict)), key=_score, reverse=True):
        try:
            a, b = float(c['start']) - context, float(c['end']) + context
        except (KeyError, TypeError, ValueError):
            continue
        idx = {i for i, line in enumerate(lines) if line['end'] > a and line['start'] < b}
        if keep and len(keep | idx) > budget:
            continue
        keep |= set(sorted(idx)[:budget])
        if len(keep) >= budget:
            break
    return sorted(keep)


def clock(t):
    t = int(max(0, t))
    return f'{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}' if t >= 3600 else f'{t // 60}:{t % 60:02d}'


def lines_text(lines, shown):
    out, prev = [], None
    for n, i in enumerate(shown, 1):
        line = lines[i]
        if prev is not None and (i != prev + 1 or line['start'] - lines[prev]['end'] > 20):
            out.append('-----')
        out.append(f"{n} | {clock(line['start'])} | {max(1, round(line['cut_end'] - line['cut_start']))}s | {line['text'][:220]}")
        prev = i
    return '\n'.join(out)


# ---------------------------------------------------------------------------------------------------------------- pieces
def _dur(lines, piece):
    return lines[piece[-1]]['cut_end'] - lines[piece[0]]['cut_start']


def _total(lines, pieces):
    return sum(_dur(lines, p) for p in pieces)


def _run(lines, idx):
    """The leading part of idx that is one unbroken run: consecutive lines with no jump of more than 20 s between them."""
    out = []
    for i in idx:
        if out and (i != out[-1] + 1 or lines[i]['start'] - lines[out[-1]]['end'] > 20):
            break
        out.append(i)
    return out


def tidy(lines, pieces):
    """Pieces (lists of line indices; the first is the hook) made into a story that fits: the hook at most HOOK_MAX s, every
    other piece at most PIECE_MAX s, no line used twice outside the hook, at most MAX_PIECES pieces, and the whole at most
    TARGET[1] s (lines are dropped from the longest piece: from its front when it is the last piece, so the payoff stays; then
    whole middle pieces go). [] when less than MIN_TOTAL s is left."""
    pieces = [_run(lines, [i for i in p if 0 <= i < len(lines)]) for p in pieces]
    pieces = [p for p in pieces if p][:MAX_PIECES]
    if not pieces:
        return []
    hook = pieces[0]
    while len(hook) > 1 and _dur(lines, hook) > HOOK_MAX:
        hook.pop()
    while _dur(lines, hook) < HOOK_MIN and hook[-1] + 1 < len(lines) and _run(lines, hook + [hook[-1] + 1]) == hook + [hook[-1] + 1]             and _dur(lines, hook + [hook[-1] + 1]) <= HOOK_MAX:
        hook.append(hook[-1] + 1)          # "Crap." alone flashes by: the line after it comes along
    used, rest = set(), []
    for p in pieces[1:]:
        p = _run(lines, [i for i in p if i not in used])
        if p:
            used.update(p)
            rest.append(p)
    for k, p in enumerate(rest):          # a piece that runs long loses lines: the last piece from its front (the payoff stays)
        while len(p) > 1 and _dur(lines, p) > PIECE_MAX:
            p.pop(0 if k == len(rest) - 1 else -1)
    if not rest and _dur(lines, hook) > HOOK_MAX:        # one long piece only: not a story
        return []
    pieces = [hook] + rest
    while _total(lines, pieces) > TARGET[1]:
        long_ones = [k for k in range(1, len(pieces)) if len(pieces[k]) > 1]
        if long_ones:
            k = max(long_ones, key=lambda k: _dur(lines, pieces[k]))
            pieces[k].pop(0 if k == len(pieces) - 1 else -1)
        elif len(pieces) > 3:
            pieces.pop(min(range(1, len(pieces) - 1), key=lambda k: _dur(lines, pieces[k])))
        elif len(pieces) > 2:
            pieces.pop()
        else:
            break
    total = _total(lines, pieces)
    return pieces if MIN_TOTAL <= total <= TARGET[1] + 4 and len(pieces) >= 2 else []


def _text(value, limit):
    return ' '.join(str(value or '').replace('*', '').split())[:limit].strip()


def finish(lines, pieces, meta=None):
    """The story dict for tidy pieces: source time ranges in play order, the lines said, and the AI's (cleaned) texts."""
    meta = meta if isinstance(meta, dict) else {}
    kind = meta.get('kind') if meta.get('kind') in KINDS else 'theme'
    return {'kind': kind, 'title': _text(meta.get('title'), 70), 'hook': _text(meta.get('hook'), 60),
            'description': _text(meta.get('description'), 200), 'ending': _text(meta.get('ending'), 30).upper(),
            'pieces': [{'start': lines[p[0]]['cut_start'], 'end': lines[p[-1]]['cut_end']} for p in pieces],
            'lines': [list(p) for p in pieces], 'text': ' '.join(lines[i]['text'] for p in pieces for i in p),
            'total': round(_total(lines, pieces), 3)}


def _distinct(story, earlier):
    """A story shares at most half of its non-hook lines with an earlier one."""
    mine = {i for p in story['lines'][1:] for i in p}
    return all(len(mine & {i for p in other['lines'][1:] for i in p}) <= len(mine) / 2 for other in earlier)


def parse(answer, lines, shown, count):
    """The AI's answer as tidy stories (at most `count`); anything unusable is dropped."""
    raw = answer.get('stories') if isinstance(answer, dict) else None
    out = []
    for item in raw if isinstance(raw, list) else ():
        if not isinstance(item, dict) or not isinstance(item.get('pieces'), list):
            continue
        pieces = []
        for p in item['pieces']:
            try:
                a, b = int(p['from']), int(p.get('to', p['from']))
            except (KeyError, TypeError, ValueError):
                continue
            a, b = min(a, b), max(a, b)
            if 1 <= a <= len(shown):
                pieces.append([shown[n - 1] for n in range(a, min(b, len(shown)) + 1)])
        pieces = tidy(lines, pieces)
        if pieces:
            story = finish(lines, pieces, item)
            if _distinct(story, out):
                out.append(story)
        if len(out) >= count:
            break
    return out


# ---------------------------------------------------------------------------------------------------------------- without AI
def _weight(line):
    import excite
    words = line['text'].split()
    return sum(excite.word_weight(w) for w in words) + line['text'].count('!') + .5 * line['text'].count('?') + .02 * len(words)


def fallback(lines, candidates, count, earlier=()):
    """Stories without the AI: a "theme" compilation of the best candidate moments. From each of up to four moments the
    liveliest line and the lines around it (about 10 s); the very best line opens as the hook, then the other moments in stream
    order, and the best moment in full last."""
    ranked = sorted((c for c in candidates or () if isinstance(c, dict) and 'start' in c and 'end' in c), key=_score, reverse=True)
    out, used = [], set()
    for other in earlier:
        used.update(i for p in other['lines'] for i in p)
    pos = 0
    while len(out) < count and pos < len(ranked):
        runs, top = [], None
        while len(runs) < 4 and pos < len(ranked):
            c = ranked[pos]
            pos += 1
            idx = [i for i, line in enumerate(lines) if line['end'] > float(c['start']) and line['start'] < float(c['end']) and i not in used]
            if not idx:
                continue
            best = max(idx, key=lambda i: _weight(lines[i]))
            run = [best]
            while _dur(lines, run) < 10:
                before, after = run[0] - 1, run[-1] + 1
                if before in idx and (len(run) % 2 or after not in idx):
                    run.insert(0, before)
                elif after in idx:
                    run.append(after)
                else:
                    break
            run = _run(lines, run)
            if any(set(run) & set(r) for r in runs):
                continue
            if top is None:
                top = (best, c)
            runs.append(run)
        if len(runs) < 2:
            break
        best_run = next(r for r in runs if top[0] in r)          # the best moment: teased as the hook, played in full last
        runs = sorted((r for r in runs if r is not best_run), key=lambda r: r[0]) + [best_run]
        pieces = tidy(lines, [[top[0]]] + runs)
        if not pieces:
            continue
        # no title or heading of its own: the best moment's belong to that moment's own clip. Make clips writes a fresh heading
        # from the story's words and names the clip after it.
        story = finish(lines, pieces, {'kind': 'theme'})
        used.update(i for p in story['lines'] for i in p)
        out.append(story)
    return out


# ---------------------------------------------------------------------------------------------------------------- the plan
def plan(model, words, candidates, count, *, title='', game='', complete=None):
    """Up to `count` stories from the stream's words (source times) and its candidate moments. One AI call when `model` is
    set (`complete(model, prompt)` returns the answer text); what the AI does not deliver is filled with fallback(). Never
    raises; [] when the words are too few to tell a story."""
    count = max(0, min(MAX_STORIES, int(count or 0)))
    lines = lines_of(words)
    if not count or len(lines) < 6:
        return []
    stories = []
    if model and complete:
        shown = shown_lines(lines, candidates)
        about = (' of "' + _text(title, 80) + '"' if title else '') + (' (game: ' + _text(game, 40) + ')' if game else '')
        try:
            import llm
            answer = llm.parse_json(complete(model, PROMPT.format(about=about, count=count, lines=lines_text(lines, shown))))
            stories = parse(answer, lines, shown, count)
        except Exception as error:      # noqa: BLE001 - no AI, a daily limit or a broken answer: the fallback still makes a story
            log.warning('story plan: the AI pass failed: %s', error)
    if len(stories) < count:
        stories += fallback(lines, candidates, count - len(stories), stories)
    return stories[:count]


def words_from_candidates(candidates):
    """One word list in source times from the candidates' own words (each relative to its start), for sources with no full
    transcript; where candidates overlap, the earlier one's words win."""
    out, upto = [], -1.0
    for c in sorted((c for c in candidates or () if isinstance(c, dict) and c.get('words')), key=lambda c: float(c['start'])):
        for w in _clean(c['words']):
            a = w['start'] + float(c['start'])
            if a >= upto:
                out.append({'start': round(a, 3), 'end': round(w['end'] + float(c['start']), 3), 'text': w['text']})
        if out:
            upto = max(upto, out[-1]['end'])
    return out


# ---------------------------------------------------------------------------------------------------------------- the clip
def story_words(words, pieces):
    """The words of the joined clip: each piece's words (those starting inside it) moved to where the piece plays."""
    out, at = [], 0.0
    for p in pieces:
        a, b = float(p['start']), float(p['end'])
        for w in _clean(words):
            if a - .01 <= w['start'] < b:
                out.append({'start': round(max(0.0, w['start'] - a) + at, 3), 'end': round(min(w['end'], b) - a + at, 3), 'text': w['text']})
        at += b - a
    return [w for w in out if w['end'] > w['start']]


def _span(seconds, word):
    seconds = abs(seconds)
    if seconds >= 5400:
        return f'{round(seconds / 3600)} HOURS {word}'
    if seconds >= 3000:
        return f'1 HOUR {word}'
    if seconds >= 90:
        return f'{max(2, round(seconds / 60))} MINUTES {word}'
    return f'MOMENTS {word}'


def jump_cards(pieces, limit=3):
    """Stage cards for the time jumps between pieces ("5 MINUTES LATER", "MOMENTS EARLIER"): [{at, dur, text, up}] in clip
    time, the rewind after the hook first, then the biggest jumps, at most `limit`. A jump of under 20 s forward gets none."""
    cards, at = [], 0.0
    for k in range(len(pieces) - 1):
        at += float(pieces[k]['end']) - float(pieces[k]['start'])
        jump = float(pieces[k + 1]['start']) - float(pieces[k]['end'])
        if jump < 0:
            cards.append((k != 0, -abs(jump), {'at': round(at + .05, 2), 'dur': 1.2, 'text': _span(jump, 'EARLIER'), 'up': True}))
        elif jump >= 20:
            cards.append((True, -jump, {'at': round(at + .05, 2), 'dur': 1.2, 'text': _span(jump, 'LATER'), 'up': True}))
    cards.sort(key=lambda c: c[:2])
    return sorted((c[2] for c in cards[:limit]), key=lambda c: c['at'])


# ---------------------------------------------------------------------------------------------------------------- the media
def layout(pieces, covers, fps):
    """Where each piece comes from and where it lands in the origin file. `covers[i]` = (file, first, length): the file holds
    the source from `first` s for `length` s. Returns ([(file, seek, frames)], [(start, end)] of the pieces inside the origin).
    Every part is a whole number of frames long (at `fps`), so the pieces' places are exact."""
    parts, segs, at = [], [], 0.0
    for p, (file, first, length) in zip(pieces, covers):
        a, b = float(p['start']), float(p['end'])
        a, b = max(a, first), min(b, first + length)
        if b - a < .3:
            raise RuntimeError('A piece of the story could not be fetched from the video.')
        lead = min(PAD, a - first)
        tail = min(PAD, first + length - b)
        frames = math.floor((lead + (b - a) + tail) * fps + 1e-6)
        seconds = frames / fps
        parts.append((str(file), round(a - lead - first, 3), frames))
        segs.append((round(at + lead, 3), round(at + min(seconds, lead + b - a), 3)))
        at += seconds
    return parts, segs


def origin_id(parts):
    return 'so' + hashlib.sha1(json.dumps(parts).encode()).hexdigest()[:20]


def graph(parts, size, fps, audio):
    W, H = size
    out, labels = [], ''
    for i, (_, _, frames) in enumerate(parts):
        seconds = frames / fps
        out.append(f'[{i}:v]setpts=PTS-STARTPTS,fps={fps:g},scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos,'
                   f'pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,trim=end_frame={frames},setpts=PTS-STARTPTS[v{i}]')
        if audio:
            out.append(f'[{i}:a]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS,apad=whole_dur={seconds:.6f},'
                       f'atrim=duration={seconds:.6f},asetpts=PTS-STARTPTS[a{i}]')
        labels += f'[v{i}][a{i}]' if audio else f'[v{i}]'
    out.append(f'{labels}concat=n={len(parts)}:v=1:a={1 if audio else 0}' + ('[v][a]' if audio else '[v]'))
    return ';'.join(out)


def build_origin(data, parts, size, fps, audio=True):
    """Join the parts (file, seek, frames) into data/<id>.mp4 (once: the same parts give the same file); returns the id."""
    oid = origin_id(parts)
    out = data / (oid + '.mp4')
    if out.exists():
        return oid
    tmp = data / (oid + '.part.mp4')
    cmd = ['ffmpeg', '-y', '-v', 'error']
    for file, seek, frames in parts:
        cmd += ['-ss', f'{seek:.3f}', '-t', f'{frames / fps + 1:.3f}', '-i', file]
    cmd += ['-filter_complex', graph(parts, size, fps, audio), '-map', '[v]'] + (['-map', '[a]', '-c:a', 'aac', '-b:a', '192k'] if audio else ['-an'])
    cmd += ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '14', '-movflags', '+faststart', str(tmp)]     # encoded again on export
    run = subprocess.run(cmd, capture_output=True, text=True)
    if run.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        raise RuntimeError('Joining the story pieces failed: ' + (run.stderr or '')[-300:])
    tmp.replace(out)
    return oid


def assemble(data, pieces, covers, size, fps, audio=True):
    """The story's files: (derived source id, origin id, [{'start','end'}] of the pieces inside the origin). The derived
    source is the pieces cut exactly and joined (segments.build), ready for the normal export from 0 to its end."""
    import segments
    parts, segs = layout(pieces, covers, fps)
    oid = build_origin(data, parts, size, fps, audio)
    sid = segments.build(data, oid, segs)
    return sid, oid, [{'start': a, 'end': b} for a, b in segs]


def entry(story, words, hype_on=False, score=80):
    """The Make-clips candidate for a story: like a found clip, plus 'story' (its pieces) and the words in clip time."""
    pieces = story['pieces']
    total = round(sum(p['end'] - p['start'] for p in pieces), 3)
    clip = {'start': round(min(p['start'] for p in pieces), 2), 'end': round(min(p['start'] for p in pieces) + total, 2),
            'title': story['title'], 'hook': story['hook'], 'hook_evidence': 'story' if story['hook'] else '',
            'description': story['description'], 'transcript': story['text'], 'words': story_words(words, pieces),
            'score': int(score), 'features': {}, 'status': 'done',
            'reason': ('Story: one event, ' if story['kind'] == 'event' else 'Story: best moments, ') + f'{len(pieces)} pieces',
            'story': {'kind': story['kind'], 'pieces': [dict(p) for p in pieces], 'total': total}}
    if hype_on:
        cards = jump_cards(pieces)
        if cards:
            clip['story']['cards'] = cards
        if story['ending'] and re.search(r'\w', story['ending']):
            import hype
            mood = hype.end_line(hype.mood(clip['words']), story['text'][:40]) or {}
            clip['hype_end'] = {'text': story['ending'], 'emoji': mood.get('emoji') or hype.EMOJI[0]}
    return clip
