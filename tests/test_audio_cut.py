"""Live clips: the picture starts ~0.7 s after the sound. Cutting the audio for the speech model must not drop that first
part, or every caption is early by the same amount (captions first, sound later)."""
import subprocess, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import captions

try:
    import static_ffmpeg
    static_ffmpeg.add_paths()
    FFMPEG = subprocess.run(['ffmpeg', '-version'], capture_output=True).returncode == 0
except Exception:      # noqa: BLE001
    FFMPEG = False


class Arguments(unittest.TestCase):
    def test_from_the_start_never_seeks_before_the_input(self):
        self.assertEqual(captions.audio_cut(0, 38), ([], ['-t', '38.000']))
        self.assertEqual(captions.audio_cut(5, 30), ([], ['-ss', '5.000', '-t', '25.000']))

    def test_far_in_seeks_close_then_trims_exactly(self):
        self.assertEqual(captions.audio_cut(100, 130), (['-ss', '90.000'], ['-ss', '10.000', '-t', '30.000']))


@unittest.skipUnless(FFMPEG, 'needs ffmpeg')
class LiveCut(unittest.TestCase):
    def test_no_audio_is_lost_when_the_picture_starts_late(self):
        d = Path(tempfile.mkdtemp()); src = d / 'live.mp4'
        # 6 s of tone, picture starting 0.7 s later (like a cut from a Twitch recording)
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=6',
                        '-f', 'lavfi', '-i', 'color=c=black:s=64x64:r=25:d=5.3', '-filter_complex', '[1:v]setpts=PTS+0.7/TB[v]',
                        '-map', '[v]', '-map', '0:a', '-c:v', 'libx264', '-c:a', 'aac', str(src)], check=True)
        def seconds(before, after):
            out = subprocess.run(['ffmpeg', '-v', 'error', *before, '-i', str(src), *after, '-vn', '-ac', '1', '-ar', '8000', '-f', 's16le', 'pipe:1'],
                                 capture_output=True).stdout
            return len(out) / 2 / 8000
        old = seconds(['-ss', '0', '-t', '6'], [])
        new = seconds(*captions.audio_cut(0, 6))
        self.assertAlmostEqual(new, 6.0, delta=.05)
        self.assertLess(old, new)          # the old way lost the start (this is what made captions early)


if __name__ == '__main__':
    unittest.main()
