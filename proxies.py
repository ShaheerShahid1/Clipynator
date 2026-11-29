"""Light preview copies for other devices (a laptop or phone on the same network).

Clips are exported at up to 4K with a high bitrate (a 40 s clip measured 135 MB on 30 Nov; sources up to 820 MB), so every preview on
a laptop over Wi-Fi had to download all of that before it played. Other devices now get a 540p copy (about 5 MB for a 40 s clip):
the Editor and My clips only use the picture's proportions, so a smaller copy lines up exactly the same. Copies are made one at a
time in the background at below-normal priority, so clipping and exports on this PC are not slowed; until a copy exists the
original is served. Downloads ('?full=1') always get the original. Copies live in data/proxies/ and are made again if the
original is newer.
"""
import os
import queue
import subprocess
import threading
from pathlib import Path

SHORT_SIDE = 540
_jobs = queue.Queue()
_pending = set()
_lock = threading.Lock()
_worker = None
LOW = 0x00004000 if os.name == 'nt' else 0          # BELOW_NORMAL_PRIORITY_CLASS


def path(data, vid):
    return Path(data) / 'proxies' / (vid + '.mp4')


def ready(data, vid):
    """The preview copy when it exists and is at least as new as the original, else None."""
    p, src = path(data, vid), Path(data) / (vid + '.mp4')
    try:
        return p if p.stat().st_size > 0 and p.stat().st_mtime >= src.stat().st_mtime else None
    except OSError:
        return None


def build(src, dst):
    """Make the 540p copy (H.264, fast start). Never raises; True when made."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.stem + '.part.mp4')
    scale = f"scale='if(gt(iw,ih),-2,{SHORT_SIDE})':'if(gt(iw,ih),{SHORT_SIDE},-2)'"
    cmd = ['ffmpeg', '-v', 'error', '-y', '-i', str(src), '-vf', scale, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '27',
           '-g', '60', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '96k', '-ac', '2', '-movflags', '+faststart', '-threads', '2', str(tmp)]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=3600, creationflags=LOW)
        if r.returncode == 0 and tmp.is_file() and tmp.stat().st_size > 0:
            os.replace(tmp, dst)
            return True
    except Exception:      # noqa: BLE001 - a preview copy is a nicety: the original is still served
        pass
    try:
        tmp.unlink()
    except OSError:
        pass
    return False


def _work(data):
    while True:
        vid = _jobs.get()
        try:
            src = Path(data) / (vid + '.mp4')
            if src.is_file() and not ready(data, vid):
                build(src, path(data, vid))
        finally:
            with _lock:
                _pending.discard(vid)


def request(data, vid):
    """Queue a preview copy of data/<vid>.mp4 (once)."""
    global _worker
    if not vid.isalnum() or ready(data, vid):
        return
    with _lock:
        if vid in _pending:
            return
        _pending.add(vid)
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, args=(data,), daemon=True, name='preview-copies')
            _worker.start()
    _jobs.put(vid)


def is_remote(request_):
    host = (request_.client.host if request_.client else '') or ''
    return host not in ('127.0.0.1', '::1', 'localhost', 'testclient')
