"""Audio mastering for exported clips: even out the level so a whisper and a gunshot sit closer together, then hit Shorts loudness.

Stream audio is quiet talk mixed with very loud game moments (measured on test clips: -14.5 to -17 LUFS integrated, 11-14 LU range),
so clips came out quieter than other Shorts and jumpy within the clip. The chain:
  highpass   cut rumble under 70 Hz (mic thumps, fan hum) that eats loudness headroom
  acompressor  gentle 3:1 above -20 dB so the loud parts come down towards the talk
  loudnorm   -14 LUFS integrated (YouTube / Shorts playback level), -1.5 dBTP so AAC encoding does not clip, range kept to 9 LU
  aresample  loudnorm works at 192 kHz internally; bring it back to 48 kHz
Turn it off with NEONCLIPPING_MASTER=0.
"""
import os

TARGET_LUFS = -14.0
TRUE_PEAK = -2.0   # -1.5 measured -0.9 dBFS after AAC; leave a little more room
LRA = 9.0
# Hype edits: louder and denser like the edited Shorts they sit next to (-9 LUFS), harder compression before it;
# -1.5 dBTP because AAC lifted -1.0 to -0.6...-0.9 dBTP in real exports
LOUD_LUFS = -9.0
LOUD_PEAK = -1.5
LOUD_LRA = 7.0


def enabled():
    return os.environ.get('NEONCLIPPING_MASTER', '1') != '0'


def chain(loud=False):
    """FFmpeg audio filter string, or None when mastering is off. `loud` is the Hype master (-9 LUFS instead of -14)."""
    if not enabled():
        return None
    if loud:
        return ('highpass=f=70,'
                'acompressor=threshold=-24dB:ratio=4:attack=5:release=120:makeup=2,'
                f'loudnorm=I={LOUD_LUFS}:TP={LOUD_PEAK}:LRA={LOUD_LRA},'
                'aresample=48000')
    return ('highpass=f=70,'
            'acompressor=threshold=-20dB:ratio=3:attack=10:release=150:makeup=1.5,'
            f'loudnorm=I={TARGET_LUFS}:TP={TRUE_PEAK}:LRA={LRA},'
            'aresample=48000')
