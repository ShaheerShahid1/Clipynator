"""Campaign rules on a creator: read the guideline doc, tag the first line of every post, refuse uploads that lose it."""
import io, json, sys, tempfile, unittest, zipfile
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import autopost
import campaign_rules as cr

GUIDE = (Path(__file__).parent / 'fixtures' / 'campaign_guide.txt').read_text(encoding='utf-8')


def docx(text):
    """A minimal Word file with one paragraph per line."""
    body = ''.join('<w:p><w:r><w:t>%s</w:t></w:r></w:p>' % l.replace('&', '&amp;').replace('<', '&lt;') for l in text.splitlines())
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('word/document.xml', '<w:document xmlns:w="w"><w:body>' + body + '</w:body></w:document>')
    return buf.getvalue()


class Reading(unittest.TestCase):
    def test_reads_tags_first_line_and_lists(self):
        r = cr.parse(GUIDE)
        self.assertEqual(r['title'], 'Foltyn GTA Clipper Guide')
        self.assertEqual(r['tags'], {'instagram': '@realfoltyn', 'youtube': '@FoltynFamily', 'tiktok': '@klfoltyn'})
        self.assertTrue(r['tag_first_line'])
        self.assertIn('NO NEGATIVITY TOWARD FOLTYN', r['donts'])
        self.assertIn('DO NOT use external logos on posts (i.e. stake, rainbet, kalshi, etc.)', r['donts'])   # its note stays with it
        self.assertIn('GTA 6', r['content'])
        self.assertFalse(any(x.endswith(':') for x in r['dos'] + r['donts']))                                # no little headings

    def test_word_file_and_bad_files(self):
        self.assertEqual(cr.parse(cr.text_from_file('guide.docx', docx(GUIDE)))['tags']['tiktok'], '@klfoltyn')
        with self.assertRaises(ValueError):
            cr.text_from_file('guide.docx', b'not a zip')
        with self.assertRaises(ValueError):
            cr.text_from_file('guide.xlsx', b'x')
        with self.assertRaises(ValueError):
            cr.text_from_link('https://example.com/doc')

    def test_edited_rules_are_validated(self):
        r = cr.clean({'title': 'X', 'tags': {'youtube': 'FoltynFamily', 'myspace': '@x'}, 'dos': ['a', ' '], 'donts': []})
        self.assertEqual(r['tags'], {'youtube': '@FoltynFamily'})
        self.assertEqual(r['dos'], ['a'])
        with self.assertRaises(ValueError):
            cr.clean({'tags': {'tiktok': 'not a handle!'}})


class Applying(unittest.TestCase):
    R = {'title': 'Foltyn', 'tags': {'youtube': '@FoltynFamily', 'tiktok': '@klfoltyn'}, 'tag_first_line': True, 'dos': ['Be positive'], 'donts': ['No logos']}

    def test_tag_goes_first_once(self):
        once = cr.with_tag('Great clip\n#gta6', self.R, 'youtube')
        self.assertEqual(once, '@FoltynFamily\nGreat clip\n#gta6')
        self.assertEqual(cr.with_tag(once, self.R, 'youtube'), once)
        self.assertEqual(cr.with_tag('x', None, 'youtube'), 'x')
        self.assertEqual(cr.check('Great clip', self.R, 'youtube')[:14], 'Campaign rule:')
        self.assertEqual(cr.check(once, self.R, 'youtube'), '')
        self.assertIn("DON'T: No logos", cr.prompt_rules(self.R))


