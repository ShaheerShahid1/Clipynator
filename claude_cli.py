"""Claude through your own Claude subscription: Claude Code's headless mode (`claude -p`), signed in with your account. No API key.

One call = one question with tools off, no MCP servers, no saved session and a short system prompt of our own, so it reads only
what we send. Guards, so it never eats into the limits you use yourself:
  - off until you switch it on (Settings > Claude);
  - a daily cap on calls (default 6);
  - optional: only between night hours;
  - when Claude says a limit is reached, no more calls for LIMIT_PAUSE hours (the caller then uses the usual AI instead).
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

DEFAULTS = {'enabled': False, 'model': 'sonnet', 'effort': 'medium', 'daily_cap': 6, 'night_only': False, 'night_from': 1, 'night_to': 8}
MODELS = ('sonnet', 'opus', 'haiku')
EFFORTS = ('low', 'medium', 'high')
LIMIT_PAUSE = 3 * 3600
TIMEOUT = 600
_LIMIT_RX = re.compile(r'usage limit|rate limit|session limit|weekly limit|limit (?:reached|will reset)|hit your .*limit|out of (?:usage|credits)', re.I)
_lock = threading.Lock()


class ClaudeError(RuntimeError):
    pass


class LimitReached(ClaudeError):
    pass


def _settings_path(data):
    return Path(data) / 'claude_settings.json'


def _usage_path(data):
    return Path(data) / 'claude_usage.json'


def _read(path, default):
    try:
        got = json.loads(Path(path).read_text(encoding='utf-8'))
        return got if isinstance(got, dict) else default
    except (OSError, ValueError):
        return default


def _write(path, value):
    tmp = Path(path).with_suffix('.tmp')
    tmp.write_text(json.dumps(value, indent=1), encoding='utf-8')
    tmp.replace(path)


def settings(data):
    s = {**DEFAULTS, **{k: v for k, v in _read(_settings_path(data), {}).items() if k in DEFAULTS}}
    return clean(s)


def clean(s):
    out = dict(DEFAULTS)
    out['enabled'] = s.get('enabled') is True
    out['model'] = s.get('model') if s.get('model') in MODELS else DEFAULTS['model']
    out['effort'] = s.get('effort') if s.get('effort') in EFFORTS else DEFAULTS['effort']
    out['night_only'] = s.get('night_only') is True
    for key, lo, hi in (('daily_cap', 0, 50), ('night_from', 0, 23), ('night_to', 0, 23)):
        try:
            out[key] = max(lo, min(hi, int(s.get(key, DEFAULTS[key]))))
        except (TypeError, ValueError):
            out[key] = DEFAULTS[key]
    return out


def save_settings(data, body):
    s = clean({**settings(data), **(body if isinstance(body, dict) else {})})
    _write(_settings_path(data), s)
    return s


def binary():
    """The Claude Code program: the native claude.exe npm installs (called directly: the claude.cmd wrapper would mangle the JSON
    arguments), else whatever `claude` is on PATH. None when Claude Code is not installed."""
    appdata = os.environ.get('APPDATA')
    if appdata:
        exe = Path(appdata) / 'npm' / 'node_modules' / '@anthropic-ai' / 'claude-code' / 'bin' / 'claude.exe'
        if exe.is_file():
            return str(exe)
    found = shutil.which('claude')
    return found if found and not found.lower().endswith(('.cmd', '.bat')) else None


def auth_status():
    """{'installed', 'logged_in', 'method'}: never raises."""
    exe = binary()
    if not exe:
        return {'installed': False, 'logged_in': False, 'method': ''}
    try:
        run = subprocess.run([exe, 'auth', 'status'], capture_output=True, text=True, timeout=30, encoding='utf-8', errors='replace')
        got = json.loads(run.stdout[run.stdout.find('{'):] or '{}')
        return {'installed': True, 'logged_in': got.get('loggedIn') is True, 'method': str(got.get('authMethod') or '')}
    except Exception:      # noqa: BLE001
        return {'installed': True, 'logged_in': False, 'method': ''}


def _today(now=None):
    return time.strftime('%Y-%m-%d', time.localtime(now or time.time()))


def usage(data, now=None):
    u = _read(_usage_path(data), {})
    day = u.get(_today(now)) if isinstance(u.get(_today(now)), dict) else {}
    return {'calls_today': int(day.get('calls', 0)), 'limited_until': float(u.get('limited_until') or 0)}


def _record(data, now=None, limited=False):
    with _lock:
        u = _read(_usage_path(data), {})
        if limited:
            u['limited_until'] = (now or time.time()) + LIMIT_PAUSE
        else:
            day = u.get(_today(now)) if isinstance(u.get(_today(now)), dict) else {}
            day['calls'] = int(day.get('calls', 0)) + 1
            u[_today(now)] = day
        keep = sorted(k for k in u if re.fullmatch(r'\d{4}-\d\d-\d\d', k))[-14:]
        _write(_usage_path(data), {k: v for k, v in u.items() if k in keep or not re.fullmatch(r'\d{4}-\d\d-\d\d', k)})


def in_night(s, now=None):
    h = time.localtime(now or time.time()).tm_hour
    a, b = s['night_from'], s['night_to']
    return a <= h < b if a < b else (h >= a or h < b) if a != b else True


def can_run(data, now=None):
    """(True, '') or (False, why in plain words)."""
    s = settings(data)
    if not s['enabled']:
        return False, 'Claude is switched off (Settings > Claude).'
    if not binary():
        return False, 'Claude Code is not installed on this PC.'
    u = usage(data, now)
    if u['limited_until'] > (now or time.time()):
        return False, 'Claude said your plan limit was reached; it is tried again at ' + time.strftime('%H:%M', time.localtime(u['limited_until'])) + '.'
    if u['calls_today'] >= s['daily_cap']:
        return False, f"Today's Claude calls are used up ({s['daily_cap']} a day, Settings > Claude)."
    if s['night_only'] and not in_night(s, now):
        return False, f"Claude only runs between {s['night_from']:02d}:00 and {s['night_to']:02d}:00 (Settings > Claude)."
    return True, ''


def command(exe, s, system, schema):
    return [exe, '-p', '--output-format', 'json', '--json-schema', json.dumps(schema, separators=(',', ':')),
            '--tools', '', '--strict-mcp-config', '--mcp-config', '{"mcpServers":{}}', '--no-session-persistence',
            '--system-prompt', system, '--model', s['model'], '--effort', s['effort'], '--max-turns', '3']


def ask(data, prompt, schema, system, timeout=TIMEOUT, runner=None):
    """Claude's structured answer (a dict) to `prompt`, following `schema`. Raises ClaudeError (or LimitReached) with a plain
    reason; counts the call against today's cap. `runner` is for tests (defaults to subprocess.run)."""
    ok, why = can_run(data)
    if not ok:
        raise ClaudeError(why)
    s = settings(data)
    work = Path(data) / 'claude_work'          # an empty folder: no project files or CLAUDE.md are read
    work.mkdir(exist_ok=True)
    try:
        run = (runner or subprocess.run)(command(binary(), s, system, schema), input=prompt, capture_output=True, text=True,
                                         encoding='utf-8', errors='replace', timeout=timeout, cwd=str(work))
    except subprocess.TimeoutExpired:
        _record(data)
        raise ClaudeError('Claude took too long to answer.') from None
    out, err = run.stdout or '', run.stderr or ''
    try:
        got = json.loads(out[out.find('{'):]) if '{' in out else {}
    except ValueError:
        got = {}
    text = ' '.join(str(x) for x in [got.get('result') or '', *(got.get('errors') or []), err[-400:]] if x)
    if _LIMIT_RX.search(text):
        _record(data, limited=True)
        raise LimitReached('Claude says your plan limit is reached: ' + text.strip()[:200])
    _record(data)
    if run.returncode != 0 or got.get('is_error'):
        if re.search(r'log ?in|auth|credential|not logged', text, re.I):
            raise ClaudeError('Claude Code is not signed in on this PC. Run "claude auth login" once.')
        raise ClaudeError('Claude could not answer: ' + (text.strip()[:200] or f'exit code {run.returncode}'))
    answer = got.get('structured_output')
    if not isinstance(answer, dict):
        try:
            answer = json.loads(str(got.get('result') or ''))
        except ValueError:
            answer = None
    if not isinstance(answer, dict):
        raise ClaudeError('Claude answered without the expected structure.')
    return answer


def attach(app, data):
    from fastapi import HTTPException

    @app.get('/claude')
    def get_claude():
        ok, why = can_run(data)
        return {'settings': settings(data), 'usage': usage(data), 'auth': auth_status(), 'ready': ok, 'why': why}

    @app.post('/claude')
    def post_claude(body: dict):
        return {'settings': save_settings(data, body)}

    @app.post('/claude/test')
    def test_claude():
        schema = {'type': 'object', 'properties': {'ok': {'type': 'boolean'}, 'note': {'type': 'string'}}, 'required': ['ok', 'note'],
                  'additionalProperties': False}
        try:
            got = ask(data, 'Reply with ok true and a five word note.', schema, 'You answer test pings for a clipping tool. Be brief.',
                      timeout=180)
        except ClaudeError as error:
            raise HTTPException(400, str(error))
        return {'ok': True, 'answer': got, 'usage': usage(data)}
