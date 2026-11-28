"""Streamer-only captions: drop caption phrases said while the streamer's lips are still (game cutscenes, NPCs, radio).

A stream VOD mixes the streamer's mic with the game, so the transcript has both, and voice matching could not tell them apart
(game music swamps the voice). The facecam can: MediaPipe Face Landmarker tracks the inner lips on every frame, and a phrase is
kept when the lip gap keeps opening and closing while it is spoken. The gap is measured against the mouth width, so distance to
the camera, head turns and a hand on the chin do not count as talking.

Cautious by design: a phrase is dropped only when the lips are clearly still. No face in view, no facecam, too little to judge,
or a result that would drop most of the clip keeps every word. Saved transcripts are never changed, so switching
`streamer_only` off brings every line back.
Experimental. On an iShowSpeed GTA 6 stream the face is ~30 px between the eyes and a single crop's verdict changed with how the
facecam was framed, so the lips are tracked in three crops around the face and a phrase is dropped only when all three agree.
That catches the clearest game lines and lets doubtful ones through.
"""
import hashlib
import os
import subprocess
import threading
from pathlib import Path

import numpy as np

os.environ.setdefault('GLOG_minloglevel', '2')          # MediaPipe is chatty on stderr
MODEL = Path(__file__).resolve().parent / 'models' / 'face_landmarker.task'
FPS = 15
TARGET_H = 450        # the facecam crop is scaled to about this height: a 150 px cam gives a face too small to track
DROP_BELOW = 0.25     # phrase lip movement / the clip's clearest talking (median of its top third phrases); under this the
                      # lips are clearly still. On the GTA 6 test clips this matches the hand-checked drops.
MAX_DROP = 0.6        # never drop more than this share of the words
CROPS = (1.3, 1.6, 2.0)   # crop sizes around the face (x face size) that must all agree before a phrase is dropped
_lock = threading.Lock()


def available():
    if not MODEL.is_file():
        return False
    try:
        from mediapipe.tasks.python import vision  # noqa: F401
        return True
    except Exception:      # noqa: BLE001 - missing or broken install: the feature simply does nothing
        return False


def phrases(words, gap=0.35, max_len=4.0):
    """Index lists of words said in one breath: a pause or a long run starts a new phrase."""
    out, cur = [], []
    for i, w in enumerate(words):
        if cur and (float(w['start']) - float(words[cur[-1]]['end']) > gap or float(w['end']) - float(words[cur[0]]['start']) > max_len):
            out.append(cur)
            cur = []
        cur.append(i)
    return out + ([cur] if cur else [])


def _frames(src, start, end, box, fps):
    """RGB frames of `box` (source pixels), scaled to about TARGET_H high."""
    x, y, w, h = box
    up = max(1.0, TARGET_H / max(h, 1))
    ow, oh = int(w * up) // 2 * 2, int(h * up) // 2 * 2
    raw = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-ss', f'{start:.3f}', '-t', f'{end - start:.3f}', '-i', str(src), '-an',
                          '-vf', f'fps={fps},crop={w}:{h}:{x}:{y},scale={ow}:{oh}:flags=lanczos', '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1'],
                         capture_output=True, timeout=600).stdout
    return np.frombuffer(raw, np.uint8)[:len(raw) // (ow * oh * 3) * ow * oh * 3].reshape(-1, oh, ow, 3)


def _face_extent(src, start, end, box):
    """Centre and size of the face inside the facecam box (source pixels), from 8 sampled frames; None when no face."""
    import mediapipe as mp
    from mediapipe.tasks.python import vision, BaseOptions
    frames = _frames(src, start, end, box, 8 / max(end - start, 1))
    opts = vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(MODEL)), running_mode=vision.RunningMode.IMAGE,
                                        num_faces=1, min_face_detection_confidence=.4)
    xs, ys = [], []
    with vision.FaceLandmarker.create_from_options(opts) as lm:
        for f in frames:
            r = lm.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(f)))
            if r.face_landmarks:
                xs += [p.x for p in r.face_landmarks[0]]
                ys += [p.y for p in r.face_landmarks[0]]
    if not xs:
        return None
    x, y, w, h = box
    return (x + w * (min(xs) + max(xs)) / 2, y + h * (min(ys) + max(ys)) / 2, max(w * (max(xs) - min(xs)), h * (max(ys) - min(ys))))


