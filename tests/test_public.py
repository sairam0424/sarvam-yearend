"""The public copy: its own address, signed lines, limits and quiet logs."""

import contextlib
import http.client
import io
import json
import os
import pathlib
import socket
import subprocess
import sys
import threading
import unittest
from unittest import mock

import app
from sayafterme import config, guard, server
from sayafterme.sarvam import SarvamError, UnusableReply

from .test_guard import CREDIT, FakeCounter
from .test_server import FakeClient

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOST = "demo.onrender.com"
ORIGIN = f"https://{HOST}"


class PublicTestCase(unittest.TestCase):
    daily = 100
    bind = "127.0.0.1"  # keep test servers off the network

    def setUp(self):
        self.client = FakeClient()
        self.counter = FakeCounter()
        self.limits = guard.Guard(self.counter, self.daily * CREDIT, 400 * CREDIT)
        site = guard.PublicSite(HOST, ORIGIN, self.limits)
        with mock.patch.object(config, "PUBLIC_BIND", self.bind):
            self.server = server.create_server(self.client, port=0, site=site)
        self.server.quiet = True
        self.port = self.server.server_address[1]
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
        connection.request(
            method, path, body=body, headers={"Host": HOST, **(headers or {})}
        )
        response = connection.getresponse()
        return response, response.read()

    def post(self, path, body, content_type, **headers):
        sent = {"Content-Type": content_type, "Origin": ORIGIN, **headers}
        return self.request("POST", path, body, sent)

    def record(self, **headers):
        return self.post("/api/lines", b"AUDIO", "audio/webm", **headers)

    def speak(self, payload, **headers):
        body = json.dumps(payload).encode()
        return self.post("/api/speak", body, "application/json", **headers)

    def signed_line(self):
        data = json.loads(self.record()[1])
        return {
            "text": data["lines"][0],
            "language": data["language"],
            "token": data["tokens"][0],
        }


class BindTests(PublicTestCase):
    bind = config.PUBLIC_BIND

    def test_listens_for_the_hosts_proxy(self):
        self.assertEqual(self.server.server_address[0], "0.0.0.0")


class AddressTests(PublicTestCase):
    def test_serves_the_page_at_its_public_name_only(self):
        self.assertEqual(self.request("GET", "/")[0].status, 200)
        for name in ("evil.example", f"127.0.0.1:{self.port}"):
            response, body = self.request("GET", "/", headers={"Host": name})
            self.assertEqual(response.status, 403, name)
            self.assertNotIn(b"127.0.0.1", body)

    def test_tells_browsers_to_keep_using_https(self):
        response, _ = self.request("GET", "/")

        self.assertEqual(
            response.getheader("Strict-Transport-Security"), "max-age=31536000"
        )

    def test_takes_posts_only_from_its_own_https_page(self):
        for origin in (f"http://{HOST}", "https://evil.example", "null"):
            response, _ = self.record(Origin=origin)
            self.assertEqual(response.status, 403, origin)

        self.assertEqual(self.record()[0].status, 200)

    def test_a_local_server_still_listens_to_this_computer_only(self):
        local = server.create_server(FakeClient(), port=0, quiet=True)
        self.addCleanup(local.server_close)

        self.assertEqual(local.server_address[0], "127.0.0.1")


class PageTests(PublicTestCase):
    def test_the_footer_names_the_voice_model_in_use(self):
        _, body = self.request("GET", "/")

        self.assertIn(b"Bulbul v4 Flash", body)

    def test_the_page_names_what_writes_english_letters(self):
        _, body = self.request("GET", "/")

        self.assertIn("“English letters” comes from Sarvam 105B".encode(), body)
        self.assertNotIn(b"Transliterate", body)


class ReadingAidTests(PublicTestCase):
    def reading(self, payload):
        body = json.dumps(payload).encode()
        return self.post("/api/reading", body, "application/json")

    def test_works_only_on_lines_it_wrote(self):
        line = {**self.signed_line(), "aid": "roman"}

        for payload in (
            {**line, "token": "0" * 64},
            {**line, "text": "read my advert"},
            {key: value for key, value in line.items() if key != "token"},
        ):
            self.assertEqual(self.reading(payload)[0].status, 403, payload)
        self.assertEqual(self.client.read, [])
        self.assertEqual(self.reading(line)[0].status, 200)

    def test_charges_by_the_character(self):
        line = {**self.signed_line(), "aid": "roman"}
        before = self.counter.values[guard.TOTAL_KEY]

        self.reading(line)

        spent = self.counter.values[guard.TOTAL_KEY] - before
        self.assertEqual(spent, len(line["text"]) * guard.READING_COST_PER_CHAR)

