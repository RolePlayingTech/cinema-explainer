import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from tools import cinema


class CinemaTests(unittest.TestCase):
    def fixture(self):
        return json.loads((cinema.ROOT / 'examples/episode.json').read_text())

    def test_fixture(self):
        self.assertEqual(cinema.validate(self.fixture()), [])

    def test_unknown_rights(self):
        d = self.fixture(); d['assets'][0]['rights'] = 'unknown'
        self.assertTrue(cinema.validate(d))

    def test_bad_shot(self):
        d = self.fixture(); d['shots'][0].update(asset_id='missing', duration_s=float('nan'))
        self.assertGreaterEqual(len(cinema.validate(d)), 2)

    def test_malformed_manifest(self):
        self.assertTrue(cinema.validate([]))
        d = self.fixture(); d['assets'] = [None]
        self.assertTrue(cinema.validate(d))

    def test_invalid_claim_reference(self):
        d = self.fixture(); d['claims'] = [{'id':'c', 'text':'claim', 'status':'verified', 'source_ids':['missing']}]
        self.assertTrue(cinema.validate(d))

    def test_tts_dry_run_never_calls_api(self):
        with patch.object(cinema, 'request') as api:
            self.assertTrue(cinema.tts('Hello', 'demo.mp3')['dry_run']); api.assert_not_called()

    def test_tts_live_mock(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {'ELEVENLABS_API_KEY':'fake', 'ELEVENLABS_VOICE_ID':'voice'}), patch.object(cinema, 'request', return_value=b'test-audio') as api:
            out = Path(tmp) / 'sample.mp3'
            cinema.tts('Hello', out, True)
            self.assertEqual(out.read_bytes(), b'test-audio')
            self.assertIn('/v1/text-to-speech/voice?', api.call_args.args[0])
            self.assertTrue(api.call_args.kwargs['binary'])
            with self.assertRaises(ValueError): cinema.tts('Hello', out, True)
            api.assert_called_once()

    def test_tts_length_limit(self):
        with self.assertRaises(ValueError): cinema.tts('x'*2501, 'demo.mp3')

    def test_tmdb_mock(self):
        with patch.dict(os.environ, {'TMDB_READ_TOKEN':'fake'}), patch.object(cinema, 'request', return_value={'results':[]}) as api:
            self.assertEqual(cinema.tmdb('movie/upcoming', {'region':'PL'}), {'results':[]})
            self.assertIn('region=PL', api.call_args.args[0])

    def test_youtube_mock(self):
        with patch.dict(os.environ, {'YOUTUBE_API_KEY':'fake'}), patch.object(cinema, 'request', return_value={'items':[]}) as api:
            self.assertEqual(cinema.youtube('official trailer'), {'items':[]})
            self.assertIn('q=official+trailer', api.call_args.args[0])

    def test_env_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {'DEMO_KEY':'existing'}):
            p = Path(tmp) / '.env'; p.write_text('DEMO_KEY=other\nDEMO_NEW="local"\n')
            cinema.load_env(p)
            self.assertEqual(os.environ['DEMO_KEY'], 'existing')
            self.assertEqual(os.environ['DEMO_NEW'], 'local')


if __name__ == '__main__':
    unittest.main()
