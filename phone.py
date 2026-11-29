"""Phone remote: use Clipynator from a phone on the same Wi-Fi.

The heavy work (recording, speech, rendering) always happens on the PC. The phone is a remote control and viewer:
paste a live link, watch the chat-hype meter, press "clip the last 20 s", and play / save the clips.

Safety rules (this opens the tool to your home network, so they are strict):
  * It is OFF unless it is switched on in Settings (data/phone.json "lan": true) or Clipynator is started with NEONCLIPPING_LAN=1
    (the "Start-Clipynator-Phone" shortcut). Without it the server only listens on 127.0.0.1 and nothing here is reachable.
  * Anything that is not the PC itself needs a 6-digit PIN (shown only on the PC, stored in data/phone.json). After 5 wrong
    tries an address is locked for 10 minutes. A correct PIN gives an HttpOnly cookie.
  * With the PIN a device gets the whole tool (the same pages as on the PC, at http://<PC address>:8770/), except what is
    PC_ONLY: passwords, keys and tokens, account connections, cookies, updates, the desktop shortcut and every /phone route.
    (Older "phone remote" page: /m.)
"""
import hmac
import hashlib
import json
import os
import secrets
import socket
import time
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

LOGIN_PAGE = '''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Clipynator</title><style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0c0d10;color:#f3f5f8;font:16px system-ui,sans-serif}
form{width:min(340px,90vw);display:flex;flex-direction:column;gap:12px;text-align:center}h1{margin:0 0 4px;font-size:24px}p{color:#9aa2b1;margin:0 0 8px;font-size:14px}
input{font:700 28px/1 ui-monospace,monospace;letter-spacing:8px;text-align:center;padding:14px;border-radius:12px;border:1px solid #30343d;background:#15171c;color:#fff}
button{padding:14px;border-radius:12px;border:0;background:#ff5b2e;color:#fff;font:700 16px system-ui}#e{color:#ff7a7a;min-height:20px;font-size:14px}</style></head>
<body><form id="f"><h1>Clipynator</h1><p>Enter the 6-digit PIN shown on the PC (Settings &gt; Other devices).</p>
<input id="pin" inputmode="numeric" maxlength="6" autocomplete="one-time-code" autofocus><button>Open Clipynator</button><div id="e"></div></form>
<script>document.getElementById('f').onsubmit=async e=>{e.preventDefault();const r=await fetch('/m/login',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify({pin:document.getElementById('pin').value})});if(r.ok)location.href='/';else document.getElementById('e').textContent=(await r.json()).detail||'Wrong PIN';};</script></body></html>'''

LOCAL = ('127.0.0.1', '::1', 'localhost')
ALLOW = ('/m', '/manifest.webmanifest', '/phone-icon.svg', '/live', '/live-active', '/library', '/media', '/text', '/make', '/status',
         '/clips', '/feedback', '/creators', '/donate', '/healthz', '/assets')
# never from another device, even with the PIN: secrets, account connections, cookies, self-update, OS shortcut, the PIN itself
PC_ONLY = ('/phone', '/social', '/social-callback', '/llm/settings', '/llm/forget-key', '/ytdl/settings', '/update/apply', '/shortcut',
           '/autopost/discord-token', '/autopost/youtube-app', '/autopost/tiktok-app',
           '/autopost/channels/default', '/autopost/channels/remove', '/autopost/channels/app', '/autopost/channels/signin')
MAX_TRIES, LOCK_SECONDS = 5, 600
COOKIE = 'nc_phone'


def is_local(host):
    return host in LOCAL or str(host).startswith('127.')


def allowed(path):
    return any(path == p or path.startswith(p + '/') for p in ALLOW)


def pc_only(path):
    return any(path == p or path.startswith(p + '/') for p in PC_ONLY)


def settings_file(data):
    return Path(data) / 'phone.json'


def lan_enabled(data=None):
    """Network access is on when Settings switched it on (saved in data/phone.json) or the app was started with NEONCLIPPING_LAN=1."""
    if os.environ.get('NEONCLIPPING_LAN') == '1':
        return True
    if data is None:
        return False
    try:
        return json.loads(settings_file(data).read_text(encoding='utf-8')).get('lan') is True
    except (OSError, ValueError, AttributeError):
        return False


LISTENING = {'lan': False}      # what the server was started with (switching the setting needs a restart)


def lan_ips():
    """Private IPv4 addresses of this PC (what a phone on the same Wi-Fi would type)."""
    found = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('10.255.255.255', 1))                 # no packet is sent; it only picks the outgoing interface
        found.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.append(info[4][0])
    except OSError:
        pass
    out = []
    for ip in found:
        parts = ip.split('.')
        private = ip.startswith(('10.', '192.168.')) or (ip.startswith('172.') and len(parts) > 1 and 16 <= int(parts[1]) <= 31)
        if private and ip not in out:
            out.append(ip)
    return out