class SignedLineTests(PublicTestCase):
    def test_reads_aloud_a_line_it_wrote(self):
        response, body = self.speak(self.signed_line())

        self.assertEqual(response.status, 200)
        self.assertEqual(body, b"MP3DATA")

    def test_reads_nothing_it_did_not_write(self):
        line = self.signed_line()
        for payload in (
            {"text": line["text"], "language": line["language"]},
            {**line, "text": "read my advert"},
            {**line, "language": "ta-IN"},
            {**line, "token": "0" * 64},
        ):
            response, _ = self.speak(payload)
            self.assertEqual(response.status, 403, payload)

        self.assertEqual(self.client.spoken, [])


class SpendingTests(PublicTestCase):
    def test_a_recording_and_a_voice_line_are_counted(self):
        line = self.signed_line()
        self.assertEqual(self.counter.values["sayafterme:total"], guard.RECORDING_COST)

        self.speak(line)

        self.assertEqual(
            self.counter.values["sayafterme:total"],
            guard.RECORDING_COST + len(line["text"]) * guard.SPEECH_COST_PER_CHAR,
        )

    def test_bad_requests_are_not_counted(self):
        self.post("/api/lines", b"", "audio/webm")
        self.post("/api/lines", b"AUDIO", "text/plain")
        self.speak({"text": "not signed", "language": "en-IN"})

        self.assertEqual(self.counter.values, {})

    def test_no_counter_means_sarvam_is_not_called(self):
        self.counter.broken = True

        with self.assertLogs("sayafterme", "ERROR"):
            response, body = self.record()

        self.assertEqual(response.status, 503)
        self.assertIn("paused", json.loads(body)["error"])
        self.assertEqual(self.client.chats, [])
        self.assertFalse(hasattr(self.client, "heard"))

    def test_each_visitor_is_told_apart_by_the_proxy_header(self):
        first = {"CF-Connecting-IP": "203.0.113.1"}
        for _ in range(3):
            self.assertEqual(self.record(**first)[0].status, 200)

        self.assertEqual(self.record(**first)[0].status, 429)
        other = {"CF-Connecting-IP": "203.0.113.2"}
        self.assertEqual(self.record(**other)[0].status, 200)


class UsedUpTests(PublicTestCase):
    daily = 0

    def test_says_today_is_used_up_without_calling_sarvam(self):
        response, body = self.record()

        self.assertEqual(response.status, 429)
        self.assertIn("Today's free limit is used up", json.loads(body)["error"])
        self.assertFalse(hasattr(self.client, "heard"))

    def test_says_that_waiting_a_minute_will_not_help(self):
        self.assertIs(json.loads(self.record()[1])["final"], True)


class RetryHintTests(PublicTestCase):
    def test_a_busy_minute_is_worth_waiting_out(self):
        for _ in range(3):
            self.record()

        response, body = self.record()

        self.assertEqual(response.status, 429)
        self.assertNotIn("final", json.loads(body))


