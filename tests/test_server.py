import http.client
import json
import re
import threading
import unittest

from sayafterme import config, server
from sayafterme.sarvam import SarvamError, UnusableReply

GOOD_REPLY = json.dumps({"lines": ["one", "two", "three", "four"]})


class FakeClient:
    """Stands in for Sarvam so the server can be tested without the network."""

    def __init__(self):
        self.transcript = ("I cooked dinner", "hi-IN")
        self.replies = [GOOD_REPLY]
        self.error = None
        self.spoken = []
        self.read = []
        self.chats = []
        self.strictness = []

    def transcribe(self, audio, content_type):
        if self.error:
            raise self.error
        self.heard = (audio, content_type)
        return self.transcript

    def chat(self, messages, strict=False):
        self.chats.append(messages)
        self.strictness.append(strict)
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]

    def speak(self, text, language_code):
        if self.error:
            raise self.error
        self.spoken.append((text, language_code))
        return b"MP3DATA"


    def transliterate(self, text, source_language):
        if self.error:
            raise self.error
        self.read.append(("roman", text, source_language))
        return "namaste"

    def translate(self, text, source_language, target_language):
        if self.error:
            raise self.error
        self.read.append(("meaning", text, source_language, target_language))
        return "hello"


class ServerTestCase(unittest.TestCase):
    def setUp(self):
        self.client = FakeClient()
        self.server = server.create_server(self.client, port=0, quiet=True)
        self.port = self.server.server_address[1]
        self.host = f"127.0.0.1:{self.port}"
        thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.01},
            daemon=True,
        )
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(connection.close)
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        return response, response.read()

    def post(self, path, body, content_type, origin=None):
        headers = {"Content-Type": content_type}
        if origin != "":
            headers["Origin"] = origin or f"http://{self.host}"
        return self.request("POST", path, body, headers)

    def post_audio(
        self, path="/api/lines", body=b"AUDIO", content_type="audio/webm;codecs=opus"
    ):
        return self.post(path, body, content_type)

    def post_speak(self, payload):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        return self.post("/api/speak", body, "application/json")


class StaticTests(ServerTestCase):
    def test_serves_the_page_with_protective_headers(self):
        response, body = self.request("GET", "/")

        self.assertEqual(response.status, 200)
        self.assertIn(b"<html", body)
        self.assertEqual(response.getheader("X-Content-Type-Options"), "nosniff")
        self.assertIn(
            "script-src 'self'", response.getheader("Content-Security-Policy")
        )

    def test_serves_script_and_style(self):
        for path, kind in (("/app.js", "text/javascript"), ("/style.css", "text/css")):
            response, _ = self.request("GET", path)
            self.assertEqual(response.status, 200, path)
            self.assertIn(kind, response.getheader("Content-Type"))

    def test_serves_every_script_and_sheet_the_page_names(self):
        _, body = self.request("GET", "/")

        named = re.findall(r'(?:src|href)="(/[^"]+\.(?:js|css))"', body.decode())

        self.assertEqual(len(named), 7)
        for path in named:
            response, _ = self.request("GET", path)
            self.assertEqual(response.status, 200, path)

    def test_serves_nothing_else(self):
        for path in ("/.env", "/../.env", "/sayafterme/config.py", "/web/index.html"):
            response, _ = self.request("GET", path)
            self.assertEqual(response.status, 404, path)

    def test_refuses_another_host_name(self):
        response, _ = self.request("GET", "/", headers={"Host": "evil.example"})

        self.assertEqual(response.status, 403)

    def test_answers_only_to_its_number_address(self):
        response, _ = self.request("GET", "/", headers={"Host": f"localhost:{self.port}"})

        self.assertEqual(response.status, 403)

    def test_the_language_list_on_the_page_matches_the_server(self):
        _, body = self.request("GET", "/")

        offered = set(re.findall(r'<option value="([a-z]{2}-IN)"', body.decode()))

        self.assertEqual(offered, set(config.LANGUAGES))

    def test_the_four_lines_come_before_the_transcript_and_the_note(self):
        # With these two above the list, a phone showed none of the lines on its first screen.
        # This guards the order only; the scroll that follows in app.js is checked in a browser.
        _, body = self.request("GET", "/")

        page = body.decode()

        self.assertLess(page.index('id="lines"'), page.index('id="said"'))
        self.assertLess(page.index('id="lines"'), page.index('class="note"'))

    def test_the_practice_bar_cannot_widen_a_line_on_a_phone(self):
        # A bare 1fr column grows to fit the bar, which ran past the card on a 360px phone.
        # This guards the two rules only; the widths themselves are measured in a browser.
        _, body = self.request("GET", "/style.css")

        css = body.decode()

        self.assertIn(".line { grid-template-columns: 1.25rem minmax(0, 1fr); }", css)
        self.assertRegex(css, r"progress \{[^}]*\bmin-width: 0;")


