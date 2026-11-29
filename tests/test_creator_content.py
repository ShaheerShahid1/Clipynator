"""Creator videos: which tabs a creator gets, how listings become cards, the route, and the page wiring."""
import sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import creator_content as cc

TW = {'id': 'a1', 'platform': 'twitch', 'ref': 'acie', 'url': 'https://twitch.tv/acie', 'name': 'acie',
      'links': {'youtube': 'https://www.youtube.com/@acieYT'}}
YT = {'id': 'b2', 'platform': 'youtube', 'ref': '@IShowSpeed', 'url': 'https://www.youtube.com/@IShowSpeed', 'name': 'IShowSpeed',
      'links': {'twitch': 'https://www.twitch.tv/ishowspeed', 'tiktok': 'https://www.tiktok.com/@x'}}


class Tabs(unittest.TestCase):
    def test_channels_from_own_link_and_profile_links(self):
        self.assertEqual(cc.channels(TW), {'twitch': 'acie', 'youtube': '@acieYT'})
        self.assertEqual(cc.channels(YT), {'youtube': '@IShowSpeed', 'twitch': 'ishowspeed'})
        self.assertEqual(cc.channels({'id': 'k', 'platform': 'kick', 'url': 'https://kick.com/x', 'name': 'x'}), {})

    def test_own_platform_first(self):
        self.assertEqual([t['key'] for t in cc.tabs_for(TW)], ['tw_vods', 'tw_clips', 'yt_streams', 'yt_videos'])
        self.assertEqual([t['key'] for t in cc.tabs_for(YT)], ['yt_streams', 'yt_videos', 'tw_vods', 'tw_clips'])

    def test_page_urls(self):
        self.assertEqual(cc.page_url(TW, 'tw_vods'), 'https://www.twitch.tv/acie/videos?filter=archives')
        self.assertEqual(cc.page_url(YT, 'yt_streams'), 'https://www.youtube.com/@IShowSpeed/streams')
        with self.assertRaises(ValueError):
            cc.page_url({'id': 'z', 'platform': 'twitch', 'ref': 'bad ref!', 'url': '', 'name': 'z'}, 'yt_videos')

    def test_no_links_gives_a_note(self):
        out = cc.content({'id': 'k', 'platform': 'kick', 'url': 'https://kick.com/x', 'name': 'x'})
        self.assertEqual(out['items'], [])
        self.assertIn('Edit profile', out['note'])


class Cards(unittest.TestCase):
    def test_youtube_rows(self):
        listing = {'entries': [
            {'id': 'abcdefghijk', 'title': 'Stream 1', 'live_status': 'was_live', 'duration': 3600, 'timestamp': 100, 'view_count': 5},
            {'id': 'bcdefghijkl', 'title': 'Soon', 'live_status': 'is_upcoming'},
            {'id': 'cdefghijklm', 'title': 'A short', 'url': 'https://www.youtube.com/shorts/cdefghijklm'},
            {'id': 'defghijklmn', 'title': 'Live now', 'live_status': 'is_live'},
            {'id': 'bad', 'title': 'not a video'}, None]}
        rows = cc.normalize(listing, 'yt_streams')
        self.assertEqual([r['title'] for r in rows], ['Stream 1', 'Live now'])
        self.assertEqual(rows[0]['url'], 'https://www.youtube.com/watch?v=abcdefghijk')
        self.assertEqual(rows[0]['thumb'], 'https://i.ytimg.com/vi/abcdefghijk/mqdefault.jpg')
        self.assertEqual((rows[0]['duration'], rows[0]['published'], rows[0]['views'], rows[0]['live']), (3600.0, 100, 5, False))
        self.assertTrue(rows[1]['live'])

    def test_twitch_rows(self):
        listing = {'entries': [
            {'id': 'v1', 'url': 'https://www.twitch.tv/videos/1', 'title': 'DAY 3', 'duration': '37503.0', 'view_count': 9,
             'thumbnail': 'https://static-cdn.jtvnw.net/x/thumb-%{width}x%{height}.jpg'},
            {'id': 'v2', 'url': 'https://evil.example/videos/2', 'title': 'elsewhere'}]}
        rows = cc.normalize(listing, 'tw_vods')
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['thumb'], 'https://static-cdn.jtvnw.net/x/thumb-320x180.jpg')
        self.assertEqual(rows[0]['duration'], 37503.0)

    def test_cached_for_ten_minutes_and_refresh_reads_again(self):
        cc._cache.clear()
        with mock.patch('creator_content.read', return_value=[{'id': 'x'}]) as r:
            cc.content(TW, 'tw_vods'); cc.content(TW, 'tw_vods')
            self.assertEqual(r.call_count, 1)
            cc.content(TW, 'tw_vods', refresh=True)
            self.assertEqual(r.call_count, 2)
            out = cc.content(TW, 'nonsense')               # an unknown tab falls back to the first one
            self.assertEqual(out['tab'], 'tw_vods')


class Route(unittest.TestCase):
    def test_route(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        app = FastAPI()
        d = Path(tempfile.mkdtemp())
        with mock.patch('creators.read_store', return_value=[TW]):
            cc.attach(app, d)
            c = TestClient(app)
            self.assertEqual(c.get('/creators/nope/content').status_code, 404)
            with mock.patch('creator_content.read', return_value=[{'id': 'v1', 'title': 't'}]):
                cc._cache.clear()
                j = c.get('/creators/a1/content?tab=yt_streams').json()
            self.assertEqual(j['creator'], {'id': 'a1', 'name': 'acie'})
            self.assertEqual(j['tab'], 'yt_streams')
            self.assertEqual(j['items'][0]['id'], 'v1')
            with mock.patch('creator_content.read', side_effect=ValueError('Could not read this list from Twitch.')):
                cc._cache.clear()
                r = c.get('/creators/a1/content')
            self.assertEqual(r.status_code, 502)
            self.assertIn('Twitch', r.json()['detail'])


class Wiring(unittest.TestCase):
    def test_page_wiring(self):
        app = (ROOT / 'app.py').read_text(encoding='utf-8')
        self.assertIn("'creator-content.js'", app)
        self.assertIn('creator_content.attach(app,DATA)', app)
        html = (ROOT / 'index.html').read_text(encoding='utf-8')
        self.assertIn('/assets/creator-content.js?v=', html)
        self.assertIn('data-pp="videos"', (ROOT / 'people.js').read_text(encoding='utf-8'))
        self.assertIn('!creator-content.js', (ROOT / '.gitignore').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