class QuietLogTests(PublicTestCase):
    SECRET_WORDS = "my-private-sentence"

    def setUp(self):
        super().setUp()
        self.server.quiet = False

    def test_logs_the_call_but_neither_address_nor_words(self):
        self.client.transcript = (self.SECRET_WORDS, "en-IN")

        with self.assertLogs("sayafterme", "INFO") as logged:
            self.post(
                f"/api/lines?language=ta-IN",
                b"AUDIO",
                "audio/webm",
                **{"CF-Connecting-IP": "203.0.113.55"},
            )

        everything = "\n".join(logged.output)
        self.assertIn("POST /api/lines 200", everything)
        self.assertIn(f"reserved={guard.RECORDING_COST}", everything)
        self.assertIn("visitor=", everything)
        for private in (self.SECRET_WORDS, "203.0.113.55", "language=", "one"):
            self.assertNotIn(private, everything)

    def test_the_log_says_where_the_visitor_address_came_from(self):
        # On a hosted copy, "connection" means everyone behind the proxy shares a limit.
        for sent, source in (
            ({"CF-Connecting-IP": "203.0.113.55"}, "header"),
            ({}, "connection"),
            ({"CF-Connecting-IP": "not an address"}, "connection"),
        ):
            with self.assertLogs("sayafterme", "INFO") as logged:
                self.record(**sent)

            self.assertIn(f" from={source} reserved=", "\n".join(logged.output), sent)

    def test_a_sarvam_failure_is_logged_without_its_reply_text(self):
        self.client.error = SarvamError(
            "Credits have run out.", detail=f"HTTP 402: {self.SECRET_WORDS}"
        )

        with self.assertLogs("sayafterme", "INFO") as logged:
            self.record()

        everything = "\n".join(logged.output)
        self.assertIn("Credits have run out.", everything)
        self.assertNotIn(self.SECRET_WORDS, everything)

    def test_a_sarvam_failure_is_logged_with_the_call_and_its_status(self):
        error = SarvamError(
            "Sarvam could not finish that. Try again.",
            detail=f"HTTP 400 from somewhere: {self.SECRET_WORDS}",
        )
        error.where = "HTTP 400 from https://api.sarvam.ai/speech-to-text"
        self.client.error = error

        with self.assertLogs("sayafterme", "INFO") as logged:
            self.record()

        everything = "\n".join(logged.output)
        self.assertIn(error.where, everything)
        self.assertNotIn(self.SECRET_WORDS, everything)

    def test_an_unusable_reply_is_logged_without_what_it_said(self):
        def chat(messages, strict=False):
            raise UnusableReply("try again", self.SECRET_WORDS)

        self.client.chat = chat

        with self.assertLogs("sayafterme", "INFO") as logged:
            self.record()

        everything = "\n".join(logged.output)
        self.assertIn("unusable reply on attempt 2", everything)
        self.assertNotIn(self.SECRET_WORDS, everything)

    def test_a_crash_is_logged_without_its_message(self):
        self.client.error = RuntimeError(self.SECRET_WORDS)

        with self.assertLogs("sayafterme", "INFO") as logged:
            response, _ = self.record()

        everything = "\n".join(logged.output)
        self.assertEqual(response.status, 500)
        self.assertIn("RuntimeError", everything)
        self.assertNotIn(self.SECRET_WORDS, everything)


class OddRequestTests(PublicTestCase):
    def setUp(self):
        super().setUp()
        self.server.quiet = False

    def raw(self, request_line: str) -> bytes:
        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as line:
            line.sendall(f"{request_line}\r\nHost: {HOST}\r\n\r\n".encode("latin-1"))
            reply = b""
            while chunk := line.recv(4096):
                reply += chunk
        return reply

    def logged_for(self, request_line: str):
        """Return (the reply, the app's log, anything written straight to stderr)."""
        with contextlib.redirect_stderr(io.StringIO()) as stray:
            with self.assertLogs("sayafterme", "INFO") as logged:
                reply = self.raw(request_line)
        return reply, "\n".join(logged.output), stray.getvalue()

    def test_an_odd_method_cannot_write_into_the_log(self):
        _, log, stray = self.logged_for("\x1b[2Jspoof / HTTP/1.1")

        self.assertIn("(other)", log)
        self.assertNotIn("\x1b", log)
        self.assertNotIn("spoof", log)
        self.assertEqual(stray, "")

    def test_a_broken_address_still_gets_an_answer_and_no_stray_traceback(self):
        reply, log, stray = self.logged_for("GET http://[ HTTP/1.1")

        self.assertIn(b" 500 ", reply.split(b"\r\n")[0])
        self.assertIn("(other)", log)
        self.assertEqual(stray, "")

    def test_an_unknown_path_is_not_written_down(self):
        _, log, stray = self.logged_for("GET /my-private-words HTTP/1.1")

        self.assertIn("GET (other) 404", log)
        self.assertNotIn("private", log)
        self.assertEqual(stray, "")

    def test_head_gets_the_headers_without_the_page(self):
        reply, log, _ = self.logged_for("HEAD / HTTP/1.1")

        self.assertIn(b" 200 ", reply.split(b"\r\n")[0])
        self.assertTrue(reply.endswith(b"\r\n\r\n"))
        self.assertIn("HEAD / 200", log)


class ProxyTests(PublicTestCase):
    def test_a_sarvam_failure_uses_a_status_the_proxy_passes_on(self):
        self.client.error = SarvamError("Credits have run out.")

        with self.assertLogs("sayafterme", "ERROR"):
            response, body = self.record()

        self.assertEqual(response.status, 503)
        self.assertEqual(json.loads(body), {"error": "Credits have run out."})

    def test_an_upload_over_two_megabytes_is_refused(self):
        line = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(line.close)
        line.putrequest("POST", "/api/lines", skip_host=True)
        for name, value in (
            ("Host", HOST),
            ("Origin", ORIGIN),
            ("Content-Type", "audio/webm"),
            ("Content-Length", str(2 * 1024 * 1024 + 1)),
        ):
            line.putheader(name, value)
        line.endheaders()

        self.assertEqual(line.getresponse().status, 413)

    def test_the_page_links_to_the_project(self):
        _, body = self.request("GET", "/")

        self.assertIn(b'href="https://github.com/sairam0424/sarvam-yearend"', body)