class FontTests(ServerTestCase):
    def fonts_named_by_the_style_sheet(self):
        _, body = self.request("GET", "/style.css")
        return re.findall(r'url\("(/fonts/[^"]+)"\)', body.decode())

    def test_serves_every_font_the_style_sheet_names(self):
        named = self.fonts_named_by_the_style_sheet()

        self.assertEqual(len(named), 11)
        for path in named:
            response, body = self.request("GET", path)
            self.assertEqual(response.status, 200, path)
            self.assertEqual(response.getheader("Content-Type"), "font/woff2", path)
            self.assertEqual(body[:4], b"wOF2", path)

    def test_fonts_are_kept_by_the_browser_and_nothing_else_is(self):
        # The whole header: a second Cache-Control line would leave "no-store" in force.
        font = self.fonts_named_by_the_style_sheet()[0]
        kept, _ = self.request("GET", font)

        self.assertEqual(
            kept.getheader("Cache-Control"), "public, max-age=31536000, immutable"
        )
        for path in ("/", "/app.js", "/check.js", "/style.css"):
            response, _ = self.request("GET", path)
            self.assertEqual(response.getheader("Cache-Control"), "no-store", path)

    def test_the_page_may_load_fonts_from_this_app_only(self):
        response, _ = self.request("GET", "/")

        self.assertIn("font-src 'self';", response.getheader("Content-Security-Policy"))

    def test_the_font_licence_travels_with_the_fonts(self):
        response, body = self.request("GET", "/fonts/OFL.txt")

        self.assertEqual(response.status, 200)
        self.assertIn(b"SIL OPEN FONT LICENSE", body)


