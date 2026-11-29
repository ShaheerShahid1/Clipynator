"""Campaign rules for a creator (Creators page): read the campaign's guideline document and apply it to every upload.

A clipping campaign (e.g. "Foltyn GTA Clipper Guide") says things like "Must TAG Foltyn on ALL POSTS (first line):
IG @realfoltyn, YT @FoltynFamily, TT @klfoltyn", plus DO / DON'T lists. Clipynator:
  - reads the document: Word (.docx), PDF, text/markdown, a Google Docs link (shared "anyone with the link"), or pasted text;
  - pulls out the handle to tag on each platform, whether the tag must be the first line, and the DO / DON'T lists
    (plain text rules, no AI needed; you can correct them on the Creators page);
  - applies them: the tag goes on the first line of every YouTube description / TikTok caption for that creator, the AI
    writing titles and captions is given the DO / DON'T lists, an upload whose first line lost the tag is refused, and the
    Upload dialog shows the checklist to confirm before posting.
"""
import io
import re
import zipfile

PLATFORMS = {'youtube': ('yt', 'youtube'), 'tiktok': ('tt', 'tiktok', 'tik tok'), 'instagram': ('ig', 'insta', 'instagram'),
             'x': ('x', 'twitter')}
MAX_TEXT = 60_000


# ---------- reading the document
def text_from_file(name, raw):
    """Plain text of an uploaded guideline document. Raises ValueError with a plain message."""
    name = (name or '').lower()
    if len(raw) > 15 * 1024 * 1024:
        raise ValueError('That document is over 15 MB.')
    if name.endswith('.docx'):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                xml = z.read('word/document.xml').decode('utf-8', 'ignore')
        except (zipfile.BadZipFile, KeyError):
            raise ValueError('That Word file could not be read. Save it as .docx again, or paste the text.') from None
        xml = re.sub(r'</w:p>', '\n', xml)                       # one line per paragraph
        xml = re.sub(r'<w:tab/>', '\t', xml)
        xml = re.sub(r'<w:br[^>]*/>', '\n', xml)
        text = re.sub(r'<[^>]+>', '', xml)
        import html
        return html.unescape(text)[:MAX_TEXT]
    if name.endswith('.pdf'):
        try:
            import pypdf
            reader = pypdf.PdfReader(io.BytesIO(raw))
            return '\n'.join((p.extract_text() or '') for p in reader.pages[:40])[:MAX_TEXT]
        except Exception:      # noqa: BLE001 - broken / scanned PDFs
            raise ValueError('That PDF has no readable text (maybe it is a scan). Paste the rules as text instead.') from None
    if name.endswith(('.txt', '.md', '.text')) or not name:
        return raw.decode('utf-8', 'ignore')[:MAX_TEXT]
    raise ValueError('Use a Word (.docx), PDF or text file, a Google Docs link, or paste the rules.')


def text_from_link(url):
    """A Google Docs link -> its text (the doc must be shared as "anyone with the link")."""
    m = re.search(r'docs\.google\.com/document/d/([\w-]{20,})', url or '')
    if not m:
        raise ValueError('Paste a Google Docs link (docs.google.com/document/d/...), or upload the file.')
    import requests
    try:
        r = requests.get(f'https://docs.google.com/document/d/{m.group(1)}/export?format=txt', timeout=20, allow_redirects=True)
    except requests.RequestException:
        raise ValueError('Google Docs could not be reached. Check the internet connection.') from None
    if r.status_code != 200 or 'text/plain' not in r.headers.get('content-type', ''):
        raise ValueError('That doc is not shared publicly. In Google Docs: Share > General access > Anyone with the link, or download it as .docx and upload that.')
    return r.content.decode('utf-8-sig', 'ignore')[:MAX_TEXT]


# ---------- reading the rules out of the text
def _platform(label):
    label = label.strip().lower().rstrip(':')
    for key, names in PLATFORMS.items():
        if label in names:
            return key
    return None


