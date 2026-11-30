"""Moments read together (one AI call per CHUNK instead of one per moment). Held back, not used by Make clips yet: on a real 19-minute run
(30 Nov) its headings and scores were weaker than the one-by-one judge and it saved ~7 s. Kept for the per-stream AI pass to come.


One request judges up to CHUNK candidates with the same rules and the same answer fields as smart._judge (score, title, heading
with a verbatim evidence quote, punch words, hashtags, description, parts, Hype picks), and every answer goes through the same
checks: a heading whose quote is not really in that clip falls back to a real line. A chunk the AI cannot answer is judged the
old way, one call per moment, so nothing is ever lost. Only used when the "Smart pipeline" tile is switched on.
"""
import json
import re

import numpy as np

CHUNK = 5            # candidates per request: big enough to save the per-call overhead, small enough for free-tier rate limits
TEXT_MAX = 2400      # characters of each candidate's transcript (the single judge reads 3500 of one)
QUOTES = '"\'“”‘’ '     # stripped from the ends of an evidence quote


def _prompt(texts, brief='', game=None, who=None, hype=False):
    import games
    import smart
    one = smart.PROMPT.split('Transcript of a candidate clip:')[0]
    rules = smart.PROMPT.split('Transcript of a candidate clip:\n"""{t}"""\n', 1)[1].split('Reply ONLY with JSON:')[0]
    reply = smart.PROMPT.split('Reply ONLY with JSON: ', 1)[1].replace('{{', '{').replace('}}', '}')
    focus = ('\nTRANSCRIPT FOCUS: ' + brief + '\nAlso return focus_match from 0 to 1 for relevance to this focus. Judge what is '
             'actually stated, not visual events you cannot see.') if brief else ''
    body = '\n'.join(f'CANDIDATE {n}:\n"""{t[:TEXT_MAX]}"""' for n, t in enumerate(texts, 1))
    return (one + f'There are {len(texts)} separate candidate clips below. Judge EACH ONE on its own, as if it were the only clip; '
            'never mix facts, names or quotes between candidates.\n' + body + '\n' + rules +
            games.rules(game) + smart.who_rules(who) + focus + ('\n' + smart.HYPE_ASK if hype else '') +
            '\nReply ONLY with JSON: {"clips": [one object per candidate, in order, each with "n" (its candidate number) and these keys: '
            + reply + ']}')


def _checked(out, text, brief='', who=None, hype=False):
    """smart._judge's checks, for one candidate's answer `out` and its transcript `text`."""
    import curation
    import smart
    out = out if isinstance(out, dict) else {}
    try:
        score = float(out.get('score', 5))
        score = max(1, min(10, score)) if np.isfinite(score) else 5
    except (TypeError, ValueError):
        score = 5
    hook = str(out.get('hook', '')).strip()[:80]
    evidence = str(out.get('evidence', '')).strip().strip(QUOTES).strip()      # read together, the AI wraps its quote in quote marks
    clip_text = text.split('[CLIP]', 1)[-1].split('[after]', 1)[0].strip()
    norm = lambda v: ' '.join(re.sub(r'[^\w\s]', ' ', v.casefold()).split())       # noqa: E731 - same words in order; punctuation and quote marks ignored
    supported = bool(evidence) and norm(evidence) in norm(smart._both(clip_text))
    numbers = set(re.findall(r'\d+(?:[.,]\d+)?', hook))
    if not supported or not curation.hook_supported(hook, smart._both(clip_text) + ' ' + str(who or '')) \
            or not numbers.issubset(set(re.findall(r'\d+(?:[.,]\d+)?', clip_text))):
        hook = curation.extract_hook(clip_text)
    if curation.filler(clip_text):
        score = min(score, 2)
    relevance = None
    if brief:
        relevance = out.get('focus_match', curation.focus_match(brief, clip_text))
        try:
            relevance = float(relevance)
            relevance = max(0, min(1, relevance)) if np.isfinite(relevance) else 0
        except (TypeError, ValueError):
            relevance = curation.focus_match(brief, clip_text)
    return {**smart.post_extras(out, clip_text), 'parts': smart._parts(out.get('parts')), 'score': score,
            'title': str(out.get('title', ''))[:70], 'hook': hook,
            'kind': out.get('kind') if out.get('kind') in curation.KINDS else 'other', 'evidence': evidence if supported else '',
            'focus_match': relevance, **(smart.hype_extras(out, clip_text) if hype else {})}


def judge_all(model, texts, brief='', game=None, who=None, hype=False, single=None, report=None):
    """Judged answers for every transcript in `texts`, in order: one request per CHUNK of them. A chunk whose answer is missing or
    broken (or a candidate it skipped) is judged one by one with `single(text)` (smart._judge), so every text gets an answer;
    a text that fails both ways gets None."""
    import llm
    import smart
    out = [None] * len(texts)
    for start in range(0, len(texts), CHUNK):
        part = list(range(start, min(len(texts), start + CHUNK)))
        if report:
            report(start, len(texts))
        got = {}
        try:
            answer = llm.parse_json(llm.complete(model, smart._payload(model, _prompt([texts[i] for i in part], brief, game, who, hype),
                                                                       (560 if hype else 420) * len(part))))
            rows = answer.get('clips') if isinstance(answer, dict) else None
            for k, row in enumerate(rows if isinstance(rows, list) else []):
                if not isinstance(row, dict):
                    continue
                try:
                    n = int(row.get('n', k + 1)) - 1
                except (TypeError, ValueError):
                    n = k
                if 0 <= n < len(part) and n not in got:
                    got[n] = row
        except Exception:      # noqa: BLE001 - the whole chunk falls back to one call per moment below
            got = {}
        for n, i in enumerate(part):
            if n in got:
                out[i] = _checked(got[n], texts[i], brief, who, hype)
            elif single:
                try:
                    out[i] = single(texts[i])
                except Exception:      # noqa: BLE001 - that moment is simply not read, as with the single judge
                    out[i] = None
    return out


def calls(n):
    """Requests judge_all makes for n candidates when every chunk is answered (the single judge makes n)."""
    return -(-n // CHUNK)


if __name__ == '__main__':      # quick look at the prompt for two fake candidates
    print(_prompt(['he jumps off the roof and lands in the pool', 'chat what is this car'])[:3000])
    print(json.dumps({'calls_for_12': calls(12)}))