class LinesTests(ServerTestCase):
    def test_returns_four_lines_in_the_language_spoken(self):
        response, body = self.post_audio()

        self.assertEqual(response.status, 200)
        self.assertEqual(
            json.loads(body),
            {
                "transcript": "I cooked dinner",
                "spoken_language": "hi-IN",
                "language": "hi-IN",
                "lines": ["one", "two", "three", "four"],
            },
        )
        self.assertEqual(self.client.heard, (b"AUDIO", "audio/webm"))

    def test_the_person_can_ask_for_another_language(self):
        response, body = self.post_audio("/api/lines?language=ta-IN")

        self.assertEqual(json.loads(body)["language"], "ta-IN")
        self.assertIn("Tamil", self.client.chats[0][0]["content"])

    def test_a_language_it_cannot_speak_falls_back(self):
        self.client.transcript = ("salaam", "ur-IN")

        _, body = self.post_audio()

        self.assertEqual(json.loads(body)["language"], config.FALLBACK_LANGUAGE)

    def test_silence_is_reported(self):
        self.client.transcript = ("", None)

        response, body = self.post_audio()

        self.assertEqual(response.status, 422)
        self.assertIn("did not catch", json.loads(body)["error"])
        self.assertEqual(self.client.chats, [])

    def test_a_bad_reply_is_retried_once(self):
        self.client.replies = ["nonsense", GOOD_REPLY]

        response, _ = self.post_audio()

        self.assertEqual(response.status, 200)
        self.assertEqual(len(self.client.chats), 2)

    def test_only_the_retry_forces_the_shape(self):
        # Seen live: Malayalam often came back as {} until the shape was fixed.
        self.client.replies = ["{}", GOOD_REPLY]

        response, _ = self.post_audio()

        self.assertEqual(response.status, 200)
        self.assertEqual(self.client.strictness, [False, True])

    def test_two_bad_replies_give_up(self):
        self.client.replies = ["nonsense"]

        response, body = self.post_audio()

        self.assertEqual(response.status, 502)
        self.assertEqual(len(self.client.chats), 2)
        self.assertNotIn("nonsense", body.decode())

    def test_a_cut_off_reply_is_retried_too(self):
        real_chat = self.client.chat
        failures = [UnusableReply("try again")]

        def chat(messages, strict=False):
            if failures:
                raise failures.pop()
            return real_chat(messages, strict)

        self.client.chat = chat

        response, _ = self.post_audio()

        self.assertEqual(response.status, 200)

    def test_the_log_says_why_a_reply_was_unusable(self):
        def chat(messages, strict=False):
            raise UnusableReply("try again", "chat stopped early: length")

        self.client.chat = chat

        with self.assertLogs("sayafterme", "INFO") as logged:
            self.post_audio()

        self.assertIn("chat stopped early: length", "\n".join(logged.output))

    def test_refuses_pages_from_elsewhere(self):
        for origin in ("", "http://evil.example", "null"):
            response, _ = self.post("/api/lines", b"AUDIO", "audio/webm", origin=origin)
            self.assertEqual(response.status, 403, repr(origin))
        self.assertEqual(self.client.chats, [])

    def test_refuses_what_is_not_audio(self):
        response, _ = self.post_audio(content_type="text/plain")

        self.assertEqual(response.status, 415)

    def test_refuses_an_empty_recording(self):
        response, _ = self.post_audio(body=b"")

        self.assertEqual(response.status, 400)

    def test_refuses_an_unknown_language(self):
        response, _ = self.post_audio("/api/lines?language=fr-FR")

        self.assertEqual(response.status, 400)

    def test_refuses_a_huge_recording_before_reading_it(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(connection.close)
        connection.putrequest("POST", "/api/lines")
        connection.putheader("Origin", f"http://{self.host}")
        connection.putheader("Content-Type", "audio/webm")
        connection.putheader("Content-Length", str(config.MAX_AUDIO_BYTES + 1))
        connection.endheaders()

        self.assertEqual(connection.getresponse().status, 413)


class SpeakTests(ServerTestCase):
    def test_returns_audio(self):
        response, body = self.post_speak({"text": "नमस्ते", "language": "hi-IN"})

        self.assertEqual(response.status, 200)
        self.assertEqual(response.getheader("Content-Type"), "audio/mpeg")
        self.assertEqual(body, b"MP3DATA")
        self.assertEqual(self.client.spoken, [("नमस्ते", "hi-IN")])

    def test_refuses_bad_requests(self):
        bad = [
            b"not json",
            b"[1, 2]",
            {"text": "", "language": "hi-IN"},
            {"text": 5, "language": "hi-IN"},
            {"text": "x" * (config.MAX_SPEAK_CHARS + 1), "language": "hi-IN"},
            {"text": "hello", "language": "fr-FR"},
            {"text": "hello", "language": ["hi-IN"]},
        ]
        for payload in bad:
            response, _ = self.post_speak(payload)
            self.assertEqual(response.status, 400, repr(payload)[:40])
        self.assertEqual(self.client.spoken, [])

    def test_needs_a_json_content_type(self):
        response, _ = self.post("/api/speak", b"{}", "text/plain")

        self.assertEqual(response.status, 415)


class FailureTests(ServerTestCase):
    def test_a_sarvam_failure_shows_the_safe_message_and_logs_the_detail(self):
        self.client.error = SarvamError(
            "Credits have run out.", detail="HTTP 402 secret-ish"
        )

        with self.assertLogs("sayafterme", "ERROR") as logged:
            response, body = self.post_audio()

        self.assertEqual(response.status, 502)
        self.assertEqual(json.loads(body), {"error": "Credits have run out."})
        self.assertIn("HTTP 402", "\n".join(logged.output))

    def test_a_crash_shows_nothing_about_the_inside(self):
        self.client.error = RuntimeError("/Users/someone/private")

        with self.assertLogs("sayafterme", "ERROR"):
            response, body = self.post_speak({"text": "hi", "language": "en-IN"})

        self.assertEqual(response.status, 500)
        self.assertNotIn("private", body.decode())

    def test_unknown_post_path_is_not_found(self):
        response, _ = self.post("/api/nothing", b"x", "audio/webm")

        self.assertEqual(response.status, 404)


class ReadingAidTests(ServerTestCase):
    def post_reading(self, payload, content_type="application/json", origin=None):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        return self.post("/api/reading", body, content_type, origin)

    def test_writes_a_line_in_english_letters(self):
        response, body = self.post_reading(
            {"text": "नमस्ते", "language": "hi-IN", "aid": "roman"}
        )

        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(body), {"text": "namaste"})
        self.assertEqual(self.client.read, [("roman", "नमस्ते", "hi-IN")])

    def test_gives_the_meaning_in_another_language(self):
        response, body = self.post_reading(
            {"text": "வணக்கம்", "language": "ta-IN", "aid": "meaning", "target": "hi-IN"}
        )

        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(body), {"text": "hello"})
        self.assertEqual(self.client.read, [("meaning", "வணக்கம்", "ta-IN", "hi-IN")])

    def test_refuses_what_it_cannot_do(self):
        line = {"text": "नमस्ते", "language": "hi-IN"}
        for payload in (
            {**line, "language": "en-IN", "aid": "roman"},
            {**line, "aid": "meaning"},
            {**line, "aid": "meaning", "target": "hi-IN"},
            {**line, "aid": "meaning", "target": "fr-FR"},
            {**line, "aid": "shout"},
            {**line, "aid": ["roman"]},
            {**line, "text": "  ", "aid": "roman"},
            {**line, "text": "x" * (config.MAX_LINE_CHARS + 1), "aid": "roman"},
            {"language": "hi-IN", "aid": "roman"},
            ["not", "an", "object"],
            b"not json",
        ):
            response, _ = self.post_reading(payload)

            self.assertEqual(response.status, 400, payload)
        self.assertEqual(self.client.read, [])

    def test_takes_json_from_its_own_page_only(self):
        payload = {"text": "नमस्ते", "language": "hi-IN", "aid": "roman"}

        self.assertEqual(self.post_reading(payload, "text/plain")[0].status, 415)
        foreign, _ = self.post_reading(payload, origin="https://evil.example")
        self.assertEqual(foreign.status, 403)
        self.assertEqual(self.client.read, [])


