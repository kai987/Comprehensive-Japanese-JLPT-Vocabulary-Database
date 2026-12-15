#!/usr/bin/env python3
"""Local morioki playback for the JLPT dictionary. Python 3.10+, no dependencies."""

import argparse
from functools import partial
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from threading import BoundedSemaphore
from urllib.parse import urlencode

PUBLIC = "https://kai987.github.io"
HOST = "127.0.0.1"
PORT = 18101
ENGINE_PORT = 10101
SPEAKER = "396a746d-742f-4e43-b722-1182a7fab9af"
STYLE = 497929760
MAX_AUDIO = 8 * 1024 * 1024
# The catalog includes iteration marks, half-width kana and separator symbols.
READING = re.compile(r"[ぁ-ゖゝゞゟァ-ヺー・ヽヾｦ-ﾟ〜～＝。、？！「」]{1,100}")


class MissingVoice(Exception):
    pass


def engine(method, path, payload=None, limit=1024 * 1024, *, port=ENGINE_PORT):
    # Direct loopback only, without environment proxies or redirect following.
    connection = HTTPConnection(HOST, port, timeout=20)
    try:
        body = None if payload is None else json.dumps(payload).encode()
        connection.request(method, path, body, {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Engine error")
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("Oversized engine response")
        return data
    finally:
        connection.close()


def synthesize(reading, rate, *, port=ENGINE_PORT):
    request = engine if port == ENGINE_PORT else partial(engine, port=port)
    speakers = json.loads(request("GET", "/speakers"))
    owners = [speaker for speaker in speakers for style in speaker["styles"]
              if style["id"] == STYLE]
    if len(owners) != 1 or owners[0]["speaker_uuid"] != SPEAKER or owners[0]["name"] != "morioki":
        raise MissingVoice
    if not any(s["id"] == STYLE and s["type"] == "talk" for s in owners[0]["styles"]):
        raise MissingVoice
    query = json.loads(request("POST", "/audio_query?" + urlencode({"speaker": STYLE, "text": reading})))
    query.update(speedScale=rate, intonationScale=1, volumeScale=1, outputSamplingRate=44100, outputStereo=False)
    audio = request("POST", f"/synthesis?speaker={STYLE}", query, MAX_AUDIO)
    if len(audio) <= 44 or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        raise ValueError("Expected WAV")
    return audio


def parse_request(body):
    data = json.loads(body)
    if not isinstance(data, dict) or set(data) != {"reading", "rate"}:
        raise ValueError
    reading, rate = data["reading"], data["rate"]
    if not isinstance(reading, str) or not READING.fullmatch(reading):
        raise ValueError
    if type(rate) not in (int, float) or rate not in (1, 0.65):
        raise ValueError
    return reading, rate


class Handler(BaseHTTPRequestHandler):
    pending = BoundedSemaphore(1)
    timeout = 8

    def log_message(self, *args):
        pass  # Do not log readings or request details.

    def allowed(self):
        return (self.path == "/v1/morioki" and self.headers.get("Host") == f"{HOST}:{PORT}"
                and self.headers.get("Origin") == self.server.origin)

    def reply(self, status, audio=b""):
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        if self.allowed():
            self.send_header("Access-Control-Allow-Origin", self.server.origin)
            if self.command == "OPTIONS":
                self.send_header("Access-Control-Allow-Methods", "POST")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Access-Control-Allow-Private-Network", "true")
        if audio:
            self.send_header("Content-Type", "audio/wav")
        if status != 204:
            self.send_header("Content-Length", str(len(audio)))
        self.end_headers()
        if audio:
            self.wfile.write(audio)

    def do_OPTIONS(self):
        self.reply(204 if self.allowed() else 403)

    def do_POST(self):
        if not self.allowed():
            return self.reply(403)
        if self.headers.get_content_type() != "application/json" or "Transfer-Encoding" in self.headers:
            return self.reply(415)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024:
                return self.reply(413)
            reading, rate = parse_request(self.rfile.read(size))
        except (ValueError, RecursionError):
            return self.reply(400)
        if not self.pending.acquire(timeout=3):
            return self.reply(429)
        try:
            audio = synthesize(reading, rate)
        except MissingVoice:
            return self.reply(409)
        except OSError:
            return self.reply(503)
        except (ValueError, KeyError, TypeError, HTTPException):
            return self.reply(502)
        finally:
            self.pending.release()
        self.reply(200, audio)


class LocalServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        # A stopped or replaced playback can disconnect during synthesis.
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", default=PUBLIC, help="For a local dictionary, its exact localhost origin")
    origin = parser.parse_args().origin
    if origin != PUBLIC and not re.fullmatch(r"http://(?:127\.0\.0\.1|localhost):[0-9]{1,5}", origin):
        parser.error("Use the published dictionary or a localhost origin.")
    with LocalServer((HOST, PORT), Handler) as server:
        server.origin = origin
        print(f"morioki ready for {origin} on {HOST}:{PORT}. Press Ctrl+C to stop.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