def attach(app, data, root):
    store = settings_file(data)
    fails = {}          # ip -> [count, first_time]

    def load():
        try:
            j = json.loads(store.read_text(encoding='utf-8'))
            if isinstance(j, dict) and j.get('pin') and j.get('salt'):
                return j
        except (OSError, ValueError):
            pass
        return new_pin()

    def new_pin():
        old = {}
        try:
            old = json.loads(store.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            pass
        j = {**(old if isinstance(old, dict) else {}), 'pin': f'{secrets.randbelow(10**6):06d}', 'salt': secrets.token_hex(16)}
        tmp = store.with_suffix('.tmp')
        tmp.write_text(json.dumps(j), encoding='utf-8')
        tmp.replace(store)
        return j

    def token(j):
        return hmac.new(j['salt'].encode(), j['pin'].encode(), hashlib.sha256).hexdigest()

    def authed(request):
        got = request.cookies.get(COOKIE, '')
        return bool(got) and hmac.compare_digest(got, token(load()))

    def port_of(request):
        return os.environ.get('NEONCLIPPING_PORT') or str(request.url.port or 8770)

    @app.middleware('http')
    async def gate(request: Request, call_next):
        host = request.client.host if request.client else ''
        if is_local(host):
            return await call_next(request)
        path = request.url.path
        if not lan_enabled(data):
            return JSONResponse({'detail': 'Access from other devices is off on this computer.'}, status_code=403)
        if path in ('/m', '/m/login', '/login', '/manifest.webmanifest', '/phone-icon.svg'):
            return await call_next(request)                 # the pages with the PIN form carry no data
        if pc_only(path):
            return JSONResponse({'detail': 'This is only available on the PC itself.'}, status_code=403)
        if not authed(request):
            if request.method == 'GET' and path in ('/', '/index.html'):
                return RedirectResponse('/login')            # the full tool: sign in with the PIN first
            return JSONResponse({'detail': 'Enter the PIN shown on the PC.'}, status_code=401)
        request.scope['clipynator_device'] = True          # a signed-in device: autopost.local() lets it through
        return await call_next(request)

    @app.get('/login')
    def login_page():
        return HTMLResponse(LOGIN_PAGE)

    @app.get('/m')
    def mobile_page():
        return HTMLResponse((Path(root) / 'mobile.html').read_text(encoding='utf-8'))

    @app.post('/m/login')
    def login(b: dict, request: Request):
        ip = request.client.host if request.client else '?'
        count, first = fails.get(ip, [0, time.time()])
        if count >= MAX_TRIES and time.time() - first < LOCK_SECONDS:
            raise HTTPException(429, 'Too many wrong PINs. Try again in a few minutes.')
        if time.time() - first >= LOCK_SECONDS:
            count, first = 0, time.time()
        j = load()
        if not hmac.compare_digest(str(b.get('pin', '')).strip(), j['pin']):
            fails[ip] = [count + 1, first]
            raise HTTPException(401, 'Wrong PIN.')
        fails.pop(ip, None)
        resp = JSONResponse({'ok': True})
        resp.set_cookie(COOKIE, token(j), httponly=True, samesite='lax', max_age=30 * 24 * 3600)
        return resp

    @app.get('/phone/status')
    def status(request: Request):
        host = request.client.host if request.client else ''
        if not is_local(host):
            raise HTTPException(403, 'This is only available on the PC.')
        port = port_of(request)
        on = lan_enabled(data)
        return {'enabled': on, 'listening': LISTENING['lan'], 'restart_needed': on != LISTENING['lan'], 'port': port,
                'urls': [f'http://{ip}:{port}/' for ip in lan_ips()] if on else [], 'pin': load()['pin'] if on else None}

    @app.post('/phone/lan')
    def set_lan(b: dict, request: Request):
        """Settings switch: let other devices on this network use Clipynator (takes effect after a restart)."""
        host = request.client.host if request.client else ''
        if not is_local(host):
            raise HTTPException(403, 'This is only available on the PC.')
        j = load()
        j['lan'] = b.get('on') is True
        tmp = store.with_suffix('.tmp')
        tmp.write_text(json.dumps(j), encoding='utf-8')
        tmp.replace(store)
        return {'enabled': j['lan'], 'restart_needed': j['lan'] != LISTENING['lan']}

    @app.post('/phone/newpin')
    def newpin(request: Request):
        host = request.client.host if request.client else ''
        if not is_local(host):
            raise HTTPException(403, 'This is only available on the PC.')
        return {'pin': new_pin()['pin']}

    @app.get('/manifest.webmanifest')
    def manifest():
        return JSONResponse({'name': 'Clipynator', 'short_name': 'Clipynator', 'start_url': '/m', 'scope': '/', 'display': 'standalone',
                             'background_color': '#0b0912', 'theme_color': '#0b0912',
                             'icons': [{'src': '/phone-icon.svg', 'sizes': 'any', 'type': 'image/svg+xml', 'purpose': 'any'}]},
                            media_type='application/manifest+json')

    @app.get('/phone-icon.svg')
    def icon():
        svg = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'><rect width='64' height='64' rx='14' fill='#0b0912'/>"
               "<text x='8' y='46' font-family='Impact,Arial Black' font-size='38' fill='#ff4ba5'>N</text>"
               "<path d='M34 40 L52 22 M40 22 H52 V34' stroke='#58e8f7' stroke-width='5' fill='none' stroke-linecap='round'/></svg>")
        return Response(svg, media_type='image/svg+xml')
