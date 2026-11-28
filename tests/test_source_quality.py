import os
import unittest

os.environ['NEONCLIPPING_NO_AUTOUPDATE'] = '1'
from standalone import source_height, source_format, source_sort, quality_label, DEFAULT_SOURCE_HEIGHT


class SourceQuality(unittest.TestCase):
    def test_default_is_1080p_not_720p(self):
        self.assertEqual(DEFAULT_SOURCE_HEIGHT, 1080)
        self.assertEqual(source_height(None), 1080)
        self.assertEqual(source_height(''), 1080)

    def test_only_known_heights_are_accepted(self):
        for ok in (720, 1080, 1440, 2160, '2160'):
            self.assertEqual(source_height(ok), int(ok))
        for bad in (999, 'x', -1, 4320, [], {}):
            self.assertEqual(source_height(bad), 1080)

    def test_1080_takes_the_most_detailed_version_and_never_caps_at_720(self):
        f = source_format(1080)
        self.assertIn('height<=1080', f)
        self.assertNotIn('height<=720', f)
        self.assertEqual(source_sort(1080), ['res:1080', 'fps', 'vcodec:h264', 'tbr'])   # resolution, fps, H.264, then bitrate

    def test_sort_prefers_1080p60_h264_with_the_higher_bitrate(self):
        import yt_dlp
        formats = [{'format_id': '299', 'height': 1080, 'width': 1920, 'fps': 60, 'vcodec': 'avc1.64002A', 'acodec': 'none', 'tbr': 3898, 'ext': 'mp4', 'url': 'https://example.com/f', 'protocol': 'https'},
                   {'format_id': '312', 'height': 1080, 'width': 1920, 'fps': 60, 'vcodec': 'avc1.64002A', 'acodec': 'none', 'tbr': 6200, 'ext': 'mp4', 'url': 'https://example.com/f', 'protocol': 'm3u8_native'},
                   {'format_id': '303', 'height': 1080, 'width': 1920, 'fps': 60, 'vcodec': 'vp9', 'acodec': 'none', 'tbr': 2383, 'ext': 'webm', 'url': 'https://example.com/f', 'protocol': 'https'},
                   {'format_id': '137', 'height': 1080, 'width': 1920, 'fps': 30, 'vcodec': 'avc1', 'acodec': 'none', 'tbr': 9000, 'ext': 'mp4', 'url': 'https://example.com/f', 'protocol': 'https'},
                   {'format_id': '1440', 'height': 1440, 'width': 2560, 'fps': 60, 'vcodec': 'vp9', 'acodec': 'none', 'tbr': 9000, 'ext': 'webm', 'url': 'https://example.com/f', 'protocol': 'https'},
                   {'format_id': '140', 'vcodec': 'none', 'acodec': 'mp4a.40.2', 'tbr': 129, 'ext': 'm4a', 'url': 'https://example.com/f', 'protocol': 'https'}]
        with yt_dlp.YoutubeDL({'quiet': True, 'check_formats': False, 'format': source_format(1080), 'format_sort': source_sort(1080)}) as y:
            info = y.process_ie_result({'id': 'v', 'title': 't', 'formats': formats, 'extractor': 'test', 'extractor_key': 'Test', 'webpage_url': 'https://example.com'}, download=False)
        self.assertEqual(info['format_id'], '312+140')

    def test_4k_allows_vp9_or_av1(self):
        f = source_format(2160)
        self.assertIn('height<=2160', f)
        self.assertNotIn('avc1', f)

    def test_720_still_available_as_fast_option(self):
        self.assertIn('height<=720', source_format(720))

    def test_labels(self):
        self.assertEqual(quality_label(2160), '4K')
        self.assertEqual(quality_label(1080), '1080p')


if __name__ == '__main__':
    unittest.main()