def _crop(box, face, factor):
    """A crop of `factor` x the face size around the face, kept inside the facecam box."""
    x, y, w, h = box
    cx, cy, size = face
    side = size * factor
    nw, nh = max(2, int(min(w, side)) // 2 * 2), max(2, int(min(h, side)) // 2 * 2)
    return (int(min(max(x, cx - nw / 2), x + w - nw)), int(min(max(y, cy - nh / 2), y + h - nh)), nw, nh)


def _track(src, start, end, crop):
    """Frame-to-frame change of the inner-lip gap (relative to mouth width) at FPS; NaN where no face was found."""
    import mediapipe as mp
    from mediapipe.tasks.python import vision, BaseOptions
    frames = _frames(src, start, end, crop, FPS)
    opts = vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(MODEL)), running_mode=vision.RunningMode.VIDEO,
                                        num_faces=1, min_face_detection_confidence=.4, min_tracking_confidence=.4)
    gap = np.full(len(frames), np.nan)
    with vision.FaceLandmarker.create_from_options(opts) as lm:
        for i, f in enumerate(frames):
            r = lm.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(f)), int(i * 1000 / FPS))
            if r.face_landmarks:
                p = r.face_landmarks[0]
                d = lambda a, b: np.hypot(p[a].x - p[b].x, p[a].y - p[b].y)
                gap[i] = d(13, 14) / max(d(78, 308), 1e-6)       # inner lips 13/14, inner mouth corners 78/308
    return np.abs(np.diff(gap, prepend=np.nan))


def _cached_track(src, start, end, crop, data):
    st = Path(src).stat()
    key = hashlib.sha1(f'{Path(src).name}:{st.st_size}:{start:.3f}:{end:.3f}:{crop}'.encode()).hexdigest()[:12]
    cache = Path(data) / f'{Path(src).stem}.lips-{key}.npy'
    if cache.is_file():
        try:
            return np.load(cache)
        except (OSError, ValueError):
            pass
    move = _track(src, start, end, crop)
    try:
        np.save(cache, move)
    except OSError:
        pass
    return move


def _still(words, groups, move):
    """Indexes of the phrases where this lip track says the lips were still, or None when the track cannot judge the clip."""
    if np.count_nonzero(~np.isnan(move)) < FPS * 3:
        return None
    score = {}
    for n, g in enumerate(groups):
        lo, hi = int(float(words[g[0]]['start']) * FPS), int(float(words[g[-1]]['end']) * FPS) + 1
        m = move[lo:hi]
        m = m[~np.isnan(m)]
        if len(m) >= max(2, .4 * (hi - lo)):          # face seen for most of the phrase, else it cannot be judged (kept)
            score[n] = float(np.mean(m))
    if len(score) < 3:
        return None
    top = sorted(score.values(), reverse=True)[:max(1, len(score) // 3)]
    talk = float(np.median(top)) or 1e-6               # how much the lips move in this clip's clearest talking
    return {n for n, v in score.items() if v < DROP_BELOW * talk}


def streamer_only(words, src, start, end, box, data):
    """Return (kept words, info). Word times are relative to `start` in `src`; `box` is the facecam (x, y, w, h) in source pixels.
    The lips are tracked in CROPS differently sized crops around the face and a phrase is dropped only when every crop agrees the
    lips were still: on a small facecam the landmarks jitter, and a single crop's verdict changed with the framing."""
    info = {'used': False, 'dropped_words': 0}
    if not words or not box or not available():
        return words, info
    groups = phrases(words)
    try:
        with _lock:
            face = _face_extent(src, start, end, box)
            crops = [_crop(box, face, f) for f in CROPS] if face else [box]
            votes = [_still(words, groups, _cached_track(src, start, end, c, data)) for c in crops]
    except Exception as e:      # noqa: BLE001 - lip check must never break an export
        return words, {**info, 'skipped': str(e)[-160:]}
    if not face or any(v is None for v in votes):
        return words, {**info, 'skipped': 'facecam face not found or too little to judge'}
    still = set.intersection(*votes)
    keep = [k for n, g in enumerate(groups) if n not in still for k in g]
    dropped = len(words) - len(keep)
    if dropped > MAX_DROP * len(words):
        return words, {**info, 'skipped': 'would drop most of the clip'}
    return [words[k] for k in keep], {'used': True, 'dropped_words': dropped, 'crops': len(crops)}