class Uploads(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.clip = 'f' * 32
        (Path(self.d) / (self.clip + '.mp4')).write_bytes(b'0' * 2000)
        (Path(self.d) / (self.clip + '.json')).write_text(json.dumps({'settings': {'title': 'Big jump', 'uploader': 'Foltyn'}}), encoding='utf-8')
        (Path(self.d) / 'creators.store').write_text(json.dumps([{'id': 'f1', 'platform': 'youtube', 'ref': '@FoltynFamily', 'name': 'Foltyn',
            'url': 'https://www.youtube.com/@FoltynFamily', 'campaign': {'on': True, 'rules': Applying.R}}]), encoding='utf-8')

    def test_metadata_and_captions_start_with_the_tag(self):
        clip, ctx = autopost.clip_record(self.d, self.clip)
        with mock.patch('smart._model', return_value=None):
            self.assertTrue(autopost.write_metadata(clip, ctx)['description'].startswith('@FoltynFamily\n'))
            self.assertTrue(autopost.write_tiktok_caption(clip, ctx).startswith('@klfoltyn\n'))
        with mock.patch('smart._model', return_value='m'), mock.patch('llm.complete', return_value='{}') as ask:
            autopost.write_metadata(clip, ctx)
        self.assertIn('CAMPAIGN RULES', ask.call_args[0][1]['prompt'])

    def test_upload_without_the_tag_is_refused(self):
        with mock.patch.object(autopost, 'upload_youtube', return_value='v1') as up:
            with self.assertRaises(ValueError) as e:
                autopost.upload_now(self.d, self.clip, 'Title', 'I removed the tag', [], 'public')
            self.assertIn('@FoltynFamily', str(e.exception))
            up.assert_not_called()
            with mock.patch('discord_bot.announce_upload'):
                self.assertEqual(autopost.upload_now(self.d, self.clip, 'Title', '@FoltynFamily\nok', [], 'public'), 'v1')

    def test_title_starts_with_the_tag(self):
        clip, ctx = autopost.clip_record(self.d, self.clip)
        with mock.patch('smart._model', return_value='m'), mock.patch('llm.complete', return_value='{"title": "Unexpected GTA VI Twist 😲"}'):
            self.assertEqual(autopost.write_metadata(clip, ctx)['title'], '@FoltynFamily   Unexpected GTA VI Twist 😲')
        self.assertEqual(cr.with_title_tag('@foltynfamily Big jump', Applying.R, 'youtube'), '@FoltynFamily   Big jump')   # once
        self.assertLessEqual(len(cr.with_title_tag('x' * 120, Applying.R, 'youtube')), 100)
        self.assertEqual(cr.with_title_tag('Big jump', None, 'youtube'), 'Big jump')

    def test_an_edited_title_gets_the_tag_back_before_upload(self):
        with mock.patch.object(autopost, 'upload_youtube', return_value='v2') as up, mock.patch('discord_bot.announce_upload'):
            autopost.upload_now(self.d, self.clip, 'Big jump', '@FoltynFamily\nok', [], 'public')
        self.assertEqual(up.call_args[0][1], '@FoltynFamily   Big jump')

    def test_campaign_off_changes_nothing(self):
        rows = json.loads((Path(self.d) / 'creators.store').read_text()); rows[0]['campaign']['on'] = False
        (Path(self.d) / 'creators.store').write_text(json.dumps(rows))
        clip, ctx = autopost.clip_record(self.d, self.clip)
        with mock.patch('smart._model', return_value=None):
            self.assertFalse(autopost.write_metadata(clip, ctx)['description'].startswith('@FoltynFamily'))

    def test_live_clips_find_their_creator_by_id(self):
        # a clip made by live auto-clipping carries the creator id, not a channel link or uploader name
        live = 'e' * 32
        (Path(self.d) / (live + '.mp4')).write_bytes(b'0' * 2000)
        (Path(self.d) / (live + '.json')).write_text(json.dumps({'settings': {'title': 'Live moment', 'creator': 'f1'}}), encoding='utf-8')
        clip, ctx = autopost.clip_record(self.d, live)
        self.assertEqual((ctx['streamer'], ctx['campaign']['title']), ('Foltyn', 'Foltyn'))
        # the live path hands the creator id over as "streamer": it must become their name
        self.assertEqual(autopost.with_profile(self.d, {'streamer': 'f1'})['streamer'], 'Foltyn')


if __name__ == '__main__':
    unittest.main()
