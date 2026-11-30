"""Capture the full FFmpeg export command and ASS file of `app.start_export` without running FFmpeg (or, with real=True, by
running it). Used for the "Hype off is byte-identical" golden (tests/fixtures/export_golden.txt) and by later Hype export tests."""
import json
import subprocess
import sys
import threading
import types
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

ID = 'a' * 32
CAM = {'x': 0, 'y': 0, 'w': .25, 'h': .3}
GAME = {'x': .25, 'y': 0, 'w': .75, 'h': 1}
WORDS = [{'start': i + .1, 'end': i + .8, 'text': text}
         for i, text in enumerate(('my', 'granny', 'is', 'chasing', 'me', 'again'))]

_PLAIN = {'id': ID, 'start': 1, 'end': 7, 'layout': 'stack', 'cam': CAM, 'game': GAME}
GOLDEN_BODIES = {
    'plain': dict(_PLAIN),
    'captions': {**_PLAIN, 'captions': True, 'caption_style': 'karaoke', 'words': WORDS},
    'cues': {**_PLAIN, 'effect_cues': [{'kind': 'hit', 'at': 1.0}, {'kind': 'flash', 'at': 2.0}, {'kind': 'sweep', 'at': 3.0}]},
    'censor': {**_PLAIN, 'censor_mode': 'bleep', 'censor_words': 'granny', 'words': WORDS},
    'fade_progress_loop': {**_PLAIN, 'fade_inout': True, 'clip_progress': True, 'loop_end': True, 'voice_volume': 1.5},
    'old_heading': {**_PLAIN, 'hook': 'Granny chases me again', 'hook_style': 'neon'},
    'landscape60': {**_PLAIN, 'layout': 'blur', 'aspect': 'landscape', 'fps': 60},
    'heading_impact2': {**_PLAIN, 'hook': 'Granny chases me again', 'hook_style': 'impact2'},
    'heading_glass_drop': {**_PLAIN, 'hook': 'Granny chases me again', 'hook_style': 'glass', 'hook_in': 'drop'},
    'frame_neon': {**_PLAIN, 'frame_style': 'neon'},
    'bg_card': {**_PLAIN, 'bg_mode': 'color', 'bg_color': '#101018', 'padding': 6},
}


class _Now:
    """threading.Thread stand-in that runs its target inside start(), so the export finishes before start_export returns."""
    def __init__(self, group=None, target=None, name=None, args=(), kwargs=None, daemon=None):
        self._target, self._args, self._kwargs = target, args, kwargs or {}

    def start(self):
        if self._target:
            self._target(*self._args, **self._kwargs)

    def join(self, timeout=None):
        pass

    def is_alive(self):
        return False


def capture(body, data, job='g', real=False, info=(30.0, True), meta=None, encoder='libx264'):
    """{'cmd': the export's ffmpeg command (with -filter_complex; str(data) -> '<DATA>'), 'ass': data/<job>.ass text or None,
    'settings': the saved data/<job>.json settings} (plus 'out', the mp4 path, with real=True). `meta` is what app.probe reports
    for the source (default 1920x1080, 10 s); `encoder` the one encoders.h264 offers. A graph passed as a file
    (-filter_complex_script) is read into 'fc_script'."""
    import app
    import glossary
    import styling
    data = Path(data)
    data.mkdir(parents=True, exist_ok=True)
    source = data / (ID + '.mp4')
    if not source.exists():
        source.write_bytes(b'')
    calls, scripts = [], {}
    real_run = subprocess.run

    def record(cmd, *args, **kwargs):
        calls.append(list(cmd) if isinstance(cmd, (list, tuple)) else cmd)
        if isinstance(cmd, (list, tuple)) and '-filter_complex_script' in cmd:
            scripts[len(calls) - 1] = Path(cmd[list(cmd).index('-filter_complex_script') + 1]).read_text(encoding='utf-8')
        if real:
            return real_run(cmd, *args, **kwargs)
        return subprocess.CompletedProcess(cmd, 0, '', '')

    now = types.SimpleNamespace(**{**vars(threading), 'Thread': _Now})
    patches = [mock.patch.object(app, 'DATA', data),
               mock.patch.object(app, 'probe', lambda p: dict(meta or {'w': 1920, 'h': 1080, 'duration': 10.0})),
               mock.patch.object(styling, 'source_info', lambda p: info),
               mock.patch.object(app.encoders, 'h264', lambda **kw: [['-c:v', encoder]]),
               mock.patch.object(app, 'threading', now),
               mock.patch.object(glossary, '_PATH', None),      # the user's words list must not change the golden
               mock.patch('subprocess.run', record)]
    for p in patches:
        p.start()
    try:
        app.start_export(dict(body), job)
    finally:
        for p in reversed(patches):
            p.stop()
    result = app.state.get(job, {})
    if result.get('status') == 'error':
        raise RuntimeError(f"export failed: {result.get('error')} | {result.get('error_detail')}")
    commands = [(i, c) for i, c in enumerate(calls) if isinstance(c, list) and ('-filter_complex' in c or '-filter_complex_script' in c)]
    if not commands:
        raise RuntimeError('no ffmpeg export command was run')
    root = str(data)
    last, command = commands[-1]
    cmd = [str(arg).replace(root + '\\', '<DATA>/').replace(root, '<DATA>') for arg in command]   # same text on any OS
    ass_path = data / (job + '.ass')
    saved = json.loads((data / (job + '.json')).read_text(encoding='utf-8'))
    out = {'cmd': cmd, 'ass': ass_path.read_text(encoding='utf-8') if ass_path.exists() else None, 'settings': saved['settings']}
    if last in scripts:
        out['fc_script'] = scripts[last]
    if real:
        out['out'] = str(data / (job + '.mp4'))
    return out
