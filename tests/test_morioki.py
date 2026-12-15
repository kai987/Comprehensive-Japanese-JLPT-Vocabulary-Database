"""Exercise the downloadable local helper with synthetic engine replies."""

from http.client import HTTPConnection
import json
from pathlib import Path
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from web.public import morioki as voice

WAV = b"RIFF" + bytes(4) + b"WAVE" + bytes(80)
IDENTITY = dict(name="morioki", speaker_uuid="396a746d-742f-4e43-b722-1182a7fab9af",
                styles=[dict(id=497929760, type="talk")])


class MoriokiTests(unittest.TestCase):
    def test_exact_identity_and_rates(self):
        for rate in (1, 0.65):
            with patch.object(voice, "engine", side_effect=[json.dumps([IDENTITY]), b'{"speedScale":1}', WAV]) as engine:
                self.assertEqual(voice.synthesize("あるく", rate), WAV)
                speakers, query, synth = engine.call_args_list
                self.assertEqual(speakers.args, ("GET", "/speakers"))
                self.assertEqual(query.args[0], "POST")
                path = urlsplit(query.args[1])
                self.assertEqual(path.path, "/audio_query")
                self.assertEqual(parse_qs(path.query), {"text": ["あるく"], "speaker": ["497929760"]})
                self.assertEqual(synth.args[:3], ("POST", "/synthesis?speaker=497929760", {"speedScale": rate, "intonationScale": 1, "volumeScale": 1, "outputSamplingRate": 44100, "outputStereo": False}))

    def test_render_workers_keep_all_requests_on_the_selected_loopback_engine(self):
        for port in (18102, 18103):
            with patch.object(voice, "engine", side_effect=[json.dumps([IDENTITY]), '{}', WAV]) as engine:
                self.assertEqual(voice.synthesize("あるく", 1, port=port), WAV)
                self.assertEqual([c.kwargs["port"] for c in engine.call_args_list], [port] * 3)

    def test_never_substitute_another_voice(self):
        for speakers in ([], [dict(IDENTITY, name="other")], [dict(IDENTITY, speaker_uuid="wrong")],
                         [dict(IDENTITY, styles=[])], [IDENTITY, IDENTITY]):
            with patch.object(voice, "engine", return_value=json.dumps(speakers)) as engine:
                with self.assertRaises(voice.MissingVoice):
                    voice.synthesize("あるく", 1)
                engine.assert_called_once_with("GET", "/speakers")

    def test_catalog_characters_and_exercises(self):
        source = Path(__file__).resolve().parents[1] / "web/src"
        prompts = json.loads((source / "dictation.json").read_text(encoding="utf-8"))
        self.assertEqual(len(prompts), 25)
        for text in ["コーヒー", "カレー・ライス", "いすゞ"] + [p["kana"] for p in prompts]:
            self.assertEqual(voice.parse_request(json.dumps({"reading": text, "rate": 1})), (text, 1))
        for data in [None, {}, {"reading": "かな", "rate": True}, {"reading": "かな", "rate": 0},
                     {"reading": "かな", "rate": 1, "speaker": 5}, {"reading": "あ"*101, "rate": 1},
                     {"reading": "private text", "rate": 1}]:
            with self.assertRaises(ValueError):
                voice.parse_request(json.dumps(data))

    def test_loopback_contract(self):
        with voice.LocalServer((voice.HOST, 0), voice.Handler) as server:
            server.origin = voice.PUBLIC
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()

            def call(origin=voice.PUBLIC, host="127.0.0.1:18101", path="/v1/morioki", method="POST",
                     body=b'{"reading":"\\u3042","rate":1}', mime="application/json"):
                conn = HTTPConnection(*server.server_address, timeout=3)
                try:
                    conn.request(method, path, body, {"Content-Type": mime, "Origin": origin, "Host": host})
                    result = conn.getresponse()
                    return result.status, result.getheader("Access-Control-Allow-Origin"), result.read()
                finally:
                    conn.close()

            try:
                with patch.object(voice, "synthesize", return_value=WAV) as synth:
                    self.assertEqual(call(method="OPTIONS"), (204, voice.PUBLIC, b""))
                    for args in (dict(host="localhost"), dict(origin="null"), dict(origin="https://example.com"),
                                 dict(path="/speakers"), dict(path="/v1/morioki?q=x")):
                        self.assertEqual(call(**args), (403, None, b""))
                    self.assertEqual(call(body=b"bad")[0], 400)
                    self.assertEqual(call(body=bytes(1025))[0], 413)
                    self.assertEqual(call(mime="text/plain")[0], 415)
                    synth.assert_not_called()
                    self.assertEqual(call(), (200, voice.PUBLIC, WAV))
                    synth.assert_called_once_with("あ", 1)
                    for problem, code in [(voice.MissingVoice, 409), (ConnectionError, 503), (ValueError, 502)]:
                        synth.side_effect = problem
                        self.assertEqual(call(), (code, voice.PUBLIC, b""))
            finally:
                server.shutdown()
                thread.join()