def parse(text):
    """{'title','tags':{platform:'@handle'},'tag_first_line','dos':[],'donts':[],'content'} from the document text."""
    lines = [re.sub(r'^[\s\-•*·–]+', '', l).strip() for l in (text or '').splitlines()]
    lines = [l for l in lines if l]
    tags = {}
    for l in lines:
        for label, handle in re.findall(r'\b(YT|YouTube|TT|TikTok|Tik Tok|IG|Insta(?:gram)?|X|Twitter)\s*[:\-]\s*(@[\w.]{2,40})', l, re.I):
            p = _platform(label)
            if p and p not in tags:
                tags[p] = handle
    joined = ' '.join(lines).lower()
    first_line = bool(re.search(r'tag[^.]{0,80}first line|first line[^.]{0,40}tag', joined))
    dos, donts, section, last = [], [], None, None
    for l in lines:
        low = l.lower().strip(' :')
        if low in ('do', 'dos', "do's", 'do’s'):
            section = 'do'; continue
        if low in ("don't", 'don’t', 'dont', "don'ts", 'don’ts', 'donts', 'do not'):
            section = 'dont'; continue
        if re.match(r'^(mandatory|for those confused|guidelines?)\b', low) or len(l) > 220:
            section = 'general' if 'guideline' in low else section
            if 'guideline' in low:
                continue
        if l.endswith(':') and len(l) < 40:              # a little heading ("For those confused:"), not a rule
            continue
        if last and last[-1] and (l.startswith('(') or re.match(r'^(this includes|i\.e\.|e\.g\.|posts taken)', low)):
            last[-1][-1] = (last[-1][-1] + ' ' + l)[:220]       # a note that belongs to the rule just above it
            continue
        if section == 'do' and not re.match(r'^(IG|YT|TT|X|TikTok|YouTube|Instagram)\s*:', l, re.I):
            dos.append(l); last = [dos]
        elif section == 'dont':
            donts.append(l); last = [donts]
        elif section == 'general':
            target = donts if re.match(r'^(no|do not|don.?t|never)\b', low) else dos
            target.append(l); last = [target]
    title = next((l for l in lines[:5] if re.search(r'guide|campaign|clipper', l, re.I)), lines[0] if lines else 'Campaign')
    content = next((l for l in lines[:12] if re.search(r'\b(any|only)\b.*\b(videos?|streams?|clips?)\b', l, re.I)), '')
    return {'title': title[:120], 'tags': tags, 'tag_first_line': first_line or bool(tags),
            'dos': [d[:220] for d in dos][:30], 'donts': [d[:220] for d in donts][:30], 'content': content[:220]}


def clean(rules):
    """Rules as edited on the Creators page, validated."""
    tags = {}
    for p, h in (rules.get('tags') or {}).items():
        h = str(h or '').strip()
        if p in PLATFORMS and h:
            if not re.fullmatch(r'@?[\w.]{2,40}', h):
                raise ValueError(f'{p}: a handle looks like @name.')
            tags[p] = '@' + h.lstrip('@')
    lst = lambda k: [str(x).strip()[:220] for x in (rules.get(k) or []) if str(x).strip()][:30]
    return {'title': str(rules.get('title') or 'Campaign').strip()[:120], 'tags': tags, 'tag_first_line': rules.get('tag_first_line') is not False,
            'dos': lst('dos'), 'donts': lst('donts'), 'content': str(rules.get('content') or '').strip()[:220]}


# ---------- applying them
def tag_line(rules, platform):
    """The first line a post must start with, e.g. '@FoltynFamily', or '' when the campaign asks for nothing."""
    if not rules or not rules.get('tag_first_line'):
        return ''
    return (rules.get('tags') or {}).get(platform, '')


def with_tag(text, rules, platform):
    """`text` with the campaign tag as its first line (once)."""
    tag = tag_line(rules, platform)
    if not tag:
        return text
    body = '\n'.join(l for l in str(text or '').split('\n') if l.strip().lower() != tag.lower()).lstrip('\n')
    return tag + '\n' + body if body else tag


TITLE_GAP = '   '        # '@FoltynFamily   Unexpected GTA VI Twist 😲': how the owner tags campaign titles


def with_title_tag(title, rules, platform, limit=100):
    """`title` starting with the campaign tag, e.g. '@FoltynFamily   Unexpected GTA VI Twist 😲' (once, within `limit`)."""
    tag = tag_line(rules, platform)
    title = str(title or '').strip()
    if not tag:
        return title[:limit]
    if title.lower().startswith(tag.lower()):
        title = title[len(tag):].strip()
    return (tag + TITLE_GAP + title[:max(0, limit - len(tag) - len(TITLE_GAP))]).strip()


def prompt_rules(rules):
    """Lines for the AI writing titles / captions."""
    if not rules:
        return ''
    out = '\nCAMPAIGN RULES (follow them; the caption must be original wording, never copied):'
    for d in rules.get('dos', [])[:12]:
        out += '\n- DO: ' + d
    for d in rules.get('donts', [])[:12]:
        out += "\n- DON'T: " + d
    return out + '\n'


def check(text, rules, platform):
    """'' when the post follows the tag rule, else the reason it does not."""
    tag = tag_line(rules, platform)
    if not tag:
        return ''
    first = next((l.strip() for l in str(text or '').split('\n') if l.strip()), '')
    if tag.lower() not in first.lower():
        return f'Campaign rule: the first line must tag {tag}. Add it back (or switch off the campaign for this creator).'
    return ''
