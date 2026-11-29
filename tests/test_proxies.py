"""Other devices get a light preview copy of clips; this PC and downloads get the original."""
import os, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import proxies

try:
    import static_ffmpeg
    static_ffmpeg.add_paths()
except Exception:      # noqa: BLE001
    pass
FFMPEG = bool(shutil.which('ffmpeg'))


class Copies(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def test_ready_only_when_newer_than_the_original(self):
        (self.d / 'abc.mp4').write_bytes(b'x' * 10)
        self.assertIsNone(proxies.ready(self.d, 'abc'))
        p = proxies.path(self.d, 'abc'); p.parent.mkdir(); p.write_bytes(b'y')
        self.assertEqual(proxies.ready(self.d, 'abc'), p)
        t = time.time() + 5
        os.utime(self.d / 'abc.mp4', (t, t))                 # the original changed after the copy was made
        self.assertIsNone(proxies.ready(self.d, 'abc'))

    def test_bad_ids_are_ignored(self):
        with mock.patch.object(proxies._jobs, 'put') as put:
            proxies.request(self.d, '../x')
        put.assert_not_called()

    @unittest.skipUnless(FFMPEG, 'needs ffmpeg')
    def test_build_makes_a_540p_copy(self):
        src = self.d / 'v.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=1080x1920:r=30:d=2', '-f', 'lavfi', '-i',
                        'sine=d=2', '-shortest', '-pix_fmt', 'yuv420p', str(src)], check=True)
        dst = proxies.path(self.d, 'v')
        self.assertTrue(proxies.build(src, dst))
        out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v', '-show_entries', 'stream=width,height', '-of', 'csv=p=0',
                              str(dst)], capture_output=True, text=True).stdout.strip()
        self.assertEqual(out, '540,960')
        self.assertLess(dst.stat().st_size, src.stat().st_size)
        self.assertFalse(proxies.build(self.d / 'missing.mp4', proxies.path(self.d, 'missing')))     # never raises


class Route(unittest.TestCase):
    def test_remote_gets_the_copy_local_and_full_get_the_original(self):
        from fastapi.testclient import TestClient
        import app as A
        d = Path(tempfile.mkdtemp())
        (d / 'abc.mp4').write_bytes(b'ORIGINAL')
        p = proxies.path(d, 'abc'); p.parent.mkdir(); p.write_bytes(b'LIGHT')
        with mock.patch.object(A, 'DATA', d):
            remote = TestClient(A.app, client=('192.168.1.50', 5000))
            remote.cookies.set('nc_phone', 'x')
            with mock.patch('phone.lan_enabled', return_value=False):
                local = TestClient(A.app, client=('127.0.0.1', 5000))
                self.assertEqual(local.get('/media/abc').content, b'ORIGINAL')
            self.assertTrue(proxies.is_remote(mock.Mock(client=mock.Mock(host='192.168.1.50'))))
            self.assertFalse(proxies.is_remote(mock.Mock(client=mock.Mock(host='127.0.0.1'))))

    def test_page_wiring(self):
        root = Path(__file__).resolve().parent.parent
        self.assertIn("a.setAttribute('href',h+'?full=1')", (root / 'app.js').read_text(encoding='utf-8'))
        self.assertIn('proxies.ready(DATA,id)', (root / 'app.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
