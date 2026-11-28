"""TikTok share kit: get one clip onto your phone at full quality, over your home Wi-Fi only.

The main app only listens on this PC (127.0.0.1). For the kit, a tiny separate server on the home network serves exactly one clip
per link: each link has a random secret, expires after 30 minutes and only exists while Clipynator runs. The phone page has a
Download button and the TikTok caption with a Copy button, so posting takes about 30 seconds in the TikTok app.
Windows may ask once whether Python may use private networks: allow it on your home Wi-Fi only.
"""
import html
import io
import secrets
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = 8771
TTL = 30 * 60
_links = {}             # secret -> {'path', 'title', 'caption', 'expires'}
_server = None
_lock = threading.Lock()


def lan_ip():
    import phone
    ips = phone.lan_ips()
    return ips[0] if ips else None


def _start():
    global _server
    with _lock:
        if _server:
            return
        _server = ThreadingHTTPServer(('0.0.0.0', PORT), Handler)
        threading.Thread(target=_server.serve_forever, daemon=True, name='share-kit').start()


def link(path, title, caption):
    """A phone link for one clip: (url, qr_svg). Raises RuntimeError when the PC is on no network."""
    ip = lan_ip()
    if not ip:
        raise RuntimeError('This PC is not on a Wi-Fi or network a phone could reach.')
    _start()
    now = time.time()
    for k in [k for k, v in _links.items() if v['expires'] < now]:
        _links.pop(k, None)
    key = secrets.token_urlsafe(18)
    _links[key] = {'path': Path(path), 'title': title, 'caption': caption, 'expires': now + TTL}
    url = f'http://{ip}:{PORT}/k/{key}'
    return url, qr_svg(url)


def qr_svg(text):
    import qrcode
    import qrcode.image.svg
    buf = io.BytesIO()
    qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2).save(buf)
    return buf.getvalue().decode('utf-8')


PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><style>body{{margin:0;font:16px system-ui,sans-serif;background:#0c0d10;color:#f3f5f8;padding:20px}}
h1{{font-size:20px;margin:0 0 14px}}a.b,button{{display:block;width:100%;box-sizing:border-box;text-align:center;padding:15px;
border-radius:12px;border:0;font:700 16px system-ui;margin:10px 0;text-decoration:none}}a.b{{background:#ff5b2e;color:#fff}}
button{{background:#1b1e24;color:#f3f5f8;border:1px solid #323743}}textarea{{width:100%;box-sizing:border-box;min-height:150px;
background:#15171c;color:#f3f5f8;border:1px solid #323743;border-radius:12px;padding:12px;font:15px/1.4 system-ui}}
p{{color:#9aa2b1;font-size:14px}}</style></head><body><h1>{title}</h1>
<a class="b" href="/k/{key}/video.mp4" download>⬇ Download the clip</a>
<p>1 · Download · 2 · Copy the caption · 3 · Open TikTok, post the video and paste the caption.</p>
<textarea id="c" readonly>{caption}</textarea><button onclick="navigator.clipboard.writeText(document.getElementById('c').value)
.then(()=>this.textContent='✓ Caption copied',()=>{{document.getElementById('c').select();document.execCommand('copy');this.textContent='✓ Caption copied'}})">
📋 Copy caption</button><p>This link works on your home Wi-Fi for 30 minutes.</p></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):          # quiet: the secret is in the path
        pass

    def do_GET(self):
        parts = urllib.parse.urlparse(self.path).path.strip('/').split('/')
        entry = _links.get(parts[1]) if len(parts) >= 2 and parts[0] == 'k' else None
        if not entry or entry['expires'] < time.time() or not entry['path'].is_file():
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b'This link has expired. Make a new one in Clipynator.')
            return
        if len(parts) == 3 and parts[2] == 'video.mp4':
            size = entry['path'].stat().st_size
            safe = ''.join(c if c.isalnum() or c in ' -_' else '' for c in entry['title'])[:60].strip() or 'clip'
            self.send_response(200)
            self.send_header('Content-Type', 'video/mp4')
            self.send_header('Content-Length', str(size))
            self.send_header('Content-Disposition', f'attachment; filename="clipynator-{safe}.mp4"')
            self.end_headers()
            with entry['path'].open('rb') as f:
                while chunk := f.read(1 << 20):
                    self.wfile.write(chunk)
            return
        body = PAGE.format(title=html.escape(entry['title']), key=parts[1], caption=html.escape(entry['caption'])).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)