class StartTests(unittest.TestCase):
    def test_a_public_start_serves_the_public_copy_on_the_hosts_port(self):
        made = {}

        class Stopped:
            def serve_forever(self):
                raise KeyboardInterrupt

            def server_close(self):
                pass

        def create(client, port, site=None):
            made.update(port=port, host=site.host)
            return Stopped()

        settings = {
            "SARVAM_API_KEY": "fake-key-value",
            "RENDER_EXTERNAL_HOSTNAME": HOST,
            "UPSTASH_REDIS_REST_URL": "https://db.example.upstash.io",
            "UPSTASH_REDIS_REST_TOKEN": "tok",
            "PORT": "4321",
        }
        with mock.patch.dict(os.environ, settings):
            with mock.patch.object(app.server, "create_server", create):
                with mock.patch.object(app.logging, "basicConfig"):
                    with mock.patch.object(sys, "argv", ["app.py"]):
                        with contextlib.redirect_stdout(io.StringIO()) as printed:
                            self.assertEqual(app.main(), 0)

        self.assertEqual(made, {"port": 4321, "host": HOST})
        self.assertIn(f"https://{HOST}", printed.getvalue())

    def test_the_port(self):
        self.assertEqual(app.choose_port([], {"PORT": "9999"}, public=False), 8000)
        self.assertEqual(app.choose_port([], {"PORT": "9999"}, public=True), 9999)
        self.assertEqual(app.choose_port([], {}, public=True), config.PUBLIC_PORT)
        self.assertEqual(app.choose_port(["8123"], {"PORT": "9"}, public=True), 8123)

    def test_a_public_start_without_a_counter_stops_and_says_why(self):
        env = {
            **os.environ,
            "SARVAM_API_KEY": "fake-key-value",
            "RENDER_EXTERNAL_HOSTNAME": HOST,
            "UPSTASH_REDIS_REST_URL": "",
            "UPSTASH_REDIS_REST_TOKEN": "",
        }
        done = subprocess.run(
            [sys.executable, "-B", str(ROOT / "app.py")],
            env=env,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        output = done.stdout + done.stderr

        self.assertEqual(done.returncode, 2, output)
        self.assertIn("UPSTASH_REDIS_REST_URL", output)
        self.assertNotIn("Traceback", output)
        self.assertNotIn("fake-key", output)


class ExampleTests(PublicTestCase):
    def example(self, language="hi-IN"):
        body = json.dumps({"language": language}).encode()
        data = json.loads(self.post("/api/example", body, "application/json")[1])
        self.assertEqual(len(data["tokens"]), len(data["lines"]))
        return [
            {"text": text, "language": data["language"], "token": token}
            for text, token in zip(data["lines"], data["tokens"])
        ]

    def spent(self):
        return dict(self.counter.values)

    def reading(self, line, aid="roman"):
        body = json.dumps({**line, "aid": aid, "target": "en-IN"}).encode()
        return self.post("/api/reading", body, "application/json")

    def test_each_of_its_readings_is_paid_for_once(self):
        line = self.example()[0]
        for aid in ("roman", "meaning"):
            first = self.reading(line, aid)[1]
            after_one = self.spent()

            response, again = self.reading(line, aid)

            self.assertEqual((response.status, again), (200, first), aid)
            self.assertEqual(self.spent(), after_one, aid)
        self.assertEqual(len(self.client.read), 2)

    def test_readings_of_other_lines_are_not_kept(self):
        line = self.signed_line()
        self.reading(line)
        self.reading(line)

        self.assertEqual(len(self.client.read), 2)

    def test_asking_for_it_costs_nothing(self):
        self.example()

        self.assertEqual((self.spent(), self.client.spoken), ({}, []))

    def test_its_lines_are_signed_like_any_others(self):
        line = self.example()[0]

        self.assertEqual(self.speak(line)[0].status, 200)
        self.assertEqual(self.speak({**line, "text": "Say anything I like."})[0].status, 403)

    def test_each_of_its_voices_is_paid_for_once(self):
        line = self.example()[0]
        first = self.speak(line)[1]
        after_one = self.spent()

        response, again = self.speak(line)

        self.assertEqual((response.status, again), (200, first))
        self.assertEqual(len(self.client.spoken), 1)
        self.assertEqual(self.spent(), after_one)

    def test_other_lines_are_not_kept(self):
        line = self.signed_line()
        self.speak(line)
        self.speak(line)

        self.assertEqual(len(self.client.spoken), 2)


if __name__ == "__main__":
    unittest.main()
