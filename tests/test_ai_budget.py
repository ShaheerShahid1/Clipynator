"""When a model's daily AI budget runs out, the next model takes over; a very long stream is read only in its liveliest parts."""
import io, sys, unittest, urllib.error
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import llm, wholepass

CFG = {'base_url': 'https://api.groq.com/openai/v1', 'model': 'openai/gpt-oss-120b', 'api_key': 'k'}


def err(code, retry, body):
    return urllib.error.HTTPError('u', code, 'x', {'Retry-After': str(retry)}, io.BytesIO(body.encode()))


class Fallback(unittest.TestCase):
    def setUp(self):
        llm._spent.clear()

    def test_daily_limit_moves_to_the_next_model_and_remembers(self):
        calls = []

        def chat(cfg, *a, **k):
            calls.append(cfg['model'])
            if cfg['model'] == 'openai/gpt-oss-120b':
                raise err(429, 1305, 'Rate limit reached ... on tokens per day (TPD): Limit 200000')
            return '{"title":"ok"}'
        with mock.patch.object(llm, 'config', return_value=CFG), mock.patch.object(llm, '_chat', side_effect=chat):
            self.assertEqual(llm.cloud_complete('p'), '{"title":"ok"}')
            self.assertEqual(calls, ['openai/gpt-oss-120b', 'openai/gpt-oss-20b'])
            calls.clear()
            llm.cloud_complete('p')
            self.assertEqual(calls, ['openai/gpt-oss-20b'])            # the spent model is not asked again today

    def test_per_minute_limit_waits_on_the_same_model(self):
        calls = []

        def chat(cfg, *a, **k):
            calls.append(cfg['model'])
            if len(calls) == 1:
                raise err(429, 2, 'tokens per minute (TPM)')
            return 'x'
        with mock.patch.object(llm, 'config', return_value=CFG), mock.patch.object(llm, '_chat', side_effect=chat), \
                mock.patch.object(llm.time, 'sleep'):
            self.assertEqual(llm.cloud_complete('p'), 'x')
        self.assertEqual(calls, ['openai/gpt-oss-120b', 'openai/gpt-oss-120b'])

    def test_a_real_error_is_not_hidden_behind_other_models(self):
        with mock.patch.object(llm, 'config', return_value=CFG), \
                mock.patch.object(llm, '_chat', side_effect=err(401, 0, 'invalid api key')) as chat:
            with self.assertRaises(RuntimeError) as e:
                llm.cloud_complete('p')
        self.assertIn('401', str(e.exception))
        self.assertTrue(all(c.args[0]['model'] == 'openai/gpt-oss-120b' for c in chat.call_args_list))

    def test_other_providers_have_no_fallbacks(self):
        self.assertEqual(llm.models_to_try(dict(CFG, base_url='https://api.openai.com/v1', model='gpt-4o-mini')), ['gpt-4o-mini'])


class LongStream(unittest.TestCase):
    def test_a_24_hour_stream_reads_only_the_liveliest_windows(self):
        words = [{'start': i * 2.0, 'end': i * 2.0 + 1, 'text': 'word.'} for i in range(43000)]       # ~24 h of talk
        loud = [0.0] * 90000
        for s in range(40000, 40300):
            loud[s] = 1.0                                                                       # one lively part around 11 h
        seen = []

        def complete(model, payload):
            seen.append(payload['prompt'])
            return '{"clips": []}'
        with mock.patch.object(wholepass.llm, 'complete', side_effect=complete):
            wholepass.proposals('cloud:m', words, 86000, 20, 60, 4, loud=loud)
        self.assertEqual(len(seen), wholepass.MAX_WINDOWS)
        self.assertTrue(any('(LOUD)' in p for p in seen))                                       # the lively part is among them


if __name__ == '__main__':
    unittest.main()