class ExampleTests(ServerTestCase):
    """Four ready-made lines, for someone who cannot or will not talk yet."""

    def example(self, payload, **headers):
        body = json.dumps(payload).encode()
        return self.post("/api/example", body, "application/json", **headers)

    def test_gives_four_lines_without_asking_sarvam_for_anything(self):
        for language in ("hi-IN", "en-IN"):
            response, body = self.example({"language": language})

            data = json.loads(body)
            self.assertEqual(response.status, 200, language)
            self.assertEqual(data["language"], language)
            self.assertEqual(len(data["lines"]), 4)
            self.assertTrue(data["example"])
            self.assertNotEqual(data["spoken_language"], language)  # so meanings can be asked
        self.assertEqual((self.client.chats, self.client.spoken, self.client.read), ([], [], []))

    def test_every_line_is_short_enough_to_be_read_aloud(self):
        for language in ("hi-IN", "en-IN"):
            for line in json.loads(self.example({"language": language})[1])["lines"]:
                self.assertLessEqual(len(line), config.MAX_LINE_CHARS)

    def test_refuses_a_language_it_has_no_example_in(self):
        for payload in ({"language": "ta-IN"}, {"language": ["hi-IN"]}, {}, []):
            response, _ = self.example(payload)

            self.assertEqual(response.status, 400, payload)

    def test_takes_json_from_its_own_page_only(self):
        body = json.dumps({"language": "hi-IN"}).encode()

        self.assertEqual(self.post("/api/example", body, "text/plain")[0].status, 415)
        self.assertEqual(
            self.post("/api/example", body, "application/json", "https://evil.example")[0].status,
            403,
        )


if __name__ == "__main__":
    unittest.main()
