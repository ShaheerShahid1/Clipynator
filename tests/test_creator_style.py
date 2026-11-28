import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import creators

ROWS = [{'id': 'a', 'platform': 'twitch', 'ref': 'acie', 'name': 'acie', 'opts': {'layout': 'stack'}},
        {'id': 'b', 'platform': 'youtube', 'ref': '@IShowSpeed', 'name': 'IShowSpeed', 'opts': {}}]


class Match(unittest.TestCase):
    def test_by_link(self):
        self.assertEqual(creators.match(ROWS, 'https://www.twitch.tv/acie')['id'], 'a')
        self.assertEqual(creators.match(ROWS, 'https://twitch.tv/acie/videos?filter=archives')['id'], 'a')
        self.assertIsNone(creators.match(ROWS, 'https://twitch.tv/aciefan'))          # a different channel
        self.assertEqual(creators.match(ROWS, 'https://www.youtube.com/@ishowspeed/streams')['id'], 'b')

    def test_by_uploader_name(self):
        self.assertEqual(creators.match(ROWS, 'https://www.twitch.tv/videos/123', 'Acie')['id'], 'a')
        self.assertEqual(creators.match(ROWS, 'https://youtu.be/x', 'iShowSpeed')['id'], 'b')
        self.assertIsNone(creators.match(ROWS, 'https://youtu.be/x', 'Someone Else'))
        self.assertIsNone(creators.match(ROWS, '', ''))


if __name__ == '__main__':
    unittest.main()
